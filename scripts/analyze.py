"""Read a completed job. Print aggregate JSON to stdout, never write into the job."""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median


def stats(values):
    values = sorted(x for x in values if isinstance(x, (int, float)) and math.isfinite(x))
    if not values:
        return {"n": 0, "mean": None, "median": None, "p90": None, "p95": None}
    return {
        "n": len(values),
        "mean": mean(values),
        "median": median(values),
        "p90": values[math.ceil(0.90 * len(values)) - 1],
        "p95": values[math.ceil(0.95 * len(values)) - 1],
    }


def metrics(rows):
    rewards = [r["reward"] for r in rows if r["reward"] is not None]
    successes = sum(x == 1 for x in rewards)
    partial = sum(0 < x < 1 for x in rewards)
    return {
        "trials": len(rows),
        "graded": len(rewards),
        "full": successes,
        "partial": partial,
        "mean_reward": mean(rewards) if rewards else None,
        "success_rate": successes / len(rewards) if rewards else None,
        "partial_rate": partial / len(rewards) if rewards else None,
        "seconds": stats(r["seconds"] for r in rows),
        "tokens": stats(r["tokens"] for r in rows),
        "timeouts": sum(r["timeout"] for r in rows),
    }


def read(path):
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else None
    except (OSError, ValueError):
        return None


def analyze(root):
    rows, groups, modes = [], defaultdict(list), defaultdict(list)
    events, affected, gateway = Counter(), Counter(), Counter()
    by_model, by_phase, coverage = Counter(), Counter(), Counter()
    for path in sorted(root.rglob("result.json")):
        data = read(path)
        if data is None:
            events["invalid_result"] += 1
            continue
        if "task_name" not in data:
            continue
        agent = data.get("agent_result") or {}
        meta = agent.get("metadata") or {}
        rewards = (data.get("verifier_result") or {}).get("rewards") or {}
        reward = rewards.get("reward")
        if not isinstance(reward, (int, float)) or not math.isfinite(reward):
            reward = None
        tokens = [agent.get(k) for k in ("n_input_tokens", "n_output_tokens")]
        ended = str((data.get("exception_info") or {}).get("exception_type") or meta.get("ended", ""))
        counts = Counter()
        row = {
            "reward": reward,
            "seconds": meta.get("seconds"),
            "tokens": sum(tokens) if None not in tokens else None,
            "timeout": bool(re.search(r"timeout|hết giờ", ended, re.I)),
        }
        rows.append(row)
        name = re.search(r"\bd[1-6]\b", data["task_name"].lower())
        groups[name[0] if name else "?"].append(row)
        modes[meta.get("kind", "?")].append(row)
        if row["timeout"]:
            counts["deadline"] += 1
        if re.search(r"environment|docker|infrastructure", ended, re.I):
            counts["infrastructure"] += 1
        if "hết số bước" in ended:
            counts["step_limit"] += 1
        if "review" in meta:
            coverage["review"] += 1
            counts["review_" + meta["review"]] += 1
        if "writes" in meta:
            coverage["write_states"] += 1
            counts["unconfirmed"] += sum(n for k, n in meta["writes"].items() if k != "verified") + meta.get("held", 0)
        if "requirements" in meta:
            coverage["requirements"] += 1
            for k, v in meta["requirements"].items():
                if k.startswith("F") and v in ("blocked", "failed", "pending"):
                    counts["artifact_" + v] += 1
        if "gateway" in meta:
            coverage["gateway"] += 1
            gateway.update(meta["gateway"])
            for error in ("RateLimitError", "APITimeoutError", "APIConnectionError", "CancelledError"):
                counts[error] += meta["gateway"].get(error, 0)
        else:
            log = path.parent / "trial.log"
            if log.exists():
                coverage["fallback_logs"] += 1
                text = log.read_text(encoding="utf8", errors="replace")
                counts["logged_429_proxy"] += len(re.findall(r"gateway: hết lượt|RateLimitError", text))
                counts["logged_timeout_proxy"] += text.count("APITimeoutError")
        trajectory = read(path.parent / "agent" / "trajectory.json")
        steps = (trajectory or {}).get("steps")
        if not isinstance(steps, list) or not steps:
            counts["trajectory_missing_or_unreadable"] += 1
            steps = []
        else:
            coverage["readable_trajectory"] += 1
        previous = None
        for step in steps:
            if not isinstance(step, dict) or step.get("source") != "agent":
                continue
            extra = step.get("extra") or {}
            usage = step.get("metrics") or {}
            total = (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)
            by_model[step.get("model_name") or "?"] += total
            by_phase[extra.get("purpose", "?")] += total
            if not extra.get("response_id"):
                counts["missing_response_id"] += 1
            if extra.get("finish_reason") == "length":
                counts["truncated"] += 1
            if extra.get("purpose") == "plan" and (extra.get("seconds") or 0) > 60:
                counts["slow_plan"] += 1
            for tool in extra.get("tools", []):
                coverage["tool_calls_with_status"] += 1
                if not tool.get("ok"):
                    counts["failed_or_held_tool"] += 1
                if tool.get("parse_error"):
                    counts["parse_error"] += 1
            for call in step.get("tool_calls") or []:
                args = call.get("arguments") or {}
                if not isinstance(args, dict):
                    continue
                signature = (
                    call.get("function_name"),
                    json.dumps({k: v for k, v in args.items() if k != "note"}, sort_keys=True),
                )
                if previous == signature:
                    counts["consecutive_repeat_proxy"] += 1
                previous = signature
        events.update({k: n for k, n in counts.items() if n})
        affected.update(k for k, n in counts.items() if n)
    return {
        "overall": metrics(rows),
        "groups": {k: metrics(v) for k, v in groups.items()},
        "modalities": {k: metrics(v) for k, v in modes.items()},
        "events": dict(events.most_common()),
        "affected_trials": dict(affected.most_common()),
        "coverage": coverage,
        "gateway": gateway,
        "tokens_by_model": by_model,
        "tokens_by_phase": by_phase,
        "review_induced_regressions": None,
        "limits": "Graded rewards only. Absent telemetry is unknown. Holds include safety checks. Repeats may be intentional. Review causality needs paired replay.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    job = parser.parse_args().job
    if not job.is_dir():
        parser.error("Expected a job directory")
    print(json.dumps(analyze(job), ensure_ascii=False, indent=2))
