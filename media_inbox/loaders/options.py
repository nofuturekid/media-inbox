"""Options a preset can set.

Only these exist. Free yt-dlp arguments could run programs on the server.
"""

from typing import Any

OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "video": {
        "height": ("best", "2160", "1440", "1080", "720", "480"),
        "container": ("mp4", "mkv"),
    },
    "audio": {"format": ("mp3", "m4a", "opus", "flac", "best")},
    "images": {"format": ("original", "jpg", "png")},
}


def check_options(kind: str, options: dict[str, Any]) -> dict[str, str]:
    """Validate options and fill in the defaults, which are the first values."""
    allowed = OPTIONS[kind]
    if unknown := set(options) - set(allowed):
        raise ValueError(f"Unknown option: {', '.join(sorted(unknown))}")
    result = {name: str(options.get(name, values[0])) for name, values in allowed.items()}
    for name, values in allowed.items():
        if result[name] not in values:
            raise ValueError(f"{name} must be one of {', '.join(values)}.")
    return result
