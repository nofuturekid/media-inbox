"""File names for videos: ``Performer A and Performer B - Title [1080p]``."""

import json
import re
import subprocess
from pathlib import Path

from . import net

JOINT = " and "
# File systems allow 255 bytes. The rest is for endings such as " (12).webm".
MAX_BYTES = 235
MAX_TITLE_BYTES = 180
# Performers give way only if they would leave less than this for the title.
MIN_TITLE_BYTES = 40


def split_title(title: str, performers: list[str]) -> str:
    """Remove performers in front of a title and a resolution at its end.

    Only a clear list such as ``Performer A, Performer B - Title`` is removed. A sentence that
    begins with a name stays complete.
    """
    title = re.sub(r"\s*[\[(]\d{3,4}p[\])]\s*$", "", title, flags=re.IGNORECASE).strip()
    found, rest = _leading_names(title, performers)
    if found and (separator := re.match(r"\s*[-–—:|]\s+(?=\S)", rest)):
        return rest[separator.end() :]
    return title


def video_name(title: str, performers: list[str], height: int | None) -> str:
    """Return the file name without its ending. The title was cleaned by split_title."""
    # Do not repeat names the title begins with.
    used, _ = _leading_names(title, performers)
    names: list[str] = []
    for name in map(net.clean_name, performers):
        if name and name.casefold() not in {*used, *map(str.casefold, names)}:
            names.append(name)
    end = f" [{height}p]" if height else ""
    text = net.clean_name(title) or ("" if names else "download")
    needed = min(_size(text), MIN_TITLE_BYTES)
    while names and _size(JOINT.join(names) + " - " + end) + needed > MAX_BYTES:
        names.pop()
    start = JOINT.join(names)
    if start and text:
        start += " - "
    text = shorten(text, min(MAX_TITLE_BYTES, MAX_BYTES - _size(start + end)))
    return net.avoid_reserved(f"{start}{text}{end}")


def shorten(text: str, limit: int) -> str:
    """Cut a text between two words.

    Only text without any space, for example in Chinese, is cut between two characters.
    """
    if _size(text) <= limit:
        return text
    cut = text.encode()[:limit].decode("utf-8", "ignore")
    if not text[len(cut)].isspace() and " " in cut:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" .,;:&+-–—")


def video_height(path: Path) -> int | None:
    """Read the height from the file itself, or return None if that is not possible."""
    try:
        done = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "V:0", "-show_entries",
             "stream=height", "-of", "json", str(path)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=True,
        )  # fmt: skip
        height = int(json.loads(done.stdout)["streams"][0]["height"])
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError):
        return None
    return height if height > 0 else None


def _size(text: str) -> int:
    return len(text.encode())


def _leading_names(title: str, performers: list[str]) -> tuple[set[str], str]:
    """Return the performers a title begins with, in lower case, and what follows them."""
    found: set[str] = set()
    rest = following = title
    while True:
        # Longer names first, and whole words only: "Ann" does not begin "Anna sings".
        for name in sorted(performers, key=len, reverse=True):
            words = r"\s+".join(map(re.escape, name.split()))
            if words and (match := re.match(words + r"(?!\w|-\w)", following, re.IGNORECASE)):
                break
        else:
            return found, rest
        found.add(net.clean_name(name).casefold())
        rest = following[match.end() :]
        joint = re.match(r"\s*(?:[,&+]|\band\b)\s*", rest)
        if joint is None:
            return found, rest
        following = rest[joint.end() :]
