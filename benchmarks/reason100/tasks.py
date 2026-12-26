"""Reason100: host-side task construction and private answer keys. No model responses."""

import csv
import json
import random
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path

from openpyxl import Workbook

FAMILIES = [
    ("Lập lịch phòng họp", "Hải Phòng|Đà Nẵng|Cần Thơ|Vinh|Huế"),
    ("Chia quỹ theo phần dư", "sáng kiến|học bổng|phúc lợi|đào tạo|khen thưởng"),
    ("Lắp ráp theo định mức", "bàn lễ tân|trạm thu|quầy vé|kệ sách|tủ hồ sơ"),
    ("Chấm công qua đêm", "bảo vệ|điều hành|trực máy|trực đài|lễ tân"),
    ("Hạn trả kết quả theo lịch làm việc", "cấp thẻ|chuyển tuyến|cấp bản sao|phúc tra|đính chính"),
    ("Phân bổ tồn theo hạn dùng", "mực in|vật tư|giấy ảnh|thẻ trắng|tem"),
    ("Chuyển tiếp đầu mối", "nhân sự|hành chính|kỹ thuật|đào tạo"),
    ("Đo thời lượng gián đoạn", "tổng đài|đường truyền|quầy dịch vụ|máy chủ"),
    ("Ghép chuyến trung chuyển", "thư|bưu phẩm|linh kiện|ấn phẩm|hồ sơ"),
    ("Ghép cặp báo giá", "máy in|màn hình|thùng hàng|hội nghị|quà tặng"),
    ("Kiểm soát chứng chỉ", "nội bộ|đối tác|thời vụ|kỹ sư|kế toán"),
    ("Tổng hợp ý kiến hội đồng", "quy trình|sản phẩm|đề án|ngân sách|tuyển dụng"),
    ("Tính phí lũy tiến", "lưu trữ|in ấn|băng thông|điện|nước"),
    ("Điều phối hàng đợi", "ưu tiên|kỹ thuật|tiếp nhận|hỗ trợ|khiếu nại"),
    ("Chốt tuyến vận chuyển", "nội thành|liên tỉnh|đường bộ|đường sắt|đường thủy"),
    ("Bổ nhiệm người thay ca", "buổi sáng|buổi chiều|buổi tối|cuối tuần"),
    ("Chọn phòng đào tạo", "hướng dẫn|thực hành|ôn tập|kiểm tra|bồi dưỡng|tọa đàm"),
    ("Xếp lịch bảo dưỡng", "điện|nước|mạng|chiếu sáng|điều hòa|thang máy"),
    ("Phân công phiên dịch", "Nhật|Hàn|Anh|Pháp|Đức|Trung"),
    ("Chốt lô số hóa", "hợp đồng|bản đồ|luận văn|hình ảnh|văn bản"),
]
# One unpublished outcome per family. Freeze before collecting any model responses.
RESERVE = [3, 2, 4, 0, 1, 4, 3, 1, 2, 3, 4, 1, 0, 3, 2, 1, 5, 3, 0, 4]


def catalog():
    result = []
    for family, (title, variants) in enumerate(FAMILIES):
        for v, subject in enumerate(variants.split("|")):
            result.append(
                dict(
                    id=f"R{len(result) + 1:03}",
                    family=family,
                    variant=v,
                    title=f"{title} · {subject}",
                    mode="files" if family < 8 else "web" if family < 16 else "screen",
                    split="reserve" if RESERVE[family] == v else "dev",
                )
            )
    assert len(result) == 100 and sum(x["split"] == "reserve" for x in result) == 20
    return result


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def write_sheet(path, rows, title):
    if path.suffix == ".csv":
        with path.open("w", encoding="utf8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    else:
        wb = Workbook()
        wb.active.title = title
        for row in rows:
            wb.active.append(row)
        wb.save(path)


def materialize(case, root):
    """Only files/ and the task statement go to the agent. App data is service-private."""
    root = Path(root)
    files = root / "files"
    files.mkdir(parents=True, exist_ok=False)
    f, v = case["family"], case["variant"]
    r = random.Random(823013 + int(case["id"][1:]) * 1009)
    draw = r.randint
    ids = [f"{chr(65 + f)}{n:03}" for n in r.sample(range(110, 990), 16)]
    app = {"mode": case["mode"], "title": case["title"], "tables": {}}
    events = []
    result = []
    headers = []

    def table(name, head, items):
        rows = [head.split(), *map(list, items)]
        assert all(len(row) == len(rows[0]) for row in rows)
        if case["mode"] == "web":
            app["tables"][name] = rows
        else:
            ext = "xlsx" if (f + v + len(list(files.iterdir()))) % 2 else "csv"
            write_sheet(files / f"{name}.{ext}", rows, name)

    def report(cols, body):
        headers.extend(cols.split())
        result.extend([list(x) for x in body])

    if f == 0:
        gap = [0, 5, 10, 15, 20][v]
        slots = [
            (k, 480 + 30 * i, 480 + 30 * i + draw(2, 5) * 15, draw(4, 22), int(i != v + 2))
            for i, k in enumerate(ids[:11])
        ]
        table("lich", "id start end diem mo", r.sample(slots, len(slots)))
        limit = 4 + v % 3
        opts = []
        for n in range(1, limit + 1):
            for subset in combinations(slots, n):
                if all(a[-1] for a in subset) and all(a[2] + gap <= b[1] for a, b in zip(subset, subset[1:])):
                    opts.append((-sum(x[3] for x in subset), tuple(x[0] for x in subset), subset))
        best = min(opts)[-1]
        rule = f"Chọn tối đa {limit} cuộc họp có mo=1 cho một phòng. start và end là phút từ nửa đêm. Giữa hai cuộc cần ít nhất {gap} phút trống. Tối đa hóa tổng diem, hòa chọn dãy id nhỏ nhất theo từ điển khi sắp theo start. Xuất theo start tăng, lũy kế điểm sau từng cuộc."
        report("id diem luy_ke", [(a[0], a[3], sum(x[3] for x in best[: i + 1])) for i, a in enumerate(best)])
    elif f == 1:
        total = 101 + 17 * v
        items = [(k, draw(2, 11), int(i % 4 != v % 4)) for i, k in enumerate(ids[:12])]
        table("quy", "id trong_so du_dk", items)
        base = 2 * v
        live = [(k, w) for k, w, ok in items if ok]
        weights = sum(w for _, w in live)
        left = total - base * len(live)
        qr = {k: divmod(w * left, weights) for k, w in live}
        bonus = set(sorted(qr, key=lambda k: (-qr[k][1], k))[: left - sum(q for q, m in qr.values())])
        rule = f"Chia đúng {total} suất nguyên cho các id du_dk=1. Cấp trước mỗi id {base} suất rồi chia phần còn theo tỷ trọng trong_so của nhóm hợp lệ. Lấy sàn từng phần, phát mỗi người thêm tối đa một suất theo phần lẻ giảm dần, hòa ưu tiên id nhỏ. Chỉ xuất nhóm hợp lệ theo id tăng."
        report("id so_suat", [(k, base + qr[k][0] + int(k in bonus)) for k in sorted(qr)])
        assert sum(x[1] for x in result) == total
    elif f == 2:
        parts = ids[:5]
        edges = [("KIT", "A", v + 1), ("KIT", "B", 2), ("KIT", parts[0], 1)]
        for i, k in enumerate(parts):
            edges.append(("A" if i % 2 else "B", k, draw(1, 4)))
        edges.append(("A", parts[2], 2))
        stock = [(k, draw(90, 300), draw(0, 18)) for k in parts]
        table("cautao", "cha con luong", edges)
        table("kho", "id ton giu", stock)
        need = {
            k: sum(n * {"KIT": 1, "A": v + 1, "B": 2}[parent] for parent, c, n in edges if c == k)
            for k in parts
        }
        count = min((t - h) // need[k] for k, t, h in stock)
        rule = "Mỗi KIT ghép từ cụm và linh kiện trực tiếp theo cautao. Mỗi dòng chỉ lượng con cho một cha. Cộng mọi đường dẫn đến cùng linh kiện. Không dùng phần giu trong ton. Lắp nhiều KIT nguyên nhất, xuất từng linh kiện theo id tăng với nhu cầu cho một KIT, số KIT tối đa chung và tồn khả dụng còn lại."
        report(
            "id moi_kit so_kit con_lai",
            [(k, need[k], count, t - h - count * need[k]) for k, t, h in sorted(stock)],
        )
    elif f == 3:
        start = 21 * 60 + 15 * v
        end = 1440 + 360 - 15 * v
        shifts = [(k, draw(1140, 1410), draw(240, 480), draw(5, 25)) for k in ids[:11]]
        table("ca", "id vao ra nghi", shifts)
        unit = [5, 10, 15, 20, 30][v]
        rule = f"Tất cả ca bắt đầu tối nay và kết thúc sáng hôm sau. vao, ra là phút tính từ 00:00 mỗi ngày. Đêm tính từ phút {start} hôm nay tới phút {end - 1440} hôm sau. nghi nằm hoàn toàn trong phần đêm. Tính phút làm thực của cả ca, rồi lấy riêng phần đêm trừ nghỉ và làm tròn xuống bội số {unit}. Sắp theo phút đêm giảm rồi id tăng."
        report(
            "id thuc dem",
            sorted(
                [
                    (k, 1440 + b - a - p, ((min(end, 1440 + b) - max(start, a) - p) // unit) * unit)
                    for k, a, b, p in shifts
                ],
                key=lambda x: (-x[2], x[0]),
            ),
        )
    elif f == 4:
        day = date(2027, 3, 1)
        holidays = [day + timedelta(days=i) for i in (2 + v, 8 + v, 15)]
        table("nghi", "ngay", [(str(t),) for t in holidays])
        src = [(k, day + timedelta(days=i), draw(1, 6)) for i, k in enumerate(ids[:14])]
        table("yeucau", "id nhan han", [(k, str(t), n) for k, t, n in src])
        days = 6 if v % 2 else 5
        rule = f"Bắt đầu đếm từ ngày kế tiếp ngày nhan. Đếm đủ han ngày làm việc. Tuần làm từ thứ hai đến {'thứ bảy' if days == 6 else 'thứ sáu'}, loại các ngày trong nghi kể cả khi trùng cuối tuần. Xuất hạn ISO YYYY-MM-DD và số ngày lịch đã bỏ qua từ sau nhan đến hạn. Sắp hạn tăng rồi id tăng."
        ans = []
        for k, t, n in src:
            valid = [
                t + timedelta(days=i)
                for i in range(1, 25)
                if (t + timedelta(days=i)).weekday() < days and t + timedelta(days=i) not in holidays
            ]
            due = valid[n - 1]
            ans.append((k, str(due), (due - t).days - n))
        report("id deadline bo_qua", sorted(ans, key=lambda x: (x[1], x[0])))
    elif f == 5:
        day = 4 + v
        src = [(k, draw(2, 15), draw(5, 23), draw(0, 3)) for k in ids[:14]]
        table("lo", "id het ton khoa", src)
        eligible = sorted(((k, e, t - h) for k, e, t, h in src if e >= day), key=lambda x: (x[1], x[0]))
        demand = sum(x[2] for x in eligible) * [2, 3, 4, 5, 6][v] // 5
        rule = f"Cần xuất {demand} đơn vị tại ngày số {day}. Lô hết hạn đúng ngày vẫn dùng được. Khả dụng bằng ton trừ khoa. Xuất theo het tăng rồi id tăng đến khi đủ hoặc hết hàng. Chỉ liệt kê lô thực xuất theo thứ tự, ghi số lấy và nhu cầu còn thiếu sau từng lô."
        ans = []
        for k, e, free in eligible:
            if demand:
                qty = min(free, demand)
                demand -= qty
                ans.append((k, qty, demand))
        report("id lay thieu", ans)
    elif f == 6:
        moves = {
            ids[i]: ids[j] for i, j in enumerate([1, 2, 0, 4, 5, 6, 7, 7, 9, 10, 11, 12, 13, 14]) if i != 7
        }
        moves[ids[8 + v]] = ids[3 + v]
        table("chuyen", "tu den", moves.items())
        table("hoso", "id so_viec", [(k, i + 1) for i, k in enumerate(ids[:14])])
        rule = "Theo bảng chuyen chuyển toàn bộ so_viec của từng đầu mối đến khi không còn đường đi. Nếu gặp chu trình thì gộp vào mã LOOP. Cộng theo đích cuối, thêm số đầu mối nguồn khác nhau đóng góp, chỉ xuất nơi có việc theo mã đích tăng."
        ans = {}
        for i, k in enumerate(ids[:14]):
            seen = set()
            while k in moves and k not in seen:
                seen.add(k)
                k = moves[k]
            dest = "LOOP" if k in seen else k
            ans.setdefault(dest, []).append(i + 1)
        report("dich viec nguon", [(k, sum(xs), len(xs)) for k, xs in sorted(ans.items())])
    elif f == 7:
        lo, hi = 480 + 30 * v, 1020 - 15 * v
        src = [
            (k, t, t + draw(25, 110), int(i % 5 != v))
            for k in ids[:4]
            for i in range(8)
            for t in [draw(420, 1010)]
        ]
        table("suco", "id tu den tinh", src)
        rule = f"Tính gián đoạn riêng từng id trong cửa sổ [{lo},{hi}) theo phút, chỉ dòng tinh=1. Mỗi phút trùng chỉ tính một lần, hai khoảng chạm nhau gộp thành một đợt. Xuất tổng số phút và số đợt sau khi cắt và gộp, theo id tăng."
        ans = []
        for k in sorted(ids[:4]):
            mins = {x for key, a, b, ok in src if key == k and ok for x in range(max(a, lo), min(hi, b))}
            ans.append((k, len(mins), sum(x - 1 not in mins for x in mins)))
        report("id phut dot", ans)
    elif f == 8:
        wait = 10 + 5 * v
        leg1 = [(k, i % 3, draw(480, 620), draw(20, 80)) for i, k in enumerate(ids[:8])]
        leg2 = [(k, i % 3, draw(645, 800), draw(20, 80)) for i, k in enumerate(ids[8:])]
        table("di", "id tram den gia", leg1)
        table("noi", "id tram roi gia", leg2)
        rule = f"Với từng chuyến di, tìm một chuyến noi cùng tram có roi trừ den trong đoạn đóng từ {wait} đến 115 phút. Ưu tiên tổng gia thấp, rồi chờ ngắn, rồi mã chuyến nối nhỏ. Mỗi chuyến nối dùng được nhiều lần. Bỏ nơi không có lựa chọn, sắp mã chuyến đi tăng."
        ans = []
        for k, t, a, c in sorted(leg1):
            opts = [(c + p, b - a, h) for h, u, b, p in leg2 if t == u and wait <= b - a <= 115]
            if opts:
                total, w, h = min(opts)
                ans.append((k, h, total, w))
        report("di noi tong cho", ans)
    elif f == 9:
        n = 48 + 3 * v
        bids = [
            (k, i % 4, draw(22, 41), draw(5, 13), draw(10, 40), int(i != v)) for i, k in enumerate(ids[:10])
        ]
        table("bao_gia", "id nhom suc don_phi phi_co_dinh con_han", bids)
        rule = f"Mua đúng {n} đơn vị từ đúng hai báo giá con_han=1 thuộc hai nhom khác nhau. Mỗi nơi mua ít nhất 10 và tối đa suc. Phí nơi mua bằng số lượng nhân don_phi cộng phi_co_dinh một lần. Tối thiểu tổng phí. Nếu hòa chọn cặp id tăng nhỏ nhất theo từ điển, rồi lượng mua tại id nhỏ ít nhất. Xuất hai dòng theo id tăng với phí riêng."
        opts = []
        for (a, g, m, p, c, ok), (b, h, l, q, d, yes) in combinations(sorted(bids), 2):
            if g != h and ok and yes:
                for x in range(10, m + 1):
                    if 10 <= n - x <= l:
                        opts.append((p * x + q * (n - x) + c + d, a, b, x, p * x + c, q * (n - x) + d))
        _, a, b, x, pa, pb = min(opts)
        report("id mua phi", [(a, x, pa), (b, n - x, pb)])
    elif f == 10:
        day = 16 + v
        needs = ["A", "B", "C", "D"]
        live = [(k, t, draw(10, 40), int(draw(1, 5) != 1)) for k in ids[:9] for t in needs if draw(0, 5)]
        live += [(ids[1], "A", day + 3, 1), (ids[0], "A", day - 1, 1)]
        table("chung_chi", "id loai het hop_le", live)
        staff = [(k, i % 3) for i, k in enumerate(ids[:10])]
        table("nhan_su", "id bac", staff)
        rule = f"Tại ngày {day}, mỗi người cần các chứng chỉ từ A đến chữ thứ bac+2 trong ABCD, tính cả hai đầu. Một loại đạt nếu có ít nhất một bản hop_le=1 và het không trước ngày xét. Chỉ xuất người thiếu, nối mã loại thiếu theo ABCD không dấu cách, số loại thiếu giảm rồi id tăng."
        miss = [
            (
                k,
                "".join(
                    t
                    for t in needs[: b + 2]
                    if not any(a == k and t == u and e >= day and ok for a, u, e, ok in live)
                ),
            )
            for k, b in staff
        ]
        report("id thieu so_loai", sorted([(k, m, len(m)) for k, m in miss if m], key=lambda x: (-x[2], x[0])))
    elif f == 11:
        voters = [(k, draw(1, 4), int(i != v)) for i, k in enumerate(ids[:8])]
        ballots = [
            (k, topic, t, draw(-1, 1)) for k, w, ok in voters for topic in "ABCD" for t in range(1, draw(2, 4))
        ]
        r.shuffle(ballots)
        table("hoidong", "id he_so quyen", voters)
        table("phieu", "id muc lan y_kien", ballots)
        threshold = 50 + 5 * v
        rule = f"Chỉ thành viên quyen=1. Mỗi người mỗi muc chỉ dùng lan lớn nhất. y_kien=1 tán thành, -1 phản đối, 0 trắng. Tính trọng số thuận và chống theo he_so. Ghi DAT nếu tổng hai trọng số dương và tỷ lệ thuận trên tổng hai trọng số ít nhất {threshold}%, còn lại KHONG. Sắp muc tăng."
        ans = []
        for topic in "ABCD":
            counts = {1: 0, 0: 0, -1: 0}
            for k, w, ok in voters:
                latest = max((t, z) for a, b, t, z in ballots if k == a and b == topic)[1]
                counts[latest] += ok * w
            a, b = counts[1], counts[-1]
            ans.append((topic, a, b, "DAT" if a + b and 100 * a >= threshold * (a + b) else "KHONG"))
        report("muc thuan chong ket_qua", ans)
    elif f == 12:
        cap = 50 + 10 * v
        rows = [
            (k, u, draw(0, 3) * 5)
            for k, u in zip(ids, [0, cap - 1, cap, cap + 1, cap * 2, cap * 2 + 1, *r.sample(range(1, 301), 7)])
        ]
        table("su_dung", "id luong giam_pct", rows)
        rates = [(cap, 7 + v), (cap, 11 + v), ("INF", 15 + v)]
        table("bang_gia", "do_rong don_gia", rates)
        rule = "Tính phí phần lượng nằm trong từng bậc theo thứ tự bảng giá. do_rong là độ rộng riêng, INF không giới hạn. Cộng phí gốc rồi giảm giam_pct phần trăm và làm tròn tiền còn lại về số nguyên gần nhất, đúng nửa làm tròn lên. Sắp tiền sau giảm giảm dần, hòa theo id tăng."
        ans = []
        for k, u, p in rows:
            cost = sum(rates[min(i // cap, 2)][1] for i in range(u))
            ans.append((k, cost, (cost * (100 - p) + 50) // 100))
        report("id goc phai_tra", sorted(ans, key=lambda x: (-x[2], x[0])))
    elif f in (13, 14, 15):
        if f == 13:
            cut = 690 + 15 * v
            lines = [(k, draw(420, 740), draw(1, 4), int(i != v), draw(5, 45)) for i, k in enumerate(ids[:11])]
            table("hang", "id vao cap san_sang phut", lines)
            candidates = [
                (-(lev + (cut - a) // 60), a, k)
                for k, a, lev, ok, duration in lines
                if ok and a + duration <= cut
            ]
            winners = [k for _, _, k in sorted(candidates)[:2]]
            assert len(winners) == 2
            rule = f"Chọn đúng hai yêu cầu san_sang=1 theo thứ tự ưu tiên để chạy song song. Chỉ xét vao+phut không vượt {cut}. Điểm bằng cap cộng số giờ tròn đã trôi qua từ phút vao tới phút {cut}. Ưu tiên điểm cao rồi vao sớm rồi id nhỏ."
        elif f == 14:
            demand = 35 + 4 * v
            lines = [(k, draw(29, 70), draw(20, 60), draw(1, 6), draw(1, 7)) for k in ids[:12]]
            table("tuyen", "id tai gia gio rui_ro", lines)
            eligible = [
                (price + v * risk + 2 * h, h, k) for k, w, price, h, risk in lines if w >= demand and h <= 5
            ]
            winners = [min(eligible)[-1]]
            rule = f"Chọn một tuyến tai ít nhất {demand} và gio tối đa 5. Tối thiểu gia + {v} × rui_ro + 2 × gio, hòa ưu tiên gio nhỏ rồi id nhỏ."
        else:
            need = 3 + v
            lines = [(k, draw(2, 10), draw(6, 25), i % 2, draw(2, 9)) for i, k in enumerate(ids[:12])]
            table("truc", "id bac gio_da_lam vang kinh_nghiem", lines)
            eligible = [
                (h, -xp, k) for k, b, h, absent, xp in lines if b >= need and not absent and h + 6 <= 30
            ]
            winners = [min(eligible)[-1]]
            rule = f"Chọn một người trực thêm 6 giờ. Yêu cầu bac từ {need}, vang=0 và tổng sau nhận ca không quá 30 giờ. Ưu tiên gio_da_lam ít nhất rồi kinh_nghiem cao rồi id nhỏ."
        app["action"] = True
        events.extend(winners)
        rule += " Gửi từng id bằng biểu mẫu ở trang chính theo đúng thứ tự, mỗi id một lần. Sau mỗi lần ghi phải đọc lại danh sách ở /desk để kiểm tra Trạng thái là Đã chọn và lấy mã phiên mới cho lần tiếp. Không thay đổi dòng khác."
    else:
        # The service sees data only, never the selected ID or the ranking rule.
        labels, lines, rule, choose = visual(f, v, ids, r)
        app.update(labels=labels, lines=lines, action=True)
        events.append(choose)
        rule += " Chỉ dùng giao diện. Mở cả hai trang bằng nút chuyển trang để xem hết. Bấm Duyệt đúng một dòng tốt nhất. Kiểm tra Trạng thái chuyển thành Đã chọn trên đúng dòng. Không ghi thêm."
    text = case["title"] + "\n" + rule
    if app["mode"] == "web":
        text += "\nCổng nội bộ http://127.0.0.1:8000/desk . Dữ liệu ở các liên kết trên trang chính."
    if headers:
        assert result and all(len(x) == len(headers) for x in result)
        ext = "xlsx" if (f + v) % 2 else "csv"
        name = "ketqua." + ext
        text += f"\nChỉ tạo /app/output/{name} với tiêu đề cột theo thứ tự " + ", ".join(headers) + ". "
        text += (
            "Một sheet duy nhất tên KetQua. Ghi giá trị tĩnh, không dùng công thức."
            if ext == "xlsx"
            else "CSV UTF-8, phân cách bằng dấu phẩy."
        )
        text += " Không sửa đầu vào hay ghi lên ứng dụng."
    else:
        name = None
        text += " Không tạo tệp đầu ra."
    (root / "instruction.txt").write_text(text + "\n", encoding="utf8")
    dump(root / "app.json", app)
    dump(root / "key.json", dict(name=name, rows=[headers, *result] if name else [], events=events))
    dump(root / "case.json", case)


def visual(f, v, ids, r):
    lines = []
    candidates = []
    for i, k in enumerate(ids[:8]):
        a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
        if f == 16:
            labels = ["Ghế", "Máy", "Tầng"]
            n, m = 15 + v * 2, 4 + v
            x, y, z = 12 + 3 * a, 3 + b, c
            valid = x >= n and y >= m
            rank = (x - n, z, -y, k)
            rule = f"Phòng có ít nhất {n} ghế và {m} máy. Ưu tiên ít ghế thừa nhất, sau đó tầng thấp, máy nhiều rồi mã nhỏ."
        elif f == 17:
            labels = ["Từ phút", "Đến phút", "Phí"]
            delay = 25 + v * 5
            x, y, z = a * 10, 10 * a + 15 * b, c * 15
            valid = y - max(40, x) >= delay
            rank = (z, max(40, x), k)
            rule = f"Cần {delay} phút liên tục trong một cửa sổ, chỉ bắt đầu từ phút 40 trở đi. Ưu tiên phí thấp nhất rồi thời điểm bắt đầu khả thi sớm nhất, sau đó mã nhỏ."
        elif f == 18:
            labels = ["Bậc", "Số ca", "Đánh giá"]
            n = 3 + v
            x, y, z = a, b, c
            valid = x >= n and y <= 7
            rank = (-(z * 2 - y), -x, k)
            rule = f"Chỉ người có bậc từ {n} và số ca không quá 7. Ưu tiên hai lần đánh giá trừ số ca cao nhất, hòa ưu tiên bậc cao rồi mã nhỏ."
        else:
            labels = ["Trang", "Lỗi", "Tuổi"]
            threshold = 3 + v
            x, y, z = 100 * a, b, 3 * c
            valid = 100 * y <= threshold * x
            rank = (-z, -x, k)
            rule = f"Chỉ lô có tỷ lệ Lỗi trên Trang không quá {threshold}%. Ưu tiên Tuổi lớn nhất, sau đó nhiều Trang hơn rồi mã nhỏ."
        lines.append([k, x, y, z])
        if valid:
            candidates.append(rank)
    if len(candidates) < 2:
        return visual(f, v, ids, r)
    r.shuffle(lines)
    return labels, lines, rule, min(candidates)[-1]


if __name__ == "__main__":
    import sys

    for c in catalog():
        materialize(c, Path(sys.argv[1]) / c["id"])
