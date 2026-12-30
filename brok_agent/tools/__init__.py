"""The tools a model may call, and one place that validates and runs them."""
from __future__ import annotations

import inspect
import re
import unicodedata

import openai

from ..llm import LLM, OutOfTime, ToolCall
from . import documents, images, screen, shell, web
from .base import Container, State, ToolResult

FINISH = {"name": "finish", "description": "Báo đã làm xong; bộ kiểm tra sẽ xem lại kết quả. Chỉ gọi khi mọi yêu cầu đã hoàn tất.",
          "parameters": {"type": "object", "required": ["summary"], "properties": {
              "summary": {"type": "string", "description": "từng yêu cầu: đã làm gì, căn cứ nào, đã kiểm lại ra sao; số nào tính ra thì viết đủ phép tính (tổng - phần trừ = kết quả) và kết quả đó phải đúng bằng số trong tệp"}}}}

COMMON = [shell.RUN_COMMAND, shell.RUN_PYTHON, documents.READ_DOCUMENT, documents.WRITE_OUTPUT, images.VIEW_IMAGE, images.READ_IMAGES]
BY_KIND = {"files": COMMON, "web": [web.HTTP_REQUEST, *COMMON],
           "screen": [screen.GUI, shell.RUN_PYTHON, documents.READ_DOCUMENT, documents.WRITE_OUTPUT, images.VIEW_IMAGE]}
RUN = {"run_command": shell.run_command, "run_python": shell.run_python, "read_document": documents.read_document,
       "write_output": documents.write_output, "view_image": images.view_image, "read_images": images.read_images,
       "http_request": web.http_request, "gui": screen.gui}


def schemas(kind: str) -> list[dict]:
    return [{"type": "function", "function": f} for f in [*BY_KIND[kind], FINISH]]


# UTF-8 bytes read as Windows-1252, such as "QuÃ¡n cÆ¡m": the model writes this now and then and nobody would type it.
GARBLED = re.compile("(?:[\u00c2-\u00c6][\u0080-\u00bf\u20ac\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u2122]|\u00e1[\u00ba\u00bb]|\u00e2\u20ac)"
                     "[\u0080-\u00bf\u20ac\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013-\u203a\u2122]?")


def ungarble(value):
    """The same arguments with such text repaired. What cannot be repaired stays, and `still_garbled` finds it."""
    def repair(match):
        raw = b""
        for char in match.group():
            try:
                raw += char.encode("cp1252")
            except UnicodeEncodeError:
                if ord(char) > 255:
                    return match.group()
                raw += bytes([ord(char)])
        for cut in range(len(raw), 1, -1):
            try:
                return raw[:cut].decode("utf-8") + match.group()[cut:]
            except UnicodeDecodeError:
                continue
        return match.group()

    if isinstance(value, str):
        return unicodedata.normalize("NFC", GARBLED.sub(repair, value)) if GARBLED.search(value) else value
    if isinstance(value, list):
        return [ungarble(v) for v in value]
    return {k: ungarble(v) for k, v in value.items()} if isinstance(value, dict) else value


def still_garbled(value) -> bool:
    if isinstance(value, str):
        return bool(re.search("\u00e1[\u00ba\u00bb](?=\\w)", value))
    return any(map(still_garbled, value.values() if isinstance(value, dict) else value)) if isinstance(value, (dict, list)) else False


CHANGES = {
    "run_python": re.compile(r"/app/output|open\([^)]*['\"][wax]b?\+?['\"]|\.(?:save|unlink|to_csv|to_excel|write_text|write_bytes|extractall)\(|shutil|subprocess"
                             r"|os\.(?:re|sys|mk|unlink)"),
    "run_command": re.compile(r"/app/output|\b(?:rm|mv|cp|tee|touch|mkdir|chmod|chown|ln|dd|truncate|install|tar|unzip|pip|kill|systemctl|crontab|python3?)\b|sed\s+-i"
                              r"|(?<![0-9&>])>{1,2}\s*(?![&\s]|/dev/null)")}


OWN_FILE = re.compile(r"open\(\s*[fr]?['\"]/tmp/brok/work/[\w.-]+['\"]\s*,\s*(?:mode=)?['\"][wa]['\"]")


def only_looks(call: ToolCall) -> bool:
    """True when a call saves nothing: neither in the business app nor in a file. On a screen it may fill in a form."""
    given = call.arguments
    if call.error or call.name not in RUN:
        return False
    if call.name in ("read_document", "view_image", "read_images"):
        return True
    if call.name in ("run_python", "run_command"):
        text = " ".join(str(v) for v in given.values())
        name = call.name
        if name == "run_command" and re.match(r"\s*(?:cd \S+\s*(?:&&|;|\n)\s*)?python3? (?:-c|-?\s*<<)", text):
            name = "run_python"         # a script in a command is judged as a script
        text = OWN_FILE.sub("", text)       # notes in the agent's own folder change nothing
        return not CHANGES[name].search(text) and not shell.writes_to_site(text)
    if call.name == "http_request":
        asked = given.get("requests")
        asked = [asked] if isinstance(asked, dict) else asked
        return bool(asked) and isinstance(asked, list) and not given.get("send_held") and not given.get("requests_file") and all(
            isinstance(r, str) or isinstance(r, dict) and str(r.get("method") or "GET").upper() == "GET" and not r.get("data") and not r.get("json")
            for r in asked)
    if call.name == "gui":
        steps = given.get("actions") or []
        if not isinstance(steps, list) or given.get("commits"):
            return False
        moved = False
        for a in steps:
            if not isinstance(a, dict) or a.get("commits"):
                return False
            kind, keys = a.get("type"), {str(k).lower() for k in a.get("keys") or []}
            # The screen tool reads what lies under a point before a click, but only on the page that is open now.
            if kind in ("click", "double_click", "fill") and moved or kind == "key" and keys & {"enter", "return", "space"}:
                return False
            if kind not in ("screenshot", "scroll", "goto", "read_page", "wait", "click", "double_click", "fill", "type", "key"):
                return False
            moved = moved or kind == "goto"
        return True
    return False


async def run_tool(call: ToolCall, box: Container, state: State, llm: LLM, on_reply) -> ToolResult:
    """Never raises for a mistake of the model: every error becomes a message it can act on."""
    if call.error:
        return ToolResult(f"Lời gọi không hợp lệ: {call.error}. Hãy gọi lại với JSON đúng.", ok=False)
    known = {f["name"]: f for f in [*BY_KIND[state.kind], FINISH]}
    if call.name not in known:
        return ToolResult(f"Không có công cụ {call.name!r}. Các công cụ: {', '.join(known)}.", ok=False)
    if missing := [k for k in known[call.name]["parameters"]["required"] if k not in call.arguments and k not in ("note", "actions")]:
        return ToolResult(f"Thiếu tham số {', '.join(missing)}.", ok=False)
    if call.name == "finish":
        return ToolResult(str(call.arguments["summary"]), done=True)
    if state.kind == "screen" and call.name in ("read_document", "view_image"):
        asked = call.arguments.get("paths", call.arguments.get("path"))
        if any(not str(p).startswith(shell.OPEN_TO_SCREEN_TASKS) or ".." in str(p) for p in (asked if isinstance(asked, list) else [asked])):
            return ToolResult("Không đọc: bài này chỉ được làm qua màn hình; tệp đọc được chỉ có trong /app/files và /app/output.", ok=False)
    is_code = call.name in ("run_python", "run_command")        # code may handle data that is broken in this way
    if not is_code:
        call.arguments = ungarble(call.arguments)
    if not is_code and still_garbled(call.arguments):
        return ToolResult("CHƯA CHẠY: chữ tiếng Việt trong lời gọi bị lỗi mã hóa (kiểu 'Quyá»nh' thay cho 'Quỳnh'). Công cụ gõ được tiếng Việt có dấu bình thường; "
                          "gọi lại và viết thẳng chữ Unicode có dấu.", ok=False)
    function = RUN[call.name]
    accepted = inspect.signature(function).parameters
    arguments = {k: v for k, v in call.arguments.items() if k in accepted and k not in ("box", "state", "llm", "on_reply")}
    if call.name in ("read_images", "gui"):
        arguments |= {"llm": llm, "on_reply": on_reply}
    try:
        return await function(box, state, **arguments)
    except (openai.APIError, OutOfTime):
        raise       # the gateway failed, not the tool
    except Exception as e:
        return ToolResult(f"Công cụ {call.name} lỗi: {type(e).__name__}: {e}", ok=False)
