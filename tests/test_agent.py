import json
import logging
from pathlib import Path
from types import SimpleNamespace

import openai
import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

from brok_agent import checker, planner
from brok_agent.agent import BrokAgent, Run, moved_between_periods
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
    run, _ = await make_run(PLAN, *[gateway_error(openai.InternalServerError, 503) for _ in range(20)], config=Config(rerun=True))
    with pytest.raises(openai.InternalServerError):
        await run.go()
    assert len(saved(run)["steps"]) == 2


async def test_a_gateway_failure_keeps_what_was_done_when_nothing_is_run_again(make_run):
    run, _ = await make_run(PLAN, answer("", WRITE), gateway_error(openai.AuthenticationError, 401))
    await run.go()
    assert run.ended == "lỗi gateway AuthenticationError" and saved(run)["steps"]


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
    run, _ = await make_run(config=Config(act_deadline=0))
    run.state.kind = "web"
    run.talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=6, keep_images=2)
    run.warn_when_late()
    assert "CHƯA thực hiện trên phần mềm" in run.talk.messages()[-1]["content"] and run.state.gate_shown


async def test_setup_brings_openpyxl_along(tmp_path):
    """The container may have no network at all, as on the first Codespaces run."""
    uploaded, commands = [], []

    class Offline:
        async def upload_file(self, source, target):
            assert Path(source).is_file()
            uploaded.append(target)

        async def exec(self, command, timeout_sec=None, **_):
            commands.append(command)
            return SimpleNamespace(return_code=1 if "pandas" in command else 0, stdout="", stderr="")

    await BrokAgent(tmp_path, model_name="openai/v-swift").setup(Offline())
    wheels = [t for t in uploaded if t.endswith(".whl")]
    assert any("openpyxl" in w for w in wheels) and any("et_xmlfile" in w for w in wheels)
    install = next(c for c in commands if "--no-index" in c)
    assert all(w in install for w in wheels)


async def test_a_rebuilt_workbook_is_sent_back(make_run, environment):
    """A new file made from a CSV export loses the sheet name and the formats, and scored 0."""
    openpyxl = pytest.importorskip("openpyxl")
    for path, title in (("app/files/data.xlsx", "Sheet1"), ("app/output/data.xlsx", "output")):
        book = openpyxl.Workbook()
        book.active.title = title
        book.active["A1"] = 1
        if "files" in path:
            book.save(environment.root / path)
    run, _ = await make_run()
    await run.box.helper("look", {"instruction": STATEMENT})
    book.save(environment.root / "app/output/data.xlsx")
    found = await checker.check_files(run.box, ["/app/output/data.xlsx"])
    assert any("sheet" in p for p in found.problems)


async def test_a_reply_that_was_cut_off_is_not_run_or_kept(make_run):
    loop = answer("`c1`, `c2`, " * 50, ("run_command", {"command": "echo loop"}), finish="length")
    run, client = await make_run(PLAN, loop, answer("", WRITE), answer("", ("finish", {"summary": "xong"})), PASS)
    await run.go()
    assert run.ended == "xong"
    after = client.requests[2]
    assert "`c1`" not in str(after["messages"]) and "bị cắt" in after["messages"][-1]["content"]
    assert "pro" in after["model"]
    assert "`c1`" in run.log.path.read_text()


async def test_a_long_file_task_gets_a_careful_look(make_run):
    look = [answer("", ("run_command", {"command": f"echo {n}"})) for n in range(4)]
    run, client = await make_run(PLAN, *look, config=Config(max_steps=4, rethink_after=2, model_files="swift", reasoning_files="off"))
    await run.go()
    models = [r["model"] for r in client.requests[1:]]
    assert ["pro" in m for m in models] == [False, False, True, False]


def test_an_objection_needs_a_real_quote():
    given = checker.words("Điều 2: chỉ dùng các gói gắn liền theo chuỗi goi_cha từ một bản TOAN_PHAN hợp lệ.")
    assert checker.supported({"issue": "sai", "quote": "chỉ dùng các gói gắn liền theo chuỗi goi_cha"}, given)
    assert not checker.supported({"issue": "sai", "quote": "phải áp dụng mọi gói theo thứ tự thời gian"}, given)
    assert not checker.supported({"issue": "sai"}, given)


async def test_the_same_call_again_is_not_fed_back(make_run):
    look = answer("", ("run_command", {"command": "cat /app/files/so.txt"}))
    run, client = await make_run(PLAN, look, look, look, answer("", WRITE), answer("", ("finish", {"summary": "xong"})), PASS)
    await run.go()
    seen = [r["content"] for s in saved(run)["steps"] for r in (s.get("observation") or {}).get("results", [])]
    assert "2\n3" in seen[0] and "GIỐNG HỆT" not in seen[0]
    assert all("GIỐNG HỆT" in text and "2\n3" not in text for text in seen[1:3])
    assert run.ended == "xong"


async def test_the_same_screen_call_four_times_is_named_a_loop_and_leaves_the_history(make_run):
    run, _ = await make_run()
    run.talk = Conversation("s", {"role": "user", "content": "đề"}, keep_turns=6, keep_images=2)
    arguments = {"note": "", "actions": [{"type": "screenshot"}]}
    found = []
    for n in range(4):
        text = json.dumps({**arguments, "note": f"lần {n}"})
        run.talk.add_reply({"role": "assistant", "content": "", "tool_calls": [{"id": str(n), "type": "function", "function": {"name": "gui", "arguments": text}}]})
        found.append(run.going_round(SimpleNamespace(id=str(n), arguments=json.loads(text))))
    assert found == [False, False, False, True] and run.state.decide_next
    assert sum(1 for m in run.talk.messages() if m.get("tool_calls")) == 1
    scroll = SimpleNamespace(id="s", arguments={"actions": [{"type": "scroll", "dy": 5}]})
    assert not any(run.going_round(scroll) for _ in range(6))       # reading on, not a loop


async def test_a_review_that_quotes_the_plan_or_never_ends_is_no_objection(make_run):
    said = {"pass": False, "issues": [{"issue": "phải là 9", "quote": "tổng cuối cùng phải bằng chín"}]}
    run, client = await make_run(answer(json.dumps(said, ensure_ascii=False)), answer(""))
    plan = Plan(requirements=["tổng cuối cùng phải bằng chín"])
    for _ in range(2):
        assert await checker.check_meaning(run.llm, STATEMENT, Look(""), plan, run.state, "{}", "xong", [], [], None) == []


async def test_step_after_step_of_enlarging_pictures_is_named(make_run):
    run, _ = await make_run()
    look = SimpleNamespace(name="view_image", arguments={"paths": ["a.png"]})
    assert [n for n in range(1, 13) if run.staring(look)] == [6, 9, 12]
    run.staring(look), run.staring(look)
    assert "KHÔNG chạy" in (await run.use(look)).text
    assert not run.staring(SimpleNamespace(name="write_output", arguments={})) and not run.state.stares


async def test_while_pro_waits_another_model_only_looks(make_run, environment, monkeypatch):
    look = answer("", ("run_command", {"command": "cat /app/files/so.txt"}))
    run, client = await make_run(PLAN, look, answer("", WRITE), answer("2 + 3 = 5", WRITE), answer("", ("finish", {"summary": "đã ghi"})), PASS,
                                config=Config(model_files="pro", reasoning_files="off"))
    left = iter([40, 30, 0, 0, 0, 0])
    monkeypatch.setattr(run.llm, "closed_for", lambda role: next(left))
    await run.go()
    assert run.ended == "xong"
    assert [r["model"][-5:] for r in client.requests] == ["v-pro", "flash", "flash", "v-pro", "v-pro", "v-pro"]     # the write of Flash is thrown away
    assert "Không chạy" in saved(run)["steps"][3]["observation"]["results"][0]["content"]


async def test_a_refusal_in_the_middle_of_a_minute_hands_the_next_look_over(make_run, monkeypatch):
    look, refused = answer("", ("run_command", {"command": "cat /app/files/so.txt"})), gateway_error(openai.RateLimitError, 429)
    run, client = await make_run(PLAN, refused, look, answer("2 + 3 = 5", WRITE), answer("", ("finish", {"summary": "đã ghi"})), PASS,
                                config=Config(model_files="pro", reasoning_files="off"))
    left = iter([0, 40, 0, 0, 0, 0])
    monkeypatch.setattr(run.llm, "closed_for", lambda role: next(left))
    await run.go()
    assert run.ended == "xong"
    assert [r["model"][-5:] for r in client.requests] == ["v-pro", "v-pro", "flash", "v-pro", "v-pro", "v-pro"]


async def test_the_same_result_from_another_script_is_not_repeated(make_run):
    first = "\n".join(f"dòng {n}: giá trị {n * 7}" for n in range(40))
    run, _ = await make_run(PLAN, answer("", ("run_python", {"code": f"print({first!r})"})), answer("", ("run_python", {"code": f"x = 1\nprint({first!r})"})),
                            answer("", WRITE), answer("", ("finish", {"summary": "xong"})), PASS)
    await run.go()
    results = [m["content"] for turn in run.talk.turns for m in turn if m["role"] == "tool"]
    assert sum(first in r for r in results) == 1 and any("GIỐNG HỆT" in r for r in results)


async def test_a_small_result_for_the_third_time_is_named(make_run):
    line = "/admin/tickets/YC-1 | Trạng thái: Mới | khách nhờ đổi sang cỡ khác, gửi ngày 04/11"
    looks = [answer("", ("run_python", {"code": f"x = {n}\nprint({line!r})"})) for n in range(3)]
    run, _ = await make_run(PLAN, *looks, answer("", WRITE), answer("", ("finish", {"summary": "xong"})), PASS)
    run.state.held = [{"method": "POST", "url": "http://a/b"}]
    assert "send_held = true NGAY" in run.waiting()
    run.state.held = []
    await run.go()
    results = [m["content"] for turn in run.talk.turns for m in turn if m["role"] == "tool"][:3]
    assert ["y hệt 3 lần" in r for r in results] == [False, False, True] and all(line in r for r in results)


async def test_the_spare_model_may_only_send_what_was_prepared(make_run):
    from brok_agent.llm import ToolCall
    run, _ = await make_run()
    run.state.kind = "web"
    send = ToolCall("1", "http_request", {"send_held": True})
    assert not run.may_finish_up(send) and not run.may_finish_up(ToolCall("2", "finish", {"summary": ""}))
    run.state.held = [{"url": "/x", "method": "POST"}]
    assert run.may_finish_up(send) and not run.may_finish_up(ToolCall("3", "http_request", {"requests": [{"method": "POST", "url": "/x"}]}))


async def test_a_rule_that_moves_amounts_between_periods_is_checked_both_ways(make_run):
    done = answer("", ("finish", {"summary": "doanh số thuần 5"}))
    run, _ = await make_run(PLAN, answer("", WRITE), done, answer("", ("finish", {"summary": "đã cộng phiếu của tháng trước"})), PASS)
    run.instruction += "\nPhiếu hoàn lập sau ngày khóa sổ trừ vào tháng chứa ngày lập phiếu."
    await run.go()
    asked = [m["content"] for turn in run.talk.turns for m in turn if m["role"] == "user" and "DỒN VÀO" in str(m["content"])]
    assert run.ended == "xong" and len(asked) == 1 and "sau ngày khóa sổ" in asked[0]


def test_a_plan_that_repeats_its_prompt_is_no_rule_about_periods():
    echo = "Điều khoản đổi kỳ (lập sau khóa sổ / trả hàng tháng sau / điều chuyển) có HAI hệ quả: khoản bị đẩy sang kỳ sau"
    assert not moved_between_periods("Xét đơn chờ duyệt.", echo)
    assert moved_between_periods("Phiếu trả lập sau ngày khóa sổ thì tính sang kỳ sau.", echo)
    assert moved_between_periods("Tính doanh số.", "Phiếu trả lập sau ngày 05 tháng sau thì trừ vào kỳ sau")
    assert "Phiếu trả lập sau" in planner.both_ways_first("Phiếu trả lập sau ngày khóa sổ thì tính sang kỳ sau.", Look("web", "")) and not planner.both_ways_first("Xét đơn.", Look("web", ""))
