"""http_request, with the write review and the ledger that stops duplicates."""
from __future__ import annotations

import json

from ..prompts import load
from .base import Container, State, ToolResult

HTTP_REQUEST = {"name": "http_request", "description": "Mở một hoặc nhiều trang của phần mềm web, hoặc gửi form (POST). Cookie phiên được gửi kèm. Tệp đính kèm được tải về và đọc luôn.",
                "parameters": {"type": "object", "required": ["requests"], "properties": {
                    "requests": {"type": "array", "description": "tối đa 15 yêu cầu, chạy lần lượt", "items": {
                        "type": "object", "required": ["url"], "properties": {
                            "method": {"type": "string", "enum": ["GET", "POST"]},
                            "url": {"type": "string"},
                            "data": {"type": "object", "description": "các trường của form"},
                            "json": {"type": "object", "description": "thân JSON, chỉ khi trang là API JSON"}}}},
                    "grep": {"type": "string", "description": "biểu thức chính quy; chỉ trả về các dòng khớp"},
                    "reason": {"type": "string", "description": "bắt buộc khi POST: đối tượng, quyết định, điều khoản làm căn cứ"}}}}


def signature(request: dict) -> str:
    body = request.get("json") if request.get("json") is not None else request.get("data") or {}
    return f"{request['url']} {json.dumps(body, ensure_ascii=False, sort_keys=True)}"


async def http_request(box: Container, state: State, requests, grep=None, reason=None) -> ToolResult:
    requests = [requests] if isinstance(requests, dict) else requests
    if isinstance(requests, str):
        requests = json.loads(requests)
    requests = [{"url": r} if isinstance(r, str) else r for r in requests][:15]
    for r in requests:
        r["method"] = str(r.get("method") or ("POST" if r.get("data") and r.get("json") is None else "GET")).upper()
        if isinstance(r.get("data"), str):
            return ToolResult("data phải là object {trường: giá trị}.", ok=False)
    writes = [r for r in requests if r["method"] != "GET"]
    if writes:
        if not reason:
            return ToolResult("Chưa gửi: thao tác ghi cần có reason (đối tượng, quyết định, điều khoản).", ok=False)
        repeated = [signature(r) for r in writes if signature(r) in state.sent]
        if repeated:
            return ToolResult(f"Chưa gửi: thao tác này đã gửi thành công trước đó, gửi lại sẽ trùng: {repeated[:3]}. Hãy đọc trạng thái hiện tại.", ok=False)
        if state.gate():
            return ToolResult(load("gate"), ok=False)
    done = await box.helper("http", {"requests": requests, "grep": grep, "max_chars": int(state.config.tool_output_chars * (1.6 if len(requests) > 2 else 1))},
                            min(150, 30 * len(requests) + 10))
    results = done.get("results") or [{"status": 0}] * len(requests)
    for r, result in zip(requests, results):
        if r["method"] == "GET":
            continue
        status = result["status"]
        if 200 <= status < 400:
            state.sent.add(signature(r))
        verdict = "đã gửi" if 200 <= status < 400 else "KHÔNG RÕ kết quả" if status == 0 else f"bị từ chối, HTTP {status}"
        state.ledger.append(f"{r['method']} {signature(r)} -> {verdict}. Lý do: {reason}")
    return ToolResult(done["text"], done["ok"])
