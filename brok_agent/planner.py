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


def expected_outputs(instruction: str) -> list[str]:
    """Output files named in the statement. Paths that hold a placeholder such as <thu_muc> are cut at the folder."""
    found = []
    for match in OUTPUT_PATH.finditer(instruction):
        path = match.group().rstrip(".:/")
        if match.end() < len(instruction) and instruction[match.end()] == "<":
            path = path.rpartition("/")[0] if not match.group().endswith("/") else path
        if "..." in path:
            path = path.partition("/...")[0]
        if path != "/app/output" and path not in found:
            found.append(path)
    # "do not write a file there" statements never name a file, so every named path is required.
    return found


async def look(box: Container, instruction: str, llm: LLM | None = None, on_reply=None) -> Look:
    done = await box.helper("look", {"instruction": instruction}, 120)
    if llm and done.get("scans"):
        done["text"] += "\n\n" + await transcribe(box, llm, on_reply, done["scans"], 36_000, instruction)
    return Look(done["text"], done.get("kind", "files"), await box.images(done.get("images", [])))


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v if isinstance(v, str) else str(v) for v in value][:12] if isinstance(value, list) else []


# Last in the message on purpose: after a long statement the models tend to start solving, with code instead of a plan.
PLAN_NOW = ("# Việc của lượt này\nChỉ lập kế hoạch theo mẫu JSON đã nêu ở đầu. Người khác sẽ làm bài và chạy mã. Không viết mã, không viết tệp kết quả, "
            "không tính đến con số cuối. Trả lời bắt đầu bằng ký tự {.")


SHIFTS = re.compile(r"[^.;\n]{0,160}(?:(?:lập|tạo|phát sinh|nhận|ghi)[^.;\n]{0,40} sau (?:ngày |khi |hạn )?(?:chốt|khóa|khoá)"
                    r"|(?:chuyển|tính|trừ|hạch toán|ghi|cộng)(?: nhận)? (?:sang|vào|qua) (?:kỳ|tháng) (?:sau|kế|tiếp|chứa|lập|phát sinh))[^.;\n]{0,160}", re.I)
ECHO = re.compile(r"hệ quả|đổi nhóm|trả hàng tháng sau|nếu [^.;]{0,20}có|không có|điều chuyển", re.I)       # the words of our own planning prompt, not of a rule


def moved_between_periods(sources: str, plan: str) -> re.Match | None:
    """The rule that moves amounts to another period. The plan counts only when it is not just repeating the prompt it was written from."""
    return SHIFTS.search(sources) or next((m for m in SHIFTS.finditer(plan) if not ECHO.search(m.group(0))), None)


BOTH_WAYS_FIRST = ("\n\n# Khoản đổi kỳ\nQuy ước có điều khoản làm một khoản đổi kỳ (\"{rule}\"). Vì vậy gán KỲ ÁP DỤNG cho từng khoản trong TOÀN BỘ danh sách khoản đó (kể cả khoản gắn với đơn hay "
                   "chứng từ của kỳ trước), rồi cộng theo kỳ áp dụng. Khoản của kỳ trước lập sau ngày chốt của kỳ trước rơi VÀO kỳ này; khoản của kỳ này lập sau ngày chốt thì sang kỳ sau. "
                   "Lọc khoản theo đơn của kỳ được hỏi là SAI vì mất khoản dồn vào.")


def both_ways_first(instruction: str, seen: Look, plan: str = "") -> str:
    """Said before the plan is written: a plan that knew one direction only was followed to the end although the note stood beside it."""
    rule = moved_between_periods(f"{instruction}\n{seen.text}", plan)
    return BOTH_WAYS_FIRST.format(rule=" ".join(rule.group(0).split())) if rule else ""


async def make_plan(llm: LLM, instruction: str, seen: Look, on_reply) -> Plan:
    config = llm.config
    text = f"# Đề bài\n{instruction}\n\n# Xem trước máy làm việc\n{seen.text}{both_ways_first(instruction, seen)}\n\n{PLAN_NOW}"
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
