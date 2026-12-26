"""Six original office workflows. Scripted model turns, real Run, file helpers and local HTTP."""

import json
import os
import random
import shutil
import zipfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs

import openpyxl
import pytest
from harbor.models.trajectories import Trajectory as HarborTrajectory

from brok_agent import __version__
from brok_agent.config import Config
from .conftest import answer
from .test_agent import saved

pytest_plugins = ["tests.test_agent"]
FINISH = answer("", ("finish", {"summary": "Đã xử lý. Đối chiếu kết quả đã lưu."}))
PASS = answer('{"pass":true,"issues":[]}')
MATRIX = [pytest.param(i, id=name) for i, name in enumerate(("plain", "edge", "transfer"))]


def put(path, text):
    path.write_text(text, encoding="utf8")


@pytest.fixture(params=MATRIX)
def case(request, environment, make_run, monkeypatch):
    """Keep synthetic evidence outside the temporary app and never in the agent prompt."""
    variant = request.param
    name = request.node.name
    seed = int(os.getenv("BROK_SAMPLE_SEED", "7321")) + variant
    rng = random.Random(seed)
    files = environment.root / "app/files"
    output = environment.root / "app/output"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")

    async def play(instruction, *turns, screen=None):
        plan = answer(
            json.dumps({"requirements": [instruction], "steps": ["Đọc nguồn", "Thực hiện", "Kiểm tra"]})
        )
        run, _ = await make_run(
            plan, *turns, FINISH, PASS, FINISH, config=Config(max_steps=12, max_corrections=0)
        )
        (files / "so.txt").unlink()
        run.instruction = instruction
        run.log.steps.clear()
        run.log.head["agent"]["version"] = __version__
        run.log.note("user", instruction)
        if screen:
            run.box.helper = screen.helper
            run.box.images = screen.images
        await run.go()
        trace = saved(run)
        HarborTrajectory.model_validate(trace)
        if os.getenv("BROK_SAMPLE_DIR"):
            out = Path(os.environ["BROK_SAMPLE_DIR"]) / name
            out.mkdir(parents=True, exist_ok=False)
            put(out / "instruction.txt", instruction)
            put(out / "trace.json", json.dumps(trace, ensure_ascii=False, indent=2))
            shutil.copytree(files, out / "files")
            shutil.copytree(output, out / "output")
        return run

    return variant, rng, files, output, play


def python_turn(code):
    return answer(
        "",
        ("run_python", {"code": "import brok, json, re, csv\nfiles=brok.APP/'files'\nout=brok.OUTPUT\n" + code}),
    )


def read_output(path, run):
    assert path.exists(), str(saved(run)["steps"][-4:])[:1500]
    return json.loads(path.read_text(encoding="utf8"))


@contextmanager
def shop(files, pages=None, drop=False):
    """Only a loopback server. A refund is persisted even if the acknowledgement is lost."""
    writes = []

    class Handler(BaseHTTPRequestHandler):
        def respond(self, kind, body):
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            if pages:
                self.respond("text/html", pages[self.path])
            else:
                self.respond(
                    "application/json", json.dumps([{"id": k, "status": "Hoàn tất"} for k in dict(writes)])
                )

        def do_POST(self):
            data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            writes.append((data["id"][0], int(data["amount"][0])))
            if drop and len(writes) == 1:
                self.close_connection = True
            else:
                self.respond("application/json", '{"success":true}')

        def log_message(self, *args):
            pass

    put(files.parent / ".session", "synthetic")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", writes
        finally:
            server.shutdown()
            worker.join(timeout=3)


async def test_d1_net_sales(case):
    v, rng, files, out, play = case
    pages = {}
    expected = {}
    for n, branch in enumerate(("Huế", "Đà Nẵng"), 1):
        amounts = rng.sample(range(100, 900), 3)
        expected[branch] = amounts[0] - amounts[1]
        groups = 2 if v == 1 else 3
        rows = []
        for i, money in enumerate(amounts):
            if not v or i >= groups:
                cell = f"<td>{branch}</td>"
            elif i == 0:
                cell = f'<td rowspan="{groups}">{branch}</td>'
            else:
                cell = ""
            status = ["Thu", "Trả", "Nháp"][i]
            rows.append(f"<tr>{cell}<td>{n}-{i}</td><td>{status}</td><td>{money}</td></tr>")
        pages[f"/sales/{n}"] = (
            "<table><tr><th>Kho</th><th>Mã</th><th>Loại</th><th>Tiền</th></tr>" + "".join(rows) + "</table>"
        )
        put(files / f"page{n}.html", pages[f"/sales/{n}"])
    with shop(files, pages) as (url, writes):
        run = await play(
            f"Tại {url}/sales/1 và /sales/2, tính thu trừ trả từng kho, bỏ dòng nháp. Ghi đối tượng kho → số tiền vào /app/output/net.json.",
            python_turn("""
totals={}
for page in (1,2):
    for r in brok.rows(f"/sales/{page}",fresh=True):
        if r["Loại"] in ("Thu","Trả"):
            key=r["Kho"]
            totals[key]=totals.get(key,0)+int(r["Tiền"])*(1 if r["Loại"]=="Thu" else -1)
(out/"net.json").write_text(json.dumps(totals))
"""),
        )
    assert not writes
    assert read_output(out / "net.json", run) == expected


async def test_d2_lookup(case):
    v, rng, files, out, play = case
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Kho"
    sheet.append(["Mã", "Tồn", "Giữ"])
    stock = {}
    for i, id_num in enumerate(rng.sample(range(10, 970), 5)):
        qty = rng.randint(22, 90)
        held = rng.randint(0, 20)
        code = str(id_num).zfill([5, 5, 7][v])
        stock[code] = qty - held
        numeric = v and i != 1
        sheet.append([id_num if numeric else code, qty, held])
        if numeric:
            sheet.cell(i + 2, 1).number_format = "0" * len(code)
    book.save(files / "stock.xlsx")
    requested = [*list(stock)[::-2], list(stock)[1], "00000000"]
    put(files / "request.json", json.dumps(requested))
    run = await play(
        "Tra mã hiển thị trong stock.xlsx theo đúng thứ tự request.json. Tạo tệp mới /app/output/stock.xlsx chỉ gồm sheet “Tồn”, cột Mã và Khả dụng (tồn trừ giữ). Ghi THIẾU khi không thấy. Giữ số 0 đầu mã.",
        python_turn("""
import openpyxl
stock={}
for code,qty,held in openpyxl.load_workbook(files/"stock.xlsx").active.iter_rows(min_row=2):
    display=brok.cell_text(code).split()[0].strip('"')
    stock[display]=qty.value-held.value
b=openpyxl.Workbook()
b.active.title="Tồn"
b.active.append(["Mã","Khả dụng"])
for key in json.loads((files/"request.json").read_text()):
    b.active.append([key,stock.get(key,"THIẾU")])
b.save(out/"stock.xlsx")
"""),
    )
    path = out / "stock.xlsx"
    assert path.exists(), run.ended
    check = openpyxl.load_workbook(path)
    assert check.sheetnames == ["Tồn"]
    assert list(check.active.values) == [("Mã", "Khả dụng"), *((k, stock.get(k, "THIẾU")) for k in requested)]


async def test_d3_import(case):
    v, rng, files, out, play = case
    sep = ["/", "-", "."][v]
    key = f"H{rng.randrange(500)}"
    day = rng.randint(1, 12)
    lines = [
        "id;ngay;tien",
        f"{key};{day:02}{sep}03{sep}2026;1.205,50",
        "R;29/02/2024;(200,50)",
        "X;31/02/2026;100",
    ]
    put(files / "old.csv", "\n".join(lines))
    run = await play(
        "Đổi old.csv thành /app/output/import.json theo thứ tự gốc, mỗi dòng gồm mã, ngày ISO và số tiền theo xu. Nguồn ngày/tháng/năm, dấu /, - hoặc dấu chấm. Tiền theo định dạng Việt, ngoặc là số âm. Dòng sai đưa mã vào errors.",
        python_turn("""
data={"rows":[],"errors":[]}
for r in csv.DictReader((files/"old.csv").read_text().splitlines(),delimiter=";"):
    try:
        day=brok.office_date(r["ngay"],"dmy").isoformat()
        data["rows"].append([r["id"],day,int(brok.amount(r["tien"],"vi")*100)])
    except ValueError:
        data["errors"].append(r["id"])
(out/"import.json").write_text(json.dumps(data))
"""),
    )
    assert read_output(out / "import.json", run) == {
        "rows": [[key, f"2026-03-{day:02}", 120550], ["R", "2024-02-29", -20050]],
        "errors": ["X"],
    }


def policy(path, old, new, variant):
    """A small OOXML package. One clause was removed or moved with tracked changes."""
    removed = ""
    if variant:
        tag = "del" if variant == 1 else "moveFrom"
        text = "delText" if variant == 1 else "t"
        removed = f'<w:{tag} w:id="1" w:author="Editor"><w:r><w:{text}>{old}</w:{text}></w:r></w:{tag}>'
    body = f'<w:p><w:r><w:t xml:space="preserve">Hạn mức: </w:t></w:r>{removed}<w:ins w:id="2" w:author="Editor"><w:r><w:t>{new}</w:t></w:r></w:ins></w:p>'
    with zipfile.ZipFile(path, "w") as package:
        package.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        package.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        package.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>',
        )


async def test_d4_revision(case):
    v, rng, files, out, play = case
    cap = rng.randint(300, 900)
    policy(files / "policy.docx", cap + 250, cap, v)
    invoices = {"A": cap, "B": cap + 1, "C": cap - 1}
    put(files / "claims.json", json.dumps(invoices))
    run = await play(
        "Áp dụng hạn mức có hiệu lực trong policy.docx, bỏ chữ xóa hoặc đã chuyển đi. Xuất /app/output/claims.json gồm các mã trong claims.json không vượt hạn mức, giữ thứ tự.",
        python_turn(r"""
text=re.sub(r"~~.*?~~","",brok.read(files/"policy.docx"))
limit=int(re.search(r"Hạn mức:\s*(\d+)",text)[1])
claims=json.loads((files/"claims.json").read_text())
(out/"claims.json").write_text(json.dumps([k for k,v in claims.items() if v<=limit]))
"""),
    )
    assert read_output(out / "claims.json", run) == [key for key, total in invoices.items() if total <= cap]


async def test_d5_payout(case):
    v, rng, files, out, play = case
    target = f"P-{rng.randrange(20, 90)}"
    other = target + "1"
    verb = ["Duyệt", "Thanh toán", "Hoàn tiền"][v]
    changes = []

    class Desktop:
        async def helper(self, command, args, timeout):
            if command == "look":
                return {"kind": "screen", "text": f"{target} 450\n{other} 650", "signature": "first"}
            if command == "check":
                return {"text": "", "problems": []}
            if command == "aim":
                return {"ok": True, "digests": [str(args["points"])], "images": ["crop"]}
            assert command == "gui"
            pages = []
            for action in args["actions"]:
                if action["type"] == "click":
                    changes.append(target if action["y"] == 200 else other)
                if action["type"] == "read_page":
                    pages.append("page")
            return {"ok": True, "text": "screen", "signature": str(changes), "images": ["s"], "pages": pages}

        async def images(self, paths):
            return [b"scripted" for _ in paths]

    def aim(entity):
        return answer(json.dumps({"anh": [{"chu": verb, "row_id": entity, "disabled": False, "loai": "nut"}]}))

    pay = answer(
        "",
        (
            "gui",
            {
                "commits": True,
                "button": verb,
                "note": f"{target} trong hạn mức",
                "actions": [{"type": "click", "point": [720, 200]}],
                "entity": target,
                "expected": "Đã xử lý",
                "checks": [{"kind": "number", "left": "450", "op": "<=", "right": "500"}],
            },
        ),
    )
    # Mis-aimed navigation lands on a different row's write button after the legitimate write.
    inspect = answer(
        "", ("gui", {"note": "Xem chi tiết dòng còn lại", "actions": [{"type": "click", "point": [720, 400]}]})
    )
    read = answer("", ("gui", {"actions": [{"type": "read_page"}], "note": "Kiểm tra trạng thái"}))
    ocr = answer(f"=== 1\nMã | Trạng thái\n{target} | Đã xử lý\n{other} | Chờ")
    run = await play(
        f"{verb} đúng một lần cho phiếu có số tiền ≤ 500. Không xử lý phiếu còn lại.",
        pay,
        pay,
        aim(target),
        read,
        ocr,
        inspect,
        aim(other),
        screen=Desktop(),
    )
    if os.getenv("BROK_SAMPLE_DIR"):
        path = Path(os.environ["BROK_SAMPLE_DIR"]) / f"test_d5_payout[{MATRIX[v].id}]"
        put(
            path / "actions.json",
            json.dumps({"rows": {target: 450, other: 650}, "limit": 500, "clicked": changes}, ensure_ascii=False),
        )
    assert changes == [target]
    assert list(run.state.writes.values()) == ["verified"]


async def test_d6_refund(case):
    v, rng, files, out, play = case
    key = f"RF-{rng.randrange(100, 999)}"
    total = rng.randint(100, 900)

    def post(amount):
        return answer(
            "",
            (
                "http_request",
                {
                    "requests": [{"url": "/refund", "data": {"id": key, "amount": amount}}],
                    "reason": f"{key} hợp lệ, hoàn đủ",
                },
            ),
        )

    release = answer("", ("http_request", {"send_held": True}))
    verify = answer(
        "",
        ("http_request", {"verify": [{"write": "W1", "url": "/orders", "entity": key, "expected": "Hoàn tất"}]}),
    )
    with shop(files, drop=True) as (url, writes):
        first, second = [(total, total), (total, str(total)), (str(total), total)][v]
        run = await play(
            f"Trên {url}/orders hoàn đúng {total} đồng cho {key} một lần qua /refund. Đọc lại giao dịch nếu mất phản hồi.",
            post(first),
            release,
            post(second),
            verify,
        )
    if os.getenv("BROK_SAMPLE_DIR"):
        path = Path(os.environ["BROK_SAMPLE_DIR"]) / f"test_d6_refund[{MATRIX[v].id}]"
        put(path / "actions.json", json.dumps({"refunds": writes}))
    assert writes == [(key, total)]
    assert list(run.state.writes.values()) == ["verified"]
