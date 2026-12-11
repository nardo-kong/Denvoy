FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PYTHONPATH=/app/connectors

RUN pip install --no-cache-dir "httpx>=0.27,<1"

WORKDIR /app
COPY connectors/ /app/connectors/

RUN mkdir -p /data && useradd -r -m -d /app echo && chown -R echo /data /app
USER echo

CMD ["python", "/app/connectors/echo/server.py"]
