FROM node:22-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web .
RUN npm run build

FROM python:3.13-slim AS build
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# Without compiled files, every start of yt-dlp takes seconds longer.
RUN uv sync --frozen --no-dev --no-install-project --no-cache --compile-bytecode

FROM python:3.13-slim
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /config /downloads \
    && chown 99:100 /config /downloads
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY media_inbox media_inbox
COPY --from=web /app/media_inbox/web media_inbox/web

ARG VERSION=
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/config \
    MEDIA_INBOX_VERSION=$VERSION \
    MEDIA_INBOX_CONFIG_DIR=/config \
    MEDIA_INBOX_DOWNLOAD_DIR=/downloads \
    MEDIA_INBOX_HOST=0.0.0.0

USER 99:100
EXPOSE 8787
VOLUME ["/config", "/downloads"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8787/health', timeout=3)"]
CMD ["python", "-m", "media_inbox"]
