import json
import logging

import openai
import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

from brok_agent.agent import Run
from brok_agent.config import Clock, Config
from brok_agent.container import brok
from brok_agent.conversation import Conversation
from brok_agent.planner import Look, Plan
from brok_agent.tools.base import HELPER, HELPER_SOURCE, HOME, Container
from brok_agent.trajectory import Trajectory

from .conftest import KEY, answer, gateway_error

STATEMENT = "Cộng hai số trong /app/files/so.txt rồi ghi `/app/output/answer.json` dạng {\"tong\": 0}."
PLAN = answer('{"requirements": ["ghi tổng"], "steps": ["đọc", "cộng"]}')
WRITE = ("write_output", {"path": "/app/output/answer.json", "content": '{"tong": 5}'})
PASS = answer('{"pass": true, "issues": []}')


@pytest.fixture
def make_run(environment, make_llm, tmp_path):
    async def make(*script, config=None):
        (environment.root / "app/files/so.txt").write_text("2\n3\n")
        box = Container(environment, tmp_path / "logs")
        await box.exec(f"mkdir -p {HOME}/work {HOME}/out {HOME}/img")
        await environment.upload_file(HELPER_SOURCE, HELPER)
        config = config or Config()
        llm, client = make_llm(*script, config=config)
        log = Trajectory(tmp_path / "logs", session_id="s", version="0", model="m", secrets=[KEY])
        log.note("user", STATEMENT)
        return Run(STATEMENT, box, llm, config, Clock(config), log, logging.getLogger("test")), client
    return make


def saved(run) -> dict:
    return json.loads(run.log.path.read_text())


async def test_a_whole_run(make_run, environment):
    run, client = await make_run(PLAN, answer("", ("run_command", {"command": "cat /app/files/so.txt"})), answer("2 + 3 = 5", WRITE),
                                 answer("", ("finish", {"summary": "đã ghi tổng 5"})), PASS)
    await run.go()
    assert run.ended == "xong"
    assert json.loads((environment.root / "app/output/answer.json").read_text()) == {"tong": 5}
    data = saved(run)
    HarborTrajectory.model_validate(data)
    replies = [s for s in data["steps"] if s["source"] == "agent"]
    assert len(replies) == len(client.requests) == 5
    assert all(s["extra"]["response_id"] for s in replies)
    assert "2\n3" in replies[1]["observation"]["results"][0]["content"]


async def test_the_trajectory_is_on_disk_after_every_call(make_run):
    run, client = await make_run(PLAN, answer("", ("run_command", {"command": "ls"})), answer("", WRITE), answer("", ("finish", {"summary": "xong"})), PASS)
    counts, create = [], client.chat.completions.create

    async def watched(**request):
        counts.append(sum(s["source"] == "agent" for s in saved(run)["steps"]))
        return await create(**request)

    client.chat.completions.create = watched
    await run.go()
    assert counts == [0, 1, 2, 3, 4]


async def test_a_missing_output_is_sent_back(make_run):
    run, client = await make_run(PLAN, answer("", ("finish", {"summary": "xong"})), answer("", WRITE), answer("", ("finish", {"summary": "xong"})))
    await run.go()
    assert run.ended == "xong"
    assert "answer.json" in client.requests[2]["messages"][-1]["content"]


async def test_a_failed_review_is_sent_back_once(make_run):
    run, _ = await make_run(PLAN, answer("", WRITE), answer("", ("finish", {"summary": "xong"})), answer('{"pass": false, "issues": ["tổng sai"]}'),
                            answer("đã xem lại", ("finish", {"summary": "xong"})))
    await run.go()
    assert run.corrections == 1 and run.ended == "xong"


async def test_gateway_failure_surfaces_and_leaves_a_trajectory(make_run):
    run, _ = await make_run(PLAN, *[gateway_error(openai.InternalServerError, 503) for _ in range(20)])
    with pytest.raises(openai.InternalServerError):
        await run.go()
    assert len(saved(run)["steps"]) == 2


async def test_out_of_time_ends_quietly(make_run):
    run, client = await make_run(config=Config(hard_deadline=5))
    await run.go()
    assert run.ended == "hết giờ" and not client.requests


async def test_the_key_never_reaches_the_log(make_run):
    run, _ = await make_run(PLAN, answer(f"khóa là {KEY}", ("run_command", {"command": f"echo {KEY}"})), config=Config(max_steps=1))
    await run.go()
    assert KEY not in run.log.path.read_text()


def test_helper_source_is_plain_python():
    assert callable(brok.main)


async def test_a_screen_task_does_not_end_before_anything_was_pressed(make_run):
    run, client = await make_run(answer("", ("finish", {"summary": "xong"})), answer("", ("finish", {"summary": "xong"})), PASS)
    run.state.kind, run.outputs, run.tools = "screen", [], []
    run.seen, run.plan = Look(""), Plan()
    run.talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=6, keep_images=2)
    assert not await run.step()
    assert "commits" in run.talk.messages()[-1]["content"]
    assert await run.step()


async def test_the_late_warning_asks_for_pending_actions_first(make_run):
    run, _ = await make_run(config=Config(soft_deadline=0))
    run.state.kind = "web"
    run.talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=6, keep_images=2)
    run.warn_when_late()
    assert "CHƯA thực hiện trên phần mềm" in run.talk.messages()[-1]["content"] and run.state.gate_shown
