"""http_request, with the write review and the ledger that stops duplicates."""
from __future__ import annotations

import json
import re

from ..prompts import load
from .base import Container, State, ToolResult

HTTP_REQUEST = {"name": "http_request", "description": "Mở một hoặc nhiều trang của phần mềm web, hoặc gửi form (POST). Cookie phiên được gửi kèm. Tệp đính kèm được tải về và đọc luôn.",
                "parameters": {"type": "object", "required": [], "properties": {
                    "requests_file": {"type": "string", "description": "thay cho requests khi có nhiều hơn 5 yêu cầu ghi: đường dẫn tệp JSON là danh sách các yêu cầu cùng dạng, do run_python tạo ra từ dữ liệu đã tính (tối đa 60)"},
                    "send_held": {"type": "boolean", "description": "true để gửi đúng các yêu cầu vừa bị giữ lại chờ rà soát, không phải viết lại"},
                    "requests": {"type": "array", "description": "tối đa 15 yêu cầu, chạy lần lượt", "items": {
                        "type": "object", "required": ["url"], "properties": {
                            "method": {"type": "string", "enum": ["GET", "POST"]},
                            "url": {"type": "string"},
                            "data": {"type": "object", "description": "các trường của form"},
                            "json": {"type": "object", "description": "thân JSON, chỉ khi trang là API JSON"}}}},
                    "grep": {"type": "string", "description": "biểu thức chính quy; chỉ trả về các dòng khớp"},
                    "reason": {"type": "string", "description": "bắt buộc khi POST: đối tượng, quyết định, điều khoản làm căn cứ"}}}}


MOST, MOST_FROM_FILE = 15, 60


def signature(request: dict) -> str:
    body = request.get("json") if request.get("json") is not None else request.get("data") or {}
    return f"{request['url']} {json.dumps(body, ensure_ascii=False, sort_keys=True)}"


CELL = re.compile(r"\[[^\]]*[\d/-][^\]]*\]")       # a field that belongs to one row of a table, such as SL[KHO-A/BUT-01]


def cells(request: dict) -> set[str]:
    data = request.get("data") or {}
    return {f"{request['url'].split('?')[0]} {k} = {v}" for k, v in data.items() if CELL.search(str(k)) and str(v).strip()}


def filled_twice(writes: list[dict], sent: set[str]) -> list[str]:
    """Cells of an entry table that would be saved a second time. A table of two pages was once sent as two forms that each held
    the changes of both pages, and every adjustment was booked twice."""
    seen, twice = set(sent), []
    for r in writes:
        twice += sorted(cells(r) & seen)
        seen |= cells(r)
    return twice


CLOSES = re.compile(r"clos|đóng|\bdong\b|\bTT\b|status|trang_?thai|resolve", re.I)


def kind_of(sent: str) -> str:
    """What sort of record a write goes to: its path without identifiers, and the screen it names."""
    path, _, body = sent.partition(" ")
    path = "/".join(p for p in path.split("?")[0].split("/") if not re.search(r"\d", p) or ":" in p)
    screen = re.search(r'"m": "([^"]+)"', body)
    return f"{path} {screen.group(1) if screen else ''}"


def closes_unasked(writes: list[dict], sent: set[str]) -> list[str]:
    """Status changes on another sort of record than the ones already written: tidying up that nobody asked for."""
    known = {kind_of(s) for s in sent}
    return [s for s in map(signature, writes) if sent and kind_of(s) not in known and CLOSES.search(s)]


def more_than_held(requests, state: State) -> bool:
    """Whether a call that says send_held brings its own list, reviewed since. One order was held, the file named in the call had
    three orders and three letters, and only the held one was sent. A repeated first form of a confirmation page is not a new list."""
    if state.held_to_confirm:
        return False
    given = json.loads(requests) if isinstance(requests, str) else requests
    given = [r for r in ([given] if isinstance(given, dict) else given) if isinstance(r, dict) and r.get("url") and isinstance(r.get("data") or {}, dict)]
    held = {signature(r) for r in state.held}
    return any(signature({"method": "POST", **r}) not in held for r in given if str(r.get("method") or "POST").upper() != "GET")


async def http_request(box: Container, state: State, requests=None, grep=None, reason=None, requests_file=None, send_held=False) -> ToolResult:
    if send_held and not requests and not requests_file and not state.held:
        return ToolResult("Không có yêu cầu nào đang được giữ lại.", ok=False)
    if requests_file and not (send_held and state.held and state.held_to_confirm):
        requests = json.loads((await box.get(str(requests_file))).decode("utf-8"))
    if send_held and state.held and not (requests and more_than_held(requests, state)):
        requests, reason, requests_file = state.held, reason or state.held_reason, None
    if isinstance(requests, str):
        requests = json.loads(requests)
    requests = [requests] if isinstance(requests, dict) else requests
    if not requests:
        return ToolResult("Thiếu requests hoặc requests_file.", ok=False)
    most = MOST_FROM_FILE if requests_file or send_held else MOST
    if len(requests) > most:
        return ToolResult(f"Chưa chạy yêu cầu nào: có {len(requests)} yêu cầu, mỗi lần tối đa {most}. Hãy chia ra, hoặc dùng requests_file.", ok=False)
    requests = [{"url": r} if isinstance(r, str) else dict(r) for r in requests]
    for r in requests:
        r["method"] = str(r.get("method") or ("POST" if r.get("data") and r.get("json") is None else "GET")).upper()
        if isinstance(r.get("data"), str):
            return ToolResult("data phải là object {trường: giá trị}.", ok=False)
        reason = reason or r.get("reason")       # models often put it inside the request
    writes, skipped = [r for r in requests if r["method"] != "GET"], ""
    if writes:
        if not reason:
            return ToolResult("Chưa gửi: thao tác ghi cần có reason (đối tượng, quyết định, điều khoản).", ok=False)
        repeated = [signature(r) for r in writes if signature(r) in state.sent]
        if len(repeated) == len(writes):
            return ToolResult(f"Chưa gửi: thao tác này đã gửi thành công trước đó, gửi lại sẽ trùng: {repeated[:3]}. Hãy đọc trạng thái hiện tại.", ok=False)
        if repeated:
            requests = [r for r in requests if r["method"] == "GET" or signature(r) not in state.sent]
            skipped = f"Bỏ qua {len(repeated)} thao tác đã gửi thành công trước đó: {repeated[:3]}\n\n"
        twice = filled_twice([r for r in requests if r["method"] != "GET"], state.sent)
        if twice and not send_held:
            return ToolResult(f"Chưa gửi yêu cầu nào: {len(twice)} ô nhập sẽ được lưu hai lần: {'; '.join(twice[:6])}. Mỗi dòng chỉ được điền giá trị trong MỘT yêu cầu "
                              "(bảng nhiều trang: mỗi trang chỉ gửi các dòng của trang đó). Sửa danh sách yêu cầu rồi gửi lại.", ok=False)
        extra = closes_unasked([r for r in requests if r["method"] != "GET"], state.sent) if state.only_asked and not send_held else []
        if extra:
            state.only_asked = False        # asked once
            state.held, state.held_reason, state.held_to_confirm = requests, reason, False
            return ToolResult(f"CHƯA GỬI. Đề dặn không thực hiện thao tác nào khác, mà thao tác này đổi trạng thái một loại hồ sơ đề không nhắc tới: {extra[:3]}. "
                              "Đóng phiếu yêu cầu cho gọn cũng là việc thừa và làm sai bài. Chỉ gửi (send_held = true) nếu chép ra được câu trong đề hoặc quy chế bảo làm đúng việc này; không có thì bỏ qua.", ok=False)
        if state.gate():
            state.held, state.held_reason, state.held_to_confirm = requests, reason, False
            return ToolResult(load("gate"), ok=False)
    done = await box.helper("http", {"requests": requests, "grep": grep, "brief_writes": len(writes) > 8, "max_chars": int(state.config.tool_output_chars * (1.6 if len(requests) > 2 else 1))},
                            min(150, 30 * len(requests) + 10))
    results = done.get("results") or [{"status": 0}] * len(requests)
    waiting, refused = [], []
    for r, result in zip(requests, results):
        if r["method"] == "GET":
            continue
        status = result["status"]
        if result.get("confirm"):
            waiting.append(result["confirm"])
            state.ledger.append(f"{r['method']} {signature(r)} -> CHƯA LƯU, mới tới trang xác nhận. Lý do: {reason}")
            continue
        if 200 <= status < 400:
            state.sent |= {signature(r)} | cells(r)
        else:
            refused.append(f"{signature(r)[:120]} (HTTP {status})")
        verdict = "đã gửi" if 200 <= status < 400 else "KHÔNG RÕ kết quả" if status == 0 else f"bị từ chối, HTTP {status}"
        state.ledger.append(f"{r['method']} {signature(r)} -> {verdict}. Lý do: {reason}")
    if writes:
        state.held, state.held_reason, state.held_to_confirm = waiting, reason, True
        state.refused = refused
    if waiting and state.late and not send_held:      # everything was reviewed before; there is no time for another round of questions
        return await http_request(box, state, reason=reason, send_held=True)
    if waiting:
        skipped += (f"CHÚ Ý: {len(waiting)}/{len(writes)} thao tác CHƯA LƯU vì phần mềm hỏi xác nhận. Đọc nội dung xác nhận bên dưới; nếu đúng thì gọi http_request "
                    "với send_held = true để xác nhận tất cả các thao tác này.\n\n")
    return ToolResult(skipped + done["text"], done["ok"])
