FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    TECHBIT_HOST=0.0.0.0 \
    TECHBIT_PORT=8787 \
    TECHBIT_DATA_DIR=/data

WORKDIR /app

# Create unprivileged runtime user
RUN groupadd --system techbit && \
    useradd --system --gid techbit --create-home --home-dir /home/techbit techbit && \
    mkdir -p /app/tools/cab_ingest /data /config && \
    touch /app/tools/__init__.py && \
    chown -R techbit:techbit /app /data /config

COPY --chown=techbit:techbit . /app/tools/cab_ingest/

USER techbit

EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=4s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/api/health', timeout=3).read()"]

CMD ["python", "-m", "tools.cab_ingest.server", "--host", "0.0.0.0", "--port", "8787"]
