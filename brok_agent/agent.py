"""BrokAgent: look, plan, execute, check, finish.

    track2 run -p tasks/examples/<task> --agent-import-path brok_agent.agent:BrokAgent
"""
from __future__ import annotations

import asyncio
import functools
import json
import os
import re
from collections import Counter
from pathlib import Path

import openai
from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2

from . import __version__, checker, planner
from .compare import wrong_comparisons
from .config import Clock, Config
from .conversation import Conversation, image_message
from .llm import LLM, Busy, ContextTooLong, OutOfTime, Reply, parse_arguments
from .prompts import load
from .tools import only_looks, run_tool, schemas
from .tools.base import HELPER, HELPER_SOURCE, HOME, Container, State, ToolResult
from .trajectory import Trajectory

EXTRAS = "pandas python-docx pdfplumber pillow lxml"      # useful, but every task must be possible without them
PROBE = 'import socket; socket.create_connection(("pypi.org", 443), 4)'      # without a network pip waits for minutes
LIBS = HELPER_SOURCE.parent / "libs"
RETHINK = ("Đã làm nhiều bước mà chưa xong. Đọc lại đề, xem cách đang làm có đúng hướng không; nếu đang vướng thì chọn cách đơn giản hơn "
           "mà vẫn đúng đề. Phần nào đã đủ và đúng thì ghi kết quả rồi gọi finish.")
LOOP = ("\n[ĐANG LẶP: bạn vừa gọi y hệt thao tác này nhiều lần mà việc không tiến thêm. KHÔNG gọi lại y như vậy nữa. Tả ngắn gọn điều đang thấy trên ảnh, "
        "xem nó đã đúng từ trước chưa. Nếu đã đúng hoặc chỉ lệch rất nhỏ thì làm bước tiếp theo của đề; nếu chưa thì dùng cách khác hẳn "
        "(nút khác, phím tắt, đường dẫn khác, xóa hết ô rồi fill lại một lần trọn vẹn).]")
STARING = ("\n[{n} bước liền chỉ để soi ảnh. Còn nhiều chỗ cần đọc thì hỏi gộp trong MỘT lần read_images. Chữ viết tay nhìn trên ảnh NGUYÊN (view_image không crop) thường rõ hơn mảnh cắt. Chỗ nào đã phóng to hai lần mà không rõ hơn thì thôi soi: "
           "chọn cách đọc khớp nhất với phần còn lại của tài liệu (số bằng chữ, tổng, tên thường gặp), hoặc ghi là không đọc được nếu đề dặn vậy, rồi ghi kết quả ngay.]")
ENOUGH = ("KHÔNG chạy: đã soi ảnh quá nhiều lần liền. Ghi ngay tệp kết quả hoặc làm bước tiếp theo bằng những gì đã đọc được; chỗ còn nghi thì chọn cách đọc hợp lý nhất.")
MISCOMPARED = ("[SO SÁNH SAI: bạn viết {wrong}, nhưng tính bằng mã thì không đúng (ngày đọc theo thứ tự ngày, tháng, năm). Xét lại mọi kết luận dựa vào phép so sánh này, "
               "kể cả đối tượng khác cùng kiểu, sửa tệp kết quả nếu đã ghi, rồi mới làm tiếp. Nếu đó chỉ là cách viết tắt và kết luận vẫn đúng thì gọi lại như cũ.]")
SHIFTS = re.compile(r"[^.;\n]{0,160}(?:(?:lập|tạo|phát sinh|nhận|ghi)[^.;\n]{0,40} sau (?:ngày |khi |hạn )?(?:chốt|khóa|khoá)"
                    r"|(?:chuyển|tính|trừ|hạch toán|ghi|cộng)(?: nhận)? (?:sang|vào|qua) (?:kỳ|tháng) (?:sau|kế|tiếp|chứa|lập|phát sinh))[^.;\n]{0,160}", re.I)
ECHO = re.compile(r"hệ quả|đổi nhóm|trả hàng tháng sau|nếu [^.;]{0,20}có|không có|điều chuyển", re.I)       # the words of our own planning prompt, not of a rule


def moved_between_periods(sources: str, plan: str) -> re.Match | None:
    """The rule that moves amounts to another period. The plan counts only when it is not just repeating the prompt it was written from."""
    return SHIFTS.search(sources) or next((m for m in SHIFTS.finditer(plan) if not ECHO.search(m.group(0))), None)


BOTH_WAYS = ("Chưa kết thúc: quy ước có điều khoản làm một khoản đổi kỳ (\"{rule}\"). Hãy chứng minh bằng số rằng chiều DỒN VÀO đã nằm trong kết quả. "
             "Bằng một script duyệt TOÀN BỘ danh sách khoản đó, không chỉ khoản gắn với đơn hay chứng từ của kỳ được hỏi, rồi in hai danh sách cho từng kỳ có trong câu hỏi: "
             "(1) khoản của kỳ này bị đẩy sang kỳ khác; (2) khoản của kỳ TRƯỚC, lập sau ngày chốt của kỳ trước, rơi vào kỳ này. "
             "LỖI HAY GẶP: danh sách in ra đã có khoản dồn vào, nhưng lúc cộng lại lọc theo đơn, chứng từ CỦA KỲ nên khoản đó rơi mất. Vì vậy in thêm hai số: A = tổng mọi khoản có kỳ áp dụng là kỳ này, "
             "lấy từ toàn bộ danh sách; B = tổng khoản thật sự đã trừ (hoặc cộng) trong công thức ra kết quả đang ghi. A phải bằng B; lệch thì công thức sai, sửa công thức và tệp kết quả rồi mới gọi finish lại. "
             "Con số theo từng khách, từng nhóm cũng phải theo cùng cách đó.")
LOOK_ONLY = re.compile(r"không (?:tạo|sửa|thêm|đổi|ghi|thao tác)[^.\n]{0,60}(?:bất cứ|bất kỳ|thứ gì|điều gì)|việc tra cứu", re.I)
NOTHING_ELSE = re.compile(r"không (?:thực hiện|làm) (?:bất kỳ )?(?:thao tác|việc)(?: nào)? khác|no other (?:action|change)", re.I)
CUT_OFF = ("Câu trả lời vừa rồi quá dài nên bị cắt và không được thực hiện. Đừng liệt kê hay suy đoán dài dòng. "
           "Gọi ngay một công cụ; nếu là script thì viết ngắn, chia thành nhiều bước.")


def without_note(arguments: dict) -> str:
    return json.dumps({k: v for k, v in arguments.items() if k != "note"}, sort_keys=True, ensure_ascii=False, default=str)


class BrokAgent(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True, atif=True)

    def __init__(self, logs_dir: Path, model_name: str | None = None, **kwargs):
        super().__init__(logs_dir, model_name, **kwargs)
        self.config = Config.from_kwargs(kwargs)

    @staticmethod
    def name() -> str:
        return "brok-agent"

    def version(self) -> str:
        return __version__

    async def setup(self, environment) -> None:
        """Put the helper in the container and add Python libraries. Harbor times this apart from the 10 minutes."""
        box = Container(environment, self.logs_dir)
        await box.exec(f"mkdir -p {HOME}/work {HOME}/out {HOME}/img")
        await environment.upload_file(HELPER_SOURCE, HELPER)
        # openpyxl travels with the agent: on some machines the container cannot reach PyPI, and spreadsheet tasks fail without it.
        wheels = []
        for wheel in sorted(LIBS.glob("*.whl")):
            wheels.append(f"{HOME}/libs/{wheel.name}")
            await box.exec(f"mkdir -p {HOME}/libs")
            await environment.upload_file(wheel, wheels[-1])
        pip = "python3 -m pip install -q --disable-pip-version-check --root-user-action=ignore"
        code, out = await box.exec(f"{pip} --no-index --no-deps {' '.join(wheels)} 2>&1 | tail -3; python3 -c 'import openpyxl'", 60)
        if code != 0:
            self.logger.error("KHÔNG CÓ openpyxl, bài Excel sẽ dễ sai: %s", out[-300:])
        code, out = await box.exec(f"timeout 6 python3 -c '{PROBE}' 2>/dev/null && {{ timeout 70 {pip} --retries 0 --timeout 10 "
                                   f"--only-binary :all: {EXTRAS} 2>&1 | tail -3; }}; python3 -c 'import pandas, docx, pdfplumber'", 90)
        if code != 0:
            self.logger.warning("container không tải được thư viện phụ (%s); agent dùng openpyxl và công cụ có sẵn", EXTRAS)

    async def run(self, instruction: str, environment, context) -> None:
        connection = self.model_connection
        names = [n.strip() for n in os.environ.get("VNPTAI_MODELS", "").split(",") if n.strip()] or [connection.model_id]
        clock = Clock(self.config)
        log = Trajectory(self.logs_dir, session_id=str(self.session_id or "brok"), version=__version__, model=names[0],
                         secrets=[connection.api_key or ""])
        log.note("user", instruction)
        llm = LLM(base_url=connection.resolved_base_url, api_key=connection.api_key or "", models=names, config=self.config, clock=clock,
                  logger=self.logger)
        run = Run(instruction, Container(environment, self.logs_dir), llm, self.config, clock, log, self.logger)
        try:
            await run.go()
        finally:
            context.n_input_tokens, context.n_output_tokens = log.prompt_tokens, log.completion_tokens
            context.metadata = {"kind": run.state.kind, "steps": len(log.steps), "seconds": round(clock.elapsed), "ended": run.ended,
                                "tokens_by_model": log.by_model}
            log.save()
            await asyncio.wait({asyncio.create_task(llm.close())}, timeout=5)


SPARE = ("Nghĩ ngắn gọn: dữ kiện nào CÒN THIẾU để quyết định, và lấy nó ở đâu nhanh nhất. Chỉ xem thêm dữ kiện đó, KHÔNG xem lại trang đã đọc, KHÔNG bấm nút ghi nhận. "
         "Gộp mọi thao tác cần thiết (mở, chọn, screenshot, mở tiếp, screenshot) vào MỘT lần gọi công cụ.")
SPARE_LATE = ("Sắp hết giờ, làm NGAY bằng một lần gọi công cụ, không tìm hiểu thêm: thao tác ghi nào đã được quyết định và đang chờ gửi thì gửi (send_held = true, hoặc requests_file đã có); "
              "tệp kết quả đề yêu cầu mà chưa có thì ghi từ các quyết định ở trên; cả hai đã xong thì gọi finish.")
SAME_RESULT = ("Kết quả này GIỐNG HỆT kết quả của một lượt trước, vẫn còn nguyên ở trên, nên không chép lại. Bạn đã có dữ liệu này: ĐỪNG in lại lần nữa. "
               "Nêu ngắn gọn kết luận rút ra từ nó, rồi làm bước KHÁC tiếp theo để hoàn thành đề (tính, ghi lên phần mềm, ghi tệp kết quả).")

SHORT_AGAIN = ("\n[Kết quả này đã ra y hệt {n} lần. Tìm thêm bằng cách khác một chút cũng chỉ ra như vậy: dữ kiện này coi như đã đủ. Làm bước KHÁC tiếp theo của đề.]")
WAITING = "\n[Đang có {n} thao tác ghi chờ gửi. Đã rà xong và không phải sửa gì thì gọi http_request với send_held = true NGAY; phải sửa thì gửi bản đã sửa.]"


class Run:
    """One task from start to end. Holds every piece of state, because several tasks share one process."""

    def __init__(self, instruction: str, box: Container, llm: LLM, config: Config, clock: Clock, log: Trajectory, logger):
        self.instruction, self.box, self.llm, self.config, self.clock, self.log, self.logger = instruction, box, llm, config, clock, log, logger
        self.state = State(config, only_asked=bool(NOTHING_ELSE.search(instruction)) and not re.search(r"(?<!hợp )(?<!hội )\bđóng\b|\bclos", instruction, re.I))
        self.ended = "chưa xong"
        self.outputs: list[str] = []
        self.corrections = 0
        self.recent: list[str] = []
        self.asked_refused = False
        self.short: Counter = Counter()      # how often each result came back
        self.last_images: list[bytes] = []
        self.warned = self.nudged = self.asked_to_act = self.halfway = False
        self.last_call, self.same = None, 0
        self.asked_both_ways = False
        self.questioned: set[str] = set()      # comparisons already asked about
        self.spares = self.refusals = 0        # steps in a row by the spare model; refusals of V Pro in a row

    async def go(self) -> None:
        work = asyncio.create_task(self.work())
        try:
            # Not asyncio.timeout: a cancelled command or connection can take minutes to give up, and then run() would return too late.
            done, _ = await asyncio.wait({work}, timeout=max(1.0, self.config.return_by - self.clock.elapsed))
            if not done:
                raise TimeoutError
            await work
        except (OutOfTime, TimeoutError):
            self.ended = "hết giờ"
        except openai.APIError as e:
            # Surface it under its own class so that the kit can rerun the task, unless only the last touches were missing.
            self.ended = f"lỗi gateway {type(e).__name__}"
            acted = self.state.kind == "files" or self.state.ledger      # a report alone is not the work when the task is in an app
            # Out of quota always surfaces: only then does `track2 batch resume` run the task again.
            if isinstance(e, openai.RateLimitError) or self.clock.elapsed < self.config.soft_deadline or not self.outputs or not acted:
                raise
            if (await checker.check_files(self.box, self.outputs)).problems:
                raise
        except asyncio.CancelledError:
            self.ended = "bị ngắt"
            raise
        finally:
            work.cancel()

    def recorder(self, purpose: str):
        return lambda reply: self.log.reply(reply, purpose)

    async def work(self) -> None:
        self.seen = await planner.look(self.box, self.instruction, self.llm, self.recorder("transcribe"))
        self.state.kind = kind = self.seen.kind
        self.last_images = self.seen.images
        self.plan = await planner.make_plan(self.llm, self.instruction, self.seen, self.recorder("plan"))
        self.outputs = planner.expected_outputs(self.instruction)
        first = f"# Đề bài\n{self.instruction}\n\n# Kế hoạch\n{self.plan.text()}\n\n# Xem trước máy làm việc\n{self.seen.text}"
        self.talk = Conversation(f"{load('system')}\n\n{load(kind)}",
                                 image_message(first, self.seen.images) if self.seen.images else {"role": "user", "content": first},
                                 keep_turns=self.config.keep_turns, keep_images=1 if kind == "screen" else self.config.keep_images)
        self.tools = schemas(kind)
        for n in range(self.config.max_steps):
            if self.clock.left() < 10:
                self.ended = "hết giờ"
                return
            if kind == "files" and n >= self.config.rethink_after and (n - self.config.rethink_after) % 6 == 0 and not self.warned:
                self.talk.add({"role": "user", "content": RETHINK})
                self.state.decide_next = True
            if kind != "screen" and self.clock.elapsed > self.config.wrap_up and not self.halfway and not self.warned:
                self.halfway = True
                self.talk.add({"role": "user", "content": f"Đã qua {int(self.clock.elapsed)} giây trong tổng số khoảng {int(self.config.hard_deadline)} giây. Phần nào đề yêu cầu mà chưa làm thì làm tiếp, gộp vào ít lần gọi. "
                               "Con số nào đã tính xong và khớp thì KHÔNG đối chiếu lại bằng cách khác nữa. Đã đủ kết quả thì ghi ngay và gọi finish, để bước kiểm tra độc lập còn đủ giờ."})
            if await self.step():
                return
        self.ended = "hết số bước"

    async def step(self) -> bool:
        """One model call and the tools it asks for. True when the run is over."""
        self.warn_when_late()
        reply, record = await self.ask()
        self.state.spare = self.spares > 0 and record["extra"]["purpose"] == "spare"
        if reply.finish_reason == "length":
            # Cut off, mostly because the model fell into a loop. Its text would only feed the loop, so it is not kept.
            self.logger.warning("câu trả lời bị cắt ở %s token, hỏi lại bằng mô hình mạnh hơn", reply.completion_tokens)
            for call in reply.tool_calls:
                self.log.observe(record, call.id, "Không chạy: câu trả lời bị cắt giữa chừng.")
            self.talk.add({"role": "user", "content": CUT_OFF})
            self.state.decide_next = True
            return False
        self.talk.add_reply(reply.as_message())
        if reply.content:
            self.state.facts.append(reply.content[:1500])
        if not reply.tool_calls:
            self.nudged = True
            self.talk.add({"role": "user", "content": "Hãy gọi công cụ để làm tiếp, hoặc gọi finish nếu mọi yêu cầu đã xong."})
            return False
        self.nudged = False
        summary, images = None, []
        miscompared = self.miscompared(reply)
        for n, call in enumerate(reply.tool_calls):
            if summary is not None:
                result = ToolResult("Bỏ qua vì finish đã được gọi trước.", ok=False)
            elif call.name == "finish" and n > 0 and not all_ok:
                result = ToolResult("Chưa kết thúc: một công cụ gọi cùng lượt bị lỗi. Hãy xử lý rồi gọi finish lại.", ok=False)
            elif miscompared and self.commits(call):
                result = ToolResult("KHÔNG chạy. " + miscompared, ok=False)
            else:
                result = await self.use(call)
                result.text += f"\n{miscompared}" if miscompared and n == 0 else ""
            if call.name == "gui" and self.going_round(call):
                result.text += LOOP
            result.text += self.staring(call) if n == 0 else ""
            all_ok = result.ok and (n == 0 or all_ok)
            if result.done:
                summary = result.text
                result.text = "Đã nhận, đang kiểm tra kết quả."
            warning = self.repeat_warning(call, result)      # may empty the text of a repeated call
            text = result.text + warning
            self.log.observe(record, call.id, text + (f"\n[{len(result.images)} ảnh]" if result.images else ""))
            self.talk.add({"role": "tool", "tool_call_id": call.id, "content": text})
            images += result.images
        if images:      # pictures go in one user message after every tool result
            self.last_images = images[-1:]
            self.talk.add(image_message("Ảnh từ công cụ vừa gọi, theo đúng thứ tự.", images[-6:]))
        return summary is not None and await self.finished(summary)

    async def ask(self) -> tuple[Reply, dict]:
        kind, config, record = self.state.kind, self.config, {}

        def keep(reply: Reply) -> None:
            record["step"] = self.log.reply(reply, "execute")

        role, effort = getattr(config, f"model_{kind}"), getattr(config, f"reasoning_{kind}")
        if kind != "files" and not self.state.gate_shown and not self.warned:       # the gate stops the first write and hands over to Pro
            role = getattr(config, f"look_{kind}")
        if self.state.decide_next:
            role, effort = "pro", config.reasoning_decide
            self.state.decide_next = False
        # Forcing a tool call and reasoning do not mix well, so reasoning is off when a call is required.
        choice = "required" if self.nudged else None
        careful = effort != "off" or choice
        for attempt in range(3):
            await self.talk.compact(self.summarise, config.compact_at, force=attempt > 0)
            if role == "pro" and not careful and (spare := await self.spare_step()):
                return spare
            try:
                ask = functools.partial(self.llm.call, self.talk.messages(), role=role, effort="off" if choice else effort, tools=self.tools,
                                        tool_choice=choice, on_reply=keep)
                try:
                    reply = await ask(tell_busy=role == "pro" and not careful and self.refusals < 3)
                    self.refusals = 0
                except Busy:
                    self.refusals += 1
                    if spare := await self.spare_step():
                        return spare
                    reply = await ask()
                return reply, record["step"]
            except ContextTooLong as e:
                self.logger.warning("ngữ cảnh quá dài, rút gọn lần %d: %s", attempt + 1, str(e)[:200])
        raise OutOfTime

    async def spare_step(self) -> tuple[Reply, dict] | None:
        """V Pro has used its tokens of this minute. Instead of waiting, another model takes the next step, but only a step that looks
        at something: a write, a result file or `finish` is thrown away and left to V Pro. Near the end it may also write the result file."""
        wait, config, record = self.llm.closed_for("pro"), self.config, {}
        if not config.model_spare or wait < 5 or self.spares >= config.spare_steps:
            self.spares = 0
            return None
        self.spares += 1

        def keep(reply: Reply) -> None:
            record["step"] = self.log.reply(reply, "spare")

        ask = functools.partial(self.llm.call, [*self.talk.messages(), {"role": "user", "content": SPARE_LATE if self.warned else SPARE}],
                                role=config.model_spare, tools=self.tools, on_reply=keep, think_only=True)
        try:
            async with asyncio.timeout(wait + 2):
                reply = await ask(effort=config.reasoning_spare, max_tokens=2500)
                if reply.finish_reason == "length" and self.llm.closed_for("pro") > 4:      # lost in thought: ask for the step alone
                    reply = await ask(effort="off", max_tokens=2500)
        except (openai.APIError, ContextTooLong, OutOfTime, TimeoutError):
            return None
        if reply.finish_reason != "length" and reply.tool_calls and all(only_looks(c) or self.warned and self.may_finish_up(c) for c in reply.tool_calls):
            return reply, record["step"]
        for call in reply.tool_calls:
            self.log.observe(record["step"], call.id, "Không chạy: bước này để V Pro quyết định.")
        self.spares = config.spare_steps
        return None

    def may_finish_up(self, call) -> bool:
        """What the spare model may do near the end: write the result file, and send what V Pro had already put together."""
        if call.name == "http_request":
            return bool(call.arguments.get("send_held") and self.state.held or call.arguments.get("requests_file"))
        if call.name == "finish":
            return not self.state.held and not self.state.refused and (self.state.kind == "files" or bool(self.state.ledger))
        return call.name in ("write_output", "run_python", "run_command")

    async def summarise(self, prompt: str) -> str:
        reply = await self.llm.call([{"role": "system", "content": "Bạn ghi biên bản công việc chính xác."}, {"role": "user", "content": prompt}],
                                    role=self.config.model_summary, max_tokens=3000, on_reply=self.recorder("summary"))
        return reply.content

    def warn_when_late(self) -> None:
        used = self.log.prompt_tokens + self.log.completion_tokens
        limit = self.config.soft_deadline if self.state.kind == "files" else self.config.act_deadline
        late = self.clock.elapsed > limit or used > self.config.token_cap(self.state.kind)
        if late and not self.warned:
            self.warned = self.state.late = True
            self.state.gate_shown = True        # no time left for a review of the decisions
            act = "" if self.state.kind == "files" else ("Quyết định nào đã chắc mà CHƯA thực hiện trên phần mềm (duyệt, từ chối, lưu, gửi) thì thực hiện ngay, "
                                                         "làm trước khi ghi báo cáo. Còn thiếu dữ kiện thì chỉ mở đúng trang thiếu, một lần. ")
            self.talk.add({"role": "user", "content": f"SẮP HẾT GIỜ (còn khoảng {int(max(0, self.clock.left()))} giây). Không tìm hiểu thêm. {act}Ghi ngay kết quả tốt nhất "
                           f"đang có vào {', '.join(self.outputs) or 'phần mềm'} rồi gọi finish."})

    async def use(self, call) -> ToolResult:
        if self.state.stares >= 14 and call.name in ("view_image", "read_images"):
            self.state.stares = 9       # one other step, and pictures are open again for a while
            return ToolResult(ENOUGH, ok=False)
        return await run_tool(call, self.box, self.state, self.llm, self.recorder("read_images"))

    def miscompared(self, reply: Reply) -> str:
        """V Pro once wrote "28.11 < 31.10", refused two good orders for it and repeated it in the review. Code does not make that mistake.
        Each comparison is questioned once, so a wrong alarm costs one step at most."""
        said = [reply.content or ""] + [str(call.arguments.get(key) or "") for call in reply.tool_calls for key in ("reason", "summary", "note")]
        wrong = [w for w in wrong_comparisons("\n".join(said)) if w not in self.questioned]
        if not wrong or self.clock.left() < 30:
            return ""
        self.questioned.update(wrong)
        self.state.decide_next = True
        return MISCOMPARED.format(wrong="; ".join(f'"{w}"' for w in wrong[:5]))

    def commits(self, call) -> bool:
        """Calls that change the software for good, or end the run."""
        a = call.arguments
        return call.name == "finish" or call.name == "gui" and bool(a.get("commits")) or call.name == "http_request" and not only_looks(call)

    def staring(self, call) -> str:
        """Steps in a row that only enlarge pictures. One receipt was cut up 45 times for a word that stayed unclear, although the
        whole picture showed it well. First advice and a careful look, then no more pictures until something else has been done."""
        looks = call.name in ("view_image", "read_images") or call.name == "run_command" and "convert " in str(call.arguments.get("command"))
        self.state.stares = self.state.stares + 1 if looks else 0
        if self.state.stares < 6 or self.state.stares % 3:
            return ""
        self.state.decide_next = True
        return STARING.format(n=self.state.stares)

    def going_round(self, call) -> bool:
        """A screen call can be repeated for a good reason, mostly to scroll on; four in a row, or the same two by turns, are a loop.
        Three public tasks ran out of steps that way."""
        same = without_note(call.arguments)
        self.state.calls = [*self.state.calls, same][-8:]
        last = self.state.calls
        if any(way in same for way in ('"scroll"', '"pagedown"', '"down"')) or not (last[-4:] == [same] * 4 or last[-6:] == last[-2:] * 3):
            return False
        self.state.calls = []
        self.state.decide_next = True
        self.talk.forget_repeats(lambda text: without_note(parse_arguments(text)[0]) == same)
        return True

    def repeat_warning(self, call, result) -> str:
        same = (call.name, json.dumps(call.arguments, sort_keys=True, ensure_ascii=False, default=str), result.text)
        self.same = self.same + 1 if same == self.last_call else 1
        self.last_call = same
        if self.same > 1 and not result.images and not result.done:
            # The model is going round in circles. The same text once more would only pull it further in, so it is left out.
            self.state.decide_next = True
            result.text = ""
            return (f"Lần gọi này GIỐNG HỆT lần trước và kết quả không đổi (đã {self.same} lần), nên không chép lại. Dữ liệu đã có ở trên. "
                    "KHÔNG gọi lại lần nữa: hãy nêu ngắn gọn điều đã biết, rồi làm bước KHÁC tiếp theo để hoàn thành đề (tính, ghi lên phần mềm, ghi tệp kết quả).")
        if result.ok and len(result.text) > 300 and not result.images and not result.done and call.name != "gui" and self.talk.holds(result.text):
            self.state.decide_next = True
            result.text = ""
            return SAME_RESULT + self.waiting()
        if result.ok and len(result.text) > 60 and not result.images and not result.done and call.name != "gui":
            # A public example once ran one small search ten times, each worded a little differently, with the decided writes waiting.
            self.short[result.text] += 1
            if self.short[result.text] > 2:
                self.recent.clear()
                self.state.decide_next = True
                return SHORT_AGAIN.format(n=self.short[result.text]) + self.waiting()
        if result.ok:
            self.recent.clear()
            return ""
        self.recent.append(call.name)
        if len(self.recent) % 3 == 0:
            self.state.decide_next = True
            return f"\n[{len(self.recent)} lần lỗi liên tiếp. Dừng cách này, nghĩ lại nguyên nhân và chọn cách khác hẳn.]"
        return ""

    def waiting(self) -> str:
        return WAITING.format(n=len(self.state.held)) if self.state.held else ""

    async def finished(self, summary: str) -> bool:
        """Step 4. Files are checked by code every time; the reviewer is asked while there is time to act on its answer."""
        found = await checker.check_files(self.box, self.outputs, self.instruction)
        issues, source = found.problems, "Kiểm tra bằng mã"
        if self.state.kind == "screen" and not self.state.ledger and not self.asked_to_act and self.clock.left() > 30:
            self.asked_to_act = True
            self.talk.add({"role": "user", "content": "Chưa kết thúc: chưa có lần gọi gui nào đặt commits là true, tức là chưa bấm duyệt, từ chối, lưu hay gửi trên phần mềm. "
                           "Báo cáo trong tệp không thay cho thao tác. Nếu đề yêu cầu thao tác thì làm ngay cho từng đối tượng và chụp lại để kiểm; "
                           "nếu đã bấm rồi hoặc đề không yêu cầu thì gọi finish lại." + "".join(f"\n- {p}" for p in found.problems)})
            return False
        if self.state.refused and not self.asked_refused and self.clock.left() > 30:
            self.asked_refused = True
            self.talk.add({"role": "user", "content": f"Chưa kết thúc: {len(self.state.refused)} thao tác ghi vừa rồi bị phần mềm từ chối ({'; '.join(self.state.refused[:5])}). "
                           "Đọc trạng thái thật trên phần mềm, làm nốt phần đề yêu cầu còn thiếu (kể cả thư, đơn chưa gửi). Nếu bị từ chối là đúng và không còn việc gì thì gọi finish lại."})
            return False
        if self.state.kind == "web" and self.state.held and not self.asked_to_act and self.clock.left() > 30:
            self.asked_to_act = True
            waiting = "; ".join(f"{r['url']} {json.dumps(r.get('data') or r.get('json') or {}, ensure_ascii=False)[:150]}" for r in self.state.held[:6])
            self.talk.add({"role": "user", "content": f"Chưa kết thúc: {len(self.state.held)} thao tác ghi còn CHƯA LƯU trên phần mềm ({waiting}). "
                           "Nếu đề cần thì gọi http_request với send_held = true rồi đọc lại trạng thái; nếu bạn cố ý bỏ thì gọi finish lại."})
            return False
        if self.state.kind == "web" and not self.state.ledger and not self.asked_to_act and self.clock.left() > 30 and not LOOK_ONLY.search(self.instruction):
            self.asked_to_act = True
            self.talk.add({"role": "user", "content": "Chưa kết thúc: chưa gửi thao tác ghi nào (POST) lên phần mềm. Báo cáo trong tệp không thay cho thao tác. "
                           "Nếu đề yêu cầu duyệt, từ chối, cập nhật, lập phiếu, trả lời thư... trên phần mềm thì gửi ngay bằng http_request cho từng đối tượng rồi đọc lại trạng thái; "
                           "nếu kết luận đúng là không được làm gì (từ chối mà đề dặn không thao tác) hoặc đề chỉ cần tra cứu thì gọi finish lại, đừng thao tác thêm. Từ chối vì quá hạn thì xem lại cách đếm ngày: câu nói cách đếm (ngày làm việc, trừ ngày nghỉ, tính từ ngày nào) áp dụng cho mọi hạn nêu trong cùng câu." + "".join(f"\n- {p}" for p in found.problems)})
            return False
        rule = None if self.asked_both_ways or self.clock.elapsed > self.config.soft_deadline else moved_between_periods(f"{self.instruction}\n{self.seen.text}", self.plan.text())
        if rule:        # also when the report mentions it: three reports did, and the sum had left the amount out
            self.asked_both_ways = True
            self.talk.add({"role": "user", "content": BOTH_WAYS.format(rule=" ".join(rule.group(0).split()))})
            return False
        can_correct = self.corrections < self.config.max_corrections and self.clock.elapsed < self.config.soft_deadline and not self.warned
        if not issues and can_correct and self.corrections == 0 and self.clock.elapsed < self.config.review_deadline:
            images = self.last_images if self.state.kind == "screen" else []
            try:
                async with asyncio.timeout(self.config.review_timeout + self.llm.closed_for("pro")):
                    issues = await checker.check_meaning(self.llm, self.instruction, self.seen, self.plan, self.state, found.evidence, summary,
                                                         images, self.state.facts, self.recorder("review"))
            except (openai.APIError, OutOfTime, TimeoutError) as e:        # the work is done; a failed review must not void it
                self.logger.warning("không gọi được bước kiểm tra: %s", type(e).__name__)
            source = "Người kiểm tra độc lập (có thể nhầm)"
        odd = found.odd if can_correct and self.corrections == 0 else []
        # A missing file is worth one more try even when late.
        if odd or issues and (can_correct or (found.problems and self.clock.left() > 60 and self.corrections <= self.config.max_corrections)):
            self.corrections += 1
            self.state.decide_next = can_correct and bool(issues)
            odd = "Khác với mẫu của đề, cần sửa:\n" + "\n".join(f"- {o}" for o in odd) + "\n\n" if odd else ""
            if not issues:
                self.talk.add({"role": "user", "content": odd + "Sửa xong thì gọi finish, không cần kiểm lại phần khác."})
                return False
            self.talk.add({"role": "user", "content": odd + f"{source} nêu:\n" + "\n".join(f"- {i}" for i in issues)
                           + "\nHãy đối chiếu từng điểm với tài liệu gốc. Điểm nào tài liệu gốc xác nhận thì sửa đúng chỗ đó; điểm nào trái với câu chữ của tài liệu gốc, hoặc không có câu nào ủng hộ, thì GIỮ NGUYÊN kết quả. "
                           "Tài liệu gốc là đề, quy chế, dữ liệu, trang phần mềm; bản kế hoạch chỉ là phỏng đoán lúc chưa đọc hết. Số bạn đã đọc trực tiếp từ nguồn thì đúng hơn số trong kế hoạch hay trong lời người kiểm tra. "
                           "Không gửi lại thao tác đã gửi. Sau đó gọi finish."})
            return False
        self.ended = "xong" if not issues else "xong, còn điểm chưa đạt"
        self.log.note("system", f"Kết thúc: {self.ended}. {'; '.join(issues)[:1500]}")
        return True
