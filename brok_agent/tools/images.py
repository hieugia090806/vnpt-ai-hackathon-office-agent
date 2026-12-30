"""view_image shows pictures to the working model; read_images has two models read them separately and compares."""
from __future__ import annotations

import asyncio
import io
import json
import re
import unicodedata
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
READ_IMAGES = {"name": "read_images", "description": "Đọc chữ và số trên ảnh hoặc trang PDF. Hai mô hình đọc độc lập; so hai bản để biết chỗ nào chắc, "
               "chỗ khác nhau thì xem lại bằng view_image có crop. Hợp với hóa đơn, phiếu, bảng chụp, chữ viết tay.",
               "parameters": {"type": "object", "required": ["paths", "question"], "properties": {
                   "paths": {"type": "array", "items": {"type": "string"}, "description": "tối đa 36 ảnh; đưa hết mọi ảnh cần đọc vào một lần gọi"},
                   "question": {"type": "string", "description": "cần đọc những trường nào; hỏi cả dấu, chữ ký, dấu tích, chỗ mờ nếu liên quan"},
                   "rotate": ROTATE}}}
DOUBT = ("[Hai lần đọc lệch nhau một chữ số: {pairs}. Bản chép ở đầu bài có ghi số nào đã được phóng to và đọc lại ba lần thì lấy số đó. Chưa có thì chọn số hợp với phần còn lại: "
         "số phiếu tăng dần theo ngày, tổng khớp các dòng, số bằng chữ. Hỏi lại câu \"A hay B\" không giúp gì vì mô hình hay ngả theo số nêu trước.]")
MAX_PAGES = 150
FULL_NAME = re.compile(r"[^\W\d_a-z][^\W\d_]*(?: [^\W\d_a-z][^\W\d_]*){1,5}")
FILLED_IN = re.compile(r"viết tay|viết bằng chữ|người nộp", re.I)       # slips filled in by hand; on printed ones a cut-out code is read worse than the page
NUMBERS = ("Tìm mọi CON SỐ VIẾT TAY trên ảnh (số phiếu, số tiền, ngày, số lượng). Trả về DUY NHẤT JSON: [{\"text\": \"số đọc được\", \"box\": [x1, y1, x2, y2]}, ...], "
           "tọa độ thang 0-1000 của ảnh. Không có thì trả [].")
LINES = ("Tìm mọi dòng viết tay là câu chữ (họ tên, lý do, nội dung), đứng sau chữ in sẵn; không lấy số, chữ ký, địa chỉ. Trả về DUY NHẤT JSON: "
         "[{\"text\": \"chữ viết tay đọc được\", \"box\": [x1, y1, x2, y2]}, ...], box bao cả dòng, tọa độ thang 0-1000 của ảnh. Không có thì trả [].")
SEPARATE = ("[Lần đọc riêng các dòng viết tay: {lines}. Lần đọc này thường đúng hơn bản chép phía trên: khác nhau thì lấy cách đọc thành cụm từ có nghĩa, thường gặp trên chứng từ, không cần cắt nhỏ ảnh để soi.]")
COPY_NUMBER = "Chép con số viết tay trên ảnh, đủ mọi chữ số kể cả số 0 ở đầu. Chỉ trả lời con số."
COPY_NAME = "Trên ảnh là họ tên người Việt viết tay. Chép đúng họ tên, đủ dấu (nhìn kỹ dấu nặng dưới chữ, dấu mũ). Chỉ trả lời họ tên."
CONFIRMED = ("[Chữ viết tay đã phóng to, ít nhất hai lần đọc giống nhau: {value}. Đây là cách đọc chắc nhất hiện có, không cần soi lại.]")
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
            for number, text in re.findall(r"^=+ *(?:Ảnh *|TRANG S[OỐ] *)?(\d+)[^\n]*\n(.*?)(?=^=+ *(?:Ảnh *|TRANG S[OỐ] *)?\d+|\Z)", reply.content + "\n", re.S | re.M):
                if 1 <= int(number) <= len(group) and reply.finish_reason != "length":
                    texts[group[int(number) - 1]] = re.sub(r"^TRANG S[OỐ] *\d+\s*", "", text.strip())

    async def all_pages() -> None:
        for _ in range(2):
            left = [p for p in pages if p not in texts]
            await asyncio.gather(*(one(left[i:i + PAGES_PER_CALL]) for i in range(0, len(left), PAGES_PER_CALL)))
        # Read alone, a page is copied more exactly than among thirteen others.
        await asyncio.gather(*(one([p]) for p in [p for p in texts if accented_code(texts[p])][:6]))

    async def places(path: str, question: str) -> list[tuple]:
        async with gate:
            done = await box.helper("image", {"paths": [path]}, 60)
            reply = await llm.call([image_message(question, await box.images(done.get("images", [])))], role="flash", max_tokens=1500, on_reply=on_reply)
        found = [(path, f["box"], str(f["text"]).strip()) for f in json.loads(re.search(r"\[.*\]", reply.content, re.S)[0]) if len(f["box"]) == 4]
        if question == LINES:       # words are read better on the whole picture than enlarged; amounts in words are not
            if lines := [f[2] for f in found if " " in f[2] and not re.search(r"\d{3}|đồng\W*$", f[2])][:4]:
                texts[path] += "\n" + SEPARATE.format(lines="; ".join(lines))
            return [f for f in found if FULL_NAME.fullmatch(f[2])][:1]
        # an amount is checked against its words, a year is never in doubt, and one or two digits cannot be told from other numbers
        return [f for f in found if re.fullmatch(r"(?!20\d\d$)\d{3,}", f[2])][:2]

    async def read_again(path: str, place: list, first: str) -> None:
        name = bool(FULL_NAME.fullmatch(first))
        async with gate:
            cut = await box.images((await box.helper("image", {"paths": [path], "crop": around(place, name)}, 60)).get("images", []))
            # the first reading of a name counts as well; that of a number does not, since a whole page shows an 8 as a 5 most of the time
            seen = [first] if name else []
            for roles in (("swift", "flash"), ("pro",)):        # V Pro is asked only when the others differ: its share per minute is small
                answers = await asyncio.gather(*(llm.call([image_message(COPY_NAME if name else COPY_NUMBER, cut)], role=role, max_tokens=100, on_reply=on_reply)
                                                 for role in roles), return_exceptions=True)
                # Flash read 16 enlarged names of 16 right and Swift did not: its reading of a name counts twice
                seen += [plain_name(a.content) if name else re.sub(r"\D", "", a.content) for role, a in zip(roles, answers) if not isinstance(a, BaseException)
                         for _ in range(2 if name and role == "flash" else 1)]
                value, votes, others = leading(seen)
                if votes > 1 and votes > others:
                    break
        if votes > 1 and votes > others and len(value) > 2:
            texts[path], old = (name_right if name else put_right)(texts[path], value)
            if value in (texts[path] if name else re.sub(r"\D", "", texts[path])):         # else it was cut badly: the copy stays as it is
                texts[path] += "\n" + CONFIRMED.format(value=value + (f" (lần chép đầu nhầm thành {old})" if old else ""))

    async def handwriting(paths: list[str]) -> None:
        """Numbers and names of handwritten slips are cut out, enlarged and read again one by one. Read with the whole page, or several cuts
        in one request, an 8 came back as a 5 most of the time; alone and enlarged it was right in 16 tries of 16."""
        spots = await asyncio.gather(*(places(p, q) for q in (NUMBERS, LINES) for p in paths), return_exceptions=True)
        done = await asyncio.gather(*(read_again(*s) for part in spots if isinstance(part, list) for s in part), return_exceptions=True)
        for e in (e for e in (*spots, *done) if isinstance(e, BaseException)):
            llm.logger.warning("chưa đọc lại được một chỗ viết tay: %s: %s", type(e).__name__, str(e)[:200])

    async def all_and_handwriting() -> None:
        await all_pages()
        if pages_by_hand := [p for p in texts if FILLED_IN.search(texts[p])][:6]:
            try:
                await handwriting(pages_by_hand)
            except Exception as e:      # the pages stay as copied
                llm.logger.warning("chưa đọc lại được chữ viết tay: %s: %s", type(e).__name__, str(e)[:200])

    try:
        await asyncio.wait_for(all_and_handwriting(), TRANSCRIBE_SECONDS)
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


def around(box, line=False) -> list[float]:
    """The place of a number, widened: the places a model gives are off by up to its width, and a cut-off number is read wrongly."""
    out = []
    for a, b, more, least in ((0, 820, 0, 820), (box[1], box[3], 0, 120)) if line else ((box[0], box[2], 60, 200), (box[1], box[3], 0, 90)):
        a, b = sorted((float(a), float(b)))
        half = min(max(b - a + more, least), 1000) / 2
        middle = min(max((a + b) / 2, half), 1000 - half)
        out.append((middle - half, middle + half))
    return [out[0][0], out[1][0], out[0][1], out[1][1]]


def put_right(text: str, number: str) -> tuple[str, str]:
    """The page with the number in place of the one that differs from it in one digit, and what stood there before."""
    found = re.findall(r"(?<![\d.,])\d[\d.,]*\d(?![\d])", text)
    if any(re.sub(r"\D", "", f) == number for f in found):
        return text, ""
    near = {f for f in found if len(d := re.sub(r"\D", "", f)) == len(number) and sum(a != b for a, b in zip(d, number)) == 1}
    if len(near) != 1:
        return text, ""
    old, digits = near.pop(), iter(number)
    return text.replace(old, "".join(next(digits) if c.isdigit() else c for c in old)), old


def plain_name(answer: str) -> str:
    """The name alone, also when the printed words before it were copied too."""
    text = unicodedata.normalize("NFC", answer).strip().split("\n")[0].split(":")[-1].strip(" .[]*\"")
    return text if FULL_NAME.fullmatch(text) else ""


def leading(readings: list[str]) -> tuple[str, int, int]:
    """The reading given most often, how often it was given, and how often the next one was."""
    counts = [*Counter(r for r in readings if r).most_common(2), ("", 0), ("", 0)]
    return *counts[0], counts[1][1]


def name_right(text: str, name: str) -> tuple[str, str]:
    """The page with the name in place of the one that differs from it in one word only, and what stood there before."""
    if name in text:
        return text, ""
    words, near = name.split(), set()
    for line in text.split("\n"):
        parts = re.findall(r"[^\W\d_]+", line)
        for i in range(len(parts) - len(words) + 1):
            there = parts[i:i + len(words)]
            if sum(a != b for a, b in zip(there, words)) == 1 and " ".join(there) in line:
                near.add(" ".join(there))
    if len(near) != 1:
        return text, ""
    old = near.pop()
    return text.replace(old, name), old


def digit_doubts(first: str, second: str) -> list[str]:
    """Numbers that the two readings give with one digit different, such as 7382 and 7352."""
    one, two = (list(dict.fromkeys(re.findall(r"(?<!\d)\d{3,}(?!\d)", re.sub(r"(?<=\d)[.,](?=\d{3})", "", text)))) for text in (first, second))
    return [f"{a} / {b}" for a in one if a not in two for b in two
            if b not in one and len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1]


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

    jobs = [(group, role) for group in groups for role in ("swift", "pro")]
    answers = await asyncio.gather(*(one(*job) for job in jobs))
    out = []
    for i, group in enumerate(groups):
        first, second = answers[2 * i], answers[2 * i + 1]
        out.append(f"### Ảnh {', '.join(group)}\n[Lần đọc 1]\n{first}\n[Lần đọc 2]\n{second}")
        if doubts := digit_doubts(first, second):
            out.append(DOUBT.format(pairs="; ".join(doubts[:8])))
    if skipped:
        out.append(f"CHƯA ĐỌC {len(skipped)} ảnh cuối: {', '.join(skipped)}")
    return ToolResult("\n\n".join(out))
