"""trajectory.json in Harbor's ATIF format, saved after every model call.

A run without this file is invalid, so it is written once before the first call and replaced atomically after that.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path


class Trajectory:
    def __init__(self, logs_dir: Path, *, session_id: str, version: str, model: str, secrets: list[str]):
        self.path = Path(logs_dir) / "trajectory.json"
        self.secrets = [s for s in secrets if s]
        self.steps: list[dict] = []
        self.prompt_tokens = self.completion_tokens = 0
        self.by_model: dict[str, list[int]] = {}
        self.head = {"schema_version": "ATIF-v1.8", "session_id": session_id,
                     "agent": {"name": "brok-agent", "version": version, "model_name": model}}

    def _add(self, step: dict) -> dict:
        step = {"step_id": len(self.steps) + 1, "timestamp": datetime.now(timezone.utc).isoformat(), **step}
        self.steps.append(step)
        self.save()
        return step

    def note(self, source: str, message: str) -> None:
        self._add({"source": source, "message": message})

    def reply(self, reply, purpose: str) -> dict:
        """Record one model call; the caller may later attach tool results with `observe`."""
        self.prompt_tokens += reply.prompt_tokens
        self.completion_tokens += reply.completion_tokens
        used = self.by_model.setdefault(reply.model, [0, 0])
        used[0] += reply.prompt_tokens
        used[1] += reply.completion_tokens
        step = {"source": "agent", "model_name": reply.model, "message": reply.content or "", "llm_call_count": 1,
                "metrics": {"prompt_tokens": reply.prompt_tokens, "completion_tokens": reply.completion_tokens},
                "extra": {"response_id": reply.id, "discarded": reply.discarded, "purpose": purpose, "finish_reason": reply.finish_reason,
                          "reasoning": reply.effort, "seconds": round(reply.seconds, 2), "waited": round(reply.waited, 2)}}
        if reply.reasoning:
            step["reasoning_content"] = reply.reasoning
        if reply.discarded and reply.tool_calls:
            step["extra"]["unexecuted"] = reply.raw_calls
        elif reply.tool_calls:
            step["tool_calls"] = [{"tool_call_id": c.id, "function_name": c.name, "arguments": c.arguments} for c in reply.tool_calls]
        return self._add(step)

    def observe(self, step: dict, call_id: str, text: str) -> None:
        step.setdefault("observation", {"results": []})["results"].append({"source_call_id": call_id, "content": text})
        self.save()

    def redact(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "[KEY]").replace(json.dumps(secret)[1:-1], "[KEY]")
        return text

    def save(self) -> None:
        data = {**self.head, "steps": self.steps,
                "final_metrics": {"total_prompt_tokens": self.prompt_tokens, "total_completion_tokens": self.completion_tokens,
                                  "total_steps": len(self.steps)}}
        # Surrogates can appear when a model or a file holds broken text; they must not break the log.
        text = self.redact(json.dumps(data, ensure_ascii=False, indent=1)).encode("utf-8", "replace")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_suffix(".tmp")
        partial.write_bytes(text)
        os.replace(partial, self.path)
