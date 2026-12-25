"""gui: one tool for both kinds of screen (HTTP desktop and DISPLAY=:99)."""
from __future__ import annotations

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
               "type": {"type": "string", "enum": ["click", "double_click", "triple_click", "drag", "fill", "type", "key", "scroll", "wait", "goto", "screenshot"]},
               "point": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] thang 0-1000; cho click, double_click, drag, fill, scroll; nhắm đúng TÂM của ô hoặc nút"},
               "to_point": {"type": "array", "items": {"type": "integer"}, "description": "đích của drag, thang 0-1000"},
               "text": {"type": "string", "description": "cho type, fill (fill: bấm vào ô nếu có point, xóa chữ cũ, gõ chữ mới)"},
               "keys": {"type": "array", "items": {"type": "string"}, "description": "cho key, ví dụ [\"ctrl\", \"a\"], [\"tab\"], [\"enter\"], [\"pagedown\"]"},
               "times": {"type": "integer", "description": "cho key: số lần bấm"},
               "dy": {"type": "integer", "description": "cho scroll: dương là cuộn xuống, 5 là khoảng nửa màn hình"},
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
       "Chỉ trả JSON: {\"anh\": [{\"chu\": \"chữ trên phần tử\", \"loai\": \"nut|o_nhap|hop_chon|dong|lien_ket|trong\"}, ...]}, đúng thứ tự ảnh.")
COMMITTING = re.compile(r"^\W*(duyệt|phê duyệt|chấp thuận|từ chối|gửi|lưu|ghi nhận|xác nhận|đồng ý|hoàn tất|đóng yêu cầu|cập nhật|xóa|hủy đơn|hủy phiếu|"
                        r"approve|reject|submit|save|send|confirm|ok)\b", re.I)


async def under_the_points(box: Container, state: State, llm: LLM, on_reply, actions: list[dict]) -> tuple[bool, str]:
    """Names what a harmless call is about to click, read on the screen as it is before the call. Points can be off by a whole
    row, and a click that slips onto a committing button cannot be undone, so such a call is stopped. Any failure lets it through."""
    points = [(a["x"], a["y"]) for a in actions if "click" in str(a.get("type")) and isinstance(a.get("x"), (int, float)) and isinstance(a.get("y"), (int, float))]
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
        return False, ""
    for i, what in zip(new, found):
        if isinstance(what, dict) and what.get("loai") == "nut" and COMMITTING.search(str(what.get("chu"))):
            return True, (f"CHƯA CHẠY thao tác nào. Điểm {[round(v) for v in points[i]]} đang nằm trên nút '{what['chu']}', bấm vào là ghi nhận ngay và thường không sửa được, "
                    "mà lần gọi này không đặt commits. Nếu định bấm ô hoặc hộp chọn khác thì xem lại ảnh dưới đây và nhắm lại; "
                    "nếu đúng là muốn bấm nút này thì gọi lại với commits: true.")
        if isinstance(what, dict):
            state.seen_points[aim["digests"][i]] = str(what.get("chu") or "chỗ trống")[:60]
    named = [f"{[round(v) for v in point]} = {state.seen_points[d]!r}" for point, d in zip(points, aim.get("digests", [])) if d in state.seen_points]
    return False, f" Dưới điểm bấm (đọc trên màn hình trước khi chạy): {'; '.join(named)}." if named else ""


NAVIGATING = ("goto", "click", "double_click", "fill", "key")
ONE_BY_ONE = ("\n[{n} lần gọi liền chỉ xem mỗi lần một trang, mỗi lần mất khoảng 12 giây. Từ lần gọi tới hãy gộp: các trang còn cần xem (chi tiết từng đơn, "
              "từng khách, hóa đơn, khoản thu...) mở 2-4 trang trong MỘT lần gọi: goto, screenshot, goto, screenshot... "
              "Địa chỉ suy từ thanh địa chỉ trên ảnh, chỉ thay mã.]")


def pace_note(state: State, actions: list[dict]) -> str:
    """The model tends to look at one page per call and then runs out of time; it is told so every third time in a row."""
    kinds = [a.get("type") for a in actions if isinstance(a, dict)]
    if kinds.count("screenshot") > 1 or not any(k in NAVIGATING for k in kinds):
        state.single_looks = 0
        return ""
    state.single_looks += 1
    return ONE_BY_ONE.format(n=state.single_looks) if state.single_looks % 3 == 0 else ""


async def gui(box: Container, state: State, actions=None, note: str = "", zoom=None, commits: bool = False, llm: LLM | None = None,
              on_reply=None) -> ToolResult:
    if isinstance(actions, str):
        actions = json.loads(actions, strict=False)
    actions = [actions] if isinstance(actions, dict) else actions or []
    commits = commits or any(isinstance(a, dict) and a.pop("commits", False) for a in actions)      # often written inside an action
    if note:
        state.facts.append(note)
    if commits and state.gate():
        return ToolResult(load("gate"), ok=False)
    steps = [with_xy(a) for a in actions if isinstance(a, dict)]
    stop, under = await under_the_points(box, state, llm, on_reply, steps) if llm and not commits else (False, "")
    if stop:
        now = await box.helper("gui", {"actions": [], "zoom": None, "scale": "permille"}, 60)
        return ToolResult(under, False, await box.images(now.get("images", [])))
    done = await box.helper("gui", {"actions": steps, "zoom": zoom if zoom and len(zoom) == 4 else None, "scale": "permille"}, 150)
    if commits:
        state.ledger.append(f"màn hình {json.dumps(actions, ensure_ascii=False)[:600]} | {note[:400]} -> {'đã bấm' if done['ok'] else 'có lỗi'}")
    state.browser = state.browser or done["ok"] and any(a.get("type") == "goto" for a in steps)
    tip = pace_note(state, steps) if state.browser and done["ok"] and not commits else ""
    return ToolResult(done["text"] + under + tip, done["ok"], await box.images(done.get("images", [])))
