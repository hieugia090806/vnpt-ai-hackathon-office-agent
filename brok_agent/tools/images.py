"""view_image shows pictures to the working model; read_images has two models read them separately and compares."""
from __future__ import annotations

import asyncio
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path


from ..conversation import image_message
from ..llm import LLM, ContextTooLong
from .base import HOME, Container, State, ToolResult

ROTATE = {"type": "integer", "enum": [90, 180, 270], "description": "số độ xoay theo chiều kim đồng hồ"}
VIEW_IMAGE = {"name": "view_image", "description": "Xem trực tiếp ảnh hoặc trang PDF. Trang PDF viết dạng /app/files/a.pdf#2. Dùng crop để phóng to một vùng, rotate để xoay ảnh bị nằm ngang hay lộn ngược.",
              "parameters": {"type": "object", "required": ["paths"], "properties": {
                  "paths": {"type": "array", "items": {"type": "string"}, "description": "tối đa 4 ảnh"},
                  "crop": {"type": "array", "items": {"type": "integer"}, "description": "[x1, y1, x2, y2] thang 0-1000 của ảnh (sau khi xoay)"},
                  "rotate": ROTATE}}}
READ_IMAGES = {"name": "read_images", "description": "Đọc chữ và số trên ảnh hoặc trang PDF. Trường số hoặc mơ hồ dùng hai lần đọc; so hai bản để biết chỗ nào chắc, "
               "chỗ khác nhau thì xem lại bằng view_image có crop. Hợp với hóa đơn, phiếu, bảng chụp, chữ viết tay.",
               "parameters": {"type": "object", "required": ["paths", "question"], "properties": {
                   "paths": {"type": "array", "items": {"type": "string"}, "description": "tối đa 36 ảnh; đưa hết mọi ảnh cần đọc vào một lần gọi"},
                   "question": {"type": "string", "description": "cần đọc những trường nào; hỏi cả dấu, chữ ký, dấu tích, chỗ mờ nếu liên quan"},
                   "rotate": ROTATE}}}
MAX_PAGES = 150
PER_CALL = 6        # images in one request; requests per minute are scarce
READER = ("Bạn đọc chứng từ từ ảnh. Chép đúng những gì nhìn thấy, giữ dấu tiếng Việt, từng chữ số. Trường nào mờ, bị che hoặc không có thì ghi rõ "
          "'không đọc được' hoặc 'không có', tuyệt đối không suy đoán. Trả lời riêng cho từng ảnh theo số thứ tự, ngắn gọn.")


TRANSCRIBE = ("Chép lại toàn bộ chữ trên từng ảnh, theo đúng thứ tự ảnh. Trên cùng mỗi ảnh có dải vàng ghi số trang, ví dụ TRANG SO 07. Mỗi ảnh mở đầu bằng một dòng "
              "\"=== <số>\" với số đọc trên dải vàng của CHÍNH ảnh đó (không tự đếm), rồi chép phần bên dưới dải. Ảnh nào cũng phải có, kể cả khi gần giống ảnh trước. Chép NGUYÊN VĂN, đủ dấu tiếng Việt, "
              "từng chữ số; bảng thì mỗi dòng một hàng, các ô cách nhau bằng \" | \", giữ dấu ✓ và ✗. Chữ bị gạch ngang viết trong ~~ ~~. Có con dấu, chữ ký, chữ viết tay, "
              "vết sửa, dấu tích vẽ tay thì tả trong [ ]. Chỗ không đọc được ghi [mờ]. Mã, ký hiệu, tên tệp chép đúng từng ký tự, không tự thêm hay bỏ dấu "
              "(thấy DH-12 thì viết DH-12, không viết ĐH-12). Không thêm lời dẫn, không giải thích, không tóm tắt.")
PAGES_PER_CALL = 10
TRANSCRIBE_SECONDS = 150
TRANSCRIPT = f"{HOME}/work/chu_trong_anh.json"


def accented_code(text: str) -> bool:
    """A short word in capitals with an accent, alone in a cell: mostly a code that the model "corrected" into Vietnamese."""
    cells = (cell.strip(" *") for line in text.splitlines() for cell in line.split("|"))
    return any(c.isupper() and not c.isascii() and " " not in c and 2 < len(c) < 12 and c != "ĐVT" for c in cells)


def by_weight(pages: list[str], instruction: str) -> list[str]:
    """The documents that the statement names come first, long numbered series last: the first message has no room for everything."""
    def series(page: str) -> str:
        return re.sub(r"\d+", "0", page.partition("#")[0])

    many = Counter(series(p) for p in {p.partition("#")[0] for p in pages})
    return sorted(pages, key=lambda p: (Path(p.partition("#")[0]).name not in instruction, many[series(p)]))


async def transcribe(box: Container, llm: LLM, on_reply, scans: list[dict], budget: int, instruction: str = "") -> str:
    """Reads every scanned page once before the work starts. Asking for them a few at a time took up to twenty model calls."""
    pages = by_weight([s["path"] for s in scans if "same" not in s], instruction)
    skipped, pages = pages[MAX_PAGES:], pages[:MAX_PAGES]
    texts, gate = {}, asyncio.Semaphore(4)

    async def one(group: list[str]) -> None:
        async with gate:
            try:
                done = await box.helper("pack", {"paths": group}, 90)
                if not done["ok"]:
                    return
                with zipfile.ZipFile(io.BytesIO(await box.get(done["pack"]))) as z:
                    images = [z.read(name) for name in sorted(z.namelist())]
                reply = await llm.call([image_message(TRANSCRIBE, images)], role="flash", max_tokens=8000, on_reply=on_reply)
            except Exception as e:      # those pages are asked for once more, then listed as unread
                llm.logger.warning("chưa chép được %d trang quét: %s: %s", len(group), type(e).__name__, str(e)[:200])
                return
            pairs = re.findall(r"^=+ *(?:Ảnh *|TRANG S[OỐ] *)?(\d+)[^\n]*\n(.*?)(?=^=+ *(?:Ảnh *|TRANG S[OỐ] *)?\d+|\Z)", reply.content + "\n", re.S | re.M)
            counts = Counter(int(n) for n, _ in pairs if len(n) < 5)
            for number, text in pairs:
                if (len(number) < 5 and counts[int(number)] == 1 and text.strip()
                        and 1 <= int(number) <= len(group) and reply.finish_reason == "stop"):
                    texts[group[int(number) - 1]] = re.sub(r"^TRANG S[OỐ] *\d+\s*", "", text.strip())

    async def all_pages() -> None:
        for _ in range(2):
            left = [p for p in pages if p not in texts]
            await asyncio.gather(*(one(left[i:i + PAGES_PER_CALL]) for i in range(0, len(left), PAGES_PER_CALL)))
        # Read alone, a page is copied more exactly than among thirteen others.
        await asyncio.gather(*(one([p]) for p in [p for p in texts if accented_code(texts[p])][:6]))

    try:
        await asyncio.wait_for(all_pages(), TRANSCRIBE_SECONDS)
    except TimeoutError:
        llm.logger.warning("hết %d giây khi chép trang quét", TRANSCRIBE_SECONDS)
    unread = [p for p in pages if p not in texts] + skipped
    if texts:
        await box.put(json.dumps({p: texts[p] for p in pages if p in texts}, ensure_ascii=False, indent=0), TRANSCRIPT)
    out = [f"### Chữ trong ảnh và trang quét (đã đọc sẵn {len(texts)} trang; toàn văn: json.load(open('{TRANSCRIPT}')) cho dict {{đường dẫn#trang: chữ}})",
           "Dùng ngay, không cần xem lại từng trang. Bản chép do mô hình đọc một lần: chữ viết tay, chỗ [mờ], hoặc con số quyết định kết quả thì soi lại đúng trang đó bằng read_images."] if texts else []
    room = budget
    for path in pages:
        if path in texts:
            part = f"[{path}]\n{texts[path]}"
            if len(part) > room:
                out.append(f"[hết chỗ; từ {path} trở đi đọc trong tệp JSON nêu trên]")
                break
            room -= len(part)
            out.append(part)
    same = [f"{s['path']} = {s['same']}" for s in scans if "same" in s]
    if same:
        out.append("Tệp giống hệt nhau từng byte: " + "; ".join(same[:40]))
    if unread:
        out.append(f"CHƯA đọc {len(unread)} trang: {', '.join(unread[:60])}")
    return "\n".join(out)


async def view_image(box: Container, state: State, paths, crop=None, rotate=None) -> ToolResult:
    paths = [paths] if isinstance(paths, str) else list(paths)
    done = await box.helper("image", {"paths": paths[:4], "crop": crop if crop and len(crop) == 4 else None, "rotate": rotate}, 90)
    return ToolResult(done["text"], done["ok"], await box.images(done.get("images", [])))


async def joined(*coroutines):
    tasks = [asyncio.create_task(c) for c in coroutines]
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def read_images(box: Container, state: State, llm: LLM, on_reply, paths, question: str, rotate=None) -> ToolResult:
    paths = [paths] if isinstance(paths, str) else list(paths)
    skipped = paths[36:]
    paths = paths[:36]
    groups = [paths[i:i + PER_CALL] for i in range(0, len(paths), PER_CALL)]

    async def one(group: list[str], role: str) -> str:
        done = await box.helper("image", {"paths": group, "rotate": rotate}, 90)
        images = await box.images(done.get("images", []))
        if not images:
            return done["text"]
        names = "\n".join(f"Ảnh {n}: {p}" for n, p in enumerate(group, 1))
        text = f"{names}\n{done['text']}\n\nCần đọc: {question}"
        labels = [f"Ảnh {n}: {p}" for n, p in enumerate(group, 1)] if len(images) == len(group) else None
        messages = [{"role": "system", "content": READER}, image_message(text, images, labels)]
        try:
            reply = await llm.call(messages, role=role, max_tokens=4000, on_reply=on_reply)
        except ContextTooLong:
            return "ảnh quá lớn, hãy đọc ít ảnh hơn mỗi lần"
        return reply.content

    # One transcription first. A second reader is appropriate for ambiguity, amounts and handwritten identifiers.
    first_pass = await joined(*(one(group, "swift") for group in groups))
    async def second(group, first):
        if re.search(r"mờ|không đọc|unclear|\?|amount|tiền|handwrit|viết tay|mã|invoice|số|\d", question + " " + first, re.I):
            return await one(group, "pro")
        return "(bỏ qua vì không có trường số hay dấu hiệu mơ hồ)"
    second_pass = await joined(*(second(g, t) for g, t in zip(groups, first_pass)))
    out = []
    for i, group in enumerate(groups):
        first, second = first_pass[i], second_pass[i]
        out.append(f"### Ảnh {', '.join(group)}\n[Lần đọc 1]\n{first}\n[Lần đọc 2]\n{second}")
    if skipped:
        out.append(f"CHƯA ĐỌC {len(skipped)} ảnh cuối: {', '.join(skipped)}")
    return ToolResult("\n\n".join(out))
