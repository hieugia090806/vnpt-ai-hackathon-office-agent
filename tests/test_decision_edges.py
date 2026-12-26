"""Integrity, budget and workflow checks for the decision guards."""

import json
from types import SimpleNamespace

import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

from brok_agent.config import Config
from brok_agent.container import brok
from brok_agent.tools import screen, web
from brok_agent.tools.decisions import guard, evidence

from .conftest import answer
from .test_agent import PLAN, saved
from .test_decisions import App, click, task, use

pytest_plugins = ["tests.test_agent"]


def limit(left="12", op="<=", right="12"):
    return {"kind": "number", "left": left, "op": op, "right": right}


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [None],
        [{}],
        [limit("NaN")],
        [limit("Infinity")],
        [limit("12 USD", "<=", "12 VND")],
        [limit("1", "=", "2")],
        [limit(), limit("13")],
        [dict(limit(), kind="other")],
    ],
)
def test_invalid_predicate(bad):
    assert guard(bad)


async def test_batch_validates_every_item_before_sending():
    app, state = App(), task("web")
    batch = [{"url": "/save", "data": {"id": n}, "checks": [limit(str(n))]} for n in [12, 13]]
    result = await use(app, state, requests=batch, reason="limit")
    assert not result.ok and "2" in result.text
    assert app.posts == 0 and not state.writes


async def test_hold_and_release_with_predicates():
    class Capture(App):
        async def helper(self, command, args, timeout):
            self.sent = args["requests"]
            return await super().helper(command, args, timeout)

    app, state = Capture(), task("web")
    state.gate_shown = False
    req = {"url": "/save", "json": {"id": "X", "decision": "reject"}, "checks": [limit("13", ">", "12")]}
    assert not (await use(app, state, requests=[req], reason="exceeds")).ok
    assert app.posts == 0 and state.held[0]["checks"]
    assert (await use(app, state, send_held=True)).ok
    assert app.posts == 1 and app.sent == [{"method": "POST", "url": "/save", "json": req["json"]}]


@pytest.mark.parametrize(
    "row",
    [
        {"ID": "A", "Note": "Paid", "Status": "Open"},
        {"ID": "A", "State": "Open", "Status": "Paid"},
        {"ID": "B", "Note": "A", "Status": "Paid"},
        {"ID": "A", "Status": "Unpaid"},
    ],
)
def test_ambiguous_or_wrong_field(row):
    assert not evidence([row], "A", "Paid")
    assert not evidence([row], "A", "Paid", "Note")


def test_custom_and_duplicate_columns():
    row = {"Key": "A", "Outcome": "Paid"}
    assert evidence([row], "A", "Paid", "Outcome", "Key")
    assert not evidence([row, row], "A", "Paid", "Outcome", "Key")
    table = SimpleNamespace(tables=[[["ID", "Status", "STATUS"], ["A", "Paid", "Open"]]])
    assert brok.read_records(table, "text/html", "").get("truncated")


@pytest.mark.parametrize("body", ["{}[", '{"items":[{"id":1}],"nextOffset":2}', "[null]", "42"])
def test_malformed_or_partial_json(body):
    assert brok.read_records(None, "application/json", body).get("truncated")


def test_exact_request_binding():
    assert not web.contains(web.signature({"url": "/save", "data": {"note": "pay A-07 today"}}), "A-07")
    assert web.contains(web.signature({"url": "/save/A%2D07"}), "A-07")
    assert web.contains(web.signature({"url": "/save?order=A-07"}), "A-07")
    assert web.contains(web.signature({"url": "/save", "json": {"order": {"id": "A-07"}}}), "A-07")


async def test_one_get_for_two_writes_and_fresh_contradiction(monkeypatch):
    seen = []

    def fetch(*args):
        seen.append(args[:2])
        status = "Paid" if len(seen) == 1 else "Rejected"
        body = [{"ID": k, "State": status} for k in ("X", "Y")]
        return 200, args[0], "application/json", json.dumps(body).encode()

    monkeypatch.setattr(brok, "fetch", fetch)
    app, state = App(), task("web")
    state.origin = "http://shop.local"
    await use(app, state, requests=[{"url": "/save", "json": {"id": k}} for k in ("X", "Y")], reason="policy")
    checks = [{"write": f"W{i}", "entity": k, "url": "/list", "expected": "Paid"} for i, k in enumerate(("X", "Y"), 1)]
    assert (await use(app, state, verify=checks)).ok
    assert seen == [("http://shop.local/list", "GET")]
    assert not (await use(app, state, verify=checks)).ok
    assert set(state.writes.values()) == {"unknown"} and len(seen) == 2


@pytest.mark.parametrize("seconds,extra,valid", [(120, "=== 2\nB", True), (120, "=== 3\nB", False), (55, "", False)])
async def test_one_missing_page(seconds, extra, valid):
    counts = []

    async def ask(messages, **kwargs):
        counts.append(str(messages).count("data:image"))
        content = "=== 1\nA\n=== 3\nC" if len(counts) == 1 else extra
        return SimpleNamespace(content=content, finish_reason="stop")

    llm = SimpleNamespace(clock=SimpleNamespace(left=lambda: seconds), config=Config(), call=ask)
    text, complete = await screen.written_out(App(), llm, None, ["1", "2", "3"])
    assert counts == ([3, 1] if seconds > 75 else [3])
    assert complete == valid
    if complete:
        assert "=== 1\nA\n=== 2\nB\n=== 3\nC" in text


async def test_verified_screen_conflict_and_replay():
    app, state = App(row="A-07 | Đã duyệt | -"), task("screen")
    await use(app, state, **click())
    await use(app, state, actions=[{"type": "read_page"}])
    assert state.writes == {"G1": "verified"}
    await use(app, state, **click(actions=[{"type": "click", "point": [100, 100]}]))
    assert app.clicks == 1
    app.row = "A-07 | Chờ | -"
    await use(app, state, actions=[{"type": "read_page"}])
    assert state.writes == {"G1": "unknown"}


async def test_screen_review_to_finish(make_run):
    commit = ("gui", click(checks=[limit()]))
    run, _ = await make_run(
        PLAN,
        answer("", commit),
        answer("", commit),
        answer('{"anh":[{"chu":"Duyệt","loai":"nut","disabled":false}]}'),
        answer("", ("gui", {"note": "Đọc lại danh sách", "actions": [{"type": "read_page"}]})),
        answer("=== 1\n| Mã | Trạng thái |\n| --- | --- |\n| A-07 | Đã duyệt |"),
        answer("", ("finish", {"summary": "A-07 đã duyệt"})),
        answer('{"pass":true,"issues":[]}'),
    )
    app = App()

    async def helper(name, args, timeout):
        if name == "look":
            return {"kind": "screen", "text": "table", "signature": "initial"}
        if name == "check":
            return {"text": "", "problems": []}
        return await app.helper(name, args, timeout)

    run.instruction = "Duyệt đơn A-07 nếu số tiền không vượt hạn mức."
    run.box.helper, run.box.images = helper, app.images
    await run.go()
    assert app.clicks == 1 and run.state.writes == {"G1": "verified"}
    assert run.ended == "xong"
    HarborTrajectory.model_validate(saved(run))


@pytest.mark.parametrize("seen,allowed", [("A-07", True), ("A-071", False), ("[mờ]", False)])
async def test_same_caption_different_rows(seen, allowed):
    class Row(App):
        async def call(self, messages, **kwargs):
            assert "A-07" not in str(messages)
            result = {"chu": "Duyệt", "loai": "nut", "row_id": seen, "disabled": False}
            return SimpleNamespace(content=json.dumps({"anh": [result]}), finish_reason="stop")

    app, state = Row(), task("screen")
    await use(app, state, **click())
    assert app.clicks == int(allowed)
    await use(app, state, **click(actions=[{"type": "click", "point": [403, 604]}]))
    assert app.clicks == int(allowed)


@pytest.mark.parametrize("lose_ack", [False, True])
async def test_persisted_write_on_loopback(tmp_path, monkeypatch, lose_ack):
    """A local app commits once, even when it closes before replying to POST."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    records = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            records.append(json.loads(data))
            if lose_ack:
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"items": records}).encode())

    class Box:
        async def helper(self, command, args, timeout):
            assert command == "http"
            return brok.cmd_http(args)

    for name in ("HOME", "SITE", "SESSION", "GUI_TOKEN"):
        monkeypatch.setattr(brok, name, tmp_path if name == "HOME" else tmp_path / name)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    state = task("web")
    box = Box()
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        state.origin = f"http://127.0.0.1:{server.server_port}"
        (tmp_path / "origins.txt").write_text(brok.url_origin(state.origin))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            row = {"id": "A-07", "status": "Paid", "note": "Unpaid"}
            post = {"url": "/save", "json": row, "checks": [limit()]}
            result = await web.http_request(box, state, [post], reason="within threshold")
            assert result.ok == (not lose_ack)
            assert not (await web.http_request(box, state, [post], reason="repeat")).ok
            check = {"write": "W1", "entity": "A-07", "expected": "Paid", "url": "/list"}
            assert (await web.http_request(box, state, verify=[check])).ok
            assert records == [row] and list(state.writes.values()) == ["verified"]
        finally:
            server.shutdown()
            worker.join(timeout=3)
