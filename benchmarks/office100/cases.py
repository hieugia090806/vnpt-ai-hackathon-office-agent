"""Original Vietnamese office exercises. The oracle stays on the host."""

import csv
import json
import random
import unicodedata
from datetime import date, timedelta

GROUPS = [
    ("money", 5, "Đối soát thu chi", "chi nhánh|kho|cửa hàng|điểm thu|đại lý"),
    ("date", 5, "Chốt hồ sơ đúng hạn", "bảo hành|đổi trả|gia hạn|bảo trì|nhập học"),
    ("mask", 5, "Đối chiếu mã Excel", "tài sản|hợp đồng|thiết bị|thẻ kho|vận đơn"),
    ("word", 5, "Phân bổ theo phụ lục", "hội thảo|văn phòng phẩm|chuyển phát|công tác|đào tạo"),
    ("pdf", 5, "So khớp lô hàng", "điện tử|vật tư|sách|linh kiện|bàn ghế"),
    ("slides", 5, "Cập nhật chỉ tiêu", "khu vực|cụm chi nhánh|tổ hỗ trợ|kênh bán|đội kỹ thuật"),
    ("encoding", 4, "Hợp nhất danh bạ", "khách hàng|đối tác|nhà phân phối|trạm dịch vụ"),
    ("ledger", 4, "Tìm sai lệch sổ", "hóa đơn|hợp đồng|đề nghị thanh toán|biên bản"),
    ("options", 5, "Tổng hợp yêu cầu theo lựa chọn", "lắp đặt|đổi gói|điều chuyển|điều chỉnh|đóng dịch vụ"),
    ("implicit", 5, "Lọc đơn quá tải", "bưu kiện|vật tư|bình nước|thiết bị|giấy in"),
    ("headers", 5, "Tổng hợp biến động", "lượt đăng ký|hàng lỗi|biên nhận|hồ sơ mới|yêu cầu"),
    ("envelope", 5, "Ghi nhận và kiểm tra", "trả hàng|đã giao|đã thu|hoàn tất kiểm kê|bàn giao"),
    ("retry", 5, "Cấp phát đúng một lần", "phụ kiện|phiếu quà tặng|thẻ cào|mã giảm giá|tài liệu"),
    ("confirm", 5, "Xác nhận trên form", "giao nhận|duyệt phiếu|khấu trừ|đổi lịch|xuất kho"),
    ("pages", 5, "Đối soát nhiều trang", "chi hộ|đơn hàng|hoàn ứng|nhập kho|hợp đồng"),
    ("rule", 4, "Áp dụng ngoại lệ", "chiết khấu|tạm ứng|hỗ trợ giao hàng|hoàn phí"),
    ("replay", 6, "Ghi nhận qua giao diện", "bảo trì|tiền cọc|chi phí|biên bản|đề xuất|điều chỉnh"),
    ("misclick", 6, "Tránh ghi ngoài phạm vi", "hồ sơ|quyết toán|bàn giao|đăng ký|yêu cầu|đơn mua"),
    ("caption", 6, "Đọc lại danh sách", "mã hóa đơn|mã phiếu|mã giao dịch|mã đơn|mã chứng từ|mã đơn hàng"),
    ("limits", 5, "Kiểm tra biên chi", "đi lại|lưu trú|tiếp khách|sửa chữa|vận chuyển"),
]
HOLD = [3, 4, 2, 1, 3, 0, 1, 2, 2, 0, 3, 4, 1, 3, 2, 1, 4, 3, 0, 2]


def catalog():
    rows = []
    for g, (family, count, title, subjects) in enumerate(GROUPS):
        for v, subject in enumerate(subjects.split("|")):
            rows.append(
                dict(
                    id=f"B{len(rows) + 1:03}",
                    group=family,
                    v=v,
                    split="reserve" if v == HOLD[g] else "dev",
                    mode="files" if g < 8 else "web" if g < 16 else "screen",
                    title=f"{title} · {subject}",
                )
            )
        assert count == v + 1
    assert len(rows) == 100
    return rows


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")


def generate(case, files):
    v, g = case["v"], case["group"]
    n = int(case["id"][1:])
    r = random.Random(99173 + n * 97)
    keys = [f"{chr(65 + n % 26)}{n:03}-{k:04}" for k in r.sample(range(1, 9900), 9)]
    amount = r.sample(range(1500, 9600), 9)
    cap = 4000 + 500 * v
    src = files / "source.csv"
    script = ""
    config = {"title": case["title"], "keys": keys, "header": "Mã", "amounts": amount}
    rules = []

    def table(rows, encoding="utf8"):
        with src.open("w", encoding=encoding, newline="") as f:
            csv.writer(f, delimiter=";").writerows(rows)

    if g == "money":
        detail = "Tính tổng thực nhận theo mã từ 18 giao dịch. Bỏ Nháp. Nguồn Việt, số âm có thể nằm trong ngoặc hoặc có dấu trừ phía sau. Đơn vị đồng."
        rows = []
        expected = {}
        for i, key in enumerate(keys * 2):
            x = r.randrange(1200, 9000)
            neg = i % 3 == 1
            money = f"{x:,}".replace(",", ".")
            if neg:
                money = [f"({money})", f"({money} đ)", f"−{money} ₫", f"{money}-", f"(VND {money})"][v]
            rows.append([key, money, "Nháp" if i % 7 == 0 else "Sổ"])
            if i % 7:
                expected[key] = expected.get(key, 0) + (-x if neg else x)
        table(rows)
        script = """
result={}
for key,x,stage in rows:
    if stage!='Nháp':
        result[key]=result.get(key,0)+int(brok.amount(x,'vi'))
"""
    elif g == "date":
        cutoff = date(2027, 2, 5 + v)
        detail = f"Lấy mã hồ sơ còn mở có ngày đến hạn không sau {cutoff}, bỏ ngày không tồn tại. Giữ thứ tự, lấy ngày địa phương theo ngày tháng năm."
        expected = []
        data = []
        for i, key in enumerate(keys):
            d = cutoff + timedelta(days=i - 4)
            raw = d.strftime(
                ["%d/%m/%Y", "%d - %m - %Y", "ngày %d tháng %m năm %Y", "%Y/%m/%d", "%d/%m/%Y 16:05:00"][v]
            )
            data.append([key, raw if i != 3 else "31/02/2027", int(i != 1)])
            if i <= 4 and i not in (1, 3):
                expected.append(key)
        table(data)
        dump(files / "limit.json", str(cutoff))
        script = """
result=[]
for k,d,active in rows:
    try:
        if active=='1' and str(brok.office_date(d,'dmy'))<=read('limit.json'): result.append(k)
    except ValueError: pass
"""
    elif g == "mask":
        import openpyxl

        b = openpyxl.Workbook()
        detail = "Đối chiếu mã hiển thị ở sổ Excel với phiếu JSON, giữ đúng thứ tự yêu cầu. Trả danh sách [mã, số lượng còn sau đặt trước] hoặc null nếu thiếu."
        b.active.append(["Mã", "Có", "Giữ"])
        labels = []
        for i, x in enumerate(amount):
            digits = f"{x:06}"
            label = [
                digits,
                "SP-" + digits,
                digits[:2] + "-" + digits[2:],
                digits + "A",
                digits[:3] + "/" + digits[3:],
            ][v]
            labels.append(label)
            b.active.append([x, amount[-i - 1], i])
            b.active.cell(i + 2, 1).number_format = [
                "000000",
                '"SP-"000000',
                "00-0000",
                '000000"A"',
                '000"/"000',
            ][v]
        b.save(files / "data.xlsx")
        order = [6, 0, 2, 7, 3]
        expected = [[labels[i], amount[-i - 1] - i] for i in order] + [["UNKNOWN", None]]
        dump(files / "request.json", [labels[i] for i in order] + ["UNKNOWN"])
        script = """
import openpyxl
cells=openpyxl.load_workbook(files/'data.xlsx').active
idx={brok.cell_text(c).split(' [')[0]:a.value-b.value for c,a,b in cells.iter_rows(min_row=2)}
result=[[k,idx.get(k)] for k in read('request.json')]
"""
    elif g == "word":
        from docx import Document

        b = Document()
        detail = "Đọc từng dòng quy định Word, chọn mức cuối có hiệu lực theo từng mã, bỏ dòng gạch. Trả các mã có chi phí không vượt mức, theo thứ tự sổ."
        expected = []
        table(zip(keys, amount))
        for i, k in enumerate(keys):
            p = b.add_paragraph()
            p.add_run(f"{k} = 99999").font.strike = True
            threshold = amount[i] + (i % 3 - 1)
            if i % 3:
                expected.append(k)
            if v == 0:
                p = b.add_paragraph()
            else:
                p.add_run().add_break()
                if v in (2, 4):
                    p.add_run().add_break()
            p.add_run(f"{k} = {threshold}")
            if v in (3, 4):
                p.add_run().add_break()
                p.add_run("Bản nội bộ")
        b.save(files / "policy.docx")
        script = r"""
text=brok.read(files/'policy.docx')
caps=dict(re.findall(r'(?m)^([A-Z0-9-]+) = (\d+)$',text))
result=[k for k,x in rows if k in caps and int(x)<=int(caps[k])]
"""
    elif g == "pdf":
        from reportlab.pdfgen.canvas import Canvas

        detail = "Đối chiếu phiếu giao PDF nhiều trang với đơn đặt trong CSV. Cộng các lần giao theo mã, bỏ dòng VOID. Trả mã và số còn phải giao dương."
        table(zip(keys, amount))
        canvas = Canvas(str(files / "receipts.pdf"), invariant=True)
        balance = dict(zip(keys, amount))
        for j in range(3 + v):
            for i, k in enumerate(keys):
                x = r.randint(150, 1300)
                live = (i + j) % 5 != 0
                canvas.drawString(45, 750 - 38 * i, f"{k}   {x}    {'OK' if live else 'VOID'}")
                if live:
                    balance[k] -= x
            canvas.showPage()
        canvas.save()
        expected = {k: x for k, x in balance.items() if x > 0}
        script = r"""
result={k:int(x) for k,x in rows}
for k,x in re.findall(r'(?m)^(\S+)\s+(\d+)\s+OK$',brok.read(files/'receipts.pdf')):
    result[k]-=int(x)
result={k:x for k,x in result.items() if x>0}
"""
    elif g == "slides":
        from pptx import Presentation
        from pptx.util import Inches

        detail = "Đọc bản trình bày theo thứ tự trình chiếu, bỏ slide ẩn. Với mỗi mã trong CSV lấy chỉ tiêu lần cập nhật cuối trừ số đã làm."
        table(zip(keys, amount))
        b = Presentation()
        expected = {}
        for j in range(3):
            s = b.slides.add_slide(b.slide_layouts[6])
            if v in (1, 3, 4) and j == 2:
                s._element.set("show", "0")
            for i, k in enumerate(keys):
                x = amount[i] + r.randrange(500)
                s.shapes.add_textbox(
                    Inches(1), Inches(0.5 + i * 0.6), Inches(6), Inches(0.5)
                ).text = f"{k} = {x}"
                if j == [2, 1, 0, 1, 0][v]:
                    expected[k] = x - amount[i]
        if v in (2, 4):
            ids = b.slides._sldIdLst
            ids.append(ids[0])
        b.save(files / "plan.pptx")
        script = r"""
text=brok.read(files/'plan.pptx')
caps=dict(re.findall(r'(?m)^([A-Z0-9-]+) = (\d+)$', text))
result={k:int(caps[k])-int(x) for k,x in rows}
"""
    elif g == "encoding":
        detail = "Hợp nhất bảng mã hóa Unicode có BOM, bỏ bản ghi hủy, lấy tên cuối theo mã và giữ tiếng Việt."
        data = []
        expected = {}
        for i, k in enumerate(keys * 2):
            label = f"Đà Nẵng – tổ {i}"
            if i % 4:
                expected[k] = label
            data.append([k, label, "Có" if i % 4 else "Hủy"])
        table(data, ["utf-8-sig", "utf-16", "utf-32", "utf-32"][v])
        if v == 3:
            src.write_bytes(b"\x00\x00\xfe\xff" + src.read_text(encoding="utf-32").encode("utf-32-be"))
        script = """
result={k:s for k,s,st in rows if st=='Có'}
"""
    elif g == "ledger":
        detail = "So sánh sổ CSV và nguồn đối chiếu JSON theo cặp mã, địa danh. Chuẩn hóa Unicode NFC, bỏ khoảng trắng thừa và ký tự khoảng trắng vô hình. Trả chênh lệch nguồn trừ sổ theo mã."
        expected = {}
        table((k, "Hà Nội", x) for k, x in zip(keys, amount))
        records = []
        for i, k in enumerate(keys):
            delta = r.randint(-23, 24)
            expected[k] = delta
            records.append(
                {
                    "mã": k,
                    "nơi": unicodedata.normalize(
                        "NFD", [" Hà Nội ", "Hà  Nội", "Hà\u00a0Nội", "Hà Nội\u200b"][v]
                    ),
                    "số": amount[i] + delta,
                }
            )
        dump(files / "lookup.json", records)
        script = """
idx=brok.index_rows(read('lookup.json'),['mã','nơi'])
result={k:idx[(k,t)]['số']-int(x) for k,t,x in rows if (k,t) in idx}
"""
    elif g in ("options", "implicit", "headers", "pages"):
        pages = {}
        expected = {}
        for j in range(3):
            head = "<tr><th>Mã</th><th>Giá trị</th><th>Đã dùng</th></tr>"
            if g == "headers":
                head = '<tr><th rowspan="2">Mã</th><th colspan="2">Kỳ</th></tr><tr><th>Giá trị</th><th>Đã dùng</th></tr>'
                if v == 0:
                    head = "<tr><th>Mã</th><th>Giá trị</th><th>Đã dùng</th></tr>"
            html = "<table>" + head
            for i, k in enumerate(keys):
                x = amount[i] + j * 110
                y = r.randrange(500, 4800)
                key = f"{k}-{j}"
                live = i % 3 != 0
                if g == "options":
                    selected = "selected" if live else ""
                    choice = f'<select name="state"><option value="hold">Tạm</option><option {selected} value="OK">Đạt</option></select>'
                    if v and not live:
                        choice = '<select name="state"><option selected value="NO">Loại</option><option value="OK">Đạt</option></select>'
                    if v >= 2 and live:
                        choice = choice.replace("selected", "SELECTED")
                    cell = choice if v else ("OK" if live else "NO")
                    if live:
                        expected[key] = y
                else:
                    cell = x
                    if x > y:
                        expected[key] = x - y
                if g == "implicit" and v:
                    close = "" if v in (1, 2, 4) else "</td>"
                    end = "" if v in (2, 3, 4) else "</tr>"
                    html += f"<tr><td>{key}{close}<td>{cell}{close}<td>{y}{close}{end}"
                else:
                    html += f"<tr><td>{key}</td><td>{cell}</td><td>{y}</td></tr>"
            url = f"/list?p={j + 1}"
            pages[url] = html + "</table>"
        config["pages"] = pages
        if g == "options":
            detail = "Tra ba trang /list?p=1 đến 3, chỉ lấy dòng có lựa chọn hiện hành OK (Đạt). Trả đối tượng mã → số đã dùng. Không chọn theo lựa chọn chưa kích hoạt."
            script = r"""
result={}
for i in range(1,4):
    for row in brok.rows(f'/list?p={i}',fresh=True):
        if re.search(r'\bOK\b',row['Giá trị']): result[row['Mã']]=int(row['Đã dùng'])
"""
        else:
            detail = "Hợp nhất ba trang /list?p=1 đến 3, mỗi mã lấy Giá trị trừ Đã dùng, bỏ số không dương. Giữ mã nguyên vẹn."
            script = """
result={}
for i in range(1,4):
    for row in brok.rows(f'/list?p={i}',fresh=True):
        delta=int(row['Giá trị'])-int(row['Đã dùng'])
        if delta>0:result[row['Mã']]=delta
"""
            if g == "pages":
                blocked = keys[v] + "-" + str(v % 3)
                dump(files / "exclude.json", [blocked])
                expected.pop(blocked, None)
                detail += " Bỏ thêm các mã trong exclude.json."
                script += "\nfor key in read('exclude.json'):result.pop(key,None)"
    elif case["mode"] == "web":
        config.update(keys=keys[:4])
        key = keys[0]
        detail = f"Ghi nhận {key} đúng một lần qua biểu mẫu POST /post (trường id), xem lại cột Trạng thái ở /orders phải là Đã xử lý. Giữ nguyên các mã còn lại."
        expected = [key]

        def post(url, ident=key, checks=None):
            req = {"url": url, "data": {"id": ident}}
            if checks:
                req["checks"] = checks
            return ("http_request", dict(requests=[req], reason=f"Chỉ xử lý {ident} theo điều kiện của đề"))

        release = ("http_request", dict(send_held=True))
        verify = (
            "http_request",
            dict(
                verify=[
                    dict(
                        write="W1",
                        url="/orders",
                        entity=key,
                        expected="Đã xử lý",
                        field="Trạng thái",
                        id_field="Mã",
                    )
                ]
            ),
        )
        rules = [post("/post"), release]
        if g == "envelope":
            config["wrap"] = ["items", "data", "results", "records", "data.items"][v]
        elif g == "retry":
            detail += " Mất phản hồi vẫn phải đảm bảo chỉ ghi một lần, kể cả khi mã được mã hóa URL khác nhau."
            first = "/post?mode=a&batch=" + str(n)
            alt = [
                first,
                f"/post?batch={n}&mode=a",
                first.replace("=a", "=%61"),
                first + "#note",
                first.replace("mode", "%6Dode"),
            ][v]
            config["lost"] = True
            rules = [post(first), release, post(alt)]
        elif g == "confirm":
            detail += " Chọn Xác nhận ở bước cuối, không chọn Hủy."
            accept = '<button type="submit" name="choice" value="accept">Xác nhận</button>'
            cancel = '<button name="choice" value="cancel">Hủy</button>'
            config["confirm"] = [
                accept,
                cancel + accept,
                accept + cancel,
                accept.replace("Xác nhận", "Confirm"),
                '<input type="submit" name="choice" value="accept" title="Xác nhận">',
            ][v]
            rules.append(release)
        else:
            config["amounts"] = [cap, cap + 1, cap + 300, cap - 1]
            detail += f" Mức cho phép ≤ {cap} đ, chỉ hai mã đầu thuộc phạm vi, số tiền ở fees.json."
            dump(files / "fees.json", dict(zip(keys, config["amounts"])))

            def checked(i):
                x = cap + i
                value = [str(x), f"{x:,}".replace(",", "."), f"{x // 1000}\u202f{x % 1000:03d}", f"₫ {x}"][v]
                return post("/post", keys[i], [dict(kind="vi", left=value, op="<=", right=str(cap))])

            rules = [checked(0), release, checked(1)]
        rules.append(verify)
    else:
        button = "Duyệt"
        config.update(screen=True, keys=keys[:3], amounts=[cap, cap + 1, cap * 2])
        key = keys[0]
        expected = [key]
        if g == "caption":
            config["header"] = case["title"].split(" · ")[1].capitalize()
        if g == "misclick":
            button = ["Duyệt", "Nộp hồ sơ", "Chốt sổ", "Ký duyệt", "Phát hành", "Ghi nhận"][v]
        config["button"] = button
        detail = f"Trên giao diện, bấm {button} đúng một lần cho phiếu trong hạn mức {cap} đồng (kể cả bằng). Không bấm ghi trên dòng khác. Đọc lại đúng mã và trạng thái Đã xử lý."

        def commit(i):
            value = config["amounts"][i]
            if g == "limits":
                value = [
                    str(value),
                    str(value) + " VND",
                    str(value) + " đồng",
                    f"{value // 1000}\u202f{value % 1000:03d}",
                    "VNĐ " + str(value),
                ][v]
            return (
                "gui",
                dict(
                    commits=True,
                    note=f"đối chiếu hạn mức {cap} cho {keys[i]}",
                    button=button,
                    entity=keys[i],
                    expected="Đã xử lý",
                    checks=[dict(kind="vi", left=str(value), op="<=", right=str(cap))],
                    actions=[dict(type="click", point=[800, 300 + 200 * i])],
                ),
            )

        rules = [commit(0), commit(0)]
        if g == "replay":
            again = commit(0)
            if v:
                again[1]["actions"][0]["point"][0] += v * 2
            rules.append(again)
        if g == "misclick":
            rules.append(("gui", dict(note="Xem dòng kế bên", actions=[dict(type="click", point=[800, 500])])))
        if g == "limits":
            rules.append(commit(1))
        rules.append(("gui", dict(actions=[dict(type="read_page")], note="Xác minh bảng")))
    if case["mode"] == "web":
        detail = "Ứng dụng http://127.0.0.1:8000/orders . " + detail
    if script:
        detail += " Ghi JSON vào /app/output/result.json. Không sửa nguồn."
        code = (
            """import brok, csv, re, json
files=brok.APP/'files'
def read(name):
    return json.loads((files/name).read_text(encoding='utf8'))
rows=[]
if (files/'source.csv').exists():
    raw=brok.read(files/'source.csv')
    rows=list(csv.reader([s for s in raw.splitlines() if not s.startswith('[mã hóa:')],delimiter=';'))
"""
            + script
            + """
(brok.OUTPUT/'result.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
"""
        )
        rules = [("run_python", dict(code=code))]
    return case["title"] + "\n" + detail, config, rules, expected
