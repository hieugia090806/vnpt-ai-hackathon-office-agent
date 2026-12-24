import json
import zipfile

import pytest

from brok_agent.config import Config
from brok_agent.container import brok
from brok_agent.conversation import Conversation, image_message, size
from brok_agent.planner import expected_outputs
from brok_agent.tools import run_tool, schemas
from brok_agent.tools.base import HELPER, HELPER_SOURCE, HOME, Container, State
from brok_agent.tools.screen import with_xy
from brok_agent.tools.shell import writes_to_site
from brok_agent.llm import ToolCall


@pytest.fixture
async def box(environment, tmp_path):
    box = Container(environment, tmp_path / "logs")
    await box.exec(f"mkdir -p {HOME}/work {HOME}/out {HOME}/img")
    await environment.upload_file(HELPER_SOURCE, HELPER)
    return box


async def use(box, state, name, **arguments):
    return await run_tool(ToolCall("1", name, arguments), box, state, None, None)


@pytest.mark.parametrize("code, blocked", [
    ("curl -X POST http://shop.local/a", True),
    ("import requests; requests.post('http://shop.local/a', data={})", True),
    ("curl -s http://shop.local/a", False),
    ("import brok; print(brok.page('http://shop.local/a'))", False),
    ("curl -d x=1 https://pypi.org/x", False)])
def test_scripts_may_read_a_site_but_not_write(code, blocked):
    assert writes_to_site(code) is blocked


async def test_first_write_waits_for_a_review_and_duplicates_are_stopped(box, monkeypatch):
    sent = []

    async def helper(command, arguments, timeout=60):
        sent.append(arguments["requests"])
        return {"ok": True, "text": "được", "results": [{"status": 200}]}

    monkeypatch.setattr(box, "helper", helper)
    state = State(Config(), kind="web")
    write = {"requests": [{"method": "POST", "url": "http://shop.local/duyet/1", "data": {"ma": "A"}}]}
    assert not (await use(box, state, "http_request", **write)).ok                     # no reason
    assert not (await use(box, state, "http_request", **write, reason="Điều 1")).ok    # the review
    assert not sent and state.decide_next
    assert (await use(box, state, "http_request", **write, reason="Điều 1")).ok
    assert not (await use(box, state, "http_request", **write, reason="Điều 1")).ok    # the same again
    assert len(sent) == 1 and len(state.ledger) == 1


async def test_writes_stay_inside_the_output_folder(box):
    state = State(Config())
    assert not (await use(box, state, "write_output", path="/app/files/a.txt", content="x")).ok
    assert not (await use(box, state, "write_output", path="../../etc/a", content="x")).ok
    assert not (await use(box, state, "write_output", path="a.json", content="{sai")).ok


async def test_long_output_is_cut_and_failures_are_told(box):
    state = State(Config())
    long = await use(box, state, "run_python", code="print('a' * 50000)")
    assert long.ok and len(long.text) < 8000 and "đã cắt" in long.text
    broken = await use(box, state, "run_python", code="1/0")
    assert not broken.ok and "ZeroDivisionError" in broken.text
    slow = await use(box, state, "run_command", command="sleep 30", timeout_sec=5)
    assert not slow.ok and "quá 5 giây" in slow.text


async def test_mistakes_of_the_model_become_messages(box):
    state = State(Config())
    assert "Không có công cụ" in (await use(box, state, "gui")).text       # exists, but not for this kind of task
    assert "Thiếu tham số" in (await use(box, state, "run_python")).text


async def test_a_workbook_is_read(box, environment):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active.append(["Mã", "Số tiền"])
    book.active.append(["PC-01", 1250000])
    book.save(environment.root / "app/files/so.xlsx")
    text = (await use(box, State(Config()), "read_document", paths=["/app/files/so.xlsx"])).text
    assert "PC-01" in text and "1250000" in text.replace(".", "").replace(",", "")


def test_points_are_turned_into_x_and_y():
    assert with_xy({"type": "click", "point": [10, 20]}) == {"type": "click", "x": 10, "y": 20}
    assert with_xy({"type": "click", "point": [0, 0, 10, 20]}) == {"type": "click", "x": 5, "y": 10}


def test_outputs_named_in_the_statement():
    text = "Ghi `/app/output/a.json`, và /app/output/bang.xlsx. Mỗi mục ở /app/output/thu/<ma>.txt; không ghi gì khác vào /app/output/."
    assert expected_outputs(text) == ["/app/output/a.json", "/app/output/bang.xlsx", "/app/output/thu"]


def test_old_images_leave_the_conversation():
    talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=2, keep_images=2)
    for n in range(5):
        talk.add_reply({"role": "assistant", "content": str(n)})
        talk.add(image_message(f"ảnh {n}", [b"\x89PNG"]))
    assert json.dumps(talk.messages()).count("data:image") == 2


async def test_compaction_keeps_tool_calls_with_their_answers():
    talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=3, keep_images=2)
    for n in range(12):
        call = {"id": str(n), "type": "function", "function": {"name": "f", "arguments": "{\"x\": \"" + "b" * 1500 + "\"}"}}
        talk.add_reply({"role": "assistant", "content": None, "tool_calls": [call]})
        talk.add({"role": "tool", "tool_call_id": str(n), "content": "a" * 3000})
    before = size(talk.messages())

    async def summarise(prompt):
        assert "aaa" in prompt
        return "ghi chú"

    await talk.compact(summarise, 4000)
    messages = talk.messages()
    assert size(messages) < before / 2 and any("ghi chú" in str(m["content"]) for m in messages)
    asked = {c["id"] for m in messages for c in m.get("tool_calls", [])}
    assert asked == {m["tool_call_id"] for m in messages if m["role"] == "tool"} and messages[0]["role"] == "system"


def test_each_kind_of_task_gets_its_tools():
    names = {kind: {t["function"]["name"] for t in schemas(kind)} for kind in ("files", "web", "screen")}
    assert "http_request" in names["web"] and "gui" in names["screen"]
    assert all("finish" in n for n in names.values()) and "gui" not in names["files"]


def test_fill_empties_the_field_first():
    steps = brok.expand({"type": "fill", "x": 5, "y": 6, "text": "Cần Thơ"})
    assert [s["type"] for s in steps] == ["click", "key", "key", "key", "type"]
    assert "click" not in [s["type"] for s in brok.expand({"type": "fill", "text": "a"})]
    assert len(brok.expand({"type": "key", "keys": ["tab"], "times": 3})) == 3


def test_points_are_scaled_to_the_screen():
    assert brok.normalise({"type": "click", "x": 500, "y": 1000}, (1280, 800), "permille") == {"type": "click", "x": 640, "y": 799}


async def test_the_screen_is_used_only_through_the_gui_tool(box):
    refused = await use(box, State(Config(), kind="screen"), "run_command", command="xdotool mousemove 1 1 click 1")
    assert not refused.ok and "gui" in refused.text


def test_slides_are_read_without_any_library(tmp_path):
    slide = ('<p:sld xmlns:p="p" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Doanh thu </a:t></a:r>'
             '<a:r><a:t>45 tỷ</a:t></a:r></a:p></p:sld>')
    with zipfile.ZipFile(tmp_path / "a.pptx", "w") as z:
        z.writestr("ppt/slides/slide10.xml", slide.replace("45", "10"))
        z.writestr("ppt/slides/slide2.xml", slide)
    text = brok.read(tmp_path / "a.pptx")
    assert "Doanh thu 45 tỷ" in text and text.index("45 tỷ") < text.index("10 tỷ")
