# Multi-stage Dockerfile for Enterprise AI Assistant Backend & Worker
FROM python:3.11-slim AS builder

WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml /build/pyproject.toml
RUN pip install --no-cache-dir --upgrade pip && \
    pip wheel --no-cache-dir --no-deps --wheel-dir /wheels --index-url https://download.pytorch.org/whl/cpu torch && \
    python -c "import glob, os, urllib.parse; w=glob.glob('/wheels/torch-*.whl')[0]; v=urllib.parse.unquote(os.path.basename(w).split('-')[1]); open('/tmp/torch-constraint.txt','w').write(f'torch=={v}\n')" && \
    pip wheel --no-cache-dir --wheel-dir /wheels --find-links /wheels -c /tmp/torch-constraint.txt .

FROM python:3.11-slim AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 10001 appuser
WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels enterprise-ai-assistant-backend && rm -rf /wheels

COPY backend/ /app/
COPY scripts/ /app/scripts/

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
