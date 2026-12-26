"""Same scripted inputs for the RC1 and RC2 tool dispatchers. No remote calls."""

import json
from types import SimpleNamespace

import pytest

from brok_agent.config import Config
from brok_agent.container import brok
from brok_agent.llm import ToolCall
from brok_agent.tools import run_tool
from brok_agent.tools.base import State


class App:
    def __init__(self, label="Duyệt", disabled=False, row="", html="", stale=False):
        self.label, self.disabled, self.row, self.html = label, disabled, row, html
        self.clicks = self.posts = self.reads = 0
        self.stale = stale
        self.config = Config()

    async def call(self, messages, **kwargs):
        if "TÂM vòng tròn" in str(messages):
            content = json.dumps({"anh": [{"chu": self.label, "loai": "nut", "disabled": self.disabled}]})
        else:
            self.reads += 1
            content = "=== 1\nMã | Trạng thái | Ghi chú\n" + self.row
        return SimpleNamespace(content=content, finish_reason="stop")

    async def images(self, paths):
        return [b"screen" for _ in paths]

    async def helper(self, command, args, timeout):
        if command == "aim":
            return {"ok": True, "digests": ["spot"], "images": ["a"]}
        if command == "gui":
            if self.stale and args["actions"]:
                self.stale = False
                return {"ok": False, "text": "moved", "stale": True, "signature": "same", "images": ["img"]}
            self.clicks += sum(a["type"] == "click" for a in args["actions"])
            pages = ["page"] if any(a["type"] == "read_page" for a in args["actions"]) else []
            return {"ok": True, "text": "done", "images": ["img"], "signature": "same", "pages": pages}
        assert command == "http"
        if args.get("read_back"):
            return brok.cmd_http(args)
        self.posts += len(args["requests"])
        return {"ok": True, "text": "accepted", "results": [{"status": 200} for _ in args["requests"]]}


def task(kind):
    return State(Config(), kind=kind, gate_shown=True, last_model="vnptai-hackathon-2026/v-pro")


async def use(app, state, **kwargs):
    name = "gui" if state.kind == "screen" else "http_request"
    return await run_tool(ToolCall("call", name, kwargs), app, state, app, None)


def click(**kwargs):
    return dict(
        {
            "actions": [{"type": "click", "point": [402, 604]}],
            "commits": True,
            "note": "Đơn A-07 đủ điều kiện theo mục 4",
            "button": "Duyệt",
            "entity": "A-07",
            "expected": "Đã duyệt",
        },
        **kwargs,
    )


@pytest.mark.parametrize(
    "actual,disabled,allowed",
    [
        ("Từ chối", False, False),
        ("Duyệt", True, False),
        ("Duyệt", False, True),
        ("Không duyệt", False, False),
    ],
)
async def test_gui_button(actual, disabled, allowed):
    app = App(actual, disabled)
    result = await use(app, task("screen"), **click())
    assert app.clicks == int(allowed) and result.ok == allowed


async def test_retarget_after_stale_screen():
    app, state = App(stale=True), task("screen")
    state.frame = "same"
    await use(app, state, **click())
    assert not state.writes and app.clicks == 0
    await use(app, state, **click())
    assert app.clicks == 1


async def test_after_click_do_not_click_again_on_unchanged_screen():
    app, state = App(), task("screen")
    await use(app, state, **click())
    await use(app, state, **click())
    assert app.clicks == 1


@pytest.mark.parametrize(
    "row,verified",
    [
        ("A-07 | Đã duyệt | -", True),
        ("A-07 | Chờ | Đã duyệt", False),
        ("A-071 | Đã duyệt | -", False),
        ("A-07 | Đã duyệt | -\nA-07 | Chờ | -", False),
    ],
)
async def test_gui_readback(row, verified):
    app, state = App(row=row), task("screen")
    await use(app, state, **click())
    await use(app, state, actions=[{"type": "read_page"}])
    assert (state.writes.get("G1") == "verified") == verified


@pytest.mark.parametrize(
    "kind,status,note,want",
    [
        ("html", "Pending", "Paid", False),
        ("json", "Pending", "Paid", False),
        ("html", "Paid", "Pending", True),
        ("json", "Paid", "Pending", True),
        ("html", "Pending", "memo | Paid", False),
    ],
)
async def test_web_readback(monkeypatch, kind, status, note, want):
    rows = (
        "<table><tr><th>Ref</th><th>Status</th><th>Note</th></tr>"
        f"<tr><td>A-07</td><td>{status}</td><td>{note}</td></tr></table>"
    )
    body = rows if kind == "html" else json.dumps([{"Ref": "A-07", "Status": status, "Note": note}])
    monkeypatch.setattr(brok, "fetch", lambda *a: (200, a[0], "text/" + kind, body.encode()))
    app, state = App(), task("web")
    await use(app, state, requests=[{"url": "/pay", "data": {"ref": "A-07"}}], reason="A-07 due")
    result = await use(
        app,
        state,
        verify=[
            {
                "write": "W1",
                "url": "http://shop.local/list",
                "entity": "A-07",
                "expected": "Paid",
                "field": "Status",
                "id_field": "Ref",
            }
        ],
    )
    assert (list(state.writes.values()) == ["verified"]) == want and result.ok == want


@pytest.mark.parametrize(
    "value,op,threshold,kind,ok",
    [
        ("1.500.000", "<", "1500000", "vi", False),
        ("1.500.000", "<=", "1500000", "vi", True),
        ("1,500.01", "<=", "1500", "en", False),
        ("1,500.00", "<=", "1500", "en", True),
        ("2026-03-01", "<=", "2026-02-28", "date", False),
        ("2026-02-28", "<=", "2026-02-28", "date", True),
        ("2026-02-29", "<=", "2026-03-01", "date", False),
        ("1.500", "<", "10", "number", False),
    ],
)
async def test_business_boundary(value, op, threshold, kind, ok):
    app, state = App(), task("web")
    request = {
        "url": "/save",
        "data": {"id": "A-07", "decision": "approve"},
        "checks": [{"left": value, "op": op, "right": threshold, "kind": kind}],
    }
    result = await use(app, state, requests=[request], reason="A-07 under limit")
    assert result.ok == ok and app.posts == int(ok)


async def test_gui_policy_denied():
    app = App()
    await use(app, task("screen"), **click(checks=[{"left": "15", "op": "<", "right": "15", "kind": "number"}]))
    assert app.clicks == 0
