"""Step 4: check what is really in the container. Code first; a model judges only what code cannot."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .conversation import image_message
from .llm import LLM, ContextTooLong, json_in
from .planner import Look, Plan
from .prompts import load
from .tools.base import Container, State


@dataclass
class CheckResult:
    problems: list[str] = field(default_factory=list)
    evidence: str = ""
    odd: list[str] = field(default_factory=list)        # allowed, but not what the statement shows
    available: bool = True
    unchecked: list[str] = field(default_factory=list)


def sample_codes(instruction: str) -> dict[str, str]:
    """The kind of code that the sample JSON of the statement puts under each key: {"da_duyet": "PC-"}."""
    found: dict[str, set] = {}
    for sample in re.findall(r"```(?:json)?\n(.*?)```", instruction, re.S):
        for key, prefix in re.findall(r'"(\w+)"\s*:\s*[\[{]?\s*"([A-Z]{2,}-)\.{2,}"', sample):
            found.setdefault(key, set()).add(prefix)
    return {key: prefixes.pop() for key, prefixes in found.items() if len(prefixes) == 1}


def single_sheets(instruction: str, outputs: list[str]) -> dict[str, str]:
    """Only an explicit single-sheet output contract can replace the default layout check."""
    required = {}
    for path in outputs:
        if not path.lower().endswith((".xlsx", ".xlsm")):
            continue
        pattern = (
            re.escape(path) + r"""[\x60"”']?\s*,?\s*"""
            r"(?:chỉ\s+(?:gồm|có|chứa)(?:\s+(?:một|1))?\s+(?:sheet|trang tính)"
            r"|with\s+(?:only\s+(?:the\s+)?|a\s+single\s+)sheet(?:\s+named)?)"
            r"""\s*["“'\x60]([^"”'\x60\n]{1,31})["”'\x60]"""
        )
        names = set(re.findall(pattern, instruction, re.I))
        if len(names) == 1:
            required[path] = names.pop()
    return required


async def check_files(box: Container, outputs: list[str], instruction: str = "") -> CheckResult:
    done = await box.helper("check", {"outputs": outputs, "samples": sample_codes(instruction),
                                      "order_hint": instruction if len(outputs) == 1 else "",
                                      "single_sheets": single_sheets(instruction, outputs)}, 100)
    if "problems" not in done:      # the check itself failed: unknown is not the same as wrong
        return CheckResult([], f"(không kiểm được bằng mã: {done['text'][:300]})", available=False)
    return CheckResult(done["problems"], done["text"], done.get("odd") or [], unchecked=done.get("unchecked", []))


async def check_meaning(llm: LLM, instruction: str, seen: Look, plan: Plan, state: State, evidence: str, summary: str,
                        images: list[bytes], facts: list[str], on_reply) -> list[str]:
    """A second reader that sees the statement and the evidence, not the reasoning of the first. It always reasons: without
    that it objected 17 times out of 18, was nearly always wrong, and one correct result was undone. No answer counts as no objection."""
    values = {"instruction": instruction, "plan": plan.text() or "(không có)", "look": seen.text[:48_000], "facts": "\n".join(facts)[-9000:] or "(không có)",
              "ledger": "\n".join(state.ledger)[-9000:] or "(không có thao tác ghi)", "evidence": evidence[:14_000] or "(đề không yêu cầu tệp)", "summary": summary[:4000]}
    state.review = "inconclusive"
    values["plan"] = state.memory.outline() or values["plan"]
    text = load("review")
    text = re.sub(r"\{(instruction|plan|look|facts|ledger|evidence|summary)\}", lambda m: values[m[1]], text)
    messages = [{"role": "system", "content": "Bạn là kiểm soát viên nội bộ, chính xác và công bằng."},
                image_message(text, images) if images else {"role": "user", "content": text}]
    try:
        reply = await llm.call(messages, role=llm.config.model_review, effort=llm.config.reasoning_review, max_tokens=8192,
                               on_reply=on_reply, think_only=True)
    except ContextTooLong:
        return []
    data = json_in(reply.content) or {}
    issues = data.get("issues")
    if data.get("pass") is True and issues == [] and reply.finish_reason == "stop":
        state.review = "pass"
        return []
    if data.get("pass") is not False or not isinstance(issues, list) or reply.finish_reason != "stop":
        return []
    sources = [words(values[k]) for k in ("instruction", "look")]
    valid = []
    for i in issues:
        if not isinstance(i, dict) or not all(isinstance(i.get(k), str) and i[k].strip()
                for k in ("requirement", "issue", "observed", "quote", "check", "fix")):
            continue
        req = state.memory.items.get(i["requirement"])
        if not req or not any(supported(i, source) for source in sources):
            continue
        if len(words(i["observed"])) < 3 or words(i["observed"]) not in words(values["evidence"]):
            continue
        valid.append(f"{req.id}: {i['issue']} (nguồn: {i['quote']}, kết quả: {i['observed']}). "
                     f"Kiểm lại: {i['check']}. Chỉ khi tái hiện được lỗi: {i['fix']}")
    state.review = "objection" if valid else "unsupported"
    return valid[:8]


def words(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def supported(issue, given: str) -> bool:
    """Keep operators, sign, decimals and negations. A quote is necessary, never sufficient."""
    if not isinstance(issue, dict) or not isinstance(issue.get("quote"), str):
        return False
    quote = words(issue["quote"])
    return len(quote.split()) >= 3 and bool(re.search(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", given))
