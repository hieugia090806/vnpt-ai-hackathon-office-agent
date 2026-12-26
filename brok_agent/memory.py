"""Task-local evidence. Claims and observed text have different provenance."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Requirement:
    id: str
    original: str
    target: str
    procedure: str
    sources: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    status: str = "pending"
    evidence: list[str] = field(default_factory=list)
    uncertainty: str = "Chưa đối chiếu"


class Memory:
    def __init__(self):
        self.items: dict[str, Requirement] = {}
        self.records: list[tuple[str, str]] = []
        self.instruction = ""

    def start(self, instruction, plan, outputs):
        self.instruction = instruction
        for n, text in enumerate(plan.requirements or [instruction], 1):
            key = f"R{n}"
            self.items[key] = Requirement(
                key,
                text,
                text,
                "Đối chiếu nguồn và kết quả",
                re.findall(r"/app/files/[^\s\`]+", text),
                [p for p in outputs if p in text],
            )
        for n, path in enumerate(outputs, 1):
            key = f"F{n}"
            self.items[key] = Requirement(key, path, path, "Mở lại, kiểm cấu trúc")
        for rule in plan.rules:
            self.record("plan", rule)

    def record(self, origin, text):
        if text and (not self.records or self.records[-1] != (origin, text)):
            self.records.append((origin, text))

    def recall(self, query="", limit=2400):
        """Return whole lines without altering identifiers, operators or amounts."""
        lines, used, seen = [], 0, set()
        for index in range(len(self.records) - 1, -1, -1):
            origin, text = self.records[index]
            for line in reversed(text.splitlines()):
                if not line.strip() or line in seen or query.casefold() not in line.casefold():
                    continue
                seen.add(line)
                if not query and not re.search(r"\d|[<>≤≥]|trừ|không|except|error|lỗi|xác nhận", line, re.I):
                    continue
                entry = f"[{index + 1} {origin}] {line}"
                if used + len(entry) > limit:
                    if query and not lines:
                        pos = line.casefold().find(query.casefold())
                        return f"[{index + 1} {origin}, đoạn trích] " + line[max(0, pos - 300) : pos + limit - 400]
                    continue
                lines.append(entry)
                used += len(entry) + 1
        return "\n".join(reversed(lines))

    def cite(self, citations):
        """A surviving literal observation proves inspection only, never correctness."""
        if not isinstance(citations, dict):
            return
        for key, quote in citations.items():
            req = self.items.get(key)
            if not req or not key.startswith("R") or not isinstance(quote, str) or len(quote.strip()) < 4:
                continue
            for idx in range(len(self.records)-1, -1, -1):
                source, text = self.records[idx]
                if source not in ("look", "read_document", "http_request", "check", "run_python", "run_command"):
                    continue
                if quote in text:
                    req.status = "inspected"
                    req.uncertainty = "Cần kiểm tra ý nghĩa"
                    req.evidence.append(f"{source} #{idx+1}: {quote}")
                    break

    def checked(self, found):
        for key, req in self.items.items():
            if not key.startswith("F"):
                continue
            req.evidence.clear()
            problems = [p for p in found.problems if req.target in p]
            if problems:
                req.status, req.uncertainty = "failed", problems[0]
            elif not found.available or req.target in found.unchecked:
                req.status, req.uncertainty = "blocked", "Không kiểm được"
            else:
                req.status, req.uncertainty = "verified", "Chỉ kiểm cấu trúc"
                req.evidence = [f"check: {req.target}"]

    def outline(self):
        return "\n".join(f"{k} [{r.status}] {r.original}" for k, r in self.items.items())
