"""Synthetic office variants only. No network, kit, credentials or official jobs."""

import asyncio
import json
import time
from decimal import Decimal
from types import SimpleNamespace

import openpyxl
import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

from brok_agent import checker, llm as gateway
from brok_agent.config import Clock, Config
from brok_agent.container import brok
from brok_agent.llm import LLM, OutOfTime, Pace, ToolCall
from brok_agent.planner import Look, Plan, expected_outputs
from brok_agent.tools import run_tool, screen, web, shell
from brok_agent.tools.base import Container, State
from .conftest import MODELS, answer
from .test_agent import PLAN, WRITE, saved

pytest_plugins = ["tests.test_agent"]


@pytest.mark.parametrize(
    "text,want",
    [
        ("If requested, save /app/output/x.csv", []),
        ("Nếu thiếu, ghi /app/output/missing.json", []),
        ("Ghi /app/output/ok.csv nhưng không được ghi /app/output/b.csv", ["ok.csv"]),
        ("Never create /app/output/x. Save /app/output/z.", ["z"]),
        ("Save '/app/output/báo cáo.xlsx' and /app/output/1.csv", ["báo cáo.xlsx", "1.csv"]),
        ("Write /app/output/a if approved", []),
        ("Ví dụ /app/output/b.csv. Ghi /app/output/x/<id>.json", ["x"]),
        ("Save /app/output/../x", []),
    ],
)
def test_scope(text, want):
    assert expected_outputs(text) == ["/app/output/" + x for x in want]


@pytest.mark.parametrize(
    "value,locale,expected",
    [
        ("1.500.000", None, "1500000"),
        ("1,500,000", None, "1500000"),
        ("1.500", "en", "1.500"),
        ("1.500", "vi", "1500"),
        ("-1.100,03 đ", "vi", "-1100.03"),
        ("(1,500.25)", "en", "-1500.25"),
    ],
)
def test_amounts(value, locale, expected):
    assert brok.amount(value, locale) == Decimal(expected)


def test_column_and_dates():
    assert brok.column_amounts(["1.500", "1.501,20"]) == [1500, Decimal("1501.20")]
    for vals in (["1.500"], ["12.32", "1,50"], ["2,00,0"]):
        with pytest.raises(ValueError):
            brok.column_amounts(vals)
    with pytest.raises(ValueError):
        brok.office_date("03/04/2026")
    assert brok.office_date("03/04/2026", "dmy").month == 4
    assert brok.office_date("12/30/2026").day == 30
    with pytest.raises(ValueError):
        brok.index_rows([{"a": "A\u0301", "b": "01"}, {"a": "Á", "b": "01"}], ["a", "b"])


def test_invariants(tmp_path):
    book = openpyxl.Workbook()
    sheet, path = book.active, tmp_path / "báo cáo.xlsx"
    sheet.title = "Tháng"
    sheet.append(["id", "VND", "total"])
    sheet.append(["02", 14000, "=B2"])
    sheet.append(["01", 11000, "=B3"])
    book.save(path)
    args = path, "Tháng", ["id", "VND", "total"], 2
    assert brok.validate_sheet(*args, unique=["id"], totals={"VND": 25000}, formulas=["C2"]) == 2
    for kwargs in ({"totals": {"VND": 10}}, {"formulas": ["A2"]}):
        with pytest.raises(ValueError):
            brok.validate_sheet(*args, **kwargs)
    sheet["B2"] = "14000"
    book.save(path)
    with pytest.raises(ValueError):
        brok.validate_sheet(*args, totals={"VND": 25000})


class Site:
    def __init__(self, results):
        self.results, self.requests = iter(results), []

    async def helper(self, cmd, args, timeout):
        self.requests += args["requests"]
        return {"ok": True, "text": "page", "results": next(self.results)}


@pytest.mark.parametrize(
    "result", [[], [{"status": 0}], [{"status": 503}], [{"status": 200}], [{"status": 200, "rejected": True}]]
)
async def test_read_after_write(result):
    row = {"url": "/records", "json": {"id": "A-12"}}
    state = State(Config(), kind="web")
    site = Site(
        [
            result,
            [{"status": 200, "records": [{"id":"A-123","status":"Paid"}, {"id":"A-12","status":"Unpaid"}]}],
            [{"status": 200, "records": [{"id":"A-12","status":"Paid"}]}],
        ]
    )
    assert not (await web.http_request(site, state, [row, row], reason="A-12 invoice")).ok
    await web.http_request(site, state, send_held=True)
    assert len(site.requests) == 1 and site.requests[0]["method"] == "POST"
    assert not (await web.http_request(site, state, [row], reason="A-12 invoice")).ok
    check = [{"write": "W1", "entity": "A-12", "expected": "Paid", "url": "/list"}]
    assert not (await web.http_request(site, state, verify=check)).ok
    assert (await web.http_request(site, state, verify=check)).ok
    assert [r["method"] for r in site.requests] == ["POST", "GET", "GET"]
    assert list(state.writes.values()) == ["verified"]


def test_invalidate_before_send_and_json_error(monkeypatch, tmp_path):
    monkeypatch.setattr(brok, "SITE", tmp_path)
    (tmp_path / "tables.json").write_text("{}")
    monkeypatch.setattr(
        brok, "fetch", lambda *args: (200, "http://shop.local/save", "application/json", b'{"success":false}')
    )
    got = brok.cmd_http({"requests": [{"method": "POST", "url": "http://shop.local/save"}]})
    assert got["results"][0]["rejected"] and not (tmp_path / "tables.json").exists()


async def test_cancellation_stops_worker(make_run):
    run, _ = await make_run()
    entered, exited = asyncio.Event(), asyncio.Event()

    async def wait():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            exited.set()

    run.work = wait
    job = asyncio.create_task(run.go())
    await entered.wait()
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert exited.is_set()
    with pytest.raises(OutOfTime):
        await run.box.exec("echo late")


async def test_bound_command(tmp_path):
    calls = []

    async def execute(cmd, timeout_sec):
        calls.append((cmd, timeout_sec))
        return SimpleNamespace(stdout="", stderr="", return_code=0)

    box = Container(SimpleNamespace(exec=execute), tmp_path)
    box.clock = SimpleNamespace(left=lambda: 12)
    await box.exec("echo OK", 90)
    assert calls == [("timeout -k 1 8 bash -c 'echo OK'", 10)]


def test_quota_window(monkeypatch):
    current = [100.0]
    monkeypatch.setattr(gateway.time, "time", lambda: current[0])
    pace, config = Pace(), Config(rpm=2, tpm=100)
    assert pace.reserve(80, config) == 0 and pace.reserve(25, config) > 0
    pace.settle(1, 80, 60)
    assert pace.reserve(25, config) == 0 and pace.reserve(1, config) > 0
    current[0] = 120
    assert pace.reserve(10, config) == 0
    pace.hit("75")
    assert pace.wait() >= 75


async def test_quota_deadline(make_llm):
    llm, client = make_llm(answer("late"), config=Config(hard_deadline=28))
    gateway.PACE.hit("60")
    with pytest.raises(OutOfTime):
        await llm.call([], role="pro")
    assert not client.requests


async def test_partial_and_retry_counted(make_run):
    run, client = await make_run(
        answer("partial", finish=None),
        PLAN,
        answer("", WRITE),
        answer("", ("finish", {"summary": "ok"})),
        answer('{"pass":true,"issues":[]}'),
    )
    await run.go()
    data = saved(run)
    HarborTrajectory.model_validate(data)
    assert data["steps"][1]["extra"]["discarded"]
    assert run.llm.stats["issued"] == len(client.requests) == 5 and run.log.prompt_tokens == 500
    assert run.state.memory.items["F1"].status == "verified"


async def test_claim_is_not_evidence(make_llm):
    quote = "Limit <= 10.50"
    issue = {
        "requirement": "R1",
        "quote": quote,
        "issue": "over",
        "observed": "total=99",
        "check": "sum column",
        "fix": "recalculate",
    }
    response = answer(json.dumps({"pass": False, "issues": [issue]}))
    llm, _ = make_llm(response, response, response)
    state = State(Config())
    plan = Plan(requirements=["total"])
    state.memory.start("total", plan, [])
    for source, obs, want in [
        (quote, "total=99", True),
        ("Limit >= 10.50", "total=99", False),
        (quote, "total=10", False),
    ]:
        issues = await checker.check_meaning(llm, "total", Look(source), plan, state, obs, quote, [], [quote], None)
        assert bool(issues) == want


async def test_recall_is_scoped():
    state = State(Config())
    exact = "INV-001 | 12.300,20 | >= 12/11/2026 | except A"
    state.memory.record("read_document", "x" * 5000 + "\n" + exact)
    call = ToolCall("1", "recall", {"query": "INV-001"})
    assert exact in (await run_tool(call, None, state, None, None)).text
    assert exact not in (await run_tool(call, None, State(Config()), None, None)).text


def test_protected_sources_and_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(brok, "HOME", tmp_path)
    monkeypatch.setattr(brok, "OUTPUT", tmp_path / "output")
    file = brok.OUTPUT / "doc.json"
    file.parent.mkdir()
    file.write_text("{}")
    backed = brok.checkpoint({"outputs": [str(file)]})
    file.write_text("{")
    assert brok.restore(backed)["ok"] and file.read_text() == "{}"
    with pytest.raises(ValueError):
        brok.fetch("https://not-an-app.invalid")
    with pytest.raises(ValueError):
        LLM(
            base_url="https://example.invalid",
            api_key="",
            models=MODELS,
            config=Config(),
            clock=Clock(Config()),
            logger=None,
        )
    for code in ("import requests", "import brok;brok.page('/')", "curl localhost"):
        assert shell._refuse(State(Config(), "screen"), code) is not None


async def test_incomplete_ocr(make_llm):
    llm, _ = make_llm(answer("=== 1\nx\n=== 1\ny"))

    async def pictures(paths):
        return [b"a"] * len(paths)

    text, complete = await screen.written_out(SimpleNamespace(images=pictures), llm, None, ["a", "b"])
    assert not complete and "CHƯA" in text and "TRỌN" not in text


def test_stale_frame(monkeypatch, tmp_path):
    actions = []

    class Display:
        size = (800, 600)

        def shot(self, path):
            path.write_bytes(b"screen2")

        def act(self, step):
            actions.append(step)

    monkeypatch.setattr(brok, "HOME", tmp_path)
    monkeypatch.setattr(brok, "screen_kind", lambda: "http")
    monkeypatch.setattr(brok, "HttpScreen", Display)
    monkeypatch.setattr(brok, "image_size", lambda p: "800x600")
    monkeypatch.setattr(brok, "enlarge", str)
    monkeypatch.setattr(brok, "sh", lambda *a: SimpleNamespace(stdout=b"pixels"))
    monkeypatch.setattr(brok, "same_picture", lambda a, b: a.read_bytes() == b.read_bytes())
    monkeypatch.setattr(time, "sleep", lambda _: None)
    (tmp_path / "last-frame.png").write_bytes(b"screen1")
    got = brok.cmd_gui({"actions": [{"type": "click", "x": 2, "y": 2}]})
    assert got["stale"] and not actions and not got["ok"]


def test_read_only_analytics(tmp_path):
    from scripts.analyze import analyze

    for idx, reward in enumerate([1, None, 0.5, 0]):
        path = tmp_path / str(idx)
        (path / "agent").mkdir(parents=True)
        data = {
            "task_name": "d2.example",
            "agent_result": {
                "n_input_tokens": 120,
                "n_output_tokens": 10,
                "metadata": {"kind": "files", "seconds": idx + 1, "gateway": {"RateLimitError": idx}, "review": "pass"},
            },
            "verifier_result": {"rewards": {"reward": reward}},
        }
        (path / "result.json").write_text(json.dumps(data))
        step = {
            "source": "agent",
            "model_name": "v-pro",
            "metrics": {"prompt_tokens": 120, "completion_tokens": 10},
            "extra": {"purpose": "execute", "response_id": "id", "tools": [{"name": "gui", "ok": False}]},
        }
        (path / "agent" / "trajectory.json").write_text(json.dumps({"steps": [step]}))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    report = analyze(tmp_path)
    assert report["overall"]["graded"] == 3 and report["overall"]["mean_reward"] == 0.5
    assert report["modalities"]["files"]["partial"] == 1
    assert report["groups"]["d2"]["seconds"]["p95"] == 4
    assert report["gateway"]["RateLimitError"] == 6 and report["tokens_by_phase"]["execute"] == 520
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


@pytest.mark.parametrize("entity,decision", [("A-71", "Đã duyệt"), ("ID-329", "Rejected"), ("X-07", "Paid")])
async def test_mock_web_run(make_run, entity, decision):
    post = (
        "http_request",
        {
            "requests": [{"url": "/save", "json": {"id": entity, "state": decision}}],
            "reason": f"{entity} decision under signed policy",
        },
    )
    again = ("http_request", {"send_held": True})
    check = ("http_request", {"verify": [{"write": "W1", "entity": entity, "url": "/rows", "expected": decision}]})
    run, client = await make_run(
        PLAN,
        answer("", post, again),
        answer("", again),
        answer("", check),
        answer("", ("finish", {"summary": "checked"})),
        answer('{"pass":true,"issues":[]}'),
    )
    run.instruction = "Apply the policy on http://example.local/records"
    sent = []

    async def helper(name, args, timeout):
        if name == "look":
            return {"kind": "web", "text": "table", "origin": "http://example.local"}
        if name == "check":
            return {"text": "", "problems": []}
        assert name == "http"
        sent.extend(args["requests"])
        return {"ok": True, "text": "page", "results": [{"status": 200, "records": [{"id":entity,"status":decision}]}]}

    run.box.helper = helper
    await run.go()
    assert run.ended == "xong" and list(run.state.writes.values()) == ["verified"]
    assert [r["method"] for r in sent] == ["POST", "GET"]
    assert client.requests[2]["reasoning_effort"] == "medium"
    HarborTrajectory.model_validate(saved(run))


async def test_unconfirmed_click_does_not_count_as_success(make_run):
    click = (
        "gui",
        {"commits": True, "button": "Approve", "note": "AB-21 eligible, rule 2", "actions": [{"type": "click", "point": [100, 200]}]},
    )
    finish = ("finish", {"summary": "viewed"})
    run, _ = await make_run(
        PLAN,
        answer("", click),
        answer("", click),
        answer('{"anh":[{"chu":"Approve","loai":"nut","disabled":false}]}'),
        answer("", finish),
        answer("", finish),
        answer('{"pass":true,"issues":[]}'),
    )
    run.instruction = "Inspect record"
    actions = []

    async def helper(name, args, timeout):
        if name == "look":
            return {"kind": "screen", "text": "table"}
        if name == "check":
            return {"text": "", "problems": []}
        if name == "aim":
            return {"ok": True, "images": ["x"], "digests": ["d"]}
        actions.extend(args["actions"])
        return {"ok": True, "text": "clicked", "images": ["x"], "signature": "abc"}

    async def pictures(paths):
        return [b"x"] * len(paths)

    run.box.helper, run.box.images = helper, pictures
    await run.go()
    assert len(actions) == 1 and list(run.state.writes.values()) == ["attempted"]
    assert "chưa xác minh" in run.ended
    HarborTrajectory.model_validate(saved(run))


async def test_static_scroll_vs_real_change():
    class Frames:
        def __init__(self):
            self.n = 0

        async def helper(self, cmd, args, timeout):
            self.n += 1
            return {"ok": True, "text": "ok", "images": [], "signature": str(min(self.n, 6))}

        async def images(self, paths):
            return []

    state, box = State(Config(), "screen"), Frames()
    for n in range(8):
        await screen.gui(box, state, [{"type": "scroll", "dy": 3}])
        assert state.decide_next == (n == 7)


async def test_unknown_check_never_passes(make_run):
    finish = answer("", ("finish", {"summary": "ok"}))
    run, _ = await make_run(PLAN, finish, config=Config(max_corrections=0))

    async def helper(name, args, timeout):
        return {"text": "failure", "ok": False}

    run.box.helper = helper
    await run.go()
    assert run.state.memory.items["F1"].status == "blocked" and run.ended != "xong"


def test_real_offline_wheels():
    import subprocess
    import sys

    wheels = sorted((brok.Path(brok.__file__).parent / "libs").glob("*.whl"))
    code = "import sys;sys.path[:0]=sys.argv[1:];import openpyxl;print(openpyxl.__version__)"
    assert subprocess.check_output([sys.executable, "-S", "-c", code, *wheels], text=True).strip() == "3.1.5"


def test_duplicate_offsets_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(brok, "SITE", tmp_path / "site")
    view = brok.Overview("http://store.local")
    view.scripts = ["/client.js"]
    seen = []

    def many(urls):
        seen.extend(urls)
        return [
            (200, u, "text/javascript", b'"/api/list"')
            if u.endswith("js")
            else (200, u, "application/json", b'{"items":[1],"nextOffset":2}')
            for u in urls
        ]

    view.many = many
    view.read_api()
    assert seen.count("/api/list?offset=2") == 1 and view.missed


async def test_no_release_to_fallback_model():
    state = State(Config(), "web", gate_shown=True, last_model=MODELS[0])
    site = Site([])
    result = await web.http_request(site, state, [{"url": "/write", "data": {"id": 7}}], reason="rule")
    assert not result.ok and not site.requests and state.decide_next


def test_citations_preserve_provenance():
    state = State(Config())
    m = state.memory
    m.start("Use all orders", Plan(requirements=["Use /app/files/X", "Reconcile"]), [])
    m.record("claim", "invoice A-15")
    m.cite({"R1": "invoice A-15"})
    assert m.items["R1"].status == "pending"
    m.record("read_document", "invoice A-15 | 15.500")
    m.cite({"R1": "invoice A-15"})
    assert m.items["R1"].status == "inspected" and m.items["R2"].status == "pending"
    assert m.items["R1"].sources == ["/app/files/X"]


async def test_malformed_or_timed_out_review(make_llm):
    llm, _ = make_llm(answer(""), answer('{"pass":true,"issues":[]}', finish="length"))
    state = State(Config())
    for _ in range(2):
        assert await checker.check_meaning(llm, "s", Look(""), Plan(), state, "{}", "ok", [], [], None) == []
        assert state.review == "inconclusive"


async def test_held_confirmation_is_not_discarded():
    a = {"method": "POST", "url": "/save", "data": {"id": "13"}}
    b = {"method": "POST", "url": "/save", "data": {"id": "14"}}
    confirm = {**a, "data": {"id": "13", "confirmed": "yes"}}
    site = Site([[{"status": 200, "confirm": confirm}], [{"status": 200}]])
    state = State(Config(), kind="web", gate_shown=True)
    await web.http_request(site, state, [a], reason="rule")
    assert not (await web.http_request(site, state, [b], reason="rule")).ok
    assert state.held == [confirm]
    await web.http_request(site, state, send_held=True)
    assert not (await web.http_request(site, state, [a], reason="rule")).ok
    assert site.requests == [a, confirm]


async def test_rotation_and_crop_options_preserved():
    from brok_agent.tools.images import view_image

    class Picture:
        async def helper(self, command, args, timeout):
            assert args["rotate"] == 90 and args["crop"] == [0, 100, 500, 700] and args["paths"] == ["x.tif#2"]
            return {"ok": True, "text": "ok", "images": ["image.jpg"]}

        async def images(self, paths):
            return [b"jpg"]

    assert (await view_image(Picture(), State(Config()), ["x.tif#2"], [0, 100, 500, 700], 90)).images == [b"jpg"]


async def test_mislabeled_page_retried_without_overwrite(make_llm):
    import io
    import zipfile
    from brok_agent.tools.images import transcribe

    groups = []

    class Scans:
        async def helper(self, command, args, timeout):
            groups.append(args["paths"])
            return {"ok": True, "pack": "x"}

        async def get(self, path):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as archive:
                for n in range(len(groups[-1])):
                    archive.writestr(f"{n}.jpg", b"jpg")
            return out.getvalue()

        async def put(self, text, target):
            assert json.loads(text) == {"one": "correct", "two": "kept"}

    llm, _ = make_llm(answer("=== 1\nbad\n=== 2\nkept\n=== 1\nwrong"), answer("=== 1\ncorrect"))
    text = await transcribe(Scans(), llm, None, [{"path": "one"}, {"path": "two"}], 3000)
    assert "correct" in text and "wrong" not in text and groups == [["one", "two"], ["one"]]


def test_offline_utf16_and_binary_check(tmp_path, monkeypatch):
    assert brok.decode("Đơn".encode("utf-16"))[0] == "Đơn"
    monkeypatch.setattr(brok, "HOME", tmp_path)
    monkeypatch.setattr(brok, "APP", tmp_path / "app")
    monkeypatch.setattr(brok, "OUTPUT", tmp_path / "app/output")
    brok.OUTPUT.mkdir(parents=True)
    (tmp_path / "goc.json").write_text("{}")
    doc = brok.OUTPUT / "x.csv"
    doc.write_text("name;sum\nLan;14,50\nAn;3\n", encoding="utf8")
    assert brok.cmd_check({"outputs": [str(doc)]})["ok"]
    broken = brok.OUTPUT / "bad.xlsx"
    broken.write_bytes(b"invalid workbook")
    assert not brok.cmd_check({"outputs": [str(broken)]})["ok"]
