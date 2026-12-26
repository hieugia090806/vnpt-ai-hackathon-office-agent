"""Audit two complete Office100 runs and produce the paired measurements."""

import argparse
import csv
import json
import re
import zipfile
from pathlib import Path

from cases import catalog


def inputs(folder):
    data = {}
    for path in (
        [folder / name for name in ("instruction.txt", "data.json", "target.json")]
        + list(folder.glob("before.png"))
        + list((folder / "files").iterdir())
    ):
        name = path.relative_to(folder).as_posix()
        if path.suffix in (".xlsx", ".pptx", ".docx"):
            # ZIP member timestamps and OOXML generation times are not task inputs.
            with zipfile.ZipFile(path) as z:
                for part in z.namelist():
                    content = z.read(part)
                    if part == "docProps/core.xml":
                        content = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"UTC", content)
                    data[name + "/" + part] = content
        else:
            data[name] = path.read_bytes()
    return data


def read(folder, case, version):
    def load(name):
        return json.loads((folder / name).read_text(encoding="utf8"))

    score = load("score.json")
    if score["version"] != "1.3.0" + version or any(score[k] != v for k, v in case.items()):
        raise ValueError(f"Wrong version or exercise in {folder}")
    same = load("observed.json") == load("target.json")
    if same != score["output"] or score["passed"] != (same and score["verified"] and score["intact"]):
        raise ValueError(f"Inconsistent score in {folder}")
    return {version + "_" + k: score[k] for k in ("passed", "output", "intact", "seconds", "turns")}


def compare(first, final, output):
    rows = []
    for root in (first, final):
        if {p.parent.name for p in root.glob("*/score.json")} != {c["id"] for c in catalog()}:
            raise ValueError(f"Need exactly 100 graded cases under {root}")
    for case in catalog():
        a, b = first / case["id"], final / case["id"]
        x, y = inputs(a), inputs(b)
        if x != y:
            raise ValueError((case["id"], [k for k in x.keys() | y.keys() if x.get(k) != y.get(k)]))
        rows.append({**case, **read(a, case, "rc3"), **read(b, case, "rc4")})
    with output.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for category in ("files", "web", "screen", "dev", "reserve", "all"):
        sample = [row for row in rows if category in ("all", row["mode"], row["split"])]
        print(
            category,
            len(sample),
            {
                key: sum(row[key] for row in sample)
                for key in ("rc3_output", "rc4_output", "rc3_passed", "rc4_passed")
            },
        )
    print("Regressions", [r["id"] for r in rows if r["rc3_passed"] and not r["rc4_passed"]])
    print("Still failing", [r["id"] for r in rows if not r["rc4_passed"]])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("first", "final", "output"):
        cli.add_argument(field, type=Path)
    compare(**vars(cli.parse_args()))
