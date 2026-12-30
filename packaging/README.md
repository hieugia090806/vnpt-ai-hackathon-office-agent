# Brok Assistant: gói nộp vòng 2, Track 2 The Builder

Lớp agent: `brok_agent.agent:BrokAgent` (khai trong `submission.json`).

| Thành phần | Nội dung |
| --- | --- |
| `submission.json` | chuỗi `agent_import_path` |
| `brok_agent/` | mã nguồn harness, giống từng file với `/harness/brok_agent` trong image |
| `Dockerfile`, `.dockerignore` | dùng để dựng image nộp |
| `requirements.txt` | thư viện chính: `harbor==0.27.0` |
| `constraints.txt` | phiên bản chính xác của mọi thư viện đi kèm trong image |
| `bao_cao_ky_thuat.pdf` | báo cáo kỹ thuật |

## Dựng image từ mã nguồn

Cần Docker có BuildKit (Docker 23 trở lên) và mạng để tải image nền và thư viện. Trên Windows chạy trong WSL. Đứng ở thư mục vừa giải nén `code.zip`:

```bash
docker build --platform linux/amd64 --provenance=false --sbom=false -t brok-assistant:v1 .
```

`--provenance=false --sbom=false` để file xuất ra chỉ có đúng một image. Mã harness nằm ở `/harness/brok_agent`, `WORKDIR` là `/harness`.

## Kiểm tra image

```bash
docker run --rm --network none --read-only --user 65534:65534 \
  --tmpfs /tmp:size=1g --tmpfs /work:size=1g -e HOME=/work \
  --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2 \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python brok-assistant:v1 -c "
import importlib, importlib.metadata, platform
from harbor.agents.base import BaseAgent
m, c = 'brok_agent.agent:BrokAgent'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent)
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
"
docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' brok-assistant:v1
```

Kết quả đúng: `OK 3.12.x harbor 0.27.0` và `amd64 /harness`.

## Khi chạy

- Harness chỉ gọi mô hình qua `self.model_connection`, tên mô hình lấy từ `VNPTAI_MODELS` và nhận theo tên (`flash`, `swift`, `pro`), không theo thứ tự.
- Harness chỉ ghi vào `self.logs_dir`, không cần mạng nào khác ngoài kết nối mô hình.
- `brok_agent/container/` là phần được chép vào container của task: chương trình phụ `brok.py` và hai thư viện `openpyxl`, `et_xmlfile`, vì task không có mạng để cài.
- Trong image và mã nguồn không có key hay địa chỉ gateway.
