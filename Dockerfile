FROM python:3.13-slim

LABEL org.opencontainers.image.title="media-inbox" \
      org.opencontainers.image.description="Local web inbox for gallery, video and audio downloads" \
      org.opencontainers.image.source="https://github.com/nofuturekid/media-inbox" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MEDIA_INBOX_CONFIG=/config/config.json \
    SXYPIX_DL=/app/media_inbox/sites/sxypix_dl.py

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Passed by the image workflow as the exact latest PyPI version so cache keys
# change whenever yt-dlp is updated. Local builds default to latest.
ARG YT_DLP_VERSION=latest
RUN spec="yt-dlp[default,curl-cffi]" \
    && if [ "$YT_DLP_VERSION" != "latest" ]; then spec="$spec==$YT_DLP_VERSION"; fi \
    && pip install --no-cache-dir "$spec" Pillow

RUN groupadd -g 100 -o media \
    && useradd -u 99 -g 100 -o -M -d /config -s /usr/sbin/nologin media \
    && mkdir -p /app /config /downloads \
    && chown -R 99:100 /config /downloads

WORKDIR /app
COPY media_inbox /app/media_inbox
COPY yt_dlp_plugins /app/yt_dlp_plugins
RUN chmod +x /app/media_inbox/sites/sxypix_dl.py

USER 99:100
EXPOSE 8787
VOLUME ["/config", "/downloads"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/health', timeout=3)"

ENTRYPOINT ["python3", "-m", "media_inbox", \
            "--config", "/config/config.json", \
            "--host", "0.0.0.0"]
