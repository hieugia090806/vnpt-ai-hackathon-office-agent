"""Steps 1 and 2: look at the container with code, then one model call that turns the statement into a plan."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .conversation import image_message
from .llm import LLM, ContextTooLong, json_in
from .prompts import load
from .tools.base import Container
from .tools.images import transcribe

OUTPUT_PATH = re.compile(r"/app/output/[^\s`'\"<>|*(){}\[\],;]+")


@dataclass
class Look:
    text: str
    kind: str = "files"
    images: list[bytes] = field(default_factory=list)
    origin: str = ""
    signature: str = ""
    form_routes: dict = field(default_factory=dict)


@dataclass
class Plan:
    requirements: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    watch_out: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)

    def text(self) -> str:
        names = (("Phải làm", self.requirements), ("Không được làm", self.forbidden), ("Cách hiểu quy chế", self.rules), ("Dễ sai", self.watch_out), ("Các bước", self.steps))
        return "\n".join(f"{name}:\n" + "\n".join(f"- {item}" for item in items) for name, items in names if items)


OPTIONAL = re.compile(
    r"\b(?:do not|don't|never|must not|should not|avoid|forbidden|example|for instance|e\.g|optional(?:ly)?|"
    r"if|unless|otherwise|may (?:write|create|save)|instead of|read from|rather than|"
    r"không (?:được |cần |được phép )?(?:tạo|ghi|lưu|xuất|nộp|đụng|sửa)|cấm|đừng|ví dụ|chẳng hạn|"
    r"nếu|chỉ khi|trường hợp|tùy chọn|tuỳ chọn|có thể (?:ghi|lưu|tạo)|thay vì|đọc từ)\b", re.I)
QUOTED = re.compile(r"""([^\w/])(/app/output/[^"'\n\x60]+)\1""")
BOUNDARY = re.compile(r"[;\n]|[.!?]\s+|\b(?:but|nhưng)\b|,\s*(?:and |và )(?=(?:write|save|create|ghi|tạo|lưu)\b)", re.I)


def expected_outputs(instruction: str) -> list[str]:
    """Only unconditional paths belong in the missing-file check. Keep all clauses in the original prompt."""
    found = []
    for clause in BOUNDARY.split(instruction):
        quoted = {m.start(2):m[2] for m in QUOTED.finditer(clause) if m[1] in "\"'\x60"}
        for match in OUTPUT_PATH.finditer(clause):
            raw = quoted.get(match.start(), match.group())
            prefix, suffix = clause[:match.start()], clause[match.start()+len(raw):]
            if OPTIONAL.search(prefix) or re.match(r"""^[\s"'\x60)]*(?:(?:is |là )?(?:optional|forbidden|tùy chọn)|if\b|only if\b|nếu\b|chỉ khi\b|must not\b|không được\b)""", suffix, re.I):
                continue
            path = raw.rstrip(".:/")
            if any(c in path for c in "<{*") or "..." in path or suffix.startswith(("<", "{", "*")):
                stem = re.split(r"<|\{|\*|\.\.\.",raw)[0]
                path = stem.rpartition("/")[0]
            if path.startswith("/app/output/") and ".." not in path.split("/") and path not in found:
                found.append(path)
    return found


def selection_limit(instruction: str) -> int | None:
    """Only a single, explicit global selection. Never infer a count from eligibility."""
    text = " ".join(instruction.casefold().split())
    if re.search(r"\b(?:cho (?:mỗi|từng)|theo từng|mỗi nhóm|từng nhóm|mỗi loại|mỗi ngày|mỗi phòng|"
                 r"mỗi đơn vị|mỗi chi nhánh|mỗi \w+ chọn|trên mỗi|for each|per|each|không chọn|đừng chọn|do not|"
                 r"chọn thêm|thay thế|dự phòng|nếu không|at least|alternat\w*)\b", text):
        return None
    matches = re.findall(
        r"\b(?:chọn|phê duyệt|duyệt|select|choose|approve)\s+"
        r"(?:(?:duy nhất|đúng|tối đa|exactly|only|at most)\s+)?"
        r"(một|hai|ba|bốn|năm|one|two|three|four|five|[1-9]\d?)\s+"
        r"(?:dòng|hồ sơ|yêu cầu|đơn|phiếu|tuyến|người|nhân viên|ứng viên|đối tượng|phương án|"
        r"mục|bản ghi|lô|rows?|records?|requests?|candidates?|routes?|entries|items?)\b"
        r"(?!\s+(?:hoặc|đến|trong mỗi|or|to)\b)", text)
    if len(matches) != 1:
        return None
    number = matches[0]
    if number.isdigit():
        return int(number)
    for words in ("một hai ba bốn năm", "one two three four five"):
        if number in words.split():
            return words.split().index(number) + 1
    return None


async def look(box: Container, instruction: str, llm: LLM | None = None, on_reply=None) -> Look:
    done = await box.helper("look", {"instruction": instruction}, 120)
    if llm and done.get("scans"):
        done["text"] += "\n\n" + await transcribe(box, llm, on_reply, done["scans"], 36_000, instruction)
    return Look(done["text"], done.get("kind", "files"), await box.images(done.get("images", [])), done.get("origin",""), done.get("signature", ""), done.get("form_routes", {}))


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v if isinstance(v, str) else str(v) for v in value][:12] if isinstance(value, list) else []


# Last in the message on purpose: after a long statement the models tend to start solving, with code instead of a plan.
PLAN_NOW = ("# Việc của lượt này\nChỉ lập kế hoạch theo mẫu JSON đã nêu ở đầu. Người khác sẽ làm bài và chạy mã. Không viết mã, không viết tệp kết quả, "
            "không tính đến con số cuối. Trả lời bắt đầu bằng ký tự {.")


async def make_plan(llm: LLM, instruction: str, seen: Look, on_reply) -> Plan:
    config = llm.config
    text = f"# Đề bài\n{instruction}\n\n# Xem trước máy làm việc\n{seen.text}\n\n{PLAN_NOW}"
    question = {"role": "user", "content": text} if not seen.images else image_message(text, seen.images)
    # What is known about file work bears on the plan; the notes on the web and the screen are only about how to operate them.
    system = load("plan") + (f"\n\n{load('files')}" if seen.kind == "files" else "")
    messages = [{"role": "system", "content": system}, question]
    for effort in (config.reasoning_plan_screen if seen.kind == "screen" else config.reasoning_plan, "off"):
        try:
            reply = await llm.call(messages, role=config.model_plan, effort=effort, on_reply=on_reply)
        except ContextTooLong:
            messages[1] = {"role": "user", "content": f"{text[:30_000]}\n\n{PLAN_NOW}"}
            continue
        if data := json_in(reply.content):
            return Plan(**{name: strings(data.get(name)) for name in ("requirements", "forbidden", "rules", "watch_out", "steps")})
    return Plan(steps=["Đọc hết tài liệu", "Làm từng yêu cầu của đề", "Đọc lại kết quả và đối chiếu"])
