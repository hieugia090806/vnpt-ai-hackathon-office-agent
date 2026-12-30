"""How the harness reaches the container: only environment.exec, upload_file and download_file."""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from ..conversation import read_and_delete

HOME = "/tmp/brok"
HELPER = f"{HOME}/brok.py"
HELPER_SOURCE = Path(__file__).parent.parent / "container" / "brok.py"
INLINE_LIMIT = 60_000       # one shell argument may hold 128 KB


@dataclass
class ToolResult:
    text: str
    ok: bool = True
    images: list[bytes] = field(default_factory=list)
    done: bool = False      # the model called finish


class Container:
    def __init__(self, environment, logs_dir: Path):
        self.environment, self.logs_dir = environment, Path(logs_dir)
        self.numbers = itertools.count(1)

    async def exec(self, command: str, timeout: int = 60) -> tuple[int, str]:
        """Exit code and output. A timeout in Harbor is a RuntimeError; here it is exit code 124."""
        try:
            done = await self.environment.exec(command, timeout_sec=timeout)
        except (RuntimeError, TimeoutError) as e:
            return 124, f"Lệnh không trả lời trong {timeout} giây ({type(e).__name__})."
        return done.return_code, (done.stdout or "") + (done.stderr or "")

    async def put(self, text: str, target: str) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        local = self.logs_dir / f"gui_len_{next(self.numbers)}.tmp"
        local.write_bytes(text.encode("utf-8", "replace"))
        try:
            await self.environment.upload_file(local, target)
        finally:
            local.unlink(missing_ok=True)

    async def get(self, source: str) -> bytes:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        local = self.logs_dir / f"tai_ve_{next(self.numbers)}.tmp"
        await self.environment.download_file(source, local)
        return read_and_delete(local)

    async def helper(self, command: str, arguments: dict, timeout: int = 60) -> dict:
        """Run one command of container/brok.py."""
        data = json.dumps(arguments, ensure_ascii=False).encode("utf-8", "replace")
        argument = base64.b64encode(data).decode()
        if len(argument) > INLINE_LIMIT:
            target = f"{HOME}/tham_so_{next(self.numbers)}.json"
            await self.put(data.decode(), target)
            argument = f"@{target}"
        code, out = await self.exec(f"PYTHONDONTWRITEBYTECODE=1 python3 {HELPER} {command} {shlex.quote(argument)}", timeout)
        start = out.find("{")
        try:
            return json.JSONDecoder().raw_decode(out, start)[0]
        except ValueError:
            return {"ok": False, "text": f"Công cụ lỗi (mã {code}): {out[-1500:]}"}

    async def images(self, paths: list[str]) -> list[bytes]:
        return list(await asyncio.gather(*(self.get(p) for p in paths)))


@dataclass
class State:
    """What one run remembers outside the conversation."""
    config: Config
    kind: str = "files"
    gate_shown: bool = False
    spare: bool = False             # the call being run was written by the spare model, which may look and fill in but not save
    late: bool = False              # past the deadline for decisions: save what has been decided
    decide_next: bool = False       # the next model call should reason carefully
    ledger: list[str] = field(default_factory=list)
    sent: set[str] = field(default_factory=set)
    only_asked: bool = False        # the task forbids any other action and does not speak of closing anything
    held: list[dict] = field(default_factory=list)      # the writes stopped by the gate, so that they need not be written again
    held_reason: str = ""
    held_to_confirm: bool = False       # held by a confirmation page of the software, not by the gate
    refused: list[str] = field(default_factory=list)    # writes of the last committing call that the software turned down
    facts: list[str] = field(default_factory=list)
    warned_points: set[str] = field(default_factory=set)
    last_place: tuple | None = None         # where the last screen call clicked first, and how many calls in a row did so
    same_place: int = 0
    calls: list[str] = field(default_factory=list)      # the latest calls of the screen tool, to notice a loop
    stares: int = 0                 # steps in a row that only looked at pictures
    single_looks: int = 0           # screen calls in a row that looked at one page only
    readings: dict[str, str] = field(default_factory=dict)
    seen_points: dict[str, str] = field(default_factory=dict)      # cut-out of the screen under a click: what is there

    def gate(self) -> bool:
        """True when the first write has to wait for a review of all decisions."""
        if self.gate_shown:
            return False
        self.gate_shown = self.decide_next = True
        return True
