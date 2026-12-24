"""view_image shows pictures to the working model; read_images has two models read them separately and compares."""
from __future__ import annotations

import asyncio

from ..conversation import image_message
from ..llm import LLM, ContextTooLong
from .base import Container, State, ToolResult

ROTATE = {"type": "integer", "enum": [90, 180, 270], "description": "số độ xoay theo chiều kim đồng hồ"}
VIEW_IMAGE = {"name": "view_image", "description": "Xem trực tiếp ảnh hoặc trang PDF. Trang PDF viết dạng /app/files/a.pdf#2. Dùng crop để phóng to một vùng, rotate để xoay ảnh bị nằm ngang hay lộn ngược.",
              "parameters": {"type": "object", "required": ["paths"], "properties": {
                  "paths": {"type": "array", "items": {"type": "string"}, "description": "tối đa 4 ảnh"},
                  "crop": {"type": "array", "items": {"type": "integer"}, "description": "[x1, y1, x2, y2] thang 0-1000 của ảnh (sau khi xoay)"},
                  "rotate": ROTATE}}}
READ_IMAGES = {"name": "read_images", "description": "Đọc chữ và số trên ảnh hoặc trang PDF. Hai mô hình đọc độc lập; so hai bản để biết chỗ nào chắc, "
               "chỗ khác nhau thì xem lại bằng view_image có crop. Hợp với hóa đơn, phiếu, bảng chụp, chữ viết tay.",
               "parameters": {"type": "object", "required": ["paths", "question"], "properties": {
                   "paths": {"type": "array", "items": {"type": "string"}, "description": "tối đa 12 ảnh"},
                   "question": {"type": "string", "description": "cần đọc những trường nào; hỏi cả dấu, chữ ký, dấu tích, chỗ mờ nếu liên quan"},
                   "rotate": ROTATE}}}
PER_CALL = 4        # images in one request; requests per minute are scarce
READER = ("Bạn đọc chứng từ từ ảnh. Chép đúng những gì nhìn thấy, giữ dấu tiếng Việt, từng chữ số. Trường nào mờ, bị che hoặc không có thì ghi rõ "
          "'không đọc được' hoặc 'không có', tuyệt đối không suy đoán. Trả lời riêng cho từng ảnh theo số thứ tự, ngắn gọn.")


async def view_image(box: Container, state: State, paths, crop=None, rotate=None) -> ToolResult:
    paths = [paths] if isinstance(paths, str) else list(paths)
    done = await box.helper("image", {"paths": paths[:4], "crop": crop if crop and len(crop) == 4 else None, "rotate": rotate}, 90)
    return ToolResult(done["text"], done["ok"], await box.images(done.get("images", [])))


async def read_images(box: Container, state: State, llm: LLM, on_reply, paths, question: str, rotate=None) -> ToolResult:
    paths = [paths] if isinstance(paths, str) else list(paths)
    paths = paths[:12]
    groups = [paths[i:i + PER_CALL] for i in range(0, len(paths), PER_CALL)]

    async def one(group: list[str], role: str) -> str:
        done = await box.helper("image", {"paths": group, "rotate": rotate}, 90)
        images = await box.images(done.get("images", []))
        if not images:
            return done["text"]
        names = "\n".join(f"Ảnh {n}: {p}" for n, p in enumerate(group, 1))
        text = f"{names}\n{done['text']}\n\nCần đọc: {question}"
        messages = [{"role": "system", "content": READER}, image_message(text, images)]
        try:
            reply = await llm.call(messages, role=role, max_tokens=3000, on_reply=on_reply)
        except ContextTooLong:
            return "ảnh quá lớn, hãy đọc ít ảnh hơn mỗi lần"
        return reply.content

    jobs = [(group, role) for group in groups for role in ("swift", "pro")]
    answers = await asyncio.gather(*(one(*job) for job in jobs))
    out = []
    for i, group in enumerate(groups):
        first, second = answers[2 * i], answers[2 * i + 1]
        out.append(f"### Ảnh {', '.join(group)}\n[Lần đọc 1]\n{first}\n[Lần đọc 2]\n{second}")
    return ToolResult("\n\n".join(out))
