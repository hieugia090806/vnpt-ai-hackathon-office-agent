"""http_request, with the write review and the ledger that stops duplicates."""
from __future__ import annotations

import json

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


async def http_request(box: Container, state: State, requests=None, grep=None, reason=None, requests_file=None, send_held=False) -> ToolResult:
    if send_held and state.held:        # also when the call repeats the first form: sending that again would only bring back the question
        requests, reason, requests_file = state.held, reason or state.held_reason, None
    elif send_held and not requests and not requests_file:
        return ToolResult("Không có yêu cầu nào đang được giữ lại.", ok=False)
    elif requests_file:
        requests = json.loads((await box.get(str(requests_file))).decode("utf-8"))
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
        if state.gate():
            state.held, state.held_reason = requests, reason
            return ToolResult(load("gate"), ok=False)
    done = await box.helper("http", {"requests": requests, "grep": grep, "brief_writes": len(writes) > 8, "max_chars": int(state.config.tool_output_chars * (1.6 if len(requests) > 2 else 1))},
                            min(150, 30 * len(requests) + 10))
    results = done.get("results") or [{"status": 0}] * len(requests)
    waiting = []
    for r, result in zip(requests, results):
        if r["method"] == "GET":
            continue
        status = result["status"]
        if result.get("confirm"):
            waiting.append(result["confirm"])
            state.ledger.append(f"{r['method']} {signature(r)} -> CHƯA LƯU, mới tới trang xác nhận. Lý do: {reason}")
            continue
        if 200 <= status < 400:
            state.sent.add(signature(r))
        verdict = "đã gửi" if 200 <= status < 400 else "KHÔNG RÕ kết quả" if status == 0 else f"bị từ chối, HTTP {status}"
        state.ledger.append(f"{r['method']} {signature(r)} -> {verdict}. Lý do: {reason}")
    if writes:
        state.held, state.held_reason = waiting, reason
    if waiting and state.late and not send_held:      # everything was reviewed before; there is no time for another round of questions
        return await http_request(box, state, reason=reason, send_held=True)
    if waiting:
        skipped += (f"CHÚ Ý: {len(waiting)}/{len(writes)} thao tác CHƯA LƯU vì phần mềm hỏi xác nhận. Đọc nội dung xác nhận bên dưới; nếu đúng thì gọi http_request "
                    "với send_held = true để xác nhận tất cả các thao tác này.\n\n")
    return ToolResult(skipped + done["text"], done["ok"])
