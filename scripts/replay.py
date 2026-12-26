"""Scaled-time gateway replay, with fixed synthetic responses and no network."""

import asyncio
import json
import logging
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from brok_agent import llm
from brok_agent.config import Clock, Config
from tests.conftest import MODELS, KEY, FakeClient, answer


async def trial(delay, long, hedging):
    llm.PACE = llm.Pace()
    client = FakeClient([answer("ok"), answer("ok")])
    send = client.chat.completions.create
    calls = []

    async def delayed(**kw):
        calls.append(kw["model"].split("/")[-1])
        if len(calls) == 1:
            await asyncio.sleep(delay)
        return await send(**kw)

    client.chat.completions.create = delayed
    config = Config(hedge_after=0.08 if hedging else 0, first_word_timeout=0.32)
    agent = llm.LLM(
        base_url="http://gateway.test",
        api_key=KEY,
        models=MODELS,
        clock=Clock(config),
        config=config,
        logger=logging.getLogger("replay"),
        client=client,
    )
    start = time.monotonic()
    reply = await agent.call([{"role": "user", "content": "abc" * (15000 if long else 10)}], role="pro")
    assert reply.content == "ok"
    return (round((time.monotonic() - start) * 1000), len(calls), agent.stats["unknown_usage"])


async def main():
    result = {}
    for delay in (0.01, 0.15, 0.7):
        for long in (False, True):
            for enabled in (False, True):
                rows = [await trial(delay, long, enabled) for _ in range(3)]
                result[f"{delay}_{'long' if long else 'short'}_{'guarded' if enabled else 'off'}"] = {
                    "median_ms": statistics.median(x[0] for x in rows),
                    "range_ms": [min(x[0] for x in rows), max(x[0] for x in rows)],
                    "issued": sum(x[1] for x in rows),
                    "unknown_usage": sum(x[2] for x in rows),
                }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
