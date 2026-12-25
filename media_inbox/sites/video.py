"""Compatibility alias for the generic yt-dlp site module."""

from .yt_dlp import (
    extract_video_links,
    fetch_page,
    list_video_all,
    probe_ytdlp,
    resolve_url,
    video_list,
)

__all__ = [
    "extract_video_links",
    "fetch_page",
    "list_video_all",
    "probe_ytdlp",
    "resolve_url",
    "video_list",
]
