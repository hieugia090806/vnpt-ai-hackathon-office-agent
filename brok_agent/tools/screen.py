"""gui: one tool for both kinds of screen (HTTP desktop and DISPLAY=:99)."""
from __future__ import annotations

import asyncio
import json
import re

import openai

from ..conversation import image_message
from ..llm import LLM, ContextTooLong, OutOfTime, json_in
from ..prompts import load
from .base import Container, State, ToolResult

GUI = {"name": "gui", "description": "Chạy lần lượt các thao tác trên màn hình rồi trả về ảnh chụp. Để actions rỗng nếu chỉ muốn chụp.",
       "parameters": {"type": "object", "required": ["note", "actions"], "properties": {
           "note": {"type": "string", "description": "dữ kiện vừa đọc được từ ảnh trước (mã, số tiền, ngày, dấu, chữ ký) và mục đích lần này"},
           "actions": {"type": "array", "items": {"type": "object", "required": ["type"], "properties": {
               "type": {"type": "string", "enum": ["click", "double_click", "triple_click", "drag", "fill", "type", "key", "scroll", "wait", "goto", "screenshot", "read_page"],
                        "description": "read_page: tự cuộn trang hoặc tài liệu từ đầu đến cuối và trả về toàn bộ chữ, không phải tự cuộn và chụp"},
               "point": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] thang 0-1000; cho click, double_click, drag, fill, scroll, read_page (chỗ sẽ cuộn); nhắm đúng TÂM của ô hoặc nút"},
               "to_point": {"type": "array", "items": {"type": "integer"}, "description": "đích của drag, thang 0-1000"},
               "text": {"type": "string", "description": "cho type, fill (fill: bấm vào ô nếu có point, xóa chữ cũ, gõ chữ mới)"},
               "keys": {"type": "array", "items": {"type": "string"}, "description": "cho key, ví dụ [\"ctrl\", \"a\"], [\"tab\"], [\"enter\"], [\"pagedown\"]"},
               "times": {"type": "integer", "description": "cho key: số lần bấm"},
               "dy": {"type": "integer", "description": "cho scroll: dương là cuộn xuống; 5 là gần trọn một màn hình, lớn hơn 5 rồi mới chụp là SÓT dòng"},
               "seconds": {"type": "number"},
               "url": {"type": "string", "description": "cho goto, chỉ khi màn hình là trình duyệt"}}}},
           "zoom": {"type": "array", "items": {"type": "integer"}, "description": "[x1, y1, x2, y2] thang 0-1000: trả thêm ảnh phóng to vùng này"},
           "commits": {"type": "boolean", "description": "true nếu có bấm nút duyệt, từ chối, gửi, lưu hoặc đóng yêu cầu"}}}}


def with_xy(action: dict) -> dict:
    """The model gives points as arrays, which it writes more reliably than separate x and y."""
    a = dict(action)
    for source, (x, y) in (("point", ("x", "y")), ("to_point", ("to_x", "to_y"))):
        point = a.pop(source, None)
        if isinstance(point, list) and len(point) == 4:     # a box: use its centre
            point = [(point[0] + point[2]) / 2, (point[1] + point[3]) / 2]
        if isinstance(point, list) and len(point) == 2:
            a[x], a[y] = point
    return a


AIM = ("Mỗi ảnh là một mảnh màn hình phần mềm; điểm sắp bấm là TÂM vòng tròn đỏ. Với từng ảnh cho biết tâm vòng đỏ nằm trên phần tử nào. "
       "Chỉ trả JSON: {\"anh\": [{\"chu\": \"chữ trên phần tử\", \"loai\": \"nut|menu|o_nhap|hop_chon|dong|lien_ket|trong\"}, ...]}, đúng thứ tự ảnh. "
       "menu là mục điều hướng ở cột bên hoặc hàng đầu trang (thường là tên một trang, như 'Duyệt công nợ').")
COMMITTING = re.compile(r"^\W*(?:không\s+|đồng ý\s+)?(duyệt|phê duyệt|chấp thuận|từ chối|bác|trả lại|trả về|gửi|lưu|ghi(?!\s*chú)|xác nhận|đồng ý|hoàn tất|đóng yêu cầu|cập nhật|xóa|hủy đơn|hủy phiếu|"
                        r"approve|reject|submit|save|send|confirm|ok)\b", re.I)


MISSED = ("CHƯA CHẠY thao tác nào. Điểm {point} không nằm trên nút nào mà ở {what}. Trang có thể đã dài ra hoặc cuộn đi sau lần ghi trước, nên nút đã đổi chỗ. "
          "Xem ảnh hiện tại dưới đây, nhắm lại TÂM nút rồi gọi lại; nếu chắc chắn điểm này đúng thì gọi lại y như cũ. "
          "COI CHỪNG GỬI HAI LẦN: đã bấm gửi hoặc lưu đối tượng này ở lần trước mà nút biến mất, hay ảnh hiện 'Đã lưu', 'Đã gửi', thì phần mềm ĐÃ nhận: "
          "không điền lại form, mở danh sách đã gửi hoặc trang của đối tượng để kiểm.")


SPARED = "CHƯA CHẠY thao tác nào: điểm sắp bấm là nút ghi nhận, hoặc chưa đọc được là gì. Xem ảnh, nếu đúng ý thì gọi lại với commits: true."


OTHER_ROW = ("CHƯA CHẠY thao tác nào. Điểm bấm đầu tiên {point} đang nằm trên '{what}', không phải đối tượng nêu trong note, nên có thể sẽ ghi nhầm dòng. "
             "Xem ảnh hiện tại dưới đây, tìm đúng dòng của đối tượng và nhắm lại; nếu chắc chắn điểm này đúng thì gọi lại y như cũ.")
IDENTITY = re.compile(r"\b[A-Z]{2,}[A-Z0-9]*-?\d[\w-]*|\b(?:[A-ZĐÀ-Ỹ][a-zà-ỹđ]+ )+[A-ZĐÀ-Ỹ][a-zà-ỹđ]+\b")


def another_object(what: dict, note: str) -> str:
    """The code or full name under the first click when the note does not mention it. Checked on three batches: 6 of 168 committing
    calls, five of them clicks on the row above the one that was meant."""
    text, note = (" ".join(str(t or "").split()) for t in (what.get("chu"), note))
    known = IDENTITY.findall(text)
    return text[:60] if what.get("loai") not in ("nut", "o_nhap", "hop_chon") and known and not any(k.lower() in note.lower() for k in known) else ""


CHOSEN = ("Ảnh 1 là một mảnh màn hình, điểm sắp bấm là TÂM vòng tròn đỏ. Ảnh 2 là toàn màn hình ngay lúc này. Trả lời theo đúng cái nhìn thấy, không đoán. Chỉ trả JSON: "
          "{\"nut\": \"chữ trên nút dưới vòng đỏ, để trống nếu không phải nút\", \"hop_chon\": \"giá trị ĐANG hiện trong hộp chọn mã lý do\", \"dang_mo\": true nếu danh sách của hộp chọn còn đang xổ ra}")
NOT_CHOSEN = (" CHƯA BẤM nút '{button}': {why}, trong khi note nêu {codes}. Các thao tác trước đó đã chạy. Xem ảnh, chọn lại mã cho đúng rồi mới bấm nút "
              "(danh sách đang mở thì bấm đúng TÂM dòng chữ của mã nhìn thấy trên ảnh, đừng đoán vị trí).")
REASON_CODE = re.compile(r"\b[A-Z]+(?:_[A-Z]+)+\b")


NAMED_BUTTON = re.compile(r"(?:bấm|nhấn|ấn|click)\s+(?:vào\s+)?(?:nút\s+)?['\"“‘]?(?:(duyệt|phê duyệt|chấp thuận|chấp nhận|đồng ý|approve)|(từ chối|bác|trả lại|trả về|reject))\b", re.I)
OPPOSITE = (" CHƯA BẤM: điểm {point} nằm trên nút '{button}', trong khi note nói bấm '{named}'. {before}Bấm nhầm hai nút này thì không sửa lại được. "
            "Xem ảnh, tìm đúng nút '{named}' và nhắm vào TÂM nút đó; nếu note ghi chưa đúng ý thì sửa note.")


def wrong_way(button: str, note: str) -> str:
    """The button the note names, when the one about to be pressed decides the opposite: approving and rejecting sit side by side, and the
    place of the button pressed for the object before is easily used again."""
    named = list(NAMED_BUTTON.finditer(note))
    if not named or len({bool(m[1]) for m in named}) > 1:
        return ""
    approves = re.match(r"\W*(?:đồng ý\s+)?(duyệt|phê duyệt|chấp thuận|chấp nhận|đồng ý|approve)\b", button, re.I)
    rejects = re.match(r"\W*(không\s+(?:phê\s+)?duyệt|từ chối|bác|trả lại|trả về|reject)\b", button, re.I)
    return (named[-1][1] or named[-1][2]) if (rejects if named[-1][1] else approves) else ""


def last_press(steps: list[dict], note: str) -> int | None:
    """The place of the final click when a value was picked earlier in the same call and the note names a reason code. An item of a list
    that opened only in this call was aimed at blindly, and a rejection with the wrong reason cannot be taken back. Also when the note names
    the button to press: see wrong_way."""
    clicks = [n for n, a in enumerate(steps) if a.get("type") == "click" and "x" in a and "y" in a]
    if len(clicks) < 2 or not (REASON_CODE.search(note) or NAMED_BUTTON.search(note)) or any(a.get("type") == "goto" for a in steps[clicks[-2]:]):
        return None
    return clicks[-1]


async def wrong_reason(box: Container, llm: LLM, on_reply, step: dict, note: str) -> tuple[str, list[bytes]]:
    """What is wrong with the value on the screen right before the button is pressed. Any doubt or failure lets the click through."""
    try:
        aim = await box.helper("aim", {"points": [(step["x"], step["y"])]}, 30)
        now = await box.helper("gui", {"actions": [], "zoom": None, "scale": "permille"}, 60)
        screen = await box.images(now.get("images", []))
        reply = await llm.call([image_message(CHOSEN, [*await box.images(aim.get("images", [])), *screen[-1:]])], role="flash", max_tokens=300, on_reply=on_reply)
        seen = json_in(reply.content) or {}
    except (openai.APIError, OutOfTime, ContextTooLong, KeyError, RuntimeError):
        return "", []
    button, shown = str(seen.get("nut") or ""), REASON_CODE.search(str(seen.get("hop_chon") or ""))
    codes = list(dict.fromkeys(REASON_CODE.findall(note)))
    if named := wrong_way(button, note):
        return OPPOSITE.format(point=[round(step["x"]), round(step["y"])], button=button[:30], named=named, before="Các thao tác trước đó đã chạy. "), screen
    if not codes or not re.match(r"\W*(từ chối|bác|trả lại|trả về|reject)", button, re.I) or not shown:
        return "", []
    why = "danh sách mã còn đang mở" if seen.get("dang_mo") is True else f"hộp chọn đang là {shown[0]}" if shown[0] not in codes else ""
    return (NOT_CHOSEN.format(button=button[:30], why=why, codes=", ".join(codes[:4])), screen) if why else ("", [])


async def under_the_points(box: Container, state: State, llm: LLM, on_reply, actions: list[dict], commits: bool = False, note: str = "") -> tuple[bool, str]:
    """Names what a harmless call is about to click, read on the screen as it is before the call. Points can be off by a whole
    row, and a click that slips onto a committing button cannot be undone, so such a call is stopped. Any failure lets it through."""
    # After an address is opened another page stands there, and what lies under the point now says nothing.
    here = next((n for n, a in enumerate(actions) if a.get("type") in ("goto", "back")), len(actions))
    points = [(a["x"], a["y"]) for a in actions[:here] if "click" in str(a.get("type")) and isinstance(a.get("x"), (int, float)) and isinstance(a.get("y"), (int, float))]
    if commits:         # only the first click: what follows may land on a dialog that is not there yet
        points = points[:1]
        click = next((n for n, a in enumerate(actions) if "click" in str(a.get("type"))), 0)
        goes_on = click + 1 < len(actions) and actions[click + 1].get("type") not in ("screenshot", "wait", "goto")     # into a field, a list
    if not points:
        return False, ""
    try:
        aim = await box.helper("aim", {"points": points}, 30)
        images = await box.images(aim.get("images", []))
        new = [i for i, d in enumerate(aim.get("digests", [])) if d not in state.seen_points]
        found = []
        if new and len(images) == len(aim["digests"]):
            reply = await llm.call([image_message(AIM, [images[i] for i in new])], role="swift", max_tokens=600, on_reply=on_reply)
            found = (json_in(reply.content) or {}).get("anh") or []
    except (openai.APIError, OutOfTime, ContextTooLong, KeyError, RuntimeError):
        return state.spare, SPARED if state.spare else ""
    if state.spare and (len(found) < len(new) or any(not isinstance(w, dict) or w.get("loai") == "nut" and COMMITTING.search(str(w.get("chu"))) for w in found)):
        return True, SPARED
    if commits:
        what = found[0] if found and isinstance(found[0], dict) else {}
        if not goes_on and what.get("loai") in ("trong", "o_nhap") and aim["digests"][0] not in state.warned_points:
            state.warned_points.add(aim["digests"][0])
            return True, MISSED.format(point=[round(v) for v in points[0]], what="chỗ trống" if what["loai"] == "trong" else f"ô nhập '{str(what.get('chu') or '')[:40]}'")
        if not goes_on and what.get("loai") == "nut" and aim["digests"][0] not in state.warned_points and (named := wrong_way(str(what.get("chu") or ""), note)):
            state.warned_points.add(aim["digests"][0])
            return True, OPPOSITE.format(point=[round(v) for v in points[0]], button=str(what.get("chu"))[:30], named=named, before="").strip()
        if note and (other := another_object(what, note)) and aim["digests"][0] not in state.warned_points:
            state.warned_points.add(aim["digests"][0])
            return True, OTHER_ROW.format(point=[round(v) for v in points[0]], what=other)
        return False, ""
    for i, what in zip(new, found):
        if isinstance(what, dict) and not state.gate_shown and what.get("loai") == "nut" and COMMITTING.search(str(what.get("chu"))):
            return True, GATED      # a decision, whatever the call says: it waits for the review like any other first write
        if isinstance(what, dict) and what.get("loai") == "nut" and COMMITTING.search(str(what.get("chu"))) and aim["digests"][i] not in state.warned_points:
            state.warned_points.add(aim["digests"][i])      # asked once: the same call again is meant
            return True, (f"CHƯA CHẠY thao tác nào. Điểm {[round(v) for v in points[i]]} đang nằm trên nút '{what['chu']}', bấm vào là ghi nhận ngay và thường không sửa được, "
                    "mà lần gọi này không đặt commits. Nếu định bấm ô hoặc hộp chọn khác thì xem lại ảnh dưới đây và nhắm lại; "
                    "nếu đúng là muốn bấm nút này thì gọi lại với commits: true; nếu đây chỉ là menu hay liên kết để mở trang thì gọi lại y như cũ.")
        if isinstance(what, dict):
            state.seen_points[aim["digests"][i]] = str(what.get("chu") or "chỗ trống")[:60]
    named = [f"{[round(v) for v in point]} = {state.seen_points[d]!r}" for point, d in zip(points, aim.get("digests", [])) if d in state.seen_points]
    return False, f" Dưới điểm bấm (đọc trên màn hình trước khi chạy): {'; '.join(named)}." if named else ""


GATED = "gate"
NAVIGATING = ("goto", "click", "double_click", "fill", "key", "scroll")
ONE_BY_ONE = ("\n[{n} lần gọi liền chỉ xem mỗi lần một màn hình, mỗi lần mất khoảng 12 giây. Từ lần gọi tới hãy gộp 2-4 màn hình trong MỘT lần gọi. "
              "Đọc danh sách, tài liệu: read_page. Xem các đối tượng còn lại: mở đối tượng 1, screenshot, "
              "mở đối tượng 2, screenshot... (trình duyệt thì mở bằng goto, địa chỉ suy từ thanh địa chỉ trên ảnh, chỉ thay mã).]")


CLIPPED = (" Chữ vừa gõ dài hơn bề rộng ô thì ô chỉ hiện một đoạn (thường là đoạn cuối): không phải gõ thiếu hay gõ lặp, đừng xóa gõ lại. "
           "Muốn chắc thì bấm vào ô, key home rồi chụp để xem đoạn đầu. fill đã tự xóa chữ cũ.")


STUCK = ("\n[{n} lần gọi liền đều bấm vào cùng một chỗ {point}. Dừng lại: đọc kỹ ảnh xem có phải nó đã đúng từ trước không (ô hẹp chỉ hiện một đoạn chữ, "
         "trạng thái đã đổi, trang đã tải xong). Nếu đã đúng thì làm bước tiếp theo; nếu chưa thì đổi cách khác hẳn.]")


def stuck_note(state: State, steps: list[dict]) -> str:
    """The same spot clicked call after call: the model has misread the picture and would go on until time runs out."""
    first = next(((round(a["x"] / 10), round(a["y"] / 10)) for a in steps if "x" in a and "y" in a and a.get("type") != "scroll"), None)
    state.same_place = state.same_place + 1 if first and first == state.last_place else 1
    state.last_place = first
    return STUCK.format(n=state.same_place, point=[first[0] * 10, first[1] * 10]) if first and state.same_place >= 4 else ""


def pace_note(state: State, actions: list[dict]) -> str:
    """The model tends to look at one page per call and then runs out of time; it is told so every third time in a row."""
    kinds = [a.get("type") for a in actions if isinstance(a, dict)]
    if kinds.count("screenshot") > 1 or "read_page" in kinds or not any(k in NAVIGATING for k in kinds):
        state.single_looks = 0
        return ""
    state.single_looks += 1
    return ONE_BY_ONE.format(n=state.single_looks) if state.single_looks % 3 == 0 else ""


FIRST_COMMIT = (" ĐÃ DỪNG sau ảnh đầu tiên: đây là lần bấm ghi đầu tiên của bài, {n} thao tác sau đó CHƯA chạy. Xem ảnh: nhiều phần mềm còn hỏi xác nhận thêm một bước, "
                "chưa bấm xác nhận thì chưa ghi gì cả. Thấy đúng cách phần mềm phản hồi rồi thì các đối tượng sau gộp đủ bước (mở, điền, bấm, xác nhận, screenshot) vào một lần gọi.")


def first_commit(steps: list[dict]) -> int:
    """How many actions of the first committing call may run: up to the picture after its click. A second object in the same call
    left the confirmation page of the first one, and nothing was recorded."""
    click = next((n for n, a in enumerate(steps) if "click" in str(a.get("type"))), None)
    if click is None or not any(a.get("type") in ("goto", "click", "double_click") for a in steps[click + 1:]):
        return len(steps)
    shot = next((n for n in range(click + 1, len(steps)) if steps[n].get("type") == "screenshot"), None)
    return shot + 1 if shot is not None else len(steps)


READ = ("Các ảnh là những đoạn màn hình liên tiếp khi cuộn một hoặc vài trang phần mềm từ trên xuống. Trên cùng mỗi ảnh có dải vàng ghi số, ví dụ TRANG SO 07. "
        "Với mỗi ảnh ghi một dòng \"=== <số trên dải vàng>\" rồi chép NGUYÊN VĂN mọi chữ trong phần nội dung, đủ dấu tiếng Việt, từng chữ số; bỏ qua thanh công cụ của trình duyệt "
        "nhưng giữ địa chỉ trang. Bảng thì mỗi dòng một hàng, các ô cách nhau bằng \" | \". Giữ dấu ✓ ✗. Chữ bị gạch ngang viết trong ~~ ~~. Con dấu, chữ ký, nút bấm, hộp chọn ghi trong [ ]. "
        "Dòng bị cắt nửa ở mép ảnh thì bỏ, nó có đủ ở ảnh kề. Chỗ không đọc được ghi [mờ]. Không thêm lời dẫn, không tóm tắt.")


async def written_out(box: Container, llm: LLM, on_reply, paths: list[str], cut: bool = False) -> str:
    """The text of whole pages. Looked at a few screens per call, a long list took ten calls and was scrolled through again and
    again, because old pictures leave the conversation while text stays."""
    images = await box.images(paths)

    async def one(at: int) -> str:
        try:
            reply = await llm.call([image_message(READ, images[at:at + 6])], role=llm.config.model_read_page, max_tokens=8000, on_reply=on_reply)
            return reply.content.strip()
        except (openai.APIError, OutOfTime, ContextTooLong) as e:
            return f"[ảnh {at + 1} đến {min(at + 6, len(images))}: chưa đọc được ({type(e).__name__}), tự cuộn và chụp để xem]"

    parts = await asyncio.gather(*(one(at) for at in range(0, len(images), 6)))
    whole = "" if cut else "Đã đọc TRỌN từ đầu đến cuối, bên dưới không còn gì; không cuộn hay phóng to để đọc lại. "
    return (f"\n\n### Chữ đọc được bằng read_page ({whole}Chữ này chép từ ảnh nét nên đáng tin hơn nhìn lại ảnh màn hình nhỏ. Hai ảnh kề nhau chồng lên nhau một đoạn, "
            "nên dòng cuối ảnh trước có thể lặp lại ở đầu ảnh sau. Con dấu, chữ ký thì xem bằng ảnh)\n" + "\n".join(parts))


FIRST_REVIEW = (load("gate") + "\nFORM VỪA ĐIỀN VẪN CÒN TRÊN MÀN HÌNH nhưng chưa lưu, rời trang là mất. Nếu riêng đối tượng này đã chắc thì gọi lại y nguyên "
                "lần vừa rồi NGAY để lưu nó, sau đó mới mở các đối tượng khác còn thiếu dữ kiện.")


def with_neighbours(text: str) -> tuple[list | dict, dict]:
    """The list of actions and the fields that slipped into the same string behind it: `[...], "note": "...", "commits": true}` or
    `[...]<parameter name="note">...`."""
    text = text.strip()
    actions, end = json.JSONDecoder(strict=False).raw_decode(text)
    rest = text[end:].strip()
    tagged = dict(re.findall(r'<parameter name="(note|commits)">([^<]*)', rest))
    if not tagged and rest.startswith(","):
        try:
            found = json.loads("{" + rest.lstrip(", \n").rstrip("}] \n") + "}", strict=False)
            tagged = {k: found[k] for k in ("note", "commits") if k in found}
        except ValueError:
            pass
    return actions, tagged


async def gui(box: Container, state: State, actions=None, note: str = "", zoom=None, commits: bool = False, llm: LLM | None = None,
              on_reply=None) -> ToolResult:
    if isinstance(actions, str):
        actions, beside = with_neighbours(actions)
        note, commits = note or str(beside.get("note") or ""), commits or str(beside.get("commits")).lower() == "true"
    actions = [dict(a) if isinstance(a, dict) else a for a in ([actions] if isinstance(actions, dict) else actions or [])]
    commits = commits or any(isinstance(a, dict) and (a.pop("commits", False) or a.get("type") == "commits") for a in actions)      # often written inside an action
    actions = [a for a in actions if not (isinstance(a, dict) and a.get("type") == "commits")]
    if note:
        state.facts.append(note)
    if commits and state.gate():
        return ToolResult(FIRST_REVIEW, ok=False)
    steps = [with_xy(a) for a in actions if isinstance(a, dict)]
    stop, under = await under_the_points(box, state, llm, on_reply, steps, commits, note) if llm else (False, "")
    if stop and under == GATED:
        state.gate()
        return ToolResult(FIRST_REVIEW.replace("lần vừa rồi NGAY", "lần vừa rồi NGAY, thêm commits: true,"), ok=False)
    if stop:
        now = await box.helper("gui", {"actions": [], "zoom": None, "scale": "permille"}, 60)
        return ToolResult(under, False, await box.images(now.get("images", [])))
    if commits and not state.ledger and (allowed := first_commit(steps)) < len(steps):
        under = FIRST_COMMIT.format(n=len(steps) - allowed)
        actions, steps = actions[:allowed], steps[:allowed]
    if commits and llm and (press := last_press(steps, note)) is not None:
        before = await box.helper("gui", {"actions": steps[:press], "zoom": None, "scale": "permille"}, 150)
        pictures = await box.images(before.get("images", [])) if any(a.get("type") == "screenshot" for a in steps[:press]) else []
        if not before["ok"]:
            return ToolResult(before["text"] + under, False, pictures or await box.images(before.get("images", [])))
        wrong, screen = await wrong_reason(box, llm, on_reply, steps[press], note)
        if wrong:
            if sum(a.get("type") == "click" for a in steps[:press]) > 3:        # an object handled earlier in the same call
                state.ledger.append(f"màn hình {json.dumps(actions[:press], ensure_ascii=False)[:600]} | {note[:400]} -> nút cuối chưa bấm")
            return ToolResult(before["text"] + wrong, False, [*pictures, *screen][-4:])
        steps = steps[press:]
    else:
        pictures = []
    done = await box.helper("gui", {"actions": steps, "zoom": zoom if zoom and len(zoom) == 4 else None, "scale": "permille"}, 150)
    if commits:
        state.ledger.append(f"màn hình {json.dumps(actions, ensure_ascii=False)[:600]} | {note[:400]} -> {'đã bấm' if done['ok'] else 'có lỗi'}")
    tip = CLIPPED if any(a.get("type") in ("fill", "type") and len(str(a.get("text") or "")) >= 25 for a in steps) else ""
    tip += stuck_note(state, steps)
    tip += pace_note(state, steps) if done["ok"] and not commits else ""
    if done.get("pages") and llm:
        tip += await written_out(box, llm, on_reply, done["pages"], "CHƯA đọc" in done["text"])
    return ToolResult(done["text"] + under + tip, done["ok"], [*pictures, *await box.images(done.get("images", []))])
