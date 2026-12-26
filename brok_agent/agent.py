"""BrokAgent: look, plan, execute, check, finish.

    track2 run -p tasks/examples/<task> --agent-import-path brok_agent.agent:BrokAgent
"""
from __future__ import annotations

import asyncio
import json
import os
import contextlib
from collections import Counter
from pathlib import Path

import openai
from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2

from . import __version__, checker, planner
from .config import Clock, Config
from .conversation import Conversation, image_message
from .llm import LLM, ContextTooLong, OutOfTime, Reply, parse_arguments
from .prompts import load
from .tools import run_tool, schemas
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
        if not self.config.extras:
            return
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
                                "tokens_by_model": log.by_model, "review": run.state.review,
                                "requirements": {k:v.status for k,v in run.state.memory.items.items()},
                                "writes": dict(Counter(run.state.writes.values())), "held": len(run.state.held),
                                "gateway": dict(llm.stats)}
            log.save()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(llm.close(), timeout=5)


class Run:
    """One task from start to end. Holds every piece of state, because several tasks share one process."""

    def __init__(self, instruction: str, box: Container, llm: LLM, config: Config, clock: Clock, log: Trajectory, logger):
        self.instruction, self.box, self.llm, self.config, self.clock, self.log, self.logger = instruction, box, llm, config, clock, log, logger
        self.state = State(config)
        self.box.clock = self.clock
        self.latency = 12.0
        self.checkpoint = None
        self.ended = "chưa xong"
        self.outputs: list[str] = []
        self.corrections = 0
        self.recent: list[str] = []
        self.last_images: list[bytes] = []
        self.warned = self.nudged = self.asked_to_act = self.halfway = False
        self.last_call, self.same = None, 0

    async def go(self) -> None:
        work = asyncio.create_task(self.work())
        try:
            # Not asyncio.timeout: a cancelled command or connection can take minutes to give up, and then run() would return too late.
            done, _ = await asyncio.wait({work}, timeout=max(0, self.clock.left()))
            if not done:
                raise TimeoutError
            await work
        except (OutOfTime, TimeoutError):
            self.ended = "hết giờ"
        except openai.APIError as e:
            # Surface it under its own class so that the kit can rerun the task, unless only the last touches were missing.
            self.ended = f"lỗi gateway {type(e).__name__}"
            acted = self.state.kind == "files" or (bool(self.state.writes) and set(self.state.writes.values()) == {"verified"} and not self.state.held)
            if self.clock.elapsed < self.config.soft_deadline or not self.outputs or not acted:
                raise
            try:
                found = await checker.check_files(self.box, self.outputs, self.instruction)
            except OutOfTime:
                raise e
            if found.problems or not found.available or found.unchecked:
                raise
        except asyncio.CancelledError:
            self.ended = "bị ngắt"
            raise
        finally:
            self.box.stopped = True
            work.cancel()
            if not work.done():
                await asyncio.wait({work}, timeout=3)
            if work.done() and not work.cancelled():
                work.exception()

    def recorder(self, purpose: str):
        return lambda reply: self.log.reply(reply, purpose)

    async def work(self) -> None:
        self.seen = await planner.look(self.box, self.instruction, self.llm, self.recorder("transcribe"))
        self.state.kind = kind = self.seen.kind
        self.state.origin = self.seen.origin
        if kind in ("web", "screen"):
            self.state.selection_limit = planner.selection_limit(self.instruction)
        self.state.form_routes.update(self.seen.form_routes)
        self.state.frame = self.seen.signature
        self.last_images = self.seen.images
        self.plan = await planner.make_plan(self.llm, self.instruction, self.seen, self.recorder("plan"))
        self.outputs = planner.expected_outputs(self.instruction)
        self.state.memory.start(self.instruction, self.plan, self.outputs)
        self.state.memory.record("look", self.seen.text)
        first = f"# Đề bài\n{self.instruction}\n\n# Kế hoạch\n{self.plan.text()}\n\n# Xem trước máy làm việc\n{self.seen.text}"
        first += "\n# Mã yêu cầu cho finish\n" + self.state.memory.outline()
        if self.state.selection_limit:
            first += "\n" + self.state.selection_note()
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
        self.state.last_model = reply.model
        self.latency = .7 * self.latency + .3 * min(60, reply.seconds)
        if self.state.gate_pending and reply.model.endswith("v-pro") and reply.effort != "off" and reply.finish_reason != "length":
            self.state.gate_pending = False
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
            self.state.memory.record("claim", reply.content)
        if not reply.tool_calls:
            self.nudged = True
            self.talk.add({"role": "user", "content": "Hãy gọi công cụ để làm tiếp, hoặc gọi finish nếu mọi yêu cầu đã xong."})
            return False
        self.nudged = False
        summary, images, all_ok = None, [], True
        for n, call in enumerate(reply.tool_calls):
            if self.clock.left() < 5:
                raise OutOfTime
            if call.name == "gui" and any(prev.name == "gui" for prev in reply.tool_calls[:n]):
                result = ToolResult("Chờ ảnh mới trước khi gọi gui tiếp.", ok=False)
            elif self.state.gate_pending and call.name in ("http_request", "gui") and n:
                result = ToolResult("Dừng để rà soát, chưa chạy.", ok=False)
            elif summary is not None:
                result = ToolResult("Bỏ qua vì finish đã được gọi trước.", ok=False)
            elif call.name == "finish" and n > 0 and not all_ok:
                result = ToolResult("Chưa kết thúc: một công cụ gọi cùng lượt bị lỗi. Hãy xử lý rồi gọi finish lại.", ok=False)
            else:
                result = await self.use(call)
            if call.name not in ("recall", "finish"):
                self.state.memory.record(call.name if result.ok else "error", result.text)
            if call.name == "gui" and call.arguments.get("note"):
                self.state.memory.record("claim", str(call.arguments["note"]))
            if call.name == "gui" and self.going_round(call):
                result.text += LOOP
            result.text += self.staring(call) if n == 0 else ""
            all_ok = result.ok and all_ok
            if result.done:
                self.state.memory.cite(call.arguments.get("evidence"))
                summary = result.text
                result.text = "Đã nhận, đang kiểm tra kết quả."
            warning = self.repeat_warning(call, result)      # may empty the text of a repeated call
            text = result.text + warning
            record["extra"].setdefault("tools", []).append({"name":call.name,"ok":result.ok,"parse_error":bool(call.error)})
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
            role, effort = getattr(config, f"look_{kind}"), config.reasoning_look
        if self.state.decide_next or self.state.gate_pending:
            role, effort = "pro", config.reasoning_decide
            self.state.decide_next = False
        # Forcing a tool call and reasoning do not mix well, so reasoning is off when a call is required.
        choice = "required" if self.nudged and not self.state.gate_pending else None
        for attempt in range(3):
            memory = self.state.memory
            self.talk.evidence = ""
            await self.talk.compact(self.summarise, config.compact_at, force=attempt > 0)
            if self.talk.notes or self.state.writes or self.state.held or self.state.invalid_urls:
                self.talk.evidence = (f"Trạng thái ghi {dict(Counter(self.state.writes.values()))}, đang giữ {len(self.state.held)}. "
                                      f"Trang lỗi {sorted(self.state.invalid_urls)[:6]}. Dùng recall để tìm nguyên văn.\n"
                                      + memory.outline()[:2000] + "\n" + memory.recall(limit=1200))
            if self.state.selection_limit:
                self.talk.evidence = self.state.selection_note() + "\n" + self.talk.evidence
            try:
                reply = await self.llm.call(self.talk.messages(), role=role, effort="off" if choice else effort, tools=self.tools,
                                            tool_choice=choice, on_reply=keep)
                return reply, record["step"]
            except ContextTooLong as e:
                self.logger.warning("ngữ cảnh quá dài, rút gọn lần %d: %s", attempt + 1, str(e)[:200])
        raise OutOfTime

    async def summarise(self, prompt: str) -> str:
        reply = await self.llm.call([{"role": "system", "content": "Bạn ghi biên bản công việc chính xác."}, {"role": "user", "content": prompt}],
                                    role=self.config.model_summary, max_tokens=3000, on_reply=self.recorder("summary"))
        return reply.content

    def warn_when_late(self) -> None:
        used = self.log.prompt_tokens + self.log.completion_tokens
        pending = len(self.state.held) + sum(v != "verified" for v in self.state.writes.values())
        missing = sum(v.status != "verified" for k,v in self.state.memory.items.items() if k.startswith("F"))
        reserve = 15 + min(5, 1 + pending + missing) * min(30, self.latency)
        late = (self.clock.elapsed >= self.config.soft_deadline or self.clock.left() < reserve
                or used + self.config.max_tokens >= self.config.token_cap(self.state.kind))
        if late and not self.warned:
            self.warned = True
            act = "" if self.state.kind == "files" else ("Quyết định nào đã chắc mà CHƯA thực hiện trên phần mềm (duyệt, từ chối, lưu, gửi) thì thực hiện ngay, "
                                                         "làm trước khi ghi báo cáo. ")
            self.talk.add({"role": "user", "content": f"SẮP HẾT GIỜ (còn khoảng {int(max(0, self.clock.left()))} giây). Không tìm hiểu thêm. {act}Ghi ngay kết quả tốt nhất "
                           f"đang có vào {', '.join(self.outputs) or 'phần mềm'} rồi gọi finish."})

    async def use(self, call) -> ToolResult:
        if self.checkpoint and call.name in ("http_request", "gui"):
            return ToolResult("Đang rà tệp. Không lặp lại giao dịch đã gửi.", False)
        if self.state.stares >= 14 and call.name in ("view_image", "read_images"):
            self.state.stares = 9       # one other step, and pictures are open again for a while
            return ToolResult(ENOUGH, ok=False)
        before = self.state.gate_shown
        result = await run_tool(call, self.box, self.state, self.llm, self.recorder(call.name))
        if not before and self.state.gate_shown:
            self.state.gate_pending = True
        return result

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
        if result.ok:
            self.recent.clear()
            return ""
        self.recent.append(call.name)
        if len(self.recent) % 3 == 0:
            self.state.decide_next = True
            return f"\n[{len(self.recent)} lần lỗi liên tiếp. Dừng cách này, nghĩ lại nguyên nhân và chọn cách khác hẳn.]"
        return ""

    async def finished(self, summary: str) -> bool:
        """Step 4. Files are checked by code every time; the reviewer is asked while there is time to act on its answer."""
        found = await checker.check_files(self.box, self.outputs, self.instruction)
        if self.checkpoint and (found.problems or not found.available or found.unchecked):
            restored = await self.box.helper("restore", {"folder": self.checkpoint}, 15)
            if restored.get("ok"):
                self.checkpoint = None
                self.state.review = "inconclusive"
                found = await checker.check_files(self.box, self.outputs, self.instruction)
                self.log.note("system", "Đã phục hồi bản trước vì sửa lỗi làm hỏng cấu trúc.")
        self.state.memory.checked(found)
        self.state.memory.record("check", found.evidence)
        issues, source = found.problems.copy(), "Kiểm tra bằng mã"
        if not found.available or found.unchecked:
            issues.append("Chưa xác minh được: " + (", ".join(found.unchecked) or found.evidence[:300]))
        unresolved = [s for s in self.state.writes.values() if s != "verified"]
        if unresolved and self.state.kind == "screen" and not self.asked_to_act and self.clock.left() > 35:
            self.asked_to_act = True
            self.talk.add({"role":"user","content":"Dùng read_page trên bảng sau ghi để kiểm tra từng mã, hoặc xem ảnh chi tiết nếu không có bảng. Không bấm lại. Gọi finish kèm bằng chứng, ghi rõ mã chưa chắc."})
            return False
        if (unresolved and self.state.kind == "web") or self.state.held:
            issues.append(f"Còn {len(unresolved)} thao tác chưa xác minh và {len(self.state.held)} đang giữ. "
                          "Đọc lại bản ghi trên phần mềm, không gửi lại khi chưa rõ kết quả.")
        if self.state.kind == "screen" and not self.state.ledger and not self.asked_to_act and self.clock.left() > 30:
            self.asked_to_act = True
            self.talk.add({"role": "user", "content": "Chưa kết thúc: chưa có lần gọi gui nào đặt commits là true, tức là chưa bấm duyệt, từ chối, lưu hay gửi trên phần mềm. "
                           "Báo cáo trong tệp không thay cho thao tác. Nếu đề yêu cầu thao tác thì làm ngay cho từng đối tượng và chụp lại để kiểm; "
                           "nếu đã bấm rồi hoặc đề không yêu cầu thì gọi finish lại." + "".join(f"\n- {p}" for p in found.problems)})
            return False
        if self.state.kind == "web" and self.state.held and not self.asked_to_act and self.clock.left() > 30:
            self.asked_to_act = True
            waiting = "; ".join(f"{r['url']} {json.dumps(r.get('data') or r.get('json') or {}, ensure_ascii=False)[:150]}" for r in self.state.held[:6])
            self.talk.add({"role": "user", "content": f"Chưa kết thúc: {len(self.state.held)} thao tác ghi còn CHƯA LƯU trên phần mềm ({waiting}). "
                           "Nếu đề cần thì gọi http_request với send_held = true rồi đọc lại trạng thái; nếu bạn cố ý bỏ thì gọi finish lại."})
            return False
        can_correct = self.corrections < self.config.max_corrections and self.clock.elapsed < self.config.soft_deadline and not self.warned
        if not issues and can_correct and self.corrections == 0 and self.clock.elapsed < self.config.review_deadline and self.clock.left() > self.config.review_timeout + self.latency + 12:
            images = self.last_images if self.state.kind == "screen" else []
            try:
                async with asyncio.timeout(self.config.review_timeout):
                    issues = await checker.check_meaning(self.llm, self.instruction, self.seen, self.plan, self.state, found.evidence, summary,
                                                         images, self.state.facts, self.recorder("review"))
            except (openai.APIError, OutOfTime, TimeoutError) as e:        # the work is done; a failed review must not void it
                self.logger.warning("không gọi được bước kiểm tra: %s", type(e).__name__)
            source = "Người kiểm tra độc lập (có thể nhầm)"
        odd = found.odd if can_correct and self.corrections == 0 else []
        # A missing file is worth one more try even when late.
        if odd or issues and (can_correct or (found.problems and self.clock.left() > 60 and self.corrections < self.config.max_corrections)):
            self.corrections += 1
            self.state.decide_next = can_correct and bool(issues)
            odd = "Khác với mẫu của đề, cần sửa:\n" + "\n".join(f"- {o}" for o in odd) + "\n\n" if odd else ""
            if self.state.review == "objection" and self.outputs and not self.checkpoint:
                saved = await self.box.helper("checkpoint", {"outputs": self.outputs}, 15)
                if not saved.get("ok"):
                    self.ended = "giữ kết quả, chưa xác minh"
                    return True
                self.checkpoint = saved["folder"]
            if not issues:
                self.talk.add({"role": "user", "content": odd + "Sửa xong thì gọi finish, không cần kiểm lại phần khác."})
                return False
            self.talk.add({"role": "user", "content": odd + f"{source} nêu:\n" + "\n".join(f"- {i}" for i in issues)
                           + "\nHãy đối chiếu từng điểm với tài liệu gốc. Điểm nào tài liệu gốc xác nhận thì sửa đúng chỗ đó; điểm nào trái với câu chữ của tài liệu gốc, hoặc không có câu nào ủng hộ, thì GIỮ NGUYÊN kết quả. "
                           "Tài liệu gốc là đề, quy chế, dữ liệu, trang phần mềm; bản kế hoạch chỉ là phỏng đoán lúc chưa đọc hết. Số bạn đã đọc trực tiếp từ nguồn thì đúng hơn số trong kế hoạch hay trong lời người kiểm tra. "
                           "Không gửi lại thao tác đã gửi. Sau đó gọi finish."})
            return False
        if not issues and self.state.review == "pass":
            for key, item in self.state.memory.items.items():
                if key.startswith("R") and item.evidence:
                    item.uncertainty = "Đã soát bằng mô hình, chưa có điểm chấm"
        self.ended = "xong" if not issues else "còn điểm chưa đạt"
        if not issues and self.state.review == "skipped":
            self.ended = "đã kiểm cấu trúc, chưa soát nội dung"
        if unresolved and self.state.kind == "screen" and not issues:
            self.ended = "đã thao tác, chưa xác minh độc lập"
        elif not issues and self.state.review in ("inconclusive", "unsupported", "objection"):
            self.ended = "đã kiểm cấu trúc, chưa xác minh nội dung"
        self.log.note("system", f"Kết thúc: {self.ended}. {'; '.join(issues)[:1500]}")
        return True
