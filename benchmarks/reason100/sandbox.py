"""Ephemeral Docker adapter, shared by environment checks and live runs."""

import asyncio
import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from brok_agent.tools.base import HELPER, HELPER_SOURCE

HERE = Path(__file__).resolve().parent
IMAGE = "brok-reason100:1"


def docker(*args, timeout=45, check=True, binary=False):
    return subprocess.run(
        ["docker", *map(str, args)],
        timeout=timeout,
        check=check,
        capture_output=True,
        text=not binary,
        encoding=None if binary else "utf8",
        errors=None if binary else "replace",
    )


class Box:
    def __init__(self, cid):
        self.cid = cid

    async def exec(self, command, timeout_sec=60, **kwargs):
        p = await asyncio.to_thread(
            docker,
            "exec",
            "-u",
            "1000:1000",
            self.cid,
            "bash",
            "-c",
            command,
            timeout=timeout_sec + 4,
            check=False,
        )
        return SimpleNamespace(return_code=p.returncode, stdout=p.stdout, stderr=p.stderr)

    async def upload_file(self, source, target):
        docker("cp", source, f"{self.cid}:{target}")
        docker("exec", self.cid, "chown", "-h", "1000:1000", target)

    async def download_file(self, source, target):
        # Read as the task user and only copy bytes, never host symlinks.
        payload = docker(
            "exec", "-u", "1000:1000", self.cid, "head", "-c", "8000000", "--", source, binary=True
        )
        Path(target).write_bytes(payload.stdout)

    def evidence(self, folder):
        state = {"events": [], "errors": []}
        if json.loads((folder / "case.json").read_text())["mode"] != "files":
            state = json.loads(docker("exec", self.cid, "cat", "/opt/desk/state.json").stdout)
        listing = docker("exec", "-u", "1000:1000", self.cid, "ls", "-1A", "/app/output").stdout.splitlines()
        outputs = {}
        for name in listing[:3]:
            if name not in ("ketqua.xlsx", "ketqua.csv"):
                outputs["unexpected"] = b""
                continue
            path = "/app/output/" + name
            regular = docker(
                "exec",
                "-u",
                "1000:1000",
                self.cid,
                "bash",
                "-c",
                'test -f "$1" && test ! -L "$1" && test "$(stat -c %s "$1")" -le 1000000',
                "check",
                path,
                check=False,
            )
            if regular.returncode == 0:
                outputs[name] = docker("exec", "-u", "1000:1000", self.cid, "cat", path, binary=True).stdout
        if len(outputs) != len(listing):
            outputs["unexpected"] = b""
        return outputs, state


@contextmanager
def sandbox(folder):
    mode = json.loads((folder / "case.json").read_text())["mode"]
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
        "--security-opt",
        "no-new-privileges",
        "--label",
        "brok.reason100=1",
        IMAGE,
        "sleep",
        "800",
    ).stdout.strip()
    try:
        docker("cp", folder / "files", cid + ":/app/files")
        docker(
            "exec",
            cid,
            "mkdir",
            "-p",
            "/tmp/brok/work",
            "/tmp/brok/img",
            "/tmp/brok/out",
            "/app/output",
            "/opt/desk",
        )
        docker("cp", HELPER_SOURCE, cid + ":" + HELPER)
        docker("exec", cid, "chmod", "-R", "a+rX,a-w", "/app/files")
        docker("exec", cid, "chown", "-R", "1000:1000", "/app/output", "/tmp/brok")
        docker("exec", cid, "chmod", "700", "/opt/desk")
        if mode != "files":
            docker("exec", cid, "touch", "/app/.session" if mode == "web" else "/app/.gui_token")
            docker("cp", folder / "app.json", cid + ":/opt/desk/app.json")
            docker("cp", HERE / "desk.py", cid + ":/opt/desk/desk.py")
            docker("exec", "-d", cid, "python", "/opt/desk/desk.py")
            docker(
                "exec", cid, "timeout", "8", "bash", "-c", "until test -e /opt/desk/ready; do sleep .1; done"
            )
        yield Box(cid)
    finally:
        docker("rm", "-f", cid, check=False)
