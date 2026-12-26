FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends imagemagick fonts-dejavu-core fonts-urw-base35 poppler-utils && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir openpyxl==3.1.5 pillow==11.3.0
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
CMD ["sleep","infinity"]
