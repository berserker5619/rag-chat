FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/huggingface \
    HOST=0.0.0.0 \
    PORT=8000

WORKDIR /app

# Install PyTorch CPU wheel in its own cached layer, then service dependencies
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch
COPY rag-service/requirements.txt /app/rag-service/requirements.txt
RUN pip install --no-cache-dir -r /app/rag-service/requirements.txt

COPY rag-core /app/rag-core
COPY rag-service /app/rag-service

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /cache/huggingface \
    && chown -R appuser:appuser /app /cache

USER appuser

WORKDIR /app/rag-service
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
