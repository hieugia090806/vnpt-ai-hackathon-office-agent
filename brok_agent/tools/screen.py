"""gui: one tool for both kinds of screen (HTTP desktop and DISPLAY=:99)."""
from __future__ import annotations

import json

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


async def gui(box: Container, state: State, actions=None, note: str = "", zoom=None, commits: bool = False) -> ToolResult:
    if isinstance(actions, str):
        actions = json.loads(actions, strict=False)
    actions = [actions] if isinstance(actions, dict) else actions or []
    if note:
        state.facts.append(note)
    if commits and state.gate():
        return ToolResult(load("gate"), ok=False)
    done = await box.helper("gui", {"actions": [with_xy(a) for a in actions], "zoom": zoom if zoom and len(zoom) == 4 else None, "scale": "permille"}, 150)
    if commits:
        state.ledger.append(f"màn hình {json.dumps(actions, ensure_ascii=False)[:600]} | {note[:400]} -> {'đã bấm' if done['ok'] else 'có lỗi'}")
    return ToolResult(done["text"], done["ok"], await box.images(done.get("images", [])))
