"""Loads video and audio with yt-dlp."""

import json
import threading
from pathlib import Path
from typing import Any

from ..ytdlp import YtDlp, error_message
from . import Task

# Only these options exist. Free yt-dlp arguments could run programs on the server.
HEIGHTS = ("best", "2160", "1440", "1080", "720", "480")
CONTAINERS = ("mp4", "mkv")
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "best")

_META = "MI-META "
_PROGRESS = "MI-PROGRESS "
_FILE = "MI-FILE "


def check_options(kind: str, options: dict[str, Any]) -> dict[str, Any]:
    """Validate options and fill in defaults."""
    allowed: dict[str, tuple[str, ...]] = {}
    if kind == "video":
        allowed = {"height": HEIGHTS, "container": CONTAINERS}
    elif kind == "audio":
        allowed = {"format": AUDIO_FORMATS}
    if unknown := set(options) - set(allowed):
        raise ValueError(f"Unknown option: {', '.join(sorted(unknown))}")
    result = {name: str(options.get(name, values[0])) for name, values in allowed.items()}
    for name, values in allowed.items():
        if result[name] not in values:
            raise ValueError(f"{name} must be one of {', '.join(values)}.")
    return result


def build_args(task: Task) -> list[str]:
    """Translate a task into yt-dlp arguments."""
    options = check_options(task.kind, task.options)
    args = [
        "--no-playlist", "--playlist-items", "1", "--continue", "--newline", "--no-mtime",
        "--no-simulate", "--progress", "--embed-metadata",
        "--print", f"before_dl:{_META}%(.{{id,title}})j",
        "--print", f"after_move:{_FILE}%(filepath)s",
        "--progress-template",
        f"download:{_PROGRESS}"
        "%(progress.{downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j",
        # A fixed name lets a restarted download find its partial files.
        "--output", "media.%(ext)s",
    ]  # fmt: skip
    if task.kind == "audio":
        args += ["--format", "ba/b", "--extract-audio", "--audio-quality", "0"]
        if options["format"] != "best":
            args += ["--audio-format", options["format"]]
    else:
        height, container = options["height"], options["container"]
        limit = [] if height == "best" else [f"res:{height}"]
        prefer = ["ext:mp4:m4a"] if container == "mp4" else []
        if limit or prefer:
            args += ["--format-sort", ",".join(limit + prefer)]
        args += ["--merge-output-format", container, "--remux-video", container]
    if task.item is not None:
        for name, value in task.item.headers.items():
            args += ["--add-headers", f"{name}:{value}"]
    if task.item is not None and task.item.media_url:
        # A bare media address has no real title, so none is written into the file.
        return [*args, "--parse-metadata", ":(?P<meta_title>)", "--", task.item.media_url]
    return [*args, "--", task.url]


class VideoLoader:
    """Runs yt-dlp and reports its progress."""

    def __init__(self, ytdlp: YtDlp):
        self.ytdlp = ytdlp

    def load(self, task: Task) -> list[Path]:
        """Download into the work folder and return the finished files."""
        task.check_stop()
        process = self.ytdlp.start(build_args(task), task.work)
        done = threading.Event()

        def watch() -> None:
            while not done.is_set():
                if task.stop.wait(0.2):
                    process.stop()
                    return

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        direct = task.item is not None and bool(task.item.media_url)
        files: list[Path] = []
        output: list[str] = []
        try:
            assert process.popen.stdout is not None
            for raw in process.popen.stdout:
                line = raw.rstrip()
                if line.startswith(_PROGRESS):
                    self._progress(task, line.removeprefix(_PROGRESS))
                elif line.startswith(_META):
                    if direct:
                        continue  # The site module knows better than a bare media address.
                    data = json.loads(line.removeprefix(_META))
                    task.report(title=data.get("title") or "", media_id=data.get("id") or "")
                elif line.startswith(_FILE):
                    files.append(task.work / line.removeprefix(_FILE))
                elif line:
                    output.append(line)
                    task.log(line)
        finally:
            done.set()
            watcher.join()
            code = process.close()
        task.check_stop()
        if code:
            raise ValueError(error_message("\n".join(output)))
        if not files or not all(path.is_file() for path in files):
            raise ValueError("Nothing was downloaded.")
        return files

    @staticmethod
    def _progress(task: Task, text: str) -> None:
        try:
            data = json.loads(text)
        except ValueError:
            return
        total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
        loaded = data.get("downloaded_bytes") or 0
        task.report(
            progress=min(loaded / total, 1) if total else 0,
            speed=data.get("speed") or 0,
            eta=data.get("eta"),
        )
