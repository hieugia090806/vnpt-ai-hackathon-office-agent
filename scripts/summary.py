"""Summarise finished runs: score, time, tokens and how each run ended.

    python scripts/summary.py <kit>/jobs/<batch or job folder>

Reads the results only; it never changes the job folder, because an edited batch scores 0.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def rows(folder: Path):
    for path in sorted(folder.rglob("result.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "task_name" not in data:     # the summary file of the whole job
            continue
        agent = data.get("agent_result") or {}
        meta = agent.get("metadata") or {}
        rewards = (data.get("verifier_result") or {}).get("rewards") or {}
        yield {"task": data["task_name"].rpartition("/")[2], "kind": meta.get("kind", "?"), "reward": rewards.get("reward"),
               "seconds": meta.get("seconds"), "tokens": (agent.get("n_input_tokens") or 0) + (agent.get("n_output_tokens") or 0),
               "ended": (data.get("exception_info") or {}).get("exception_type") or meta.get("ended", "?"),
               "trajectory": (path.parent / "agent" / "trajectory.json").exists()}


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    found = list(rows(Path(sys.argv[1])))
    if not found:
        sys.exit("Không thấy bài nào trong thư mục này.")
    for r in found:
        print(f"{r['task']:<40} {r['kind']:<7} điểm={r['reward']!s:<6} {r['seconds']!s:>5}s {r['tokens']:>9,} token  {r['ended']}"
              + ("" if r["trajectory"] else "  THIẾU trajectory.json"))
    total = sum(r["tokens"] for r in found)
    print(f"\n{len(found)} bài, {total:,} token, trung bình {total // len(found):,} token/bài")
    print("Kết thúc:", dict(Counter(r["ended"] for r in found)))
    scored = [r["reward"] for r in found if r["reward"] is not None]
    if scored:
        print(f"Điểm trung bình của {len(scored)} bài có chấm: {sum(scored) / len(scored):.3f}")


if __name__ == "__main__":
    main()
