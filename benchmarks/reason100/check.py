"""Fixture validation only. Never calls a model, executes a solution, or produces a score."""

import argparse
import asyncio
import csv
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from judge import assess
from tasks import catalog, materialize, write_sheet


def controls(folder):
    key = json.loads((folder / "key.json").read_text(encoding="utf8"))
    name = key["name"]
    events = key["events"]
    state = dict(events=events, checked=list(range(1, len(events) + 1)), previews=[[0, 1]], errors=[])
    outputs = {}

    def require(ok):
        if not ok:
            raise AssertionError(folder.name)

    if name:
        with tempfile.TemporaryDirectory() as tmp:

            def render(rows):
                fn = Path(tmp) / name
                write_sheet(fn, rows, "KetQua")
                return {name: fn.read_bytes()}

            outputs = render(key["rows"])
            bad = render([key["rows"][0], *reversed(key["rows"][1:])])
            require(assess(folder, bad, state, True))
            require(assess(folder, render(key["rows"][:-1]), state, True))
    else:
        require(assess(folder, {}, dict(state, events=events + events), True))
        require(assess(folder, {}, dict(state, checked=[]), True))
    require(not assess(folder, outputs, state, True))
    require(assess(folder, {}, dict(state, events=[]), True))
    require(assess(folder, outputs, state, False))
    require(assess(folder, dict(outputs, extra=b""), state, True))
    if json.loads((folder / "case.json").read_text())["mode"] == "screen":
        require(assess(folder, outputs, dict(state, previews=[[1]]), True))
        return 6
    return 5


def check_one(case, root, containers):
    folder = root / case["id"]
    materialize(case, folder)
    tests = controls(folder)
    if containers:
        from sandbox import sandbox, docker
        from brok_agent.tools.base import Container

        with sandbox(folder) as box:
            logs = folder / "check"
            call = Container(box, logs)
            instruction = (folder / "instruction.txt").read_text(encoding="utf8")
            view = asyncio.run(call.helper("look", {"instruction": instruction}, 60))
            if not view.get("ok") or view.get("kind") != case["mode"]:
                raise ValueError((case["id"], str(view)[:300]))
            if (
                asyncio.run(
                    box.exec("test ! -r /opt/desk/app.json && test ! -w /app/files && test -w /app/output")
                )
            ).return_code:
                raise ValueError("sandbox permissions")
            if case["mode"] == "screen":
                if not view.get("images"):
                    raise ValueError((case["id"], view["text"][-300:]))
                for i in (1, 2):
                    docker("cp", box.cid + f":/opt/desk/page{i}.png", folder / f"page{i}.png")
            if case["mode"] == "web":
                app = json.loads((folder / "app.json").read_text(encoding="utf8"))
                if not all(str(rows[1][0]) in view["text"] for rows in app["tables"].values()):
                    raise ValueError((case["id"], view["text"][-500:]))
            if case["mode"] == "files" and not all(
                p.name in view["text"] for p in (folder / "files").iterdir()
            ):
                raise ValueError("input not visible")
            outputs, state = box.evidence(folder)
            if outputs or state["events"] or not assess(folder, outputs, state, True):
                raise ValueError("Empty submission accepted")
    return dict(**case, rejected_controls=tests, container_checked=containers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--containers", action="store_true")
    cli.add_argument("--sample", action="store_true")
    args = cli.parse_args()
    args.root.mkdir(parents=True, exist_ok=False)
    cases = catalog()
    if args.sample:
        cases = [cases[i] for i in (0, 38, 63, 77)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = []
        for row in pool.map(lambda c: check_one(c, args.root, args.containers), cases):
            print(row["id"], row["mode"], flush=True)
            results.append(row)
    with (args.root / "checks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=results[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    print("Fixture checks only", len(results), sum(row["rejected_controls"] for row in results))
