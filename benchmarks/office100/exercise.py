"""Run from the agent repository. No real models, team secrets or external task network."""

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(Path.cwd()), str(HERE)]
from cases import catalog, dump, generate

from brok_agent import __version__
from brok_agent.agent import Run
from brok_agent.config import Clock, Config
from brok_agent.llm import LLM
from brok_agent.tools.base import HELPER, HELPER_SOURCE, Container
from brok_agent.trajectory import Trajectory
from tests.conftest import KEY, MODELS, FakeClient, answer


def docker(*args, timeout=45, check=True):
    return subprocess.run(
        ["docker", *map(str, args)], timeout=timeout, check=check, capture_output=True, text=True
    )


class Box:
    def __init__(self, cid):
        self.cid = cid

    async def exec(self, command, timeout_sec=60, **kw):
        p = await asyncio.to_thread(
            docker, "exec", self.cid, "bash", "-c", command, timeout=timeout_sec, check=False
        )
        return SimpleNamespace(return_code=p.returncode, stdout=p.stdout, stderr=p.stderr)

    async def upload_file(self, source, target):
        docker("cp", source, f"{self.cid}:{target}")

    async def download_file(self, source, target):
        docker("cp", f"{self.cid}:{source}", target)


class Playback(FakeClient):
    """Route simulated vision and planning turns separately so skipped calls do not shift the script."""

    def __init__(self, turns, app, cid):
        super().__init__([])
        self.todo = iter(turns)
        self.app = app
        self.cid = cid
        self.last = None

    async def create(self, **request):
        messages = request["messages"]
        if request.get("tools"):
            self.last = next(self.todo, ("finish", {"summary": "Kiểm tra kết quả đã lưu."}))
            reply = answer("", self.last)
        elif "TÂM vòng tròn" in str(messages):
            act = self.last[1]["actions"][0]
            i = (act["point"][1] - 300) // 200
            reply = answer(
                json.dumps(
                    {
                        "anh": [
                            {
                                "chu": self.app["button"],
                                "loai": "nut",
                                "row_id": self.app["keys"][i],
                                "disabled": False,
                            }
                        ]
                    }
                )
            )
        elif "TRANG SO" in str(messages):
            events = json.loads(docker("exec", self.cid, "cat", "/tmp/events.json").stdout)
            text = "=== 1\n" + self.app["header"] + " | Số tiền | Trạng thái\n"
            text += "\n".join(
                f"{key} | {amt} | " + ("Đã xử lý" if key in events else "Chờ")
                for key, amt in zip(self.app["keys"], self.app["amounts"])
            )
            reply = answer(text)
        else:
            reply = answer(
                '{"requirements":["Đúng phạm vi và kết quả"],"steps":["Đọc nguồn","Thực hiện","Kiểm tra"]}'
            )
        self.script.append(reply)
        return await super().create(**request)


def prepare(cid, mode, folder):
    env = Box(cid)
    docker("exec", cid, "mkdir", "-p", "/tmp/brok/work", "/tmp/brok/out", "/tmp/brok/img", "/app/output")
    docker("cp", folder / "files", cid + ":/app/files")
    docker("cp", HELPER_SOURCE, cid + ":" + HELPER)
    if mode != "files":
        docker("cp", folder / "data.json", cid + ":/opt/data.json")
        docker("cp", HERE / "service.py", cid + ":/opt/service.py")
        docker("exec", cid, "touch", "/app/.session" if mode == "web" else "/app/.gui_token")
        docker("exec", "-d", cid, "python", "/opt/service.py")
        docker("exec", cid, "timeout", "8", "bash", "-c", "until test -f /tmp/ready; do sleep .05; done")
        if mode == "screen":
            docker("cp", cid + ":/tmp/before.png", folder / "before.png")
    return env


@pytest.mark.asyncio
@pytest.mark.parametrize("case", catalog(), ids=lambda c: c["id"] + "-" + c["split"])
async def test_workflow(case, monkeypatch):
    # Independent virtual quotas for scripted clients. No gateway traffic.
    from brok_agent import llm as gateway

    monkeypatch.setattr(gateway, "PACE", gateway.Pace())
    root = Path(os.environ["OFFICE100_OUT"]) / case["id"]
    files = root / "files"
    files.mkdir(parents=True, exist_ok=False)
    instruction, cfg, turns, expected = generate(case, files)
    (root / "instruction.txt").write_text(instruction, encoding="utf8")
    dump(root / "data.json", cfg)
    dump(root / "target.json", expected)
    start = time.monotonic()
    cid = docker(
        "run",
        "--rm",
        "-d",
        "--network",
        "none",
        "--add-host",
        "gui.local:127.0.0.1",
        "--memory",
        "768m",
        "--cpus=1",
        "--pids-limit",
        "100",
        "brok-office100:1",
    ).stdout.strip()
    try:
        env = prepare(cid, case["mode"], root)
        config = Config(max_steps=15, max_corrections=0, extras=False)
        clock = Clock(config)
        client = Playback(turns, cfg, cid)
        logger = logging.getLogger("offline")
        llm = LLM(
            base_url="http://gateway.test",
            api_key=KEY,
            models=MODELS,
            config=config,
            clock=clock,
            logger=logger,
            client=client,
        )
        log = Trajectory(root, session_id=case["id"], version=__version__, model=MODELS[0], secrets=[KEY])
        log.note("user", instruction)
        run = Run(instruction, Container(env, root), llm, config, clock, log, logger)
        await run.go()
        log.save()
        trace = json.loads(log.path.read_text())
        HarborTrajectory.model_validate(trace)
        assert run.state.kind == case["mode"]
        if isinstance(expected, dict) or turns[0][0] == "run_python":
            docker("cp", cid + ":/app/output", root / "output")
            result = root / "output/result.json"
            actual = json.loads(result.read_text()) if result.exists() else None
            verified = True
        else:
            actual = json.loads(docker("exec", cid, "cat", "/tmp/events.json").stdout)
            verified = list(run.state.writes.values()) == ["verified"] and not run.state.held
        docker("cp", cid + ":/app/files", root / "after")

        def contents(folder):
            return {p.name: p.read_bytes() for p in folder.iterdir()}

        intact = contents(files) == contents(root / "after")
        shutil.rmtree(root / "after")
        same = actual == expected
        ok = bool(same and intact and verified)
        dump(root / "observed.json", actual)
        dump(
            root / "score.json",
            dict(
                **case,
                version=__version__,
                passed=ok,
                output=same,
                verified=verified,
                intact=intact,
                seconds=round(time.monotonic() - start, 3),
                turns=len(client.requests),
                end=run.ended,
            ),
        )
        assert ok, (actual, expected, verified)
    finally:
        docker("rm", "-f", cid, check=False)
