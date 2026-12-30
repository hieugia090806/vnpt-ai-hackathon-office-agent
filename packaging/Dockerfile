# Image nộp vòng 2, Track 2 The Builder. Dựng từ thư mục gốc của code.zip:
#   docker build --platform linux/amd64 -t brok-assistant:v1 .
FROM --platform=linux/amd64 python:3.12-slim-bookworm

COPY requirements.txt constraints.txt /tmp/
# pip_ca là tùy chọn, chỉ cần khi máy dựng đi qua proxy có chứng chỉ riêng; nó không nằm lại trong image.
RUN --mount=type=secret,id=pip_ca \
    if [ -s /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir --root-user-action=ignore -r /tmp/requirements.txt -c /tmp/constraints.txt \
    && rm /tmp/requirements.txt /tmp/constraints.txt

# Hệ thống file lúc chạy chỉ đọc và không có mạng: không ghi .pyc, không tải bảng giá mô hình của litellm.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/harness \
    LITELLM_LOCAL_MODEL_COST_MAP=True

WORKDIR /harness
COPY brok_agent /harness/brok_agent
RUN chmod -R a+rX /harness
