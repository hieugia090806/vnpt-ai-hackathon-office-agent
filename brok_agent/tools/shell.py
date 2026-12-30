"""run_command and run_python."""
from __future__ import annotations

import re
import shlex

from .base import HOME, Container, State, ToolResult

LOCAL_HOST = re.compile(r"https?://[\w.-]*\.local|\.local:\d+|brok\.absolute|/v1/action")
WRITES = re.compile(r"-X\s*['\"]?(POST|PUT|PATCH|DELETE)|--request\s+['\"]?(POST|PUT|PATCH|DELETE)|curl[^\n|;]*\s(-d|-F|--data\S*|--form)\b"
                    r"|\.(post|put|patch|delete)\(\s*[fr]?['\"]?\w*[:/{+]|method\s*=\s*['\"](POST|PUT|PATCH|DELETE)|urlopen\([^)]*,\s*data\s*=|brok\.fetch\([^)]*POST", re.I)

RUN_COMMAND = {"name": "run_command", "description": "Chạy lệnh bash trong container. Mỗi lần là một phiên mới, thư mục làm việc là /tmp/brok/work.",
               "parameters": {"type": "object", "required": ["command"], "properties": {
                   "command": {"type": "string"},
                   "timeout_sec": {"type": "integer", "description": "mặc định 60, tối đa 90"}}}}
RUN_PYTHON = {"name": "run_python", "description": "Chạy một script Python 3 trong container; dùng print để xem kết quả. Script không giữ biến giữa các lần gọi. "
              "Có sẵn module brok (brok.read(path), brok.cells(path)) và openpyxl; các thư viện khác xem danh sách ở đầu phần xem trước.",
              "parameters": {"type": "object", "required": ["code"], "properties": {
                  "code": {"type": "string"},
                  "timeout_sec": {"type": "integer", "description": "mặc định 60, tối đa 90"}}}}


# A screen task may be done only through pictures of the screen, mouse and keyboard; the organisers remove a team that finds another way in.
# So a script there may compute and handle the files of the task, and nothing else: no network, no other programs, no look at the machine.
AROUND_THE_SCREEN = re.compile(r"gui\.local|\.local\b|localhost|127\.0\.0\.1|\.gui_token|\bxdotool\b|\bimport\s+-window|\bDISPLAY\b|subprocess|os\.(?:system|popen|exec|spawn|walk|listdir|scandir)"
                               r"|\bsocket\b|urllib|requests\b|http\.client|httpx|sqlite|psutil|ctypes|importlib|__import__|\bglob\b|\bbrok\.(?:sh|fetch|get|page|rows|all_rows|tables|site)\b", re.I)
ABSOLUTE = re.compile(r"(?<=['\"])/(?:app|tmp|srv|opt|var|etc|home|root|usr|proc|data|mnt|run|dev|sys|lib)\b[\w./-]*|open\(\s*['\"](/[^'\"]*)")
OPEN_TO_SCREEN_TASKS = ("/app/files", "/app/output", f"{HOME}/work", f"{HOME}/img")


def writes_to_site(code: str) -> bool:
    return bool(LOCAL_HOST.search(code) and WRITES.search(code))


async def _run(box: Container, state: State, inner: str, seconds) -> ToolResult:
    limit = state.config.tool_output_chars
    seconds = max(5, min(state.config.command_timeout, int(seconds or 60)))
    out = f"{HOME}/out/{next(box.numbers)}.txt"
    head, tail = int(limit * 0.7), int(limit * 0.3)
    # Output goes to a file first, so that a flood of text or a background process cannot block the harness.
    command = (f"mkdir -p {HOME}/out {HOME}/work; cd {HOME}/work; export PYTHONPATH={HOME} PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8; "
               f"timeout -k 3 {seconds} {inner} > {out} 2>&1 < /dev/null; code=$?; size=$(wc -m < {out}); "
               f"if [ \"$size\" -le {limit} ]; then cat {out}; else python3 -c \"import sys; t=open('{out}',errors='replace').read(); "
               f"sys.stdout.write(t[:{head}]+'\\n...[đã cắt; toàn văn {out}, '+str(len(t))+' ký tự]...\\n'+t[-{tail}:])\"; fi; exit $code")
    code, text = await box.exec(command, seconds + 15)
    note = {0: "", 124: f"\n[quá {seconds} giây, đã dừng]"}.get(code, f"\n[mã thoát {code}]")
    return ToolResult((text.strip() or "(không in gì)") + note, ok=code == 0)


def _refuse(state: State, code: str) -> ToolResult | None:
    if state.kind == "web" and writes_to_site(code):
        return ToolResult("Không chạy: gửi dữ liệu lên phần mềm chỉ được làm bằng http_request, để tránh gửi trùng. Script chỉ dùng để đọc.", ok=False)
    if state.kind == "screen" and (AROUND_THE_SCREEN.search(code) or any(not (m[1] or m[0]).startswith(OPEN_TO_SCREEN_TASKS) for m in ABSOLUTE.finditer(code))):
        return ToolResult("Không chạy: bài này chỉ được làm qua màn hình, bằng công cụ gui (point thang 0-1000), kể cả mở tài liệu có liên kết trên phần mềm. "
                          "run_python ở đây chỉ để tính toán và đọc, ghi tệp trong /app/files, /app/output.", ok=False)
    return None


async def run_command(box: Container, state: State, command: str, timeout_sec: int = 60) -> ToolResult:
    if refused := _refuse(state, command):
        return refused
    done = await _run(box, state, f"bash -c {shlex.quote(command)}", timeout_sec)
    return ToolResult(MONTH_FIRST + done.text, done.ok) if month_first(command) else done


MONTH_FIRST = ("[CHÚ Ý: script giữ kỳ dưới dạng cặp (tháng, năm). So sánh hay sắp xếp cặp đó thì sai khi qua năm: (10, 2026) đứng sau (5, 2027). "
               "Đổi sang (năm, tháng) rồi chạy lại nếu script có so sánh trước/sau.]\n")


def month_first(code: str) -> bool:
    """Months kept as (month, year): such pairs compare wrongly across a new year, and a check written the same way agrees."""
    month = re.search(r"\(\\d(?:\{1,2\}|\+)\)[^()\n]{0,12}\(\\d\{4\}\)", code)
    pair = re.search(r"int\(\w+(?:\.group\(1\)|\[1\])\)\s*,\s*int\(\w+(?:\.group\(2\)|\[2\])\)", code)
    return bool(month and pair and re.search(r">=|<=|sorted\(|\.sort\(", code))


async def run_python(box: Container, state: State, code: str, timeout_sec: int = 60) -> ToolResult:
    if refused := _refuse(state, code):
        return refused
    script = f"{HOME}/work/script_{next(box.numbers)}.py"
    await box.put(code, script)
    done = await _run(box, state, f"python3 {script}", timeout_sec)
    return ToolResult(MONTH_FIRST + done.text, done.ok) if month_first(code) else done


__all__ = ["RUN_COMMAND", "RUN_PYTHON", "run_command", "run_python", "writes_to_site"]
