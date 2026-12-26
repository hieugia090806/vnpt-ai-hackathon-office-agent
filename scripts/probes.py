"""Matched, offline behavioral checks. Run from the checkout being measured."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path.cwd()))
from brok_agent import checker, planner
from brok_agent.agent import Run
from brok_agent.config import Config
from brok_agent.conversation import Conversation, size, image_message
from brok_agent.tools import screen, web
from brok_agent.tools.base import State


class Fake:
    def __init__(self, status):
        self.status, self.count = status, 0

    async def helper(self, name, args, timeout):
        self.count += len(args.get("requests", []))
        return {
            "ok": bool(self.status),
            "results": [{"status": self.status}] * len(args.get("requests", [])),
            "text": "response",
            "images": ["shot"],
            "signature": "identical",
        }

    async def images(self, paths):
        return [b"same"]


async def main():
    cases = {}
    for n, prefix in enumerate(
        ("Do not write", "Không được tạo", "If requested, save", "Ví dụ", "Optional", "Never create")
    ):
        wanted = f"/app/output/Đơn-{n}.csv"
        cases[f"path_{n}"] = planner.expected_outputs(f"Save {wanted}. {prefix} /app/output/other{n}.csv") == [wanted]
    cases["review_text"] = not checker.supported("wrong", "a b c")
    cases["review_operator"] = not checker.supported(
        {"issue": "wrong", "quote": "amount >= 100"}, checker.words("amount <= 100")
    )
    state = State(Config(), "web")
    run = SimpleNamespace(
        state=state,
        config=state.config,
        log=SimpleNamespace(prompt_tokens=0, completion_tokens=0),
        clock=SimpleNamespace(elapsed=480, left=lambda: 65),
        warned=False,
        outputs=[],
        latency=12,
        talk=Conversation("s", {"role": "user", "content": "x"}, keep_turns=2, keep_images=1),
    )
    Run.warn_when_late(run)
    cases["late_gate"] = state.gate()
    for n, status in enumerate((0, 200, 503)):
        box, state = Fake(status), State(Config(), "web", gate_shown=True)
        row = {"url": "/records", "method": "POST", "data": {"id": f"R-{n}"}}
        for batch in ([row, row], [row]):
            await web.http_request(box, state, batch, reason="Approve record under rule A")
        cases[f"send_once_{status}"] = box.count == 1
    click = {"type": "click", "point": [120, 300]}
    cases["stop_before_navigation"] = screen.first_commit([click, {"type": "goto", "url": "/other"}]) == 1
    state = State(Config(), "screen")
    for _ in range(4):
        await screen.gui(Fake(200), state, [{"type": "scroll", "dy": 3}])
    cases["static_scroll"] = state.decide_next
    talk = Conversation("s", image_message("first", [b"a"]), keep_turns=2, keep_images=1)
    for _ in range(2):
        talk.add_reply({"role": "assistant", "content": "ok"})
        talk.add(image_message("next", [b"b"]))
    cases["one_screen"] = str(talk.messages()).count("data:image") == 1
    print(
        json.dumps(
            {
                "passed": sum(cases.values()),
                "total": len(cases),
                "cases": cases,
                "context_estimate": size(talk.messages()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
