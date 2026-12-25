FROM python:3.13-slim AS base
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH
WORKDIR /app
RUN useradd --system --uid 10001 --create-home app && mkdir -p /data/media /data/simulator && chown -R app:app /data
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

FROM base AS test
RUN uv sync --locked
COPY . .
USER app
CMD ["pytest", "-p", "no:cacheprovider"]

FROM base AS app
COPY alembic.ini ./
COPY migrations migrations
COPY app app
USER app
# The panel is a server of its own from the same image: app.panel:app in compose.yaml.
# Without the limit an open page of the panel would hold up every stop. Docker kills after 10 seconds.
# Addresses of clients behind a proxy: FORWARDED_ALLOW_IPS in compose.yaml.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "8"]
