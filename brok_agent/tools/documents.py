"""read_document and write_output."""
from __future__ import annotations

import json
import posixpath
import shlex

from .base import Container, State, ToolResult

READ_DOCUMENT = {"name": "read_document", "description": "Đọc PDF, Word (cả .doc, .odt, .rtf), PowerPoint, Excel, CSV, văn bản, danh sách trong tệp nén. Đọc được nhiều tệp một lần. "
                 "Chữ gạch ngang hiện dạng ~~chữ~~ (Word, Excel).",
                 "parameters": {"type": "object", "required": ["paths"], "properties": {
                     "paths": {"type": "array", "items": {"type": "string"}},
                     "pages": {"type": "string", "description": "trang PDF, ví dụ 2-4"},
                     "sheet": {"type": "string"},
                     "rows": {"type": "string", "description": "dòng Excel hoặc văn bản, ví dụ 100-250"}}}}
WRITE_OUTPUT = {"name": "write_output", "description": "Ghi nguyên văn một tệp văn bản (UTF-8) trong /app/output. Tệp Excel và nội dung cần tính thì ghi bằng run_python.",
                "parameters": {"type": "object", "required": ["path", "content"], "properties": {
                    "path": {"type": "string"}, "content": {"type": "string"}}}}


async def read_document(box: Container, state: State, paths, pages=None, sheet=None, rows=None) -> ToolResult:
    paths = [paths] if isinstance(paths, str) else list(paths)
    limit = state.config.tool_output_chars * (2 if len(paths) > 1 else 1)
    done = await box.helper("read", {"paths": paths[:15], "pages": pages, "sheet": sheet, "rows": rows, "max_chars": limit}, 90)
    return ToolResult(done["text"], done["ok"])


async def write_output(box: Container, state: State, path: str, content) -> ToolResult:
    path = posixpath.normpath(posixpath.join("/app/output", path))
    if not path.startswith("/app/output/"):
        return ToolResult("Chỉ được ghi trong /app/output.", ok=False)
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    if path.endswith(".json"):
        try:
            json.loads(content)
        except ValueError as e:
            return ToolResult(f"Chưa ghi: nội dung không phải JSON hợp lệ ({e}).", ok=False)
    await box.exec(f"mkdir -p {shlex.quote(posixpath.dirname(path))}")
    await box.put(content, path)
    # Uploaded files keep the owner and mode of the harness machine; make them ordinary files of the container.
    await box.exec(f"chown \"$(id -u):$(id -g)\" {shlex.quote(path)}; chmod 644 {shlex.quote(path)}")
    return ToolResult(f"Đã ghi {path}, {len(content)} ký tự.")
