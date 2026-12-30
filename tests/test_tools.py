import shutil
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from brok_agent import checker
from brok_agent.agent import Run
from brok_agent.config import Config
from brok_agent.container import brok
from brok_agent.conversation import Conversation, image_message, size
from brok_agent.planner import expected_outputs
from brok_agent.tools import images, only_looks, run_tool, schemas, screen
from brok_agent.tools.base import HELPER, HELPER_SOURCE, HOME, Container, State
from brok_agent.tools.screen import with_xy
from brok_agent.tools.shell import writes_to_site
from brok_agent.llm import ToolCall

from .conftest import answer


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


async def test_many_writes_come_from_a_file_and_need_not_be_written_again(box, monkeypatch):
    sent = []

    async def helper(command, arguments, timeout=60):
        sent.extend(arguments["requests"])
        return {"ok": True, "text": "xong", "results": [{"status": 200}] * len(arguments["requests"])}

    monkeypatch.setattr(box, "helper", helper)
    state = State(Config(), kind="web")
    assert not (await use(box, state, "http_request", send_held=True)).ok       # nothing is held yet
    await box.put(json.dumps([{"url": "/thu", "method": "POST", "data": {"so": str(n)}} for n in range(20)]), "/tmp/brok/work/gui.json")
    held = await use(box, state, "http_request", requests_file="/tmp/brok/work/gui.json", reason="Điều 1")
    assert not held.ok and not sent
    assert (await use(box, state, "http_request", send_held=True)).ok and len(sent) == 20 == len(state.ledger)
    assert not (await use(box, state, "http_request", requests_file="/tmp/brok/work/gui.json", reason="Điều 1")).ok     # the same again


CONFIRM = """<h1>Xác nhận</h1><form method="post" action="/thu/gui"><input type="hidden" name="den" value="a@b.vn"><input type="hidden" name="noi_dung" value="dòng 1
dòng 2"><input type="hidden" name="xac_nhan" value="1"><button type="submit">Xác nhận</button></form>"""


def test_an_are_you_sure_page_is_not_a_saved_write():
    sent = {"data": {"den": "a@b.vn", "noi_dung": "dòng 1\r\ndòng 2"}}
    again = brok.confirmation(brok.compact(CONFIRM), sent, "http://shop.local/thu/gui")
    assert again == {"url": "http://shop.local/thu/gui", "method": "POST", "data": {**sent["data"], "xac_nhan": "1"}}
    filled_in_again = CONFIRM.replace('type="hidden" name="den"', 'type="text" name="den"')     # a rejected form shown again
    assert brok.confirmation(brok.compact(filled_in_again), sent, "http://shop.local/thu/gui") is None
    assert brok.confirmation(brok.compact(CONFIRM), {"data": {"den": "khac@b.vn"}}, "http://shop.local/") is None


async def test_waiting_confirmations_are_sent_with_one_call(box, monkeypatch):
    calls = []

    async def helper(command, arguments, timeout=60):
        calls.append(arguments["requests"])
        results = [{"status": 200} if "xac_nhan" in r["data"] else {"status": 200, "confirm": {**r, "data": {**r["data"], "xac_nhan": "1"}}} for r in arguments["requests"]]
        return {"ok": True, "text": "trang", "results": results}

    monkeypatch.setattr(box, "helper", helper)
    state = State(Config(), kind="web", gate_shown=True)
    write = {"requests": [{"method": "POST", "url": "/duyet", "data": {"ma": n}} for n in "AB"], "reason": "Điều 1"}
    first = await use(box, state, "http_request", **write)
    assert "2/2 thao tác CHƯA LƯU" in first.text and not state.sent and len(state.held) == 2
    # The model often repeats the file of the first form; what counts is the question that is waiting.
    await use(box, state, "http_request", send_held=True, requests_file="/tmp/brok/work/khong-co.json")
    assert calls[1][0]["data"] == {"ma": "A", "xac_nhan": "1"} and len(state.sent) == 2 and not state.held


async def test_closing_a_ticket_nobody_asked_for_is_questioned_once(box, monkeypatch):
    sent = []

    async def helper(command, arguments, timeout=60):
        sent.extend(arguments["requests"])
        return {"ok": True, "text": "xong", "results": [{"status": 200}] * len(arguments["requests"])}

    monkeypatch.setattr(box, "helper", helper)
    state = State(Config(), kind="web", gate_shown=True, only_asked=True)
    refund = {"method": "POST", "url": "http://a/erp", "data": {"m": "tra-hang", "MOI[TIEN]": "1"}}
    close = {"method": "POST", "url": "http://a/erp", "data": {"m": "ho-tro", "TT[YC-1]": "DO"}}
    assert (await use(box, state, "http_request", requests=[refund], reason="Điều 1")).ok
    held = await use(box, state, "http_request", requests=[close], reason="xong việc")
    assert not held.ok and len(sent) == 1
    assert (await use(box, state, "http_request", send_held=True)).ok and len(sent) == 2       # the model may insist


def test_only_a_task_that_forbids_other_actions_is_watched():
    def watched(text):
        return Run(text, None, None, Config(), None, None, None).state.only_asked
    assert watched("Lập phiếu. Không thực hiện thao tác nào khác. Theo hợp đồng.")
    assert not watched("Có thể đóng yêu cầu đã xử lý. Không thực hiện thao tác nào khác.") and not watched("Lập phiếu.")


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
    assert not refused.ok
    state = State(Config(), kind="screen")
    for code in ("import subprocess", "import sqlite3", "import brok; brok.get('/a')", "open('/srv/app.db','rb')", "import urllib.request", "import os; print(os.listdir('/'))"):
        assert "gui" in (await use(box, state, "run_python", code=code)).text
    assert (await use(box, state, "run_python", code="import json, datetime; print(open('/app/files/x').name if 0 else 5/2, '1/2')")).text.startswith("2.5")
    assert not (await use(box, state, "read_document", paths=["/app/.gui_token"])).ok


def test_slides_are_read_without_any_library(tmp_path):
    slide = ('<p:sld xmlns:p="p" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Doanh thu </a:t></a:r>'
             '<a:r><a:t>45 tỷ</a:t></a:r></a:p></p:sld>')
    with zipfile.ZipFile(tmp_path / "a.pptx", "w") as z:
        z.writestr("ppt/slides/slide10.xml", slide.replace("45", "10"))
        z.writestr("ppt/slides/slide2.xml", slide)
    text = brok.read(tmp_path / "a.pptx")
    assert "Doanh thu 45 tỷ" in text and text.index("45 tỷ") < text.index("10 tỷ")


async def test_scanned_pages_that_failed_are_asked_for_again(box, make_llm, monkeypatch):
    async def helper(command, arguments, timeout=60):
        asked.append(len(arguments["paths"]))
        if len(asked) == 1:
            raise zipfile.BadZipFile("tệp hỏng")
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for n in range(len(arguments["paths"])):
                z.writestr(f"{n:03d}.jpg", b"anh")
        packs.append(data.getvalue())
        return {"ok": True, "pack": str(len(packs) - 1)}

    async def get(path):
        return packs[int(path)]

    asked, packs = [], []
    monkeypatch.setattr(box, "helper", helper)
    monkeypatch.setattr(box, "get", get)
    llm, _ = make_llm(answer("=== 1\nchữ trang ba"), answer("=== 1\nchữ trang một\n=== 2\nchữ trang hai"))
    monkeypatch.setattr(images, "PAGES_PER_CALL", 2)
    text = await images.transcribe(box, llm, lambda reply: None, [{"path": f"a.pdf#{n}"} for n in (1, 2, 3)], 9000)
    assert asked == [2, 1, 2] and "chữ trang hai" in text and "CHƯA đọc" not in text


@pytest.mark.parametrize("text, doubtful", [("| ĐKTT | Hợp đồng |", True), ("DKTT | Hợp đồng", False), ("TỔNG CỘNG | 5 | ✓", False), ("Tên | ĐVT", False)])
def test_codes_with_accents_are_read_again(text, doubtful):
    assert images.accented_code(text) is doubtful


def test_named_documents_come_before_long_series():
    pages = [f"/app/files/phieu_{n}.pdf#1" for n in range(1, 5)] + ["/app/files/bang.png", "/app/files/quy_che.pdf#1", "/app/files/quy_che.pdf#2"]
    assert images.by_weight(pages, "Đọc /app/files/quy_che.pdf")[:3] == ["/app/files/quy_che.pdf#1", "/app/files/quy_che.pdf#2", "/app/files/bang.png"]


class Screen:
    """Stands in for the container: every call works and returns no pictures."""
    calls = []

    async def helper(self, name, args, timeout):
        self.calls.append(args)
        return {"ok": True, "text": "Đã chạy.", "images": []}

    async def images(self, paths):
        return []


async def test_looking_page_by_page_is_pointed_out_and_an_inner_commits_counts():
    state = State(Config(), kind="screen", gate_shown=True)
    look = [{"type": "goto", "url": "http://a/1"}, {"type": "screenshot"}]
    texts = [(await screen.gui(Screen(), state, look)).text for _ in range(3)]
    assert "gộp" not in texts[1] and "gộp" in texts[2]
    assert "gộp" not in (await screen.gui(Screen(), state, look * 2)).text and state.single_looks == 0
    await screen.gui(Screen(), state, [{"type": "click", "point": [5, 5]}, {"type": "screenshot", "commits": True}])
    assert "đoạn cuối" in (await screen.gui(Screen(), state, [{"type": "fill", "text": "số 68 đường Nguyễn Chí Thanh"}, {"type": "screenshot"}])).text
    assert len(state.ledger) == 1 and "commits" not in str(Screen.calls)


def test_codes_of_another_kind_and_extra_files_are_questioned(tmp_path, monkeypatch):
    sample = '```json\n{"da_ap_dung": ["YC-...", ...], "tu_choi": [{"ma_phieu": "YC-...", "ma_ly_do": "A" | "B"}]}\n```'
    samples = checker.sample_codes(sample)
    assert samples == {"da_ap_dung": "YC-", "ma_phieu": "YC-"}
    assert checker.sample_codes('```json\n{"tu_choi": {"DH-.....": "MA_LY_DO"}, "de_xuat": "NCC-..."}\n```') == {"tu_choi": "DH-", "de_xuat": "NCC-"}
    monkeypatch.setattr(brok, "OUTPUT", tmp_path)
    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps({"da_ap_dung": ["YC-1", "DV-101-15"], "tu_choi": [{"ma_phieu": "YC-2", "ma_ly_do": "A"}]}))
    ask = {"outputs": [str(answer)], "samples": samples}
    assert len(brok.odd_things(ask)) == 1 and "DV-101-15" in brok.odd_things(ask)[0]
    (tmp_path / "giai_trinh.txt").write_text("x")
    assert "giai_trinh.txt" in brok.odd_things(ask)[1]
    assert not brok.odd_things({"outputs": [], "samples": {}})


def test_the_first_commit_stops_at_its_picture():
    click, shot, goto = {"type": "click", "x": 1, "y": 1}, {"type": "screenshot"}, {"type": "goto", "url": "http://a/2"}
    assert screen.first_commit([goto, click, shot, goto, click, shot]) == 3
    assert screen.first_commit([{"type": "fill", "text": "x"}, click, shot]) == 3 and screen.first_commit([goto, shot]) == 2
    assert screen.first_commit([click, click, shot]) == 3       # a list opened, an item chosen: nothing after the picture is lost


def test_back_is_understood():
    assert brok.normalise({"type": "back"}, (1280, 720), "permille") == {"type": "key", "keys": ["alt", "left"]}


async def test_clicking_the_same_place_again_and_again_is_pointed_out():
    state = State(Config(), kind="screen", gate_shown=True)
    texts = [(await screen.gui(Screen(), state, [{"type": "click", "point": [880, 792]}, {"type": "screenshot"}], commits=True)).text for _ in range(4)]
    assert "cùng một chỗ" not in texts[2] and "cùng một chỗ" in texts[3]
    assert "cùng một chỗ" not in (await screen.gui(Screen(), state, [{"type": "click", "point": [100, 792]}], commits=True)).text


def test_text_with_broken_encoding_is_repaired():
    from brok_agent.tools import still_garbled, ungarble
    good = "Quán cơm Kim Quỳnh, số 68 Nguyễn Chí Thanh, Phường 18, Thanh Hóa – Đỗ Ưng Ẩn"
    broken = "".join(bytes([b]).decode("cp1252", "ignore") or chr(b) for b in good.encode())
    assert ungarble([{"text": broken}]) == [{"text": good}]
    fine = "MÃ ĐƠN: BÃO – ÂN, Ã, á, «á» Đã Ấp 30°, giá ±5"
    assert ungarble(fine) == fine and not still_garbled(fine)
    assert still_garbled(ungarble("Quyá»nh"))


async def test_a_commit_that_misses_the_button_is_stopped_once():
    class Seen(Screen):
        async def helper(self, name, args, timeout):
            return {"ok": True, "text": "", "images": ["x"], "digests": ["d1"]} if name == "aim" else await super().helper(name, args, timeout)

        async def images(self, paths):
            return [b"x"] * len(paths)

    class Eyes:
        async def call(self, messages, **_):
            return type("R", (), {"content": '{"anh": [{"chu": "", "loai": "trong"}]}'})()

    state, send = State(Config(), kind="screen", gate_shown=True), [{"type": "fill", "point": [5, 5], "text": "x"}, {"type": "click", "point": [806, 742]}, {"type": "screenshot"}]
    first = await screen.gui(Seen(), state, send, commits=True, llm=Eyes())
    assert not first.ok and "không nằm trên nút nào" in first.text and not state.ledger
    assert (await screen.gui(Seen(), state, send, commits=True, llm=Eyes())).ok and state.ledger
    typing = [{"type": "click", "point": [5, 5]}, {"type": "type", "text": "x"}, {"type": "click", "point": [806, 742]}]
    assert (await screen.gui(Seen(), State(Config(), kind="screen", gate_shown=True), typing, commits=True, llm=Eyes())).ok


def test_open_records_at_the_end_of_a_long_list_are_read(tmp_path, monkeypatch):
    """A list longer than the room for one kind of page: the records still to be handled come before the old ones."""
    status = {n: "Chờ duyệt" if n in (297, 299) else "Đã duyệt" for n in range(100, 1000)}
    rows = "".join(f'<tr><td><a href="/don/DN-{n}">DN-{n}</a></td><td>{s}</td></tr>' for n, s in status.items())
    fetched = []

    def fetch(url, **_):
        path = url.removeprefix("http://shop.local")
        fetched.append(path)
        text = f"<h1>{path}</h1>" if path.startswith("/don/") else f"<table><tr><th>Số</th><th>Trạng thái</th></tr>{rows}</table>"
        return 200, url, "text/html", text.encode()

    monkeypatch.setattr(brok, "SITE", tmp_path / "site")
    monkeypatch.setattr(brok, "SESSION", tmp_path / "none")
    monkeypatch.setattr(brok, "fetch", fetch)
    view = brok.Overview("http://shop.local/don", seconds=60, max_pages=300)
    view.crawl()
    assert {"/don/DN-297", "/don/DN-299", "/don/DN-999"} <= set(view.pages)
    assert sum(view.missed.values()) == 900 + 1 - len(view.pages)
    assert "còn ít nhất" in view.report(8000)


def test_table_lines_come_as_dicts_with_empty_cells(tmp_path, monkeypatch):
    source = "<table><tr><th>Mã</th><th>Đơn</th><th>Ghi chú</th><th>Ngày</th></tr><tr><td>1</td><td><a href='/don/DH-1'>DH-1</a></td><td></td><td>2026-09-04</td></tr></table>"
    monkeypatch.setattr(brok, "SITE", tmp_path / "site")
    monkeypatch.setattr(brok, "fetch", lambda url, **_: (200, url, "text/html", source.encode()))
    view = brok.Overview("http://shop.local/hoan-tien")
    view.crawl()
    view.report(3000)
    monkeypatch.setattr(brok, "fetch", None)        # the saved copy is enough
    want = [{"Mã": "1", "Đơn": "DH-1", "Ghi chú": "", "Ngày": "2026-09-04"}]
    assert brok.rows("/hoan-tien") == want == brok.rows("http://shop.local/hoan-tien")


async def test_a_whole_page_comes_back_as_text():
    class Pages(Screen):
        async def helper(self, name, args, timeout):
            return {**await super().helper(name, args, timeout), "pages": [f"p{n}" for n in range(8)]}

        async def images(self, paths):
            return [p.encode() for p in paths]

    class Reader:
        config, asked = Config(), []

        async def call(self, messages, **options):
            self.asked.append((options["role"], sum(p["type"] == "image_url" for p in messages[0]["content"])))
            return type("R", (), {"content": f"=== phần {len(self.asked)}"})()

    result = await screen.gui(Pages(), State(Config(), kind="screen"), [{"type": "read_page"}], llm=Reader())
    assert sorted(Reader.asked) == [("flash", 2), ("flash", 6)] and "phần 1" in result.text and "phần 2" in result.text


def test_a_blinking_cursor_does_not_make_another_page(tmp_path):
    if not shutil.which("convert"):
        pytest.skip("cần ImageMagick")
    for name, box in (("a", "0,0 1,20"), ("b", "0,0 0,0"), ("c", "0,0 200,200")):
        brok.sh(["convert", "-size", "400x300", "xc:white", "-fill", "black", "-draw", f"rectangle {box}", str(tmp_path / f"{name}.png")])
    assert brok.same_picture(tmp_path / "a.png", tmp_path / "b.png") and not brok.same_picture(tmp_path / "a.png", tmp_path / "c.png")


def test_deleted_text_in_a_word_file_is_marked():
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    paragraph = brok.ElementTree.fromstring(f'<w:p {ns}><w:r><w:t>Hạn mức </w:t></w:r><w:del><w:r><w:delText>15</w:delText></w:r></w:del>'
                                            '<w:ins><w:r><w:t>20</w:t></w:r></w:ins></w:p>')
    assert brok.docx_paragraph(paragraph) == "Hạn mức ~~15~~20"


@pytest.mark.parametrize("name, arguments, looks", [
    ("run_python", {"code": "print(brok.rows('/phieu'))"}, True),
    ("run_python", {"code": "for r in rows:\n    if r['n'] > 5: print(r['a'].replace('.', ''))"}, True),
    ("run_command", {"command": "grep -c x /app/a.log 2>/dev/null | head"}, True),
    ("run_command", {"command": "echo 1 > /tmp/a"}, False),
    ("run_python", {"code": "open('/app/output/a.csv','w').write('x')"}, False),
    ("run_command", {"command": "tar xf a.tar"}, False),
    ("http_request", {"requests": [{"url": "http://a.local/x"}]}, True),
    ("http_request", {"requests": [{"url": "http://a.local/x", "method": "POST", "data": {"a": 1}}], "reason": "r"}, False),
    ("http_request", {"requests": [{"url": "http://a.local/x", "data": {"a": 1}}]}, False),
    ("http_request", {"send_held": True}, False),
    ("gui", {"actions": [{"type": "scroll"}, {"type": "screenshot"}]}, True),
    ("gui", {"actions": [{"type": "click", "point": [1, 2]}], "commits": True}, False),
    ("gui", {"actions": [{"type": "fill", "text": "a"}]}, True),
    ("gui", {"actions": [{"type": "goto", "text": "http://a"}, {"type": "click", "point": [1, 2]}]}, False),
    ("gui", {"actions": [{"type": "key", "keys": ["enter"]}]}, False),
    ("write_output", {"path": "a", "content": "b"}, False),
    ("finish", {"summary": "x"}, False)])
def test_only_looks(name, arguments, looks):
    assert only_looks(ToolCall("1", name, arguments)) is looks


def test_records_named_in_the_statement_are_read_with_what_they_name(tmp_path, monkeypatch):
    menu = "<p>Phần mềm bán hàng An Phát - hệ thống quản trị doanh nghiệp</p><p>Trang chủ của phòng kinh doanh</p>"
    pages = {"/phieu": "<table><tr><th>Phiếu</th><th>Đơn</th></tr><tr><td><a href='/phieu?id=YC-10'>YC-10</a></td><td>-</td></tr></table>",
             "/phieu?id=YC-77": "<p>Khách hỏi về đơn DH-501</p>", "/phieu?id=YC-10": "<p>Phiếu cũ, xem <a href='/don?id=DH-100'>DH-100</a></p>",
             "/don?id=DH-100": "<p>Đơn thường</p>", "/don?id=DH-501": "<p>Đơn của khách hỏi</p>"}
    fetched = []

    def fetch(url, **_):
        path = url.removeprefix("http://shop.local")
        fetched.append(path)
        return (200 if path in pages else 404), url, "text/html", (menu + pages.get(path, "")).encode()

    monkeypatch.setattr(brok, "SITE", tmp_path / "site")
    monkeypatch.setattr(brok, "fetch", fetch)
    text = brok.overview("http://shop.local/phieu", instruction="Xử lý phiếu YC-77")
    assert "Đơn của khách hỏi" in text and text.index("DH-501]") < text.index("DH-100]")
    assert text.count("Trang chủ của phòng kinh doanh") <= 1        # the menu once
    saved = brok.site()
    assert "Đơn của khách hỏi" in saved["http://shop.local/don?id=DH-501"] and "/don?id=DH-999" not in saved
    pages["/don?id=DH-999"] = "<p>Đơn mới</p>"
    assert "Đơn mới" in saved["/don?id=DH-999"] and "/don?id=DH-999" in brok.site()


def test_open_records_that_share_the_words_of_the_statement_are_at_hand():
    view = brok.Overview("http://127.0.0.1:9/", instruction="Duyệt đề nghị đang chờ duyệt của Phòng Kỹ thuật, và phiếu DN-0009")
    record = lambda id, status, department: {"id": id, "status": status, "department": department, "attachment": f"{id}.pdf"}
    view.data = {"/api/x": [record("DN-0001", "Đã duyệt", "Phòng Kỹ thuật"), record("DN-0002", "Chờ duyệt", "Phòng Kế toán"),
                            record("DN-0003", "Chờ duyệt", "Phòng Kỹ thuật"), record("DN-0009", "Đã duyệt", "Phòng Kế toán")]}
    assert [r["id"] for r in view.at_hand()] == ["DN-0003", "DN-0009"]


def test_a_page_number_past_the_end_gives_nothing(monkeypatch):
    def fetch(url, **_):
        found = brok.PAGE_NUMBER.search(url)
        n = min(3, int(found[2]) if found else 1)       # the site answers page 9 with page 3
        kept = "/kho?ma=A&amp;trang=" if "ma=A" in url else "/kho?trang="
        return 200, url, "text/html", (f"<table><tr><th>Mã</th></tr><tr><td>H{n}</td></tr></table><a href='{kept}2'>2</a><a href='{kept}3'>3</a>").encode()
    monkeypatch.setattr(brok, "fetch", fetch)
    brok.LAST_ROWS.clear()
    want = [{"Mã": f"H{n}"} for n in (1, 2, 3)]
    assert [r for n in range(1, 9) for r in brok.rows(f"/kho?trang={n}")] == want
    assert brok.all_rows("/kho") == brok.all_rows("/kho?ma=A") == want


def test_forms_of_several_pages_that_post_to_one_address_are_all_told(tmp_path, monkeypatch):
    grid = "".join(f"<input name='SL[K1/HANG-{c}]'>" for c in "ABCDE")
    pages = {"/erp": "<a href='/erp?m=don'>Đơn</a><a href='/erp?m=ton'>Tồn</a>",
             "/erp?m=don": "<form method=post action=/erp><input type=hidden name=m value=don><input type=hidden name=csrf value=ab12cd><input name=GHI_CHU></form>",
             "/erp?m=ton": f"<form method=post action=/erp><input type=hidden name=m value=ton>{grid}<input name=SO_PHIEU></form>"}
    monkeypatch.setattr(brok, "SITE", tmp_path / "site")
    monkeypatch.setattr(brok, "fetch", lambda url, **_: (200, url, "text/html", pages[url.removeprefix("http://shop.local")].encode()))
    text = brok.overview("http://shop.local/erp", instruction="")
    told = text[text.index("Thao tác ghi"):text.index("Thao tác ghi") + 700]
    assert "m='don'" in told and "m='ton'" in told and "SO_PHIEU" in told and "ab12cd" not in told and "3 trường nữa kiểu SL[...]" in told


def test_the_first_page_of_a_long_list_says_so_once(monkeypatch, capsys):
    lines = "".join(f"<tr><td>H{n}</td></tr>" for n in range(12))
    more = {"on": "<a href='/kho?trang=2'>2</a>"}
    monkeypatch.setattr(brok, "fetch", lambda url, **_: (200, url, "text/html", f"<table><tr><th>Mã</th></tr>{lines}</table>{more['on']}".encode()))
    brok.LAST_ROWS.clear(), brok.TOLD.clear()
    assert len(brok.rows("/kho")) == len(brok.rows("/kho")) == 12
    assert capsys.readouterr().out.count("TRANG ĐẦU") == 1
    more["on"] = ""
    brok.rows("/hang"), brok.rows("/kho?trang=1"), brok.all_rows("/khac")
    assert not capsys.readouterr().out


def test_sample_answers_and_short_codes():
    view = brok.Overview("http://127.0.0.1:9/", instruction='Xử lý đề nghị DN-7001. Ghi ```json\n{"DN-0123": "MA"}``` (vd. DN-0999)')
    assert view.asked == ["DN-7001"]
    assert brok.LEGEND.findall("Chú thích TT: CD Chờ duyệtDD Đã duyệtTC Từ chối") == [("CD", "Chờ duyệt"), ("DD", "Đã duyệt"), ("TC", "Từ chối")]


def test_every_different_remark_is_listed_once(tmp_path):
    lines = ["Ngày,Người,Ghi chú", *["1/2,Trần Văn An,Đã duyệt chi rồi"] * 30, "2/2,Lê Thị Bình,Chờ khách chuyển tiền", "3/2,Lê Thị Bình,Khách trả lại hàng"]
    (tmp_path / "so.csv").write_text("\n".join(lines), "utf-8")
    text = brok.remarks(tmp_path / "so.csv")
    assert "cột 3: Đã duyệt chi rồi (x30) | Chờ khách chuyển tiền | Khách trả lại hàng" in text and "An" not in text


def test_a_body_built_by_the_script_is_shown_with_its_lines():
    script = "api(`/a/${encode(o.id)}/b`,\n { kho: v.kho, dong: lines.map((l) => ({ ma: l.ma })) });"
    assert brok.argument(script, script.index("{ kho")) == "{ kho: v.kho, dong: lines.map((l) => ({ ma: l.ma })) }"


def test_a_cell_of_an_entry_table_is_saved_only_once():
    from brok_agent.tools.web import cells, filled_twice
    first = {"url": "/a?x=1", "data": {"SO_BB": "B1", "MOI[SO_BB]": "B1", "SL[K-1/M-2]": "-3", "SL[K-1/M-3]": ""}}
    second = {"url": "/a", "data": {"MOI[SO_BB]": "B1", "SL[K-1/M-3]": "4"}}
    assert filled_twice([first, second], set()) == []
    assert filled_twice([first, first], set()) == filled_twice([first], cells(first)) == ["/a SL[K-1/M-2] = -3"]


def test_months_kept_as_month_and_year_are_named():
    from brok_agent.tools.shell import month_first
    code = 'm = re.search(r"(\\d{1,2})\\s*/\\s*(\\d{4})", t)\nky = ({})\nprint(ky >= bat_dau)'
    assert month_first(code.replace("{})", "int(m.group(1)), int(m.group(2)))"))
    assert not month_first(code.replace("{})", "int(m.group(2)), int(m.group(1)))"))


def test_cells_carry_the_name_of_their_column(tmp_path):
    (tmp_path / "a.csv").write_text("ma;mst;di_dong\nK1;0300000001;0900000001\nK2;;0900000002\n", encoding="utf-8")
    assert brok.cells(tmp_path / "a.csv") == [("", 2, "ma", "K1"), ("", 2, "mst", "0300000001"), ("", 2, "di_dong", "0900000001"),
                                              ("", 3, "ma", "K2"), ("", 3, "di_dong", "0900000002")]
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    for line in (["DANH SÁCH"], ["Tên", "MST"], ["A", "0300000001"]):
        book.active.append(line)
    book.create_sheet("Trống")
    book.save(tmp_path / "b.xlsx")
    assert brok.cells(tmp_path / "b.xlsx")[-1] == ("Sheet", 3, "MST", "0300000001")


def test_two_readings_that_differ_in_one_digit_are_named():
    assert images.digit_doubts("Số: 7382, tiền 2.640.000 đ", "Số 7352, tiền 2640000") == ["7382 / 7352"]
    assert images.digit_doubts("Số 7380 và 7382", "Số 7382 và 7380") == []


def test_an_enlarged_number_corrects_the_copy():
    assert images.around([660, 240, 710, 300]) == [585, 225, 785, 315]
    assert images.around([950, 0, 1000, 30]) == [800, 0, 1000, 90]
    assert images.put_right("Số: 7352, 2.640.000 đ", "7382") == ("Số: 7382, 2.640.000 đ", "7352")
    assert images.put_right("Số: 7380 và 7382", "7382") == ("Số: 7380 và 7382", "")
    assert images.put_right("Số: 7362 và 7352", "7382")[1] == ""         # two numbers could be meant: nothing is changed


def test_an_enlarged_name_corrects_the_copy():
    page = "Họ và tên người nộp tiền: [Đỗ Thị Nga Mai]\nĐịa chỉ: Hà Nội"
    assert images.plain_name("Họ và tên: Đỗ Thị Ngọc Mai.") == "Đỗ Thị Ngọc Mai" and not images.plain_name("không đọc được")
    assert images.name_right(page, "Đỗ Thị Ngọc Mai") == (page.replace("Nga", "Ngọc"), "Đỗ Thị Nga Mai")
    assert images.name_right(page, "Trần Văn Ba") == (page, "")


async def test_handwritten_numbers_are_read_a_second_time(tmp_path):
    class Box:
        async def helper(self, name, given, timeout):
            return {"ok": True, "pack": "p.zip", "images": ["1.jpg"]}
        async def get(self, path):
            packed = io.BytesIO()
            with zipfile.ZipFile(packed, "w") as z:
                z.writestr("1.jpg", b"x")
            return packed.getvalue()
        async def images(self, paths):
            return [b"x"]
        async def put(self, text, path):
            pass

    class Model:
        logger = None
        async def call(self, messages, **given):
            said = str(messages)
            return SimpleNamespace(finish_reason="stop", content='[{"text": "7352", "box": [610, 208, 680, 245]}]' if "CON SỐ VIẾT TAY" in said
                                   else "7382" if "Chép con số" in said else '[{"text": "Thu tiền hàng", "box": [1, 2, 3, 4]}]' if "câu chữ" in said else "=== 1\nPhiếu thu\nSố: 7352\n(Viết bằng chữ): Một triệu đồng")

    text = await images.transcribe(Box(), Model(), lambda reply: None, [{"path": "a.png"}], 9000)
    assert "Thu tiền hàng" in text and "Số: 7382" in text and "nhầm thành 7352" in text


class Marked(Screen):
    async def helper(self, name, args, timeout):
        self.ran = [*getattr(self, "ran", []), (name, args.get("actions"))]
        return {"ok": True, "text": "", "images": ["x"], "digests": ["d1"]} if name == "aim" else await super().helper(name, args, timeout)

    async def images(self, paths):
        return [b"x"] * len(paths)


def eyes(under, chosen):
    class Eyes:
        async def call(self, messages, role="", **_):
            return type("R", (), {"content": json.dumps(under if role == "swift" else chosen, ensure_ascii=False)})()
    return Eyes()


async def test_a_click_on_the_row_of_another_person_is_stopped_once():
    under, state = {"anh": [{"chu": "Võ Văn Hai", "loai": "dong"}]}, State(Config(), kind="screen", gate_shown=True)
    steps, note = [{"type": "click", "point": [160, 137]}, {"type": "screenshot"}], "Dòng Lý Thị Ba, 1 ngày, bấm Duyệt"
    first = await screen.gui(Marked(), state, steps, note=note, commits=True, llm=eyes(under, {}))
    assert not first.ok and "Võ Văn Hai" in first.text and not state.ledger
    assert (await screen.gui(Marked(), state, steps, note=note, commits=True, llm=eyes(under, {}))).ok
    assert not screen.another_object({"chu": "Võ Văn Hai", "loai": "dong"}, "đơn của Võ Văn Hai") and not screen.another_object({"chu": "Từ chối", "loai": "nut"}, note)


async def test_a_rejection_waits_until_the_right_reason_is_chosen():
    steps = [{"type": "click", "point": [160, 131]}, {"type": "click", "point": [838, 181]}, {"type": "click", "point": [838, 257]}, {"type": "click", "point": [838, 221]}, {"type": "screenshot"}]
    under, note = {"anh": [{"chu": "PC-03", "loai": "dong"}]}, "PC-03 có dấu hủy, chọn DA_HUY rồi bấm Từ chối"
    for shown, opened, pressed in (("THIEU_CHUNG_TU", False, False), ("DA_HUY", True, False), ("DA_HUY", False, True), ("", False, True)):
        box, state = Marked(), State(Config(), kind="screen", gate_shown=True, ledger=["trước đó"])
        result = await screen.gui(box, state, steps, note=note, commits=True, llm=eyes(under, {"nut": "Từ chối", "hop_chon": shown, "dang_mo": opened}))
        clicks = [a["y"] for name, actions in box.ran if name == "gui" for a in actions if a["type"] == "click"]
        assert result.ok is pressed and clicks == [131, 181, 257, 221][:4 if pressed else 3], shown


async def test_the_button_pressed_is_the_one_the_note_names():
    row = {"anh": [{"chu": "Lý Thị Ba", "loai": "dong"}]}
    note = "Võ Văn Hai đã 'Đã từ chối (SAI_MAU)'. Tiếp: chọn dòng Lý Thị Ba rồi bấm Duyệt"
    steps = [{"type": "click", "point": [48, 97]}, {"type": "click", "point": [406, 516]}, {"type": "screenshot"}]
    for button, pressed in (("Từ chối", False), ("Duyệt", True)):
        box, state = Marked(), State(Config(), kind="screen", gate_shown=True, ledger=["trước đó"])
        result = await screen.gui(box, state, steps, note=note, commits=True, llm=eyes(row, {"nut": button, "hop_chon": "SAI_MAU", "dang_mo": False}))
        assert result.ok is pressed and [a["y"] for name, actions in box.ran if name == "gui" for a in actions if a["type"] == "click"] == [97, 516][:2 if pressed else 1]
    state = State(Config(), kind="screen", gate_shown=True, ledger=["trước đó"])
    alone = await screen.gui(Marked(), state, steps[1:], note=note, commits=True, llm=eyes({"anh": [{"chu": "Từ chối", "loai": "nut"}]}, {}))
    assert not alone.ok and "Duyệt" in alone.text and len(state.ledger) == 1
    assert screen.wrong_way("Duyệt", "bấm nút 'Từ chối'") == "Từ chối" and not screen.wrong_way("Không duyệt", "bấm Từ chối")
    assert screen.wrong_way("Không duyệt", "bấm Duyệt") and not screen.wrong_way("Lưu", "bấm Duyệt") and not screen.wrong_way("Từ chối", "bấm Duyệt A, bấm Từ chối B")


def test_two_readings_of_a_name_against_two_are_no_decision():
    assert images.leading(["Lý Nga", "Lý Nga", "Lý Ngọc", "Lý Ngọc"])[1:] == (2, 2)
    assert images.leading(["Lý Nga", "Lý Nga", "Lý Ngọc", "Lý Ngọc", "Lý Ngọc"]) == ("Lý Ngọc", 3, 2) and images.leading([]) == ("", 0, 0)


async def test_a_reviewed_list_is_sent_whole_although_one_write_was_held(box, monkeypatch):
    sent, real = [], box.helper

    async def helper(name, args, timeout):
        if name != "http":
            return await real(name, args, timeout)
        sent.append([r["data"]["ma"] for r in args["requests"]])
        return {"ok": True, "text": "", "results": [{"status": 400 if r["data"]["ma"] == "C" else 200} for r in args["requests"]]}

    monkeypatch.setattr(box, "helper", helper)
    one, more = ([{"method": "POST", "url": "/don", "data": {"ma": n}} for n in names] for names in ("A", "ABC"))
    state = State(Config(), kind="web")
    assert not (await use(box, state, "http_request", requests=one, reason="Điều 1")).ok and len(state.held) == 1
    await use(box, state, "http_request", requests=more, send_held=True, reason="Điều 1")
    assert sent == [["A", "B", "C"]] and len(state.refused) == 1 and "HTTP 400" in state.refused[0] and not state.held
    again = State(Config(), kind="web")
    await use(box, again, "http_request", requests=more, reason="Điều 1")
    await use(box, again, "http_request", requests=one, send_held=True)
    assert sent[-1] == ["A", "B", "C"]


def test_the_months_asked_about_are_read_before_the_rest_of_a_long_list(monkeypatch, tmp_path):
    months = brok.periods("doanh số tháng 08/2026, hôm nay 11/10/2026, năm 2025")
    assert months.search("đặt 2026-07-31") and months.search("05/10/2026") and not months.search("2026-06-30 | 2025-08-01")
    assert brok.periods("tháng 1 năm 2026").search("2025-12-31") and brok.periods("đơn năm 2026") is None
    monkeypatch.setattr(brok, "SITE", tmp_path)
    rows = "".join(f'<tr><td><a href="/don/DH-{n}">DH-{n}</a></td><td>{"2026-08-03" if 200 <= n < 230 else "2025-01-01"}</td></tr>' for n in range(100, 500))
    read = []

    def fetch(url, **_):
        read.append(url.rpartition("/")[2])
        return 200, url, "text/html", (f"<table>{rows}</table>" if url.endswith("/ds") else "<p>đơn</p>").encode()

    monkeypatch.setattr(brok, "fetch", fetch)
    view = brok.Overview("http://a.local/ds", max_pages=200, instruction="Doanh số tháng 08/2026?")
    view.crawl()
    assert len(read) == 200 and {f"DH-{n}" for n in range(200, 230)} <= set(read)


def test_scripts_may_ask_every_reader_for_a_fresh_page(monkeypatch):
    monkeypatch.setattr(brok, "fetch", lambda url, **_: (200, url, "text/html", b"<p>moi</p><table><tr><td>a</td></tr></table>"))
    assert "moi" in brok.page("/x", fresh=True) and "moi" in brok.get("/x", fresh=True) and brok.tables("/x", fresh=True) == [[["a"]]]


def test_fields_that_slipped_into_the_list_of_actions_are_put_back():
    click = [{"type": "click", "point": [1, 2]}]
    text = json.dumps(click)
    for tail, beside in (("", {}), (', "note": "xem [A] {B}", "commits": true}', {"note": "xem [A] {B}", "commits": True}), ('\n<parameter name="commits">true', {"commits": "true"}), (" thừa", {})):
        assert screen.with_neighbours(text + tail) == (click, beside)
