# Brok Assistant: AI agent xử lý office tasks

A bilingual (Vietnamese–English) AI agent that plans, executes and checks office tasks, built for VNPT AI Hackathon 2026, Track 2: The Builder.

> [!NOTE]
> Đây là cấu trúc **đề xuất, chưa chốt**. Repo chưa có code. Các thư mục code bên dưới chỉ được tạo khi đội duyệt thiết kế. Tài liệu nằm trong [docs/](docs/README.md).

![Toàn cảnh agent: máy của đội, gateway VNPT và container của từng bài](docs/images/tong-quan.png)

## Cấu trúc thư mục

```text
vnpt-ai-hackathon-office-agent/
├── brok_agent/            code của agent, phần đội nộp
│   ├── agent.py           lớp BrokAgent, vòng lặp 5 bước
│   ├── planner.py         hiểu đề và lập kế hoạch
│   ├── checker.py         kiểm tra kết quả
│   ├── llm.py             gọi gateway VNPT
│   ├── trajectory.py      ghi nhật ký trajectory.json
│   ├── config.py          trần thời gian, token, số lần sửa
│   ├── prompts/           lời hướng dẫn cho mô hình
│   └── tools/             9 công cụ của agent
│       ├── shell.py       run_command, run_python
│       ├── documents.py   read_document, write_output
│       ├── images.py      view_image
│       ├── web.py         http_request
│       └── screen.py      gui_screenshot, gui_action
├── practice_tasks/        bài tập đội tự viết, nhất là bài màn hình
├── tests/                 kiểm thử từng module, không gọi mô hình
├── scripts/               lệnh chạy và tổng hợp kết quả
├── docs/                  tài liệu của đội
│   ├── README.md          mục lục tài liệu
│   ├── design/            bản thiết kế PDF, Việt và Anh
│   ├── diagrams/          sơ đồ draw.io và bản PDF
│   ├── report/            báo cáo kỹ thuật, tối đa 5 trang
│   └── images/            hình dùng trong README
├── .gitignore             chặn khóa, bộ kit và kết quả chạy
└── README.md
```

Công cụ thứ 9 là `finish`. Nó chỉ báo đã làm xong, nên `agent.py` xử lý luôn. Tên file trong `tools/` là gợi ý.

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

## Chia việc

Mỗi gói viết và thử riêng được. Bảng xếp theo thứ tự nên làm, đội tự điền tên.

| Thứ tự | Gói việc | File | Người làm |
| --- | --- | --- | --- |
| 1 | Gọi mô hình và nhật ký | `llm.py`, `trajectory.py`, `config.py` | |
| 2 | Vòng lặp và kế hoạch | `agent.py`, `planner.py`, `prompts/` | |
| 3 | Công cụ file và ảnh | `tools/shell.py`, `documents.py`, `images.py` | |
| 4 | Công cụ web | `tools/web.py` | |
| 5 | Công cụ màn hình | `tools/screen.py`, `practice_tasks/` | |
| 6 | Kiểm tra | `checker.py`, `tests/` | |
| Song song | Chạy thử và báo cáo | `scripts/`, `docs/` | |

## Không đưa lên GitHub

| Thứ | Lý do |
| --- | --- |
| `api-keys.json`, `.env.team` | Chứa khóa API của đội |
| Bộ kit và `tasks/` của ban tổ chức | Sửa nhầm đề thì bài đó 0 điểm. Để kit ở thư mục riêng ngoài repo |
| `jobs/`, file `.zip` | Kết quả chạy phải giữ nguyên, sửa là vi phạm thể lệ |

`.gitignore` đã chặn các mục này, nhưng vẫn nên xem lại `git status` trước mỗi lần commit.

## Cách làm chung

1. Tạo nhánh riêng cho mỗi gói việc, ví dụ `feature/llm`.
2. Mở pull request vào `main` và nhờ một người khác đọc.
3. Muốn góp ý cấu trúc thì mở Issue.
