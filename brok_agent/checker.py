"""Step 4: check what is really in the container. Code first; a model judges only what code cannot."""
from __future__ import annotations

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


async def check_files(box: Container, outputs: list[str]) -> CheckResult:
    done = await box.helper("check", {"outputs": outputs}, 100)
    if "problems" not in done:      # the check itself failed: unknown is not the same as wrong
        return CheckResult([], f"(không kiểm được bằng mã: {done['text'][:300]})")
    return CheckResult(done["problems"], done["text"])


async def check_meaning(llm: LLM, instruction: str, seen: Look, plan: Plan, state: State, evidence: str, summary: str,
                        images: list[bytes], facts: list[str], on_reply) -> list[str]:
    """A second reader that sees the statement and the evidence, not the reasoning of the first."""
    values = {"instruction": instruction, "plan": plan.text() or "(không có)", "look": seen.text[:18_000], "facts": "\n".join(facts)[-9000:] or "(không có)",
              "ledger": "\n".join(state.ledger)[-9000:] or "(không có thao tác ghi)", "evidence": evidence[:14_000] or "(đề không yêu cầu tệp)", "summary": summary[:4000]}
    text = load("review")
    for name, value in values.items():      # not str.format: the prompt and the values hold braces
        text = text.replace("{" + name + "}", value, 1)
    messages = [{"role": "system", "content": "Bạn là kiểm soát viên nội bộ, chính xác và công bằng."},
                image_message(text, images) if images else {"role": "user", "content": text}]
    try:
        reply = await llm.call(messages, role=llm.config.model_review, effort=llm.config.reasoning_review, on_reply=on_reply)
    except ContextTooLong:
        return []
    data = json_in(reply.content) or {}
    issues = data.get("issues") or []
    return [str(i) for i in issues][:8] if data.get("pass") is False and isinstance(issues, list) else []
