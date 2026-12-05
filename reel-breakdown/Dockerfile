FROM python:3.12-slim

RUN apt-get update \
  && apt-get install -y --no-install-recommends ffmpeg \
  && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY reelscan ./reelscan
COPY rubric ./rubric

RUN pip install --no-cache-dir . \
  && python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"

ENV DATA_DIR=/data \
    TRUST_PROXY=true \
    PORT=8000

EXPOSE 8000
VOLUME ["/data"]

CMD ["sh", "-c", "uvicorn --factory reelscan.web.app:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
