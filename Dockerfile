FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    VERIDEAL_PREDRAFT=1 \
    PYTHONUNBUFFERED=1 \
    VERIDEAL_LLM_PROVIDER=offline_stub \
    VERIDEAL_LLM_FALLBACK=offline_stub \
    VERIDEAL_STATE_DB=/app/out/verideal_state.db \
    VERIDEAL_PARSE_CACHE_DIR=/app/.parse_cache \
    VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-hin \
    libreoffice-calc \
    libreoffice-writer \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/out /app/.parse_cache /app/data/confidential /app/data/au /app/data/au_internal \
    && python -c "from verideal.pipeline import Session; Session()" \
    && groupadd -r folioproof && useradd -r -g folioproof -d /app folioproof \
    && chown -R folioproof:folioproof /app/out /app/.parse_cache

USER folioproof

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health')" || exit 1

CMD ["sh", "-c", "uvicorn verideal.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
