import asyncio

import openai
import pytest

from brok_agent import llm as llm_module
from brok_agent.config import Clock, Config
from brok_agent.llm import ContextTooLong, OutOfTime, json_in, parse_arguments, pick_models

from .conftest import MODELS, answer, gateway_error

ASK = [{"role": "user", "content": "xin chào"}]
TOOLS = [{"type": "function", "function": {"name": "run_python", "parameters": {}}}]


def test_models_are_matched_by_role_and_survive_a_rename():
    assert pick_models(MODELS)["pro"].endswith("v-pro")
    assert pick_models(["ten-moi"]) == {"swift": "ten-moi", "pro": "ten-moi", "flash": "ten-moi"}


async def test_a_429_is_retried(make_llm):
    llm, client = make_llm(gateway_error(openai.RateLimitError, 429), answer("xong"))
    assert (await llm.call(ASK, role="swift")).content == "xong"
    assert len(client.requests) == 2


@pytest.mark.parametrize("kind, status", [(openai.InternalServerError, 503), (openai.RateLimitError, 429), (openai.APIConnectionError, 0)])
async def test_lasting_gateway_errors_keep_their_class(make_llm, kind, status):
    llm, _ = make_llm(*[gateway_error(kind, status) for _ in range(20)], config=Config(rerun=True))
    with pytest.raises(kind) as caught:
        await llm.call(ASK, role="swift")
    assert type(caught.value) is kind       # the kit compares exact class names


async def test_a_model_out_of_its_daily_quota_stops_the_task_early(make_llm):
    refused = [gateway_error(openai.RateLimitError, 429) for _ in range(3)]
    llm, client = make_llm(*refused, answer("ok"), refused[0], answer("ok"), answer("xong"), config=Config(pro_fallback="", refused_for=0))
    with pytest.raises(openai.RateLimitError):
        await llm.call(ASK, role="pro")
    assert [r["model"].endswith("v-pro") for r in client.requests] == [True, True, True, False]
    with pytest.raises(openai.RateLimitError):      # the next task knows after one refusal
        await llm.call(ASK, role="pro")
    assert len(client.requests) == 6
    assert (await llm.call(ASK, role="pro")).content == "xong"       # open again
    assert not llm_module.PACE.shut


async def test_flash_takes_over_once_pro_has_used_its_day(make_llm):
    refused = [gateway_error(openai.RateLimitError, 429) for _ in range(3)]
    llm, client = make_llm(*refused, answer("ok"), answer("xong"), answer("tiếp"), config=Config(refused_for=0))
    assert (await llm.call(ASK, role="pro", effort="medium")).content == "xong" and (await llm.call(ASK, role="pro")).content == "tiếp"
    assert [r["model"].endswith("v-pro") for r in client.requests] == [True, True, True, False, False, False]
    assert "reasoning_effort" not in client.requests[4] and "v-flash" in client.requests[4]["model"]
    llm_module.PACE.shut.clear()


async def test_errors_are_waited_out_when_nothing_is_run_again(make_llm):
    llm, client = make_llm(*[gateway_error(openai.InternalServerError, 503) for _ in range(12)], answer("xong"))
    assert (await llm.call(ASK, role="flash")).content == "xong" and len(client.requests) == 13
    llm, client = make_llm(*[gateway_error(openai.RateLimitError, 429) for _ in range(12)], answer("xong"))
    assert (await llm.call(ASK, role="flash")).content == "xong"


async def test_never_more_requests_at_once_than_allowed(make_llm):
    llm, _ = make_llm()
    now, most = 0, 0

    async def stream(*_):
        nonlocal now, most
        now, most = now + 1, max(most, now + 1)
        await asyncio.wait({asyncio.get_running_loop().create_future()}, timeout=0.01)
        now -= 1
        found = llm_module.Assembled()
        found.finish_reason = found.content = "stop"
        return found

    llm.stream = stream
    await asyncio.gather(*(llm.call(ASK, role="flash") for _ in range(12)))
    assert most == Config().at_once < 5


def test_models_are_found_in_the_order_of_round_2():
    names = [f"vnptai-hackathon-2026/{n}" for n in ("v-flash", "v-swift", "v-pro")]
    assert llm_module.pick_models(names) == {"swift": names[1], "pro": names[2], "flash": names[0]}


async def test_a_limit_shared_by_all_models_is_waited_out(make_llm):
    llm, client = make_llm(*[gateway_error(openai.RateLimitError, 429) for _ in range(5)], answer("xong"))
    assert (await llm.call(ASK, role="pro")).content == "xong"
    assert not llm_module.PACE.shut


async def test_a_second_timeout_moves_to_another_model(make_llm):
    llm, client = make_llm(gateway_error(openai.APITimeoutError), gateway_error(openai.APITimeoutError), answer("xong"))
    await llm.call(ASK, role="pro", effort="medium")
    assert [r["model"][-5:] for r in client.requests] == ["v-pro", "v-pro", "swift"]
    assert "reasoning_effort" not in client.requests[2]


async def test_too_long_is_told_apart_from_other_bad_requests(make_llm):
    llm, _ = make_llm(gateway_error(openai.BadRequestError, 400, "maximum context length is 65536 tokens"))
    with pytest.raises(ContextTooLong):
        await llm.call(ASK, role="swift")


async def test_reasoning_that_uses_all_the_room_is_asked_again_without_it(make_llm):
    llm, client = make_llm(answer("", finish="length"), answer("xong"))
    seen = []
    assert (await llm.call(ASK, role="pro", effort="medium", on_reply=seen.append)).content == "xong"
    assert "reasoning_effort" not in client.requests[1]
    assert len(seen) == 2       # discarded answers are recorded too


async def test_no_call_starts_when_time_is_up(make_llm):
    llm, client = make_llm(answer("xong"))
    llm.clock = Clock(Config(hard_deadline=5))
    with pytest.raises(OutOfTime):
        await llm.call(ASK, role="swift")
    assert not client.requests


async def test_reasoning_switches_per_model(make_llm):
    llm, client = make_llm(answer("a"), answer("b"), answer("c"))
    await llm.call(ASK, role="pro", effort="low")
    await llm.call(ASK, role="swift", effort="low")
    await llm.call(ASK, role="swift")
    assert client.requests[0]["reasoning_effort"] == "low"
    assert client.requests[1]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}}
    assert "extra_body" not in client.requests[2]


async def test_a_tool_call_written_as_text_is_understood(make_llm):
    llm, _ = make_llm(answer('<tool_call>{"name": "run_python", "arguments": {"code": "print(1)"}}</tool_call>'))
    reply = await llm.call(ASK, role="swift", tools=TOOLS)
    assert reply.tool_calls[0].arguments == {"code": "print(1)"}


async def test_broken_arguments_do_not_stay_in_the_history(make_llm):
    llm, _ = make_llm(answer("", ("run_python", '{"code": "print(')))
    reply = await llm.call(ASK, role="swift", tools=TOOLS)
    assert reply.tool_calls[0].error
    assert reply.raw_calls[0]["function"]["arguments"] == "{}"


def test_json_helpers():
    assert parse_arguments('{"a": [1, 2,],}') == ({"a": [1, 2]}, None)
    assert json_in('Kết quả {sai} rồi\n```json\n{"pass": true}\n```') == {"pass": True}
    assert json_in("không có gì") is None


async def test_a_silent_gateway_is_given_up_early(make_llm):
    llm, client = make_llm(answer("xong"), config=Config(first_word_timeout=0.2, hedge_after=0.1))
    llm.flowing = True
    create, asked = client.chat.completions.create, []

    async def slow_pro(**request):
        asked.append(request["model"][-5:])
        if "pro" in request["model"]:
            await asyncio.Event().wait()
        return await create(**request)

    client.chat.completions.create = slow_pro
    assert (await llm.call(ASK, role="pro")).content == "xong"
    assert asked == ["v-pro", "v-pro", "swift"]


async def test_a_question_that_hangs_is_asked_twice_and_the_first_answer_wins(make_llm):
    llm, client = make_llm(answer("xong"), config=Config(hedge_after=0.1))
    create, asked = client.chat.completions.create, []

    async def slow_once(**request):
        asked.append(request["model"][-5:])
        if len(asked) == 1:
            await asyncio.Event().wait()
        return await create(**request)

    client.chat.completions.create = slow_once
    assert (await llm.call(ASK, role="pro")).content == "xong"
    assert asked == ["v-pro", "v-pro"]


async def test_an_answer_cut_in_the_middle_is_asked_again(make_llm):
    llm, client = make_llm(answer("nửa", finish=None), answer("xong"))
    assert (await llm.call(ASK, role="swift")).content == "xong"


async def test_thinking_that_takes_too_long_is_asked_again_with_less(make_llm):
    llm, client = make_llm(answer("xong"), config=Config(first_word_timeout=0.05, call_timeout=0.05))
    create, asked = client.chat.completions.create, []

    async def slow_thinker(**request):
        asked.append(request.get("reasoning_effort"))
        if len(asked) == 1:
            await asyncio.Event().wait()
        return await create(**request)

    client.chat.completions.create = slow_thinker
    assert (await llm.call(ASK, role="pro", effort="medium")).content == "xong"
    assert asked == ["medium", "low"]


async def test_a_refusal_closes_one_model_and_can_be_told_at_once(make_llm):
    llm, _ = make_llm(gateway_error(openai.RateLimitError, 429))
    with pytest.raises(llm_module.Busy):
        await llm.call(ASK, role="pro", tell_busy=True)
    assert llm.closed_for("pro") > 0 and llm.closed_for("flash") == 0


async def test_answers_that_only_arrive_when_complete_are_waited_for(make_llm):
    llm, client = make_llm(answer("xong"), answer("nữa"), config=Config(first_word_timeout=0.1, stall_timeout=0.1, hedge_after=0.05, call_timeout=5))
    create, asked = client.chat.completions.create, []

    async def late(**request):
        asked.append((request["model"][-5:], request.get("reasoning_effort")))
        try:
            await asyncio.wait_for(asyncio.Event().wait(), 0.3)
        except TimeoutError:
            pass
        return await create(**request)

    client.chat.completions.create = late
    assert (await llm.call(ASK, role="pro", effort="medium")).content == "xong"
    assert (await llm.call(ASK, role="pro", effort="medium")).content == "nữa"
    assert asked == [("v-pro", "medium")] * 4       # the first question and its twin, then one patient question each
    assert llm.flowing is False
