"""The only module that talks to the gateway: model choice, reasoning switches, retries and reply parsing."""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
from dataclasses import dataclass, field

import httpx
import openai
from openai import AsyncOpenAI

from .config import Clock, Config

RETRYABLE = (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError)     # includes timeouts
CONTEXT_HINTS = ("context", "maximum", "too long", "length", "ngữ cảnh")


class Pace:
    """The gateway allows one key 20 requests a minute over all models and a number of tokens per calendar minute. How many V Pro gets
    changes: on 26/12/2026 more than 120,000, in the night of 28/12 only 40,000 to 60,000 for an hour while the other models still
    answered, later more again. So nothing is counted here: a 429 closes that one model for a while, longer each time, but no longer than
    until the next minute. In round 2 the limit belongs to one task: 30 requests and 300,000 tokens a minute, 5 requests at once."""

    def __init__(self):
        self.closed_until: dict[str, float] = {}
        self.shut: set[str] = set()     # models whose daily quota is used up: a new task then needs one refusal to know, not three

    def hit(self, model: str, times: int = 1) -> None:
        now = time.time()
        self.closed_until[model] = max(self.closed_until.get(model, 0.0), min(now - now % 60 + 60, now + 8 * times) + random.uniform(0.4, 1.0))

    def wait(self, model: str) -> float:
        return max(0.0, self.closed_until.get(model, 0.0) - time.time())


PACE = Pace()       # one per process on purpose: the quota belongs to the key, not to a task


class ContextTooLong(Exception):
    """The gateway refused the request because the conversation is too big."""


class Busy(Exception):
    """The model was refused for the rest of this minute and the caller asked to be told instead of waiting."""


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
                call["name"] = call["name"] or piece.function.name or ""
                call["arguments"] += piece.function.arguments or ""


class LLM:
    def __init__(self, *, base_url: str, api_key: str, models: list[str], config: Config, clock: Clock, logger, client=None):
        self.config, self.clock, self.logger = config, clock, logger
        self.models = pick_models(models)
        # Retries are handled here so that they can see the clock and change model.
        self.slots = asyncio.Semaphore(config.at_once)
        # Whether answers arrive piece by piece. A connection that passes them on only when complete looks just like a stuck one: then
        # silence means nothing, and every long answer would be given up. None until one of the two has been seen.
        self.flowing: bool | None = None
        self.client = client or AsyncOpenAI(base_url=base_url, api_key=api_key, max_retries=0)

    def closed_for(self, role: str) -> float:
        """Seconds until this model takes requests again."""
        return PACE.wait(self.models[role])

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
                   tool_choice: str | None = None, max_tokens: int | None = None, on_reply=None, think_only: bool = False,
                   tell_busy: bool = False) -> Reply:
        """One answer from a model. `on_reply` sees every answer received, including a discarded one, so that the
        trajectory holds each response id. Gateway errors that outlast the retries surface under their own class. think_only: an
        answer whose reasoning used up all the room is returned empty instead of being asked for without reasoning."""
        failures, limited, grown, refused_since = 0, 0, False, 0.0
        pictures = any(isinstance(m.get("content"), list) for m in messages[-2:])     # reading pictures takes longer to start
        while True:
            if self.clock.left() < 8:
                raise OutOfTime
            body = self.request(role, effort, max_tokens)
            if tools:
                body["tools"] = tools
                if tool_choice:
                    body["tool_choice"] = tool_choice
            if (pause := PACE.wait(body["model"])) > 0:
                if pause > self.clock.left() - 12:
                    raise OutOfTime
                await asyncio.sleep(pause)
            started = time.monotonic()
            try:
                patience = self.config.call_timeout if self.flowing is False else self.config.stall_timeout if failures or pictures else self.config.first_word_timeout
                response = await self.answer(messages, body, patience)
            except openai.RateLimitError as e:
                limited += 1
                refused_since = refused_since or time.time()
                PACE.hit(body["model"], limited)
                self.logger.warning("gateway: hết lượt gọi trong phút này, lần %d: %s", limited, str(e)[:300])
                name = body["model"]
                if tell_busy and name not in PACE.shut:
                    raise Busy from e
                if (limited >= 3 and time.time() - refused_since >= self.config.refused_for or name in PACE.shut) and await self.others_answer(name):
                    PACE.shut.add(name)
                    PACE.closed_until.pop(name, None)
                    if (deputy := self.models.get(self.config.pro_fallback)) and name == self.models["pro"] != deputy:
                        self.logger.warning("gateway: %s hết hạn mức ngày, từ đây %s làm thay trong bài này", name, deputy)
                        self.models = {**self.models, "pro": deputy}
                        limited, refused_since = 0, 0.0
                        continue
                    self.logger.error("gateway: %s HẾT HẠN MỨC NGÀY (mô hình khác vẫn trả lời). Dừng bài này để không cháy bài; "
                                      "chờ hạn mức mở lại rồi chạy `track2 batch resume <mã batch>`", name)
                    raise
                if limited >= 8 and self.config.rerun:
                    raise
                if self.clock.left() < PACE.wait(name) + 12:      # the pace of the minute, not a failure: keep what has been done
                    raise OutOfTime from e
                continue
            except RETRYABLE as e:
                if isinstance(e, openai.APITimeoutError) and self.flowing is None and time.monotonic() - started < 0.6 * self.config.call_timeout:
                    self.logger.warning("gateway: chưa thấy câu trả lời nào về từng đoạn, từ đây chờ tới khi trả lời xong")
                    self.flowing = False
                    failures += 1       # the same model again: it may have been working all the time
                    continue
                failures += getattr(e, "asked", 1)
                wait = 0.0 if isinstance(e, openai.APITimeoutError) else self.wait_before_retry(e, failures)
                self.logger.warning("gateway: %s, lần %d", type(e).__name__, failures)
                if failures >= 8 and self.config.rerun or self.clock.left() < wait + 30:
                    raise
                await asyncio.sleep(wait)
                if isinstance(e, openai.APITimeoutError) and time.monotonic() - started > 0.6 * self.config.call_timeout:
                    effort = "off" if effort in ("off", "low") else "low"      # it was thinking, not stuck: the same again would take as long
                if failures >= 2:      # one stall is usually chance, so the same model gets a second try
                    role = {"pro": "swift", "swift": "pro", "flash": "swift"}[role]
                    effort = "off" if isinstance(e, openai.APITimeoutError) else effort
                continue
            except openai.BadRequestError as e:
                text = str(e).lower()
                if any(hint in text for hint in CONTEXT_HINTS) and "virtual key" not in text:
                    raise ContextTooLong(str(e)) from e
                if effort != "off" or tool_choice:      # an unsupported switch: ask again in the plainest form
                    effort, tool_choice = "off", None
                    continue
                raise
            PACE.shut.discard(body["model"])
            reply = self.parse(response, effort, time.monotonic() - started, tools)
            if on_reply:
                on_reply(reply)
            if reply.finish_reason == "length" and not reply.tool_calls and not reply.content.strip() and not grown and not think_only:
                # Reasoning used up all the room: leave it out and allow a longer answer.
                grown, effort, max_tokens = True, "off", 10_000
                continue
            return reply

    async def others_answer(self, refused: str) -> bool:
        """True when another model still answers. A model that is refused at the start of three minutes in a row, and alone, has used
        up its own share of the day; waiting for the next minute does not help."""
        for name in dict.fromkeys(self.models.values()):
            if name == refused:
                continue
            try:
                async with self.slots:
                    await self.client.chat.completions.create(model=name, messages=[{"role": "user", "content": "ok"}], max_tokens=1, timeout=10)
                return True
            except openai.APIError:
                continue
        return False

    async def answer(self, messages: list[dict], body: dict, first_word: float) -> Assembled:
        """One answer. Most begin within 9 seconds and a few hang for half a minute, so after a while of silence the same question
        is asked a second time and whichever begins first is kept."""
        attempts: list[asyncio.Task] = []
        answers: list[Assembled] = []

        def ask() -> None:
            answers.append(Assembled())
            attempts.append(asyncio.create_task(self.collect(messages, body, first_word, answers[-1])))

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
                winner = await asyncio.wait_for(begun(), self.config.hedge_after)
            except TimeoutError:
                if not self.slots.locked() and self.flowing is not False:
                    ask()
                winner = await begun()
            try:
                return await (winner or attempts[0])
            except openai.APITimeoutError as e:
                e.asked = 1 if winner else len(attempts)
                raise
        finally:
            for task in attempts:
                task.cancel()
            await asyncio.wait(attempts, timeout=2)
            for task in attempts:       # read, so that asyncio does not report it as never looked at
                if task.done() and not task.cancelled():
                    task.exception()

    async def collect(self, messages: list[dict], body: dict, first_word: float, answer: Assembled) -> Assembled:
        """Read a streamed answer. Streaming shows early that a request is stuck in the gateway's queue, which happens
        now and then and would otherwise cost the whole call timeout."""
        async with self.slots:
            return await self.stream(messages, body, first_word, answer)

    async def stream(self, messages: list[dict], body: dict, first_word: float, answer: Assembled) -> Assembled:
        silent = httpx.Request("POST", "http://gateway")
        room = max(5.0, min(self.config.call_timeout, self.clock.left() - 3))
        try:
            loop = asyncio.get_running_loop()
            begin = last = loop.time()
            end, moments = begin + room, 0
            async with asyncio.timeout(min(room, first_word)) as limit:
                stream = await self.client.chat.completions.create(messages=messages, timeout=room, **body)
                async for chunk in stream:
                    now = loop.time()
                    limit.reschedule(min(end, now + (room if self.flowing is False else self.config.stall_timeout)))
                    answer.waited = answer.waited or max(0.01, now - begin)
                    answer.add(chunk)
                    moments += now - last > 0.02
                    last = now
        except TimeoutError as e:
            raise openai.APITimeoutError(silent) from e
        except httpx.HTTPError as e:        # the connection broke in the middle of an answer
            raise openai.APIConnectionError(request=silent) from e
        if moments >= 5:
            self.flowing = True
        elif moments <= 2 and last - begin > 3 and getattr(answer.usage, "completion_tokens", 0) >= 100:
            self.flowing = False
        if not answer.finish_reason:
            raise openai.APIConnectionError(message="câu trả lời bị ngắt giữa chừng", request=silent)
        return answer

    def wait_before_retry(self, error: Exception, failures: int) -> float:
        header = getattr(getattr(error, "response", None), "headers", {}).get("retry-after")
        try:
            return min(30.0, float(header))
        except (TypeError, ValueError):
            return min(20.0, 2.0 ** failures) * random.uniform(0.8, 1.2)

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
