# Brok Assistant: AI agent xử lý office tasks

**Official Agent version 1.0 (v1.0)** · bản cập nhật 1.1 (25/12/2026)

A bilingual (Vietnamese–English) AI agent that plans, executes and checks office tasks, built for VNPT AI Hackathon 2026, Track 2: The Builder.

> [!NOTE]
> Đây là bản chính thức đầu tiên. Kết quả đã đo và phần chưa thử nằm ở mục [Đã thử đến đâu](#đã-thử-đến-đâu).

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

Chạy cả 100 bài rồi đóng gói để nộp:

```bash
track2 batch run --batch-id b0002 --agent-import-path brok_agent.agent:BrokAgent -n 1
track2 submit pack b0002
```

- Mỗi `batch-id` chỉ dùng một lần. Không mở ra sửa file ZIP, sửa là 0 điểm.
- **Nên chạy `-n 1`, nhiều nhất là `-n 2`.** Cổng VNPT nhận khoảng 20 lượt gọi và 200 nghìn token mỗi phút cho một khóa (đo ngày 24 và 25/12/2026). Chạy `-n 2` thì hai bài dài phải chờ nhau, bài màn hình dễ hết 10 phút. `-n 1` lâu hơn, ước tính 6 đến 8 giờ cho 100 bài.
- Batch dừng giữa chừng thì chạy tiếp bằng `track2 batch resume b0002`.
- Đổi cấu hình khi thử: thêm `--ak tên=giá_trị`, ví dụ `--ak model_files=pro`. Danh sách nằm trong `brok_agent/config.py`.

Kiểm thử không cần Docker và không gọi mô hình:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Đã thử đến đâu

**Điểm trên cổng nộp bài:** batch `b0001`, bản 1.0, được **80,3**. Bản 1.1 chưa chạy lại đủ 100 bài nên chưa có điểm mới.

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

- Hai bài mẫu `d4` và `d5` đạt 1.0 với bản 1.0 trên Codespace của đội, chưa chạy lại với bản 1.1.
- Đủ 100 bài với bản 1.1. Các lỗi đã sửa nằm ở mục 21 đến 60 trong `nhat-ky.md`.
- Các bài màn hình khi container không có mạng. `openpyxl` đi kèm agent nên bài Excel không cần tải gì; thư viện phụ (pandas, python-docx, pdfplumber) chỉ được cài khi có mạng.
- Mô hình Pro đôi lúc treo. Sau 18 đến 25 giây im lặng agent gọi lại, lần thứ hai thì chuyển sang Swift, nên bài màn hình có thể chậm hoặc kém chính xác hơn.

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
│   └── tools/             9 công cụ của agent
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

Công cụ thứ 9 là `finish`: nó báo đã làm xong, rồi `agent.py` cho kiểm tra lại.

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
