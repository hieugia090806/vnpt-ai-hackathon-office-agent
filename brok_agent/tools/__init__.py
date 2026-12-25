"""The tools a model may call, and one place that validates and runs them."""
from __future__ import annotations

import inspect

import openai

from ..llm import LLM, OutOfTime, ToolCall
from . import documents, images, screen, shell, web
from .base import Container, State, ToolResult

FINISH = {"name": "finish", "description": "Báo đã làm xong; bộ kiểm tra sẽ xem lại kết quả. Chỉ gọi khi mọi yêu cầu đã hoàn tất.",
          "parameters": {"type": "object", "required": ["summary"], "properties": {
              "summary": {"type": "string", "description": "từng yêu cầu: đã làm gì, căn cứ nào, đã kiểm lại ra sao"}}}}

COMMON = [shell.RUN_COMMAND, shell.RUN_PYTHON, documents.READ_DOCUMENT, documents.WRITE_OUTPUT, images.VIEW_IMAGE, images.READ_IMAGES]
BY_KIND = {"files": COMMON, "web": [web.HTTP_REQUEST, *COMMON],
           "screen": [screen.GUI, shell.RUN_PYTHON, shell.RUN_COMMAND, documents.READ_DOCUMENT, documents.WRITE_OUTPUT, images.VIEW_IMAGE]}
RUN = {"run_command": shell.run_command, "run_python": shell.run_python, "read_document": documents.read_document,
       "write_output": documents.write_output, "view_image": images.view_image, "read_images": images.read_images,
       "http_request": web.http_request, "gui": screen.gui}


def schemas(kind: str) -> list[dict]:
    return [{"type": "function", "function": f} for f in [*BY_KIND[kind], FINISH]]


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
