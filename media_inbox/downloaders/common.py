"""Shared download file cleanup and sidecar metadata helpers."""

import contextlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from ..config import AUDIO_EXTS, VIDEO_EXTS


def read_json_file(path):
    """Read a JSON sidecar file, returning an empty dict when unreadable."""
    path = Path(path)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def resolve_contained_path(directory, raw):
    """Resolve raw to a path strictly inside directory, or return None."""
    text = str(raw).strip().strip('"')
    if not text:
        return None
    try:
        base = Path(directory).resolve()
        candidate = Path(text)
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved = candidate.resolve()
    except (OSError, ValueError):
        return None
    if resolved == base or not resolved.is_relative_to(base):
        return None
    return resolved


class DownloadHelpersMixin:
    """Spawn download processes and clean up temporary/sidecar files."""

    @staticmethod
    def spawn_process(cmd, env):
        """Start a download subprocess in its own process group."""
        return subprocess.Popen(  # pylint: disable=consider-using-with
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
            start_new_session=True,
        )

    @staticmethod
    def _temp_prefixes(path):
        """Return regex patterns matching yt-dlp temporary files for path."""
        name = path.name
        stem = path.stem
        patterns = []
        if name:
            patterns.append(re.escape(name) + r"\.(?:part|ytdl)(?:-[^/]+)?$")
        stems = [stem] if stem else []
        match = re.match(r"^(.*)\.f[0-9A-Za-z_-]+$", stem)
        if match and match.group(1) and match.group(1) not in stems:
            stems.append(match.group(1))
        for prefix in stems:
            pattern = re.escape(prefix) + r"\.f[0-9A-Za-z_-]+\.[^./]+\.(?:part|ytdl)(?:-[^/]+)?$"
            if pattern not in patterns:
                patterns.append(pattern)
        return [pattern for pattern in patterns if pattern]

    @staticmethod
    def _partial_glob(directory, patterns):
        """Return existing temporary download files matching the patterns."""
        if not directory.is_dir():
            return []
        found = {}
        for item in directory.iterdir():
            if not (item.is_file() or item.is_symlink()):
                continue
            name = item.name
            if any(re.fullmatch(pattern, name) for pattern in patterns):
                found[str(item)] = item
        return [found[key] for key in sorted(found)]

    @classmethod
    def _candidate_files(cls, candidates):
        """Return candidate download paths plus existing yt-dlp partial files."""
        files = []
        for candidate in candidates:
            if str(candidate) not in files:
                files.append(str(candidate))
            for partial in cls._partial_glob(candidate.parent, cls._temp_prefixes(candidate)):
                if str(partial) not in files:
                    files.append(str(partial))
        return files

    @staticmethod
    def remove_history_path(target):
        """Remove a downloaded file or directory including temporary/sidecar files."""
        if target.is_dir():
            shutil.rmtree(target)
            return
        if target.exists() or target.is_symlink():
            target.unlink()
        if target.suffix.lower() not in (VIDEO_EXTS | AUDIO_EXTS):
            return
        for partial in DownloadHelpersMixin._partial_glob(
            target.parent, DownloadHelpersMixin._temp_prefixes(target)
        ):
            with contextlib.suppress(OSError):
                partial.unlink()
        base = str(target.with_suffix(""))
        for suffix in (".info.json", ".nfo"):
            sidecar = Path(base + suffix)
            if sidecar.exists():
                sidecar.unlink()
