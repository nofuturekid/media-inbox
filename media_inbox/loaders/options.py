"""Options a preset can set.

Only these exist. Free yt-dlp arguments could run programs on the server.
"""

from typing import Any

OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "video": {
        "height": ("best", "2160", "1440", "1080", "720", "480"),
        "container": ("mp4", "mkv"),
    },
    "audio": {
        "format": ("mp3", "m4a", "opus", "ogg", "flac", "best"),
        "bitrate": ("best", "320", "256", "192", "128"),
    },
    "images": {"format": ("original", "jpg", "png")},
}


# Options that only make sense with certain values of another one: kind, option, other, values.
ONLY_FOR: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "audio": {"bitrate": ("format", ("mp3", "m4a", "opus", "ogg"))},
}


def merge_options(kind: str, preset: dict[str, str], chosen: dict[str, str]) -> dict[str, str]:
    """Combine a preset with single choices. A bitrate belongs to the format it was made for."""
    result = {**preset, **chosen}
    for name, (other, _) in ONLY_FOR.get(kind, {}).items():
        if other in chosen and name not in chosen:
            result.pop(name, None)
    return result


def check_options(kind: str, options: dict[str, Any]) -> dict[str, str]:
    """Validate options and fill in the defaults, which are the first values."""
    allowed = OPTIONS[kind]
    if unknown := set(options) - set(allowed):
        raise ValueError(f"Unknown option: {', '.join(sorted(unknown))}")
    result = {name: str(options.get(name, values[0])) for name, values in allowed.items()}
    for name, values in allowed.items():
        if result[name] not in values:
            raise ValueError(f"{name} must be one of {', '.join(values)}.")
    for name, (other, values) in ONLY_FOR.get(kind, {}).items():
        if result[other] not in values:
            if name in options:
                raise ValueError(f"{name} is not possible with {other} {result[other]}.")
            del result[name]
    return result
