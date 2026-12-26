"""A fake gateway and a fake container, so that the tests need neither Docker nor a key."""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from brok_agent import llm as llm_module  # noqa: E402
from brok_agent.config import Clock, Config  # noqa: E402
from brok_agent.llm import LLM  # noqa: E402

MODELS = ["vnptai-hackathon-2026/v-swift", "vnptai-hackathon-2026/v-flash", "vnptai-hackathon-2026/v-pro"]
KEY = "sk-kiem-thu-khong-phai-khoa-that"
ids = itertools.count(1)


def answer(content: str = "", *calls: tuple[str, dict], finish: str = "stop", tokens: tuple[int, int] = (100, 10)):
    """One gateway response in the shape of the openai client."""
    tool_calls = [SimpleNamespace(id=f"call_{next(ids)}", function=SimpleNamespace(name=n, arguments=a if isinstance(a, str) else json.dumps(a)))
                  for n, a in calls]
    message = SimpleNamespace(content=content, tool_calls=tool_calls or None, reasoning_content=None)
    return SimpleNamespace(id=f"resp_{next(ids)}", model="", choices=[SimpleNamespace(message=message, finish_reason=finish)],
                           usage=SimpleNamespace(prompt_tokens=tokens[0], completion_tokens=tokens[1]))


def gateway_error(kind: type, status: int = 500, text: str = "lỗi thử"):
    request = httpx.Request("POST", "http://gateway.test")
    if kind is openai.APIConnectionError:
        return kind(request=request)
    if kind is openai.APITimeoutError:
        return kind(request)
    return kind(text, response=httpx.Response(status, request=request), body=None)


class FakeClient:
    """Plays a list of responses and errors, and keeps what was asked."""

    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **request):
        self.requests.append(json.loads(json.dumps(request)))
        step = self.script.pop(0) if self.script else answer("hết kịch bản")
        if isinstance(step, Exception):
            raise step
        return self.stream(step, request["model"])

    async def stream(self, step, model):
        """The answer in two pieces, then the usage, as the gateway sends it."""
        choice = step.choices[0]
        calls = [SimpleNamespace(index=n, id=c.id, function=SimpleNamespace(name=c.function.name, arguments=c.function.arguments))
                 for n, c in enumerate(choice.message.tool_calls or [])]
        head = [SimpleNamespace(index=c.index, id=c.id, function=SimpleNamespace(name=c.function.name, arguments=c.function.arguments[:9])) for c in calls]
        tail = [SimpleNamespace(index=c.index, id=None, function=SimpleNamespace(name=None, arguments=c.function.arguments[9:])) for c in calls]
        for text, pieces, finish in ((choice.message.content, head, None), ("", tail, choice.finish_reason)):
            delta = SimpleNamespace(content=text, tool_calls=pieces, reasoning_content=None)
            yield SimpleNamespace(id=step.id, model=model, usage=None, choices=[SimpleNamespace(delta=delta, finish_reason=finish)])
        yield SimpleNamespace(id=step.id, model=model, usage=step.usage, choices=[])

    async def close(self):
        pass


class FakeEnvironment:
    """Runs commands on this machine, with /app and /tmp/brok moved into a temporary folder."""

    def __init__(self, root: Path):
        self.root, self.commands = root, []
        for folder in ("app/output", "app/files", "tmp/brok"):
            (root / folder).mkdir(parents=True)

    def local(self, text: str) -> str:
        return text.replace('"/app"', f'"{self.root.as_posix()}/app"').replace("/app/", f"{self.root.as_posix()}/app/").replace("/tmp/brok", f"{self.root.as_posix()}/tmp/brok")

    def local_arguments(self, match) -> str:
        return match[1] + base64.b64encode(self.local(base64.b64decode(match[2]).decode()).encode()).decode()

    async def exec(self, command: str, timeout_sec: int | None = None, **_):
        self.commands.append(command)
        command = re.sub(r"(brok\.py \w+ )([A-Za-z0-9+/=]+)", self.local_arguments, command)
        if os.name == "nt":
            command = command.replace("python3 ", "python ")
        done = await asyncio.to_thread(subprocess.run, ["bash", "-c", self.local(command)], capture_output=True, text=True, timeout=timeout_sec,
                                       env={**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"})
        return SimpleNamespace(return_code=done.returncode, stdout=done.stdout, stderr=done.stderr)

    async def upload_file(self, source, target):
        path = Path(self.local(str(target)))
        path.parent.mkdir(parents=True, exist_ok=True)
        data = Path(source).read_bytes()
        path.write_bytes(self.local(data.decode()).encode() if path.name == "brok.py" else data)

    async def download_file(self, source, target):
        Path(target).write_bytes(Path(self.local(str(source))).read_bytes())


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retries wait for seconds or for the next minute; the tests must not."""
    real = asyncio.sleep
    pace = llm_module.Pace()
    monkeypatch.setattr(llm_module, "PACE", pace)
    # Fake sleep must also advance the rate-limit window.
    async def advance(seconds):
        if seconds > 0.05:
            pace.closed_until = 0
            pace.minute = -1
        await real(0)
    monkeypatch.setattr(llm_module.asyncio, "sleep", advance)


@pytest.fixture
def make_llm():
    def make(*script, config: Config | None = None):
        config = config or Config()
        client = FakeClient(script)
        return LLM(base_url="http://gateway.test", api_key=KEY, models=MODELS, config=config, clock=Clock(config), logger=logging.getLogger("test"),
                   client=client), client
    return make


@pytest.fixture
def environment(tmp_path):
    return FakeEnvironment(tmp_path / "may")
