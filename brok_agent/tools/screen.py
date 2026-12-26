"""gui: one tool for both kinds of screen (HTTP desktop and DISPLAY=:99)."""
from __future__ import annotations

import json
import re

import openai

from ..conversation import image_message
from ..llm import LLM, ContextTooLong, OutOfTime, json_in
from ..prompts import load
from .base import Container, State, ToolResult
from .images import joined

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
          "Xem ảnh hiện tại dưới đây, nhắm lại TÂM nút rồi gọi lại; không lặp lại tọa độ cũ.")


async def under_the_points(box: Container, state: State, llm: LLM, on_reply, actions: list[dict], commits: bool = False) -> tuple[bool, str]:
    """Names what a harmless call is about to click, read on the screen as it is before the call. Points can be off by a whole
    row. Uncertain commit targets must wait for another observation."""
    # After an address is opened another page stands there, and what lies under the point now says nothing.
    here = next((n for n, a in enumerate(actions) if a.get("type") in ("goto", "back")), len(actions))
    points = [(a["x"], a["y"]) for a in actions[:here] if ("click" in str(a.get("type")) or a.get("type") == "fill") and isinstance(a.get("x"), (int, float)) and isinstance(a.get("y"), (int, float))]
    if commits:
        points = [(a["x"],a["y"]) for a in actions[:here] if a.get("type")=="click" and "x" in a and "y" in a]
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
        return True, "Chưa chạy: không xác định được vị trí bấm."
    if not commits and (len(found) != len(new) or len(aim.get("digests", [])) != len(points)):
        return True, "Chưa chạy: thiếu ảnh nhận diện. Chia nhỏ thao tác."
    if commits:
        what = found[0] if found and isinstance(found[0], dict) else {}
        if not what and aim.get("digests") and aim["digests"][0] in state.seen_points:
            what = state.seen_points[aim["digests"][0]]
        if not what:
            return True, "Chưa chạy, không đọc được nút ghi."
        if not goes_on and what.get("loai") not in ("nut","lien_ket"):
            return True, MISSED.format(point=[round(v) for v in points[0]], what="chỗ trống" if what["loai"] == "trong" else f"ô nhập '{str(what.get('chu') or '')[:40]}'")
        return False, ""
    for i, what in zip(new, found):
        if isinstance(what, dict) and not state.gate_shown and what.get("loai") == "nut" and COMMITTING.search(str(what.get("chu"))):
            return True, GATED      # a decision, whatever the call says: it waits for the review like any other first write
        if isinstance(what, dict) and what.get("loai") == "nut" and COMMITTING.search(str(what.get("chu"))):
            return True, (f"CHƯA CHẠY thao tác nào. Điểm {[round(v) for v in points[i]]} đang nằm trên nút '{what['chu']}', bấm vào là ghi nhận ngay và thường không sửa được, "
                    "mà lần gọi này không đặt commits. Nếu định bấm ô hoặc hộp chọn khác thì xem lại ảnh dưới đây và nhắm lại; "
                    "nếu đúng là muốn bấm nút này thì gọi lại với commits: true; nếu là menu hãy dùng điều hướng khác.")
        if isinstance(what, dict):
            state.seen_points[aim["digests"][i]] = what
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
                "chưa bấm xác nhận thì chưa ghi gì cả. Tách riêng từng lần bấm ghi.")


def first_commit(steps: list[dict]) -> int:
    """How many actions of the first committing call may run: up to the picture after its click. A second object in the same call
    left the confirmation page of the first one, and nothing was recorded."""
    click = next((n for n, a in enumerate(steps) if "click" in str(a.get("type"))), None)
    if click is None or not any(a.get("type") in ("goto", "click", "double_click") for a in steps[click + 1:]):
        return len(steps)
    shot = next((n for n in range(click + 1, len(steps)) if steps[n].get("type") == "screenshot"), None)
    return shot + 1 if shot is not None and not any(s.get("type") == "goto" for s in steps[click+1:shot]) else click + 1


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
            ids = [int(n) for n in re.findall(r"^=+\s*(?:TRANG S[OỐ]\s*)?(\d{1,4})", reply.content, re.M)]
            expected = list(range(at+1, min(at+6, len(images))+1))
            incomplete = ids != expected or getattr(reply, "finish_reason", "stop") != "stop"
            return ("[CHƯA đủ số ảnh hoặc sai thứ tự] " if incomplete else "") + reply.content.strip()
        except (openai.APIError, OutOfTime, ContextTooLong) as e:
            return f"[ảnh {at + 1} đến {min(at + 6, len(images))}: chưa đọc được ({type(e).__name__}), tự cuộn và chụp để xem]"

    parts = await joined(*(one(at) for at in range(0, len(images), 6)))
    incomplete = cut or any("CHƯA" in p or "chưa đọc được" in p for p in parts)
    whole = "CHƯA đủ, kiểm tra phần thiếu. " if incomplete else "Đã chép đủ các ảnh đã chụp. "
    return (f"\n\n### Chữ đọc được bằng read_page ({whole}Chữ này chép từ ảnh nét nên đáng tin hơn nhìn lại ảnh màn hình nhỏ. Hai ảnh kề nhau chồng lên nhau một đoạn, "
            "nên dòng cuối ảnh trước có thể lặp lại ở đầu ảnh sau. Con dấu, chữ ký thì xem bằng ảnh)\n" + "\n".join(parts))


FIRST_REVIEW = (load("gate") + "\nFORM VỪA ĐIỀN VẪN CÒN TRÊN MÀN HÌNH nhưng chưa lưu, rời trang là mất. Nếu riêng đối tượng này đã chắc thì gọi lại y nguyên "
                "lần vừa rồi NGAY để lưu nó, sau đó mới mở các đối tượng khác còn thiếu dữ kiện.")


def without_capture(steps):
    return json.dumps([a for a in steps if a.get("type") not in ("wait", "screenshot")], sort_keys=True)


async def gui(box: Container, state: State, actions=None, note: str = "", zoom=None, commits: bool = False, llm: LLM | None = None,
              on_reply=None) -> ToolResult:
    if isinstance(actions, str):
        actions = json.loads(actions, strict=False)
    actions = [dict(a) if isinstance(a, dict) else a for a in ([actions] if isinstance(actions, dict) else actions or [])]
    commits = commits or any(isinstance(a, dict) and (a.pop("commits", False) or a.get("type") == "commits") for a in actions)      # often written inside an action
    actions = [a for a in actions if not (isinstance(a, dict) and a.get("type") == "commits")]
    if note:
        state.facts.append(note)
    if commits and state.last_model and not state.last_model.endswith("v-pro"):
        state.decide_next = True
        return ToolResult("Chưa ghi. Cần Pro rà soát.", False)
    if commits and (state.gate_pending or state.gate()):
        return ToolResult(FIRST_REVIEW, ok=False)
    steps = [with_xy(a) for a in actions if isinstance(a, dict)]
    if commits and llm and (not note.strip() or len([a for a in steps if a.get("type") not in ("screenshot","wait")]) != 1
                            or not any(a.get("type") == "click" and "x" in a and "y" in a for a in steps)):
        return ToolResult("Tách riêng đúng một click ghi với note ghi rõ mã, quyết định và căn cứ. Điền, xem ảnh trước.", False)
    if not commits and any(a.get("type") in ("goto","back","scroll","read_page") and
                           any("x" in b and b["type"] not in ("read_page","scroll") for b in steps[i+1:])
                           for i,a in enumerate(steps)):
        return ToolResult("Màn hình sẽ đổi, cần xem ảnh mới trước khi bấm.", False)
    if commits and state.frame and state.last_commit == (state.frame, without_capture(steps)):
        return ToolResult("Không bấm lại trên cùng màn hình. Kiểm tra trạng thái đối tượng.", False)
    stop, under = await under_the_points(box, state, llm, on_reply, steps, commits) if llm else (False, "")
    if stop and under == GATED:
        state.gate()
        return ToolResult(FIRST_REVIEW.replace("lần vừa rồi NGAY", "lần vừa rồi NGAY, thêm commits: true,"), ok=False)
    if stop:
        now = await box.helper("gui", {"actions": [], "zoom": None, "scale": "permille"}, 60)
        return ToolResult(under, False, await box.images(now.get("images", [])))
    if commits and (allowed := first_commit(steps)) < len(steps):
        under = FIRST_COMMIT.format(n=len(steps) - allowed)
        actions, steps = actions[:allowed], steps[:allowed]
    if commits:
        state.last_commit = (state.frame, without_capture(steps))
    done = await box.helper("gui", {"actions": steps, "commits": commits, "zoom": zoom if zoom and len(zoom) == 4 else None, "scale": "permille"}, 150)
    frame = done.get("signature")
    if frame:
        state.unchanged = state.unchanged + 1 if state.frame == frame else 0
        state.frame = frame
        if state.unchanged >= 2 and steps:
            state.decide_next = True
            under += " Màn hình không thay đổi. Kiểm tra tiêu điểm, hộp thoại hoặc đổi vùng cuộn, không lặp lại."
    if commits and not done.get("stale"):
        state.writes[f"G{len(state.writes)+1}"] = "attempted" if done["ok"] else "unknown"
        under += " Chưa xác minh. Đọc ảnh sau thao tác và kiểm tra bản ghi trước khi tiếp tục."
        state.ledger.append(f"màn hình {json.dumps(actions, ensure_ascii=False)[:600]} | {note[:400]} -> {'đã bấm' if done['ok'] else 'có lỗi'}")
    tip = CLIPPED if any(a.get("type") in ("fill", "type") and len(str(a.get("text") or "")) >= 25 for a in steps) else ""
    tip += stuck_note(state, steps)
    tip += pace_note(state, steps) if done["ok"] and not commits else ""
    if done.get("pages") and llm:
        tip += await written_out(box, llm, on_reply, done["pages"], "CHƯA đọc" in done["text"])
    return ToolResult(done["text"] + under + tip, done["ok"], await box.images(done.get("images", [])))
