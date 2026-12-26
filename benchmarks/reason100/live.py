"""Explicit VNPT-only Reason100 evaluation. No fallback, mock responses or supplied actions."""

import argparse
import asyncio
import csv
import json
import logging
import os
import sys
import time
from pathlib import Path

from tasks import catalog, dump, materialize
from judge import assess

BASE = "https://api.genai.vnpt.vn/llm/v1"
MODELS = {"vnptai-hackathon-2026/v-" + role for role in ("swift", "flash", "pro")}


def settings():
    endpoint = os.environ.get("VNPTAI_BASE_URL", "").strip().rstrip("/")
    models = [n.strip() for n in os.environ.get("VNPTAI_MODELS", "").split(",") if n.strip()]
    key = os.environ.get("VNPTAI_API_KEY", "").strip()
    if endpoint != BASE or set(models) != MODELS or len(models) != 3 or not key:
        raise SystemExit(
            "BLOCKED. Configure VNPTAI_API_KEY, VNPTAI_BASE_URL and VNPTAI_MODELS for all three approved roles. No model call or score."
        )
    return key, models


async def solve(case, folder, key, models):
    from harbor.models.trajectories import Trajectory as HarborTrajectory
    from brok_agent import __version__
    from brok_agent.agent import Run
    from brok_agent.config import Clock, Config
    from brok_agent.llm import LLM
    from brok_agent.tools.base import Container
    from brok_agent.trajectory import Trajectory
    from sandbox import sandbox

    materialize(case, folder)
    logs = folder / "logs"
    instruction = (folder / "instruction.txt").read_text(encoding="utf8")
    config = Config()
    logger = logging.getLogger("reason100")
    with sandbox(folder) as env:
        clock = Clock(config)
        log = Trajectory(logs, session_id=case["id"], version=__version__, model=models[0], secrets=[key])
        log.note("user", instruction)
        llm = LLM(base_url=BASE, api_key=key, models=models, config=config, clock=clock, logger=logger)
        run = Run(instruction, Container(env, logs), llm, config, clock, log, logger)
        try:
            await asyncio.wait_for(run.go(), timeout=600)
        finally:
            log.save()
            await asyncio.wait_for(llm.close(), timeout=10)
        seconds = round(clock.elapsed, 2)
        if not log.by_model or set(log.by_model) - MODELS or not log.completion_tokens:
            raise RuntimeError("No verified VNPT inference")
        if run.state.kind != case["mode"]:
            raise RuntimeError("Unexpected environment type")
        HarborTrajectory.model_validate(json.loads(log.path.read_text(encoding="utf8")))
        outputs, state = env.evidence(folder)
        # /app and /app/files are immutable to uid 1000. Compare input bytes again.
        intact = True
        for original in (folder / "files").iterdir():
            target = logs / ("after-" + original.name)
            await env.download_file("/app/files/" + original.name, target)
            intact &= target.read_bytes() == original.read_bytes()
        errors = assess(folder, outputs, state, intact)
        dump(folder / "observed.json", state)
        for name, content in outputs.items():
            if name in ("ketqua.csv", "ketqua.xlsx"):
                (folder / name).write_bytes(content)
        return dict(
            **case,
            version=__version__,
            passed=not errors,
            errors="|".join(errors),
            seconds=seconds,
            calls=sum(1 for x in log.steps if x["source"] == "agent"),
            tokens_in=log.prompt_tokens,
            tokens_out=log.completion_tokens,
            ended=run.ended,
            models=",".join(sorted(log.by_model)),
        )


async def batch(args, key, models):
    from brok_agent import __version__
    from sandbox import docker, IMAGE

    root = args.out.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[2]):
        raise SystemExit("Select a private output folder outside the repository.")
    image = docker("image", "inspect", IMAGE, "--format", "{{.Id}}").stdout.strip()
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    cases = [c for c in catalog() if c["split"] == args.split]
    dump(
        root / "manifest.json",
        dict(
            version=__version__,
            image=image,
            split=args.split,
            models=models,
            start=int(time.time()),
            ids=[c["id"] for c in cases],
        ),
    )
    rows = []
    for case in cases:
        folder = root / case["id"]
        try:
            result = await solve(case, folder, key, models)
        except Exception as exc:
            # Never include raw response text or credentials. Keep incomplete batches unscored.
            dump(root / "incomplete.json", dict(case=case["id"], error=type(exc).__name__, completed=len(rows)))
            print("INCOMPLETE", case["id"], type(exc).__name__, file=sys.stderr)
            return 2
        rows.append(result)
        dump(folder / "measurement.json", result)
        print(case["id"], "completed", flush=True)
    with (root / "measurements.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("Synthetic VNPT run", args.split, sum(x["passed"] for x in rows), "/", len(rows))
    return 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--split", choices=["dev", "reserve"])
    cli.add_argument("--out", type=Path)
    cli.add_argument("--run", action="store_true", help="Explicitly start a live VNPT run")
    args = cli.parse_args()
    key, models = settings()
    if not args.run:
        print("Configuration present. No network request, authorization or quota check performed.")
    elif not args.split or not args.out:
        cli.error("A live run requires --split and --out")
    else:
        os.umask(0o077)
        raise SystemExit(asyncio.run(batch(args, key, models)))
