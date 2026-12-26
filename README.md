# Brok Assistant: AI agent xử lý office tasks

**Bản thử nghiệm 1.3.0rc4** · nhánh optimization/verified-execution · nền 1.2 cd23948

[Kiểm toán, cấu hình và hướng dẫn chạy lại](docs/optimization.md) · [Bản thảo báo cáo](docs/report/technical-draft.md)

RC4 đã qua 255/255 kiểm thử ngoại tuyến. Trong [100 bài tự tạo trên GitHub Codespaces](benchmarks/office100/README.md), RC3 đạt 37/100 và RC4 đạt 100/100, gồm 20/20 biến thể dự phòng. [Kết quả từng bài](docs/measurements/office-100.csv) đo khả năng thực thi với lệnh, mã giải và nhận dạng theo kịch bản. Chưa có điểm thi VNPT cho RC4.

RC3 đã qua 230/230 kiểm thử ngoại tuyến. Trên [sáu bài tự tạo, mỗi bài ba biến thể](docs/office-six.md) chạy trong GitHub Codespaces, RC2 đạt 6/18 và RC3 đạt 18/18. Lời gọi mô hình và kết quả nhận dạng ảnh dùng kịch bản cố định. Mục tiêu 95+ cần kiểm chứng bằng bộ chấm chính thức. Giữ nguyên bộ kit, kết quả đã chạy và tệp đóng gói.

A bilingual (Vietnamese–English) AI agent that plans, executes and checks office tasks, built for VNPT AI Hackathon 2026, Track 2: The Builder.

> [!NOTE]
> Bảng dưới đây ghi số liệu lịch sử của đội. Chi tiết tại mục [Đã thử đến đâu](#đã-thử-đến-đâu).

![Toàn cảnh agent: máy của đội, gateway VNPT và container của từng bài](docs/images/tong-quan.png)

## Chạy agent

Cần bộ kit của ban tổ chức (tải ở portal), Docker, Python 3.12 và `.env.team` trong thư mục kit. Agent không cần thêm thư viện nào ngoài `harbor==0.27.0` mà kit đã cài.

```bash
cd <thư mục kit>
ln -s <thư mục repo>/brok_agent brok_agent        # để kit tìm thấy agent

# Thử một bài mẫu (bài mẫu có chấm điểm)
track2 run -p tasks/examples/<tên bài> --agent-import-path brok_agent.agent:BrokAgent -o jobs --job-name thu1

# Xem điểm, thời gian, token
python <thư mục repo>/scripts/summary.py jobs/thu1
```

Sau khi xác minh CLI của bộ kit và thử đủ bài mẫu, dùng mã mới chưa từng chạy trong biến BATCH.

```bash
track2 batch run --batch-id "$BATCH" --agent-import-path brok_agent.agent:BrokAgent -n 1
track2 submit pack "$BATCH"
```

- Mỗi `batch-id` chỉ dùng một lần. Không mở ra sửa file ZIP, sửa là 0 điểm.
- **Nên chạy `-n 1`.** Đội từng quan sát khoảng 20 lượt gọi và 200 nghìn token mỗi phút chung cho ba mô hình. Xác nhận lại hạn mức và chu kỳ cấp mới với BTC. Token của V Pro bị tính nặng hơn khoảng 1,6 lần (đo ngày 26/12/2026). Chạy `-n 2` thì hai bài phải chờ nhau, bài dài dễ hết 10 phút.
- Batch dừng giữa chừng thì chạy tiếp bằng `track2 batch resume "$BATCH"`.
- Đổi cấu hình khi thử: thêm `--ak tên=giá_trị`, ví dụ `--ak model_files=pro`. Danh sách nằm trong `brok_agent/config.py`.

Kiểm thử không cần Docker và không gọi mô hình:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Đã thử đến đâu

**Điểm trên cổng nộp bài:** batch `b0001`, bản 1.0, được **80,3**; batch `b0002`, bản 1.1, được **85,5** (8 giờ 50 phút, 36,6 triệu token). Bản 1.2 chưa chạy đủ 100 bài nên chưa có điểm.

### Bản 1.2 (26/12/2026)

Chạy lại 11 bài, phần lớn từng sai hoặc hết giờ ở batch `b0002`, hai bài cùng lúc. Bài công khai không có bộ chấm: kết quả là so với các batch trước và tự kiểm từ tài liệu của đề, không phải điểm chính thức.

| Bài công khai | Batch `b0002` | Bản 1.2 | Thời gian |
| --- | --- | --- | --- |
| `d1.duyet-phieu-chi-gui.s0105` | hết bước, chưa làm gì | làm đủ 2 phiếu | 296 s |
| `d1.nhap-kho-theo-giao-hang.s0106` | hết giờ | làm xong, giống `b0001` | khoảng 270 s |
| `d3.don-thu-muc-chung.s0100` | gán nhầm tệp | khớp cách tính riêng, 16 tệp | 450 s |
| `d3.don-thu-muc-chung.s0102` | xong | cùng kết quả | 335 s |
| `d3.phan-tich-nhat-ky.s0100` | đếm sai số lỗi | đúng theo dòng ✓ | khoảng 360 s |
| `d4.xem-tim-hoa-don.s0103` | hết bước | điền và lưu đủ 4 ô | 135 s |
| `d5.chon-nha-cung-cap.s0103` | loại hết ứng viên | chọn được và gửi thư | 259 s |
| `d5.doi-chieu-ba-ben.s0100` | từ chối nhầm một phiếu | duyệt đúng cả 4 | 339 s |
| `d6.han-muc-cong-no.s0100` | hết bước | đúng cả 3 đơn (lần đầu hết lượt gọi, tự chạy lại) | 447 s |
| `d6.hoan-tien.s0105` | gửi khoản đã quá hạn | chỉ gửi khoản còn hạn | 190 s |
| `d3.khoi-phuc-sao-luu.s0100` | trộn chuỗi sao lưu cũ | chỉ dùng chuỗi mới nhất (lần đầu còn sai, sửa thêm rồi đúng) | 257 s |

Sáu bài khác loại chạy thêm để tìm lỗi mới: `d2.duyet-thanh-toan-ncc.s0100`, `d4.tim-hoa-don.s0100`, `d6.ap-dung-ma-giam-gia.s0103` giống hoặc tốt hơn batch trước; `d5.ho-so-du-thau.s0104` và `d4.hoa-don-viet-tay.s0102` lần đầu lộ lỗi, sửa rồi chạy lại thì đúng (216 s và 76 s); `d6.duyet-nghi-phep.s0100` xong trong khoảng 310 s, trước là 503 s.

| Bài mẫu có bộ chấm | Điểm | Thời gian | Bản 1.1 |
| --- | --- | --- | --- |
| `d1.tra-cuu-doanh-so` | 1.0 | 236 s | 276–509 s |
| `d2.tra-nhieu-ma` | 1.0 | 38 s | 168 s |
| `d3.chuyen-du-lieu-cu` | 1.0 | 330 s | 230 s |
| `d6.huy-doi-don` | 1.0 | 130 s | 202 s |

Mỗi bài mẫu chỉ chạy một lần, chung lượt gọi với bài khác.

### Bản 1.1 (25/12/2026)

Chạy lại khoảng 40 bài công khai, đủ các loại hay sai. Bài công khai không có bộ chấm: kết quả dưới đây là so với batch `b0001` và tự tính tay từ tài liệu của đề, không phải điểm chính thức.

| Bài công khai | Batch `b0001` | Bản 1.1 | Thời gian |
| --- | --- | --- | --- |
| `d5.cap-nhat-thong-tin-khach.s0100` | hết giờ | làm đủ mọi việc | 378 s |
| `d6.han-muc-cong-no.s0113` | xong nhưng chưa thao tác trên phần mềm | đúng cả 3 đơn | 496 s |
| `d6.han-muc-cong-no.s0100` | hết giờ | làm đủ mọi việc | 492 s |
| `d3.sua-cau-hinh.s0101` | sai 2 chỗ | khớp cách tính tay | 364 s |
| `d3.don-thu-muc-chung.s0100` | sai 4 tệp | khớp cách tính tay | 347 s |
| `d3.ra-soat-du-lieu-ca-nhan.s0100` | tìm được 11 tệp | tìm được 25 tệp | 451 s |
| `d4.hoa-don-viet-tay.s0100` | đọc nhầm một chữ | đọc đúng | 225 s |
| `d6.cong-tac-phi.s0100` | xong | cùng kết quả | 237 s |
| `d6.duyet-nghi-phep.s0100` | xong | cùng kết quả | 503 s |

Lần chạy đầu của `d6.duyet-nghi-phep.s0100` bằng bản 1.1 bị hết giờ khi chạy song song với bài khác; chạy một mình thì xong. Bài màn hình vẫn là phần dễ hết giờ nhất.

Bài mẫu có bộ chấm, chạy bằng bản 1.1:

| Bài mẫu | Điểm | Thời gian |
| --- | --- | --- |
| `d1.tra-cuu-doanh-so` | 1.0 cả 3 lần sau khi sửa (trước đó 0.375 hai lần) | 276–509 s |
| `d2.tra-nhieu-ma` | 1.0 | 168 s |
| `d3.chuyen-du-lieu-cu` | 1.0 | 230 s |
| `d6.huy-doi-don` | 1.0 | 202 s |

### Bản 1.0 (24/12/2026)

Chạy thật với mô hình VNPT ngày 24/12/2026, mỗi bài một lần trừ khi ghi khác. Bài `d2`, `d3`, `d6` chạy đúng ảnh gốc của đề và container không có mạng ra ngoài:

| Bài | Loại | Kết quả | Thời gian | Token |
| --- | --- | --- | --- | --- |
| Mẫu `d1.tra-cuu-doanh-so` | web | 1.0 | 451 s | 433 nghìn |
| Mẫu `d2.tra-nhieu-ma` | Excel | 1.0 cả 4 lần | 49–64 s | 20–25 nghìn |
| Mẫu `d3.chuyen-du-lieu-cu` | tệp | 1.0 | 157 s | 224 nghìn |
| Mẫu `d6.huy-doi-don` | web | 1.0 | 166 s | 159 nghìn |
| Công khai `d4.xem-bao-cao` | màn hình | làm xong, không có bộ chấm | 408 s | 181 nghìn |
| Công khai `d2.duyet-chi-quy` | màn hình | làm xong, không có bộ chấm | 406 s | 236 nghìn |
| Công khai `d6.duyet-nghi-phep` (quy chế tự viết thay bản gốc) | desktop | đúng cả 2 đơn | 485 s | 469 nghìn |
| 3 ảnh hóa đơn tự tạo | ảnh | đúng cả 3 | 68 s | 29 nghìn |
| Bài tự tạo: hóa đơn trong PDF quét, ảnh nằm ngang, ảnh PNG, quy định trong Word, không có mạng | ảnh, tài liệu | đúng cả 3 | 82 s | 58 nghìn |

Lần đầu bài `d1.tra-cuu-doanh-so` chỉ được 0.375, vì agent bỏ sót phiếu hoàn tiền của tháng trước lập sau ngày khóa sổ. Bản 1.0 đã sửa bằng lời hướng dẫn chung, không ghi đáp án riêng cho bài nào.

Chưa thử, hoặc chưa đủ để kết luận:

- Hai bài mẫu `d4` và `d5` đạt 1.0 với bản 1.0 trên Codespace của đội, chưa chạy lại với bản 1.1 và 1.2.
- Đủ 100 bài với bản 1.2. Các lỗi đã sửa nằm ở mục 21 đến 74 trong `nhat-ky.md`.
- Các bài màn hình khi container không có mạng. `openpyxl` đi kèm agent nên bài Excel không cần tải gì; thư viện phụ (pandas, python-docx, pdfplumber) chỉ được cài khi có mạng.
- Mô hình Pro đôi lúc treo. Sau 10 giây im lặng agent hỏi thêm một lượt giống hệt và dùng câu trả lời đến trước; cả hai cùng im lặng thì chuyển sang Swift.

## Cấu trúc thư mục

```text
vnpt-ai-hackathon-office-agent/
├── brok_agent/            code của agent, phần đội nộp
│   ├── agent.py           lớp BrokAgent, vòng lặp 5 bước
│   ├── planner.py         xem trước máy làm việc và lập kế hoạch
│   ├── checker.py         kiểm tra kết quả bằng mã và bằng người đọc thứ hai
│   ├── conversation.py    lịch sử hội thoại, bỏ ảnh cũ, rút gọn khi dài
│   ├── llm.py             gọi gateway VNPT, thử lại, chờ khi hết lượt
│   ├── trajectory.py      ghi trajectory.json sau mỗi lượt gọi
│   ├── config.py          trần thời gian, token, chọn mô hình
│   ├── prompts/           lời hướng dẫn cho mô hình
│   ├── container/brok.py  chương trình phụ chép vào container của bài
│   ├── container/libs/    openpyxl mang sẵn, cài được khi container không có mạng
│   └── tools/             công cụ của agent và recall tra lại bằng chứng
│       ├── shell.py       run_command, run_python
│       ├── documents.py   read_document, write_output
│       ├── images.py      view_image, read_images
│       ├── web.py         http_request
│       └── screen.py      gui
├── tests/                 kiểm thử từng module, không gọi mô hình
├── scripts/summary.py     tổng hợp điểm, thời gian, token
├── docs/                  thiết kế PDF, sơ đồ draw.io, chỗ cho báo cáo kỹ thuật
├── requirements.txt       phiên bản harbor của bộ kit
├── nhat-ky.md             nhật ký lỗi, đọc trước khi làm
├── .gitignore             chặn khóa, bộ kit và kết quả chạy
└── README.md
```

Công cụ kết thúc là `finish`: nó báo đã làm xong, rồi `agent.py` cho kiểm tra lại.

## Mỗi phần nối với nhau thế nào

```mermaid
flowchart LR
  A["agent.py<br/>điều khiển"] --> P["planner.py<br/>lập kế hoạch"]
  A --> T["tools/<br/>làm việc"]
  A --> C["checker.py<br/>kiểm tra"]
  A --> J["trajectory.py<br/>ghi nhật ký"]
  P --> L["llm.py<br/>gọi mô hình"]
  A --> L
  C --> L
  L --> G(["Gateway VNPT"])
  T --> D(["Container của bài"])
  C --> D
```

Chỉ `llm.py` được gọi gateway.

## Không đưa lên GitHub

| Thứ | Lý do |
| --- | --- |
| `api-keys.json`, `.env.team` | Chứa khóa API của đội |
| Bộ kit và `tasks/` của ban tổ chức | Sửa nhầm đề thì bài đó 0 điểm. Để kit ở thư mục riêng ngoài repo |
| `jobs/`, file `.zip` | Kết quả chạy phải giữ nguyên, sửa là vi phạm thể lệ |

`.gitignore` đã chặn các mục này, nhưng vẫn nên xem lại `git status` trước mỗi lần commit.

## Cách làm chung

Đọc [nhật ký lỗi](nhat-ky.md) trước khi làm. Gặp lỗi mới thì ghi thêm vào đó.

1. Tạo nhánh riêng cho mỗi gói việc, ví dụ `feature/screen`.
2. Mở pull request vào `main` và nhờ một người khác đọc.
3. Muốn góp ý cấu trúc thì mở Issue.
