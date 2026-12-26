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


def sample_codes(instruction: str) -> dict[str, str]:
    """The kind of code that the sample JSON of the statement puts under each key: {"da_duyet": "PC-"}."""
    found: dict[str, set] = {}
    for sample in re.findall(r"```(?:json)?\n(.*?)```", instruction, re.S):
        for key, prefix in re.findall(r'"(\w+)"\s*:\s*[\[{]?\s*"([A-Z]{2,}-)\.{2,}"', sample):
            found.setdefault(key, set()).add(prefix)
    return {key: prefixes.pop() for key, prefixes in found.items() if len(prefixes) == 1}


async def check_files(box: Container, outputs: list[str], instruction: str = "") -> CheckResult:
    done = await box.helper("check", {"outputs": outputs, "samples": sample_codes(instruction)}, 100)
    if "problems" not in done:      # the check itself failed: unknown is not the same as wrong
        return CheckResult([], f"(không kiểm được bằng mã: {done['text'][:300]})")
    return CheckResult(done["problems"], done["text"], done.get("odd") or [])


async def check_meaning(llm: LLM, instruction: str, seen: Look, plan: Plan, state: State, evidence: str, summary: str,
                        images: list[bytes], facts: list[str], on_reply) -> list[str]:
    """A second reader that sees the statement and the evidence, not the reasoning of the first. It always reasons: without
    that it objected 17 times out of 18, was nearly always wrong, and one correct result was undone. No answer counts as no objection."""
    values = {"instruction": instruction, "plan": plan.text() or "(không có)", "look": seen.text[:48_000], "facts": "\n".join(facts)[-9000:] or "(không có)",
              "ledger": "\n".join(state.ledger)[-9000:] or "(không có thao tác ghi)", "evidence": evidence[:14_000] or "(đề không yêu cầu tệp)", "summary": summary[:4000]}
    text = load("review")
    for name, value in values.items():      # not str.format: the prompt and the values hold braces
        text = text.replace("{" + name + "}", value, 1)
    messages = [{"role": "system", "content": "Bạn là kiểm soát viên nội bộ, chính xác và công bằng."},
                image_message(text, images) if images else {"role": "user", "content": text}]
    try:
        reply = await llm.call(messages, role=llm.config.model_review, effort=llm.config.reasoning_review, max_tokens=8192,
                               on_reply=on_reply, think_only=True)
    except ContextTooLong:
        return []
    data = json_in(reply.content) or {}
    issues = data.get("issues") or []
    if data.get("pass") is not False or not isinstance(issues, list):
        return []
    # Not the plan: it was written before the data had been read, and an objection that quotes a guess is itself a guess.
    given = words(" ".join(text for name, text in values.items() if name != "plan"))
    return [f"{i.get('issue')} (căn cứ: {i.get('quote')})" if isinstance(i, dict) else str(i) for i in issues if supported(i, given)][:8]


def words(text: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).lower()))


def supported(issue, given: str) -> bool:
    """A reviewer that has not seen a scanned rule tends to invent one, and a wrong objection can undo correct work. So an
    objection counts only when the sentence it quotes really stands in what the reviewer was given."""
    if not isinstance(issue, dict):
        return True
    quote = words(str(issue.get("quote") or "")).split()
    if len(quote) < 3:
        return bool(quote) and " ".join(quote) in given
    parts = [" ".join(quote[n:n + 3]) for n in range(len(quote) - 2)]
    return sum(part in given for part in parts) >= 0.7 * len(parts)
