"""http_request, with the write review and the ledger that stops duplicates."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, unquote, urldefrag, urlencode, urljoin, urlsplit

from ..prompts import load
from .base import Container, State, ToolResult
from .decisions import CHECKS, evidence, guard

HTTP_REQUEST = {
    "name": "http_request",
    "description": "Mở một hoặc nhiều trang của phần mềm web, hoặc gửi form (POST). Cookie phiên được gửi kèm. Tệp đính kèm được tải về và đọc luôn.",
    "parameters": {
        "type": "object",
        "required": [],
        "properties": {
            "requests_file": {
                "type": "string",
                "description": "thay cho requests khi có nhiều hơn 5 yêu cầu ghi: đường dẫn tệp JSON là danh sách các yêu cầu cùng dạng, do run_python tạo ra từ dữ liệu đã tính (tối đa 60)",
            },
            "send_held": {
                "type": "boolean",
                "description": "true để gửi đúng các yêu cầu vừa bị giữ lại chờ rà soát, không phải viết lại",
            },
            "requests": {
                "type": "array",
                "description": "tối đa 15 yêu cầu, chạy lần lượt",
                "items": {
                    "type": "object",
                    "required": ["url"],
                    "properties": {
                        "checks": CHECKS,
                        "method": {"type": "string", "enum": ["GET", "POST"]},
                        "url": {"type": "string"},
                        "data": {"type": "object", "description": "các trường của form"},
                        "json": {"type": "object", "description": "thân JSON, chỉ khi trang là API JSON"},
                    },
                },
            },
            "verify": {
                "type": "array",
                "description": "Dùng riêng sau POST, tự GET mới, không kèm requests. Mỗi mục chỉ rõ Wn, trang GET, mã đối tượng, trạng thái cần thấy trên cùng dòng.",
                "items": {
                    "type": "object",
                    "required": ["write", "url", "entity", "expected"],
                    "properties": {k: {"type": "string"} for k in ("write", "url", "entity", "expected", "field", "id_field")},
                },
            },
            "grep": {"type": "string", "description": "biểu thức chính quy; chỉ trả về các dòng khớp"},
            "reason": {
                "type": "string",
                "description": "bắt buộc khi POST: đối tượng, quyết định, điều khoản làm căn cứ",
            },
        },
    },
}


MOST, MOST_FROM_FILE = 15, 60


def signature(request: dict) -> str:
    """Compare form values as transmitted, retaining repeat order and JSON types."""
    if request.get("json") is not None:
        body = {"json": request["json"]}
    else:
        # Mirror fetch(..., data=...) including doseq, empty values and numeric coercion.
        fields = {}
        for name, value in parse_qsl(urlencode(request.get("data") or {}, doseq=True), keep_blank_values=True):
            fields.setdefault(name, []).append(value)
        body = {"form": fields}
    url = urlsplit(urldefrag(request["url"])[0])
    # Stable key sort keeps the transmitted order of repeated fields.
    params = parse_qsl(url.query, keep_blank_values=True, errors="surrogateescape")
    query = urlencode(sorted(params, key=lambda item: item[0]), errors="surrogateescape")
    target = url._replace(query=query).geturl()
    return f"{target} {json.dumps(body, ensure_ascii=False, sort_keys=True)}"


def posted_entity(request):
    payload = request.get("data") or request.get("json") or {}
    ids = [str(v).strip() for k, v in payload.items()
           if (str(k).casefold() in ("id", "code", "ref", "ma") or str(k).casefold().endswith("_id"))
           and type(v) in (str, int) and str(v).strip()]
    return ids[0] if len(ids) == 1 else None


def remember_routes(state, results):
    for result in results:
        if page := result.get("form_page"):
            state.form_routes.pop(page, None)
            if result.get("form_route"):
                state.form_routes[page] = result["form_route"]


def duplicate_reads(origin, requests, verify):
    """A verify already performs a fresh GET. Only absorb strictly identical, bodyless reads."""
    if not isinstance(verify, list) or not isinstance(requests, list) or not 1 <= len(requests) <= MOST:
        return False
    urls = {urljoin(origin, c["url"]) for c in verify
            if isinstance(c, dict) and isinstance(c.get("url"), str) and c["url"].strip()}
    return all(isinstance(r, dict) and set(r) <= {"url", "method"} and r.get("method", "GET") == "GET"
               and isinstance(r.get("url"), str) and r["url"].strip() and urljoin(origin, r["url"]) in urls
               for r in requests)


async def http_request(
    box: Container,
    state: State,
    requests=None,
    grep=None,
    reason=None,
    requests_file=None,
    send_held=False,
    verify=None,
) -> ToolResult:
    if verify is not None:
        if requests_file or send_held or (requests and not duplicate_reads(state.origin, requests, verify)):
            return ToolResult("verify đã tự GET. Gọi lại chỉ với verify, bỏ requests, requests_file và send_held.", False)
        return await read_back(box, state, verify)
    if send_held and (requests or requests_file):
        return ToolResult("send_held không kèm requests.", False)
    if send_held and not requests and not requests_file:
        if not state.held:
            return ToolResult("Không có yêu cầu nào đang được giữ lại.", ok=False)
        requests, reason = state.held, reason or state.held_reason
    elif requests_file:
        requests = json.loads((await box.get(str(requests_file))).decode("utf-8"))
    if isinstance(requests, str):
        requests = json.loads(requests)
    requests = [requests] if isinstance(requests, dict) else requests
    if not requests:
        return ToolResult("Thiếu requests hoặc requests_file.", ok=False)
    most = MOST_FROM_FILE if requests_file or send_held else MOST
    if len(requests) > most:
        return ToolResult(
            f"Chưa chạy yêu cầu nào: có {len(requests)} yêu cầu, mỗi lần tối đa {most}. Hãy chia ra, hoặc dùng requests_file.",
            ok=False,
        )
    requests = [{"url": r} if isinstance(r, str) else dict(r) for r in requests]
    for n, r in enumerate(requests, 1):
        r["method"] = str(r.get("method") or ("POST" if "data" in r or "json" in r else "GET")).upper()
        if r["method"] not in ("GET", "POST") or not isinstance(r.get("url"), str) or not r["url"].strip():
            return ToolResult("Cần GET hoặc POST và url.", False)
        if (r["method"] == "GET" and "json" in r) or ("data" in r and "json" in r):
            return ToolResult("Thân JSON cần POST và không kèm data.", False)
        if any(not isinstance(r[k], dict) for k in ("json", "data") if k in r):
            return ToolResult("data phải là object {trường: giá trị}.", ok=False)
        if "checks" in r and (problem := guard(r["checks"])):
            return ToolResult(f"Chưa gửi cả lô. Yêu cầu {n}. {problem}", False)
        if state.origin:
            r["url"] = urljoin(state.origin, r["url"])
        if r["method"] == "POST" and r.get("data") and (route := state.form_routes.get(r["url"])):
            if sorted(r["data"]) == route["fields"]:
                return ToolResult(
                    f"Chưa gửi cả lô. Đây là trang chứa form. Form POST có đúng các trường này "
                    f"chỉ tới {route['action']}. Kiểm tra action và trường ẩn mới nhất rồi lập lại yêu cầu.", False)
        reason = reason or r.get("reason")  # models often put it inside the request
    if grep:
        re.compile(grep)
    unique, seen, writes = [], set(), []
    for r in requests:
        if r["method"] == "POST":
            key = signature(r)
            if key in seen or key in state.writes or key in state.confirmations:
                continue
            seen.add(key)
            writes.append(r)
        unique.append(r)
    if not unique:
        return ToolResult("Đã thử gửi trước đó. Không gửi trùng. Dùng verify để đọc lại.", False)
    skipped = f"Đã chặn {len(requests) - len(unique)} thao tác trùng.\n" if len(requests) != len(unique) else ""
    requests = unique
    if writes:
        if state.selection_limit:
            entities = [entity for r in writes if (entity := posted_entity(r))]
            if state.exceeds_scope(entities):
                return ToolResult("Đã chặn cả lô vượt phạm vi. " + state.selection_note(), False)
        if state.last_model and not state.last_model.endswith("v-pro"):
            state.decide_next = True
            return ToolResult("Chưa gửi. Cần Pro rà soát.", False)
        if state.gate_pending or not isinstance(reason, str) or not reason.strip():
            state.decide_next = True
            return ToolResult("Chưa gửi. Cần rà lại bằng Pro và ghi reason (đối tượng, quyết định, điều khoản).", False)
        if state.gate():
            state.held, state.held_reason = requests, reason
            return ToolResult(load("gate"), False)
        if (
            any(signature(r) in state.confirmations.values() for r in state.held)
            and not send_held
            and any(signature(r) not in state.confirmations.values() for r in writes)
        ):
            return ToolResult("Còn trang xác nhận. Xử lý bằng send_held trước.", False)
        # No response, cancellation or a partial batch must never make replay automatic.
        for r in writes:
            state.writes[signature(r)] = "unknown"
            if state.selection_limit and (entity := posted_entity(r)):
                state.selections[signature(r)] = entity
    done = await box.helper(
        "http",
        {
            "requests": [{k: v for k, v in r.items() if k != "checks"} for r in requests],
            "grep": grep,
            "brief_writes": len(writes) > 8,
            "max_chars": int(state.config.tool_output_chars * (1.6 if len(requests) > 2 else 1)),
        },
        min(150, 30 * len(requests) + 10),
    )
    results = done.get("results") or []
    remember_routes(state, results)
    waiting = {signature(r): r for r in state.held if signature(r) in state.confirmations.values()}
    notes = []
    ok = done.get("ok", False) and len(results) == len(requests)
    for index, r in enumerate(requests):
        result = results[index] if index < len(results) else {}
        status = result.get("status", 0)
        if r["method"] == "GET":
            if status == 404:
                state.invalid_urls.add(r["url"])
            continue
        key = signature(r)
        waiting.pop(key, None)
        if result.get("confirm"):
            next_request = result["confirm"]
            if signature(next_request) == key or signature(next_request) in state.writes:
                ok = False
                state.ledger.append(f"POST {key} -> xác nhận trùng, đã dừng.")
                continue
            waiting[signature(next_request)] = next_request
            state.confirmations[key] = signature(next_request)
            del state.writes[key]
            state.selections.pop(key, None)
            verdict = "CHƯA LƯU"
        else:
            verdict = (
                "rejected"
                if result.get("rejected") or 400 <= status < 500
                else "attempted"
                if 200 <= status < 300
                else "unknown"
            )
            state.writes[key] = verdict
            if verdict == "rejected":
                ok = False
            if verdict == "attempted":
                state.sent.add(key)  # transport only
        state.ledger.append(f"POST {key} -> {verdict}. Lý do: {reason}")
    if writes:
        state.held, state.held_reason = list(waiting.values()), reason
        for idx, (key, status) in enumerate(state.writes.items(), 1):
            if key in seen:
                notes.append(f"W{idx}: {status}, {key[:100]}")
        if waiting:
            skipped += (
                f"{len(waiting)}/{len(writes)} thao tác CHƯA LƯU, kiểm trang xác nhận trước khi dùng send_held.\n"
            )
        if notes:
            skipped += "\n".join(notes) + "\nChưa xác minh lưu. Dùng verify để đọc lại, không POST lại.\n"
    return ToolResult(skipped + done.get("text", ""), ok)


async def read_back(box, state, checks):
    """Evidence must be from a subsequent, fresh GET, scoped to one record."""
    keys = list(state.writes)
    if not isinstance(checks, list) or not checks or len(checks) > 60:
        return ToolResult("verify cần danh sách tối đa 60 mục.", False)
    targets = []
    for c in checks:
        if not isinstance(c, dict) or not all(isinstance(c.get(k, ""), str) for k in ("field", "id_field")):
            return ToolResult("Cần tên cột hợp lệ.", False)
        if not all(isinstance(c.get(k), str) and c[k].strip() for k in ("write", "url", "entity", "expected")):
            return ToolResult("Thiếu write, url, entity hoặc expected.", False)
        if not re.fullmatch(r"W[1-9]\d*", c["write"]) or int(c["write"][1:]) > len(keys):
            return ToolResult("Không có mã thao tác đó.", False)
        key = keys[int(c["write"][1:]) - 1]
        if key in targets or not contains(key, c["entity"]) or c["entity"] == c["expected"]:
            return ToolResult("Mã đối tượng phải có trong yêu cầu ghi, khác trạng thái.", False)
        targets.append(key)
    urls = list(dict.fromkeys(urljoin(state.origin, c["url"]) for c in checks))
    done = await box.helper(
        "http",
        {"requests": [{"method": "GET", "url": url} for url in urls], "read_back": True, "max_chars": 5000},
        min(120, 30 * len(urls)),
    )
    remember_routes(state, done.get("results", []))
    pages = dict(zip(urls, done.get("results", [])))
    notes, ok = [], True
    for key, c in zip(targets, checks):
        result = pages.get(urljoin(state.origin, c["url"]), {})
        proof = evidence(
            result.get("records", []), c["entity"], c["expected"], c.get("field"), c.get("id_field")
        )
        if result.get("status") == 200 and proof and not result.get("truncated"):
            state.writes[key] = "verified"
            state.ledger.append(f"{c['write']} GET {c['url']} -> {proof}")
            notes.append(f"{c['write']} khớp: {proof[:350]}")
        else:
            if state.writes[key] == "verified":
                state.writes[key] = "unknown"
                state.ledger.append(f"{c['write']} GET {c['url']} -> chưa xác minh lại được.")
            ok = False
            notes.append(f"{c['write']} chưa xác minh được, xem chi tiết.")
    return ToolResult("\n".join(notes) + "\n" + done.get("text", ""), ok)


def contains(key, entity):
    """A complete value in the form, URL path or query, never part of free text."""
    url, _, body = key.partition(" ")
    parts = urlsplit(url)
    if entity in [unquote(segment) for segment in parts.path.split("/")]:
        return True
    if any(v == entity for _, v in parse_qsl(parts.query)):
        return True

    def member(value):
        if isinstance(value, dict):
            return any(member(v) for v in value.values())
        if isinstance(value, list):
            return any(member(v) for v in value)
        return value is not None and str(value) == entity

    return member(json.loads(body))
