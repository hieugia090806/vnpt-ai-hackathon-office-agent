"""The only module that talks to the gateway: model choice, reasoning switches, retries and reply parsing."""
from __future__ import annotations

import asyncio
import contextlib
import math
from collections import Counter
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import json
import random
import re
import time
from dataclasses import dataclass, field

import httpx
import openai
from openai import AsyncOpenAI

from .conversation import size
from .config import Clock, Config

RETRYABLE = (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError)     # includes timeouts
CONTEXT_HINTS = ("context", "maximum", "too long", "length", "ngữ cảnh")


class Pace:
    """The gateway allows about 20 requests and about 200,000 tokens per calendar minute for one key (measured on 24 and
    25/12/2026), shared by all tasks running in parallel. With long prompts the tokens run out first. After a 429 every task waits for the next minute instead of retrying blindly."""

    def __init__(self):
        self.closed_until = 0.0
        self.minute = -1
        self.requests = self.tokens = 0

    def reserve(self, cost, config):
        """Synchronous check + debit is atomic across tasks on this event loop."""
        now = time.time()
        minute = int(now // 60)
        if minute != self.minute:
            self.minute, self.requests, self.tokens = minute, 0, 0
        if delay := self.wait():
            return delay
        if cost > config.tpm:
            raise ContextTooLong("Prompt exceeds local token budget")
        if self.requests and (self.requests >= config.rpm or self.tokens + cost > config.tpm):
            return (minute + 1) * 60 - now + .3
        self.requests += 1
        self.tokens += cost
        return 0

    def settle(self, minute, reserved, actual):
        if self.minute == minute and actual:
            self.tokens += actual - reserved

    def hit(self, retry_after=None) -> None:
        now = time.time()
        delay = retry_seconds(retry_after)
        self.closed_until = max(self.closed_until, now + (delay if delay is not None else 60 - now % 60) + random.uniform(.3, 2))

    def wait(self) -> float:
        return max(0.0, self.closed_until - time.time())


def retry_seconds(value):
    if value is None:
        return None
    try:
        delay = float(value)
    except (TypeError, ValueError):
        try:
            delay = parsedate_to_datetime(str(value)).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0, delay) if math.isfinite(delay) else None


PACE = Pace()       # one per process on purpose: the quota belongs to the key, not to a task


class ContextTooLong(Exception):
    """The gateway refused the request because the conversation is too big."""


class OutOfTime(Exception):
    """Not enough time left for another call; the run should end with the state it has."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    error: str | None = None


@dataclass
class Reply:
    id: str
    model: str
    content: str
    reasoning: str
    tool_calls: list[ToolCall]
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int
    effort: str
    seconds: float
    raw_calls: list[dict] = field(default_factory=list)
    waited: float = 0.0
    discarded: bool = False

    def as_message(self) -> dict:
        message = {"role": "assistant", "content": self.content or None}
        if self.raw_calls:
            message["tool_calls"] = self.raw_calls
        elif not self.content:
            message["content"] = "(trống)"
        return message


def pick_models(names: list[str]) -> dict[str, str]:
    """Role to full model name. Falls back to the first name so that a renamed model does not break the run."""
    return {role: next((n for n in names if role in n.lower()), names[0]) for role in ("swift", "pro", "flash")}


def parse_arguments(raw: str) -> tuple[dict, str | None]:
    for text in (raw, re.sub(r",\s*([}\]])", r"\1", raw or "")):
        try:
            value = json.loads(text or "{}", strict=False)
        except ValueError as e:
            error = str(e)
            continue
        return (value, None) if isinstance(value, dict) else ({}, "arguments phải là một object JSON")
    return {}, f"arguments không phải JSON hợp lệ: {error}"


def calls_in_text(content: str, known: set[str]) -> list[dict]:
    """Models sometimes write a tool call as text instead of using tool_calls."""
    found = []
    for block in re.findall(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", content, re.S) or re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.S):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        name = data.get("name") if isinstance(data, dict) else None
        arguments = data.get("arguments", data.get("parameters")) if name in known else None
        if isinstance(arguments, dict):
            found.append({"id": f"text_{len(found)}_{int(time.time() * 1000)}", "type": "function",
                          "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}})
    return found


def json_in(text: str) -> dict | None:
    """The first JSON object in a reply, with or without a code fence."""
    decoder = json.JSONDecoder(strict=False)
    for match in re.finditer(r"\{", text or ""):
        try:
            value, _ = decoder.raw_decode(text, match.start())
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


class Assembled:
    """The pieces of a streamed answer put together."""

    def __init__(self):
        self.id = self.model = self.content = self.reasoning = self.finish_reason = ""
        self.calls: dict[int, dict] = {}
        self.usage = None
        self.waited = 0.0       # seconds until the first piece

    def add(self, chunk) -> None:
        self.id = self.id or chunk.id or ""
        self.model = self.model or chunk.model or ""
        self.usage = getattr(chunk, "usage", None) or self.usage
        for choice in chunk.choices[:1]:
            delta = choice.delta
            self.finish_reason = choice.finish_reason or self.finish_reason
            self.content += getattr(delta, "content", None) or ""
            self.reasoning += getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None) or ""
            for piece in getattr(delta, "tool_calls", None) or []:
                call = self.calls.setdefault(piece.index, {"id": "", "name": "", "arguments": ""})
                call["id"] = call["id"] or piece.id or ""
                if not piece.function:
                    continue
                call["name"] = call["name"] or piece.function.name or ""
                call["arguments"] += piece.function.arguments or ""


class LLM:
    def __init__(self, *, base_url: str, api_key: str, models: list[str], config: Config, clock: Clock, logger, client=None):
        self.config, self.clock, self.logger = config, clock, logger
        self.stats = Counter()
        if client is None:
            parsed = urlsplit(base_url)
            if (parsed.scheme, parsed.netloc, parsed.path.rstrip("/")) != ("https", "api.genai.vnpt.vn", "/llm/v1") or parsed.query or parsed.fragment:
                raise ValueError("Expected the VNPT competition gateway")
            if not models or any(not re.fullmatch("vnptai-hackathon-2026/v-(swift|flash|pro)", name) for name in models):
                raise ValueError("Expected VNPT competition model IDs")
        self.models = pick_models(models)
        for role, model in self.models.items():
            if client is None and not model.endswith("v-" + role):
                raise ValueError("Set VNPTAI_MODELS to all three approved model IDs")
        # Retries are handled here so that they can see the clock and change model.
        self.client = client or AsyncOpenAI(base_url=base_url, api_key=api_key, max_retries=0)

    async def close(self) -> None:
        await self.client.close()

    def request(self, role: str, effort: str, max_tokens: int | None) -> dict:
        thinking = effort != "off"
        name = self.models[role]
        body = {"model": name, "stream": True, "stream_options": {"include_usage": True},
                "temperature": self.config.temperature_reasoning if thinking else self.config.temperature,
                "top_p": 0.95 if thinking else 0.8,
                "max_tokens": max_tokens or (self.config.max_tokens_reasoning if thinking else self.config.max_tokens)}
        if thinking and "pro" in name.lower():
            body["reasoning_effort"] = effort
        elif thinking:
            body["extra_body"] = {"chat_template_kwargs": {"enable_thinking": True}}
        return body

    async def call(self, messages: list[dict], *, role: str, effort: str = "off", tools: list[dict] | None = None,
                   tool_choice: str | None = None, max_tokens: int | None = None, on_reply=None, think_only: bool = False) -> Reply:
        """One answer from a model. `on_reply` sees every answer received, including a discarded one, so that the
        trajectory holds each response id. Gateway errors that outlast the retries surface under their own class. think_only: an
        answer whose reasoning used up all the room is returned empty instead of being asked for without reasoning."""
        failures, limited, grown = 0, 0, False
        pictures = any(isinstance(m.get("content"), list) for m in messages[-2:])     # reading pictures takes longer to start
        while True:
            if self.clock.left() < 8:
                raise OutOfTime
            body = self.request(role, effort, max_tokens)
            if tools:
                body["tools"] = tools
                if tool_choice:
                    body["tool_choice"] = tool_choice
            weight = self.config.pro_weight if "pro" in body["model"] else 1
            cost = math.ceil((size(messages) + len(json.dumps(tools or [], ensure_ascii=False)) // 3
                              + min(1000, body["max_tokens"])) * weight)
            while (pause := PACE.reserve(cost, self.config)) > 0:
                if pause > self.clock.left() - 20:
                    raise OutOfTime
                self.stats["wait_ms"] += round(pause * 1000)
                await asyncio.sleep(pause)
                if self.clock.left() < 8:
                    raise OutOfTime
            started = time.monotonic()
            try:
                response = await self.answer(messages, body, self.config.stall_timeout if failures or pictures else self.config.first_word_timeout,
                                             cost, weight, on_reply, effort, tools)
            except openai.RateLimitError as e:
                limited += 1
                PACE.hit(e.response.headers.get("retry-after"))
                self.logger.warning("gateway: hết lượt gọi trong phút này, lần %d", limited)
                if limited >= 8 or self.clock.left() < PACE.wait() + 30:
                    raise
                continue
            except RETRYABLE as e:
                failures += getattr(e, "asked", 1)
                wait = 0.0 if isinstance(e, openai.APITimeoutError) else self.wait_before_retry(e, failures)
                self.logger.warning("gateway: %s, lần %d", type(e).__name__, failures)
                if failures >= 8 or self.clock.left() < wait + 30:
                    raise
                if failures >= 4:
                    wait = max(wait, 8.0)
                    self.stats["cooldowns"] += 1
                if wait + 10 > self.clock.left():
                    raise
                await asyncio.sleep(wait)
                if not think_only and isinstance(e, openai.APITimeoutError) and time.monotonic() - started > 0.6 * self.config.call_timeout:
                    effort = "off" if effort in ("off", "low") else "low"      # it was thinking, not stuck: the same again would take as long
                if failures >= 2 and not think_only:      # one stall is usually chance, so the same model gets a second try
                    role = {"pro": "swift", "swift": "pro", "flash": "swift"}[role]
                    effort = "off" if isinstance(e, openai.APITimeoutError) else effort
                continue
            except openai.BadRequestError as e:
                text = str(e).lower()
                if any(hint in text for hint in CONTEXT_HINTS) and "virtual key" not in text:
                    raise ContextTooLong(str(e)) from e
                if think_only:
                    raise
                if effort != "off" or tool_choice:      # an unsupported switch: ask again in the plainest form
                    effort, tool_choice = "off", None
                    continue
                raise
            reply = self.parse(response, effort, time.monotonic() - started, tools)
            if on_reply:
                on_reply(reply)
            if reply.finish_reason == "length" and not reply.tool_calls and not reply.content.strip() and not grown and not think_only:
                # Reasoning used up all the room: leave it out and allow a longer answer.
                grown, effort, max_tokens = True, "off", 10_000
                continue
            return reply

    async def answer(self, messages: list[dict], body: dict, first_word: float, cost, weight, on_reply, effort, tools) -> Assembled:
        """One answer. Most begin within 9 seconds and a few hang for half a minute, so after a while of silence the same question
        is asked a second time and whichever begins first is kept."""
        attempts: list[asyncio.Task] = []
        answers: list[Assembled] = []

        selected = None
        started = time.monotonic()

        async def dispatch(answer, minute):
            self.stats["issued"] += 1
            self.stats["issued_" + body["model"].split("/")[-1]] += 1
            try:
                return await self.collect(messages, body, first_word, answer)
            except (asyncio.CancelledError, Exception) as exc:
                self.stats[type(exc).__name__] += 1
                raise
            finally:
                if answer.usage:
                    used = (answer.usage.prompt_tokens or 0) + (answer.usage.completion_tokens or 0)
                    PACE.settle(minute, cost, math.ceil(used * weight))
                else:
                    self.stats["unknown_usage"] += 1

        def ask() -> None:
            answers.append(Assembled())
            attempts.append(asyncio.create_task(dispatch(answers[-1], PACE.minute)))

        async def begun() -> asyncio.Task | None:
            """The attempt that answers first; None when all failed."""
            while True:
                for task, answer in zip(attempts, answers):
                    if answer.waited or task.done() and not task.cancelled() and task.exception() is None:
                        return task
                if all(task.done() for task in attempts):
                    return None
                await asyncio.sleep(0.05)

        try:
            ask()
            try:
                if not self.config.hedge_after or cost > self.config.hedge_max_tokens:
                    winner = await begun()
                else:
                    winner = await asyncio.wait_for(begun(), self.config.hedge_after)
            except TimeoutError:
                if (not attempts[0].done() and not answers[0].waited and self.clock.left() >= 25
                        and not PACE.reserve(cost, self.config)):
                    self.stats["hedges"] += 1
                    ask()
                winner = await begun()
            try:
                chosen = winner or attempts[0]
                for task in attempts:
                    if task is not chosen:
                        task.cancel()
                selected = await chosen
                return selected
            except openai.APITimeoutError as e:
                e.asked = 1 if winner else len(attempts)
                raise
        finally:
            for task in attempts:
                task.cancel()
            await asyncio.wait(attempts, timeout=2)
            for task, answer in zip(attempts, answers):
                if task.done() and not task.cancelled():
                    error = task.exception()
                    if isinstance(error, openai.RateLimitError) and selected:
                        PACE.hit(error.response.headers.get("retry-after"))
                if answer is not selected and answer.id and on_reply:
                    partial = self.parse(answer, effort, time.monotonic()-started, tools)
                    partial.discarded = True
                    on_reply(partial)

    async def collect(self, messages: list[dict], body: dict, first_word: float, answer: Assembled) -> Assembled:
        """Read a streamed answer. Streaming shows early that a request is stuck in the gateway's queue, which happens
        now and then and would otherwise cost the whole call timeout."""
        silent = httpx.Request("POST", "http://gateway")
        room = min(self.config.call_timeout, self.clock.left() - 3)
        if room <= 0:
            raise OutOfTime
        stream = None
        try:
            loop = asyncio.get_running_loop()
            begin = loop.time()
            end = begin + room
            async with asyncio.timeout(min(room, first_word)) as limit:
                stream = await self.client.chat.completions.create(messages=messages, timeout=room, **body)
                async for chunk in stream:
                    limit.reschedule(min(end, loop.time() + self.config.stall_timeout))
                    answer.waited = answer.waited or max(0.01, loop.time() - begin)
                    answer.add(chunk)
        except TimeoutError as e:
            raise openai.APITimeoutError(silent) from e
        except httpx.HTTPError as e:        # the connection broke in the middle of an answer
            raise openai.APIConnectionError(request=silent) from e
        finally:
            close = getattr(stream, "close", None) or getattr(stream, "aclose", None)
            if close:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(close(), timeout=1)
        if not answer.finish_reason:
            raise openai.APIConnectionError(message="câu trả lời bị ngắt giữa chừng", request=silent)
        return answer

    def wait_before_retry(self, error: Exception, failures: int) -> float:
        header = getattr(getattr(error, "response", None), "headers", {}).get("retry-after")
        delay = retry_seconds(header)
        return delay if delay is not None else min(20.0, 2.0 ** failures) * random.uniform(0.8, 1.2)

    def parse(self, response: Assembled, effort: str, seconds: float, tools: list[dict] | None) -> Reply:
        content, reasoning = response.content, response.reasoning
        if "</think>" in content:
            thought, _, content = content.rpartition("</think>")
            reasoning = reasoning or thought.replace("<think>", "").strip()
        raw = [{"id": c["id"] or f"call_{n}_{int(time.time() * 1000)}", "type": "function",
                "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for n, c in sorted(response.calls.items())]
        if not raw and tools and content:
            raw = calls_in_text(content, {t["function"]["name"] for t in tools})
        calls = []
        for item in raw:
            arguments, error = parse_arguments(item["function"]["arguments"])
            if error:       # history must hold valid JSON or later requests may be refused
                item["function"]["arguments"] = "{}"
            calls.append(ToolCall(item["id"], item["function"]["name"], arguments, error))
        usage = response.usage
        return Reply(id=response.id, model=response.model, content=content.strip(), reasoning=reasoning, tool_calls=calls,
                     finish_reason=response.finish_reason, prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                     completion_tokens=getattr(usage, "completion_tokens", 0) or 0, effort=effort, seconds=seconds, raw_calls=raw, waited=response.waited)
