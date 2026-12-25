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
        """Return filename prefixes used by yt-dlp for temporary files."""
        prefixes = [path.name]
        stem = path.stem
        if stem and stem != path.name:
            prefixes.append(stem)
        match = re.match(r"^(.*)\.f[0-9A-Za-z_-]+$", stem)
        if match and match.group(1):
            prefixes.append(match.group(1))
        unique = []
        for prefix in prefixes:
            if prefix and prefix not in unique:
                unique.append(prefix)
        return unique

    @staticmethod
    def _partial_glob(directory, prefixes):
        """Return existing temporary download files matching the prefixes."""
        if not directory.is_dir():
            return []
        found = {}
        for item in directory.iterdir():
            if not (item.is_file() or item.is_symlink()):
                continue
            name = item.name
            for prefix in prefixes:
                if not name.startswith(prefix):
                    continue
                rest = name[len(prefix) :]
                if ".part" in rest or ".ytdl" in rest:
                    found[str(item)] = item
                    break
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
