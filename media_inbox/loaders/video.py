"""Loads video and audio with yt-dlp."""

import json
import threading
from pathlib import Path

from ..sites import item_from_ytdlp
from ..ytdlp import YtDlp, error_message
from . import Task
from .convert import convert, finished_file, has_codec
from .options import check_options

_META = "MI-META "
_FIELDS = "id,title,upload_date,description,channel,uploader,tags,cast,thumbnail,webpage_url"
_PROGRESS = "MI-PROGRESS "
_STEP = "MI-STEP "
_FILE = "MI-FILE "


def build_args(task: Task) -> list[str]:
    """Translate a task into yt-dlp arguments."""
    options = check_options(task.kind, task.options)
    args = [
        "--no-playlist", "--playlist-items", "1", "--continue", "--newline", "--no-mtime",
        "--no-simulate", "--progress", "--embed-metadata",
        "--print", f"before_dl:{_META}%(.{{{_FIELDS}}})j",
        "--print", f"after_move:{_FILE}%(filepath)s",
        "--progress-template",
        f"download:{_PROGRESS}"
        "%(progress.{downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j",
        "--progress-template", f"postprocess:{_STEP}%(progress.postprocessor)s",
        # A fixed name lets a restarted download find its partial files.
        "--output", "media.%(ext)s",
    ]  # fmt: skip
    if task.kind == "audio":
        # The audio is only extracted here and converted afterwards.
        args += ["--format", "ba/b", "--extract-audio", "--audio-quality", "0"]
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
        options = check_options(task.kind, task.options)
        if task.kind != "audio" or options["format"] == "best":
            return self._download(task)
        audio_format, bitrate = options["format"], options.get("bitrate", "best")
        # The app may have been stopped right after the conversion.
        finished = finished_file(task.work, audio_format)
        if finished.is_file():
            return [finished]
        # Under this name, a complete download is found again after a stop.
        source = next(task.work.glob("source.*"), None)
        if source is None:
            loaded = self._download(task)[0]
            source = loaded.replace(task.work / f"source{loaded.suffix}")
        taken_over = bitrate == "best" and source.suffix == f".{audio_format}"
        if taken_over and (audio_format != "ogg" or has_codec(source, audio_format)):
            return [source]
        with task.conversion():
            return [convert(task, source, audio_format, bitrate)]

    def _download(self, task: Task) -> list[Path]:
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
                elif line.startswith(_STEP):
                    task.converting()
                elif line.startswith(_META):
                    if direct:
                        continue  # The site module knows better than a bare media address.
                    data = json.loads(line.removeprefix(_META))
                    item = item_from_ytdlp(data)
                    details = item.details()
                    if task.item is not None:
                        # The site module knows its site better than yt-dlp.
                        item.title = task.item.title or item.title
                        details |= task.item.details()
                    media_id = details.get("id", "")
                    task.report(title=item.title, media_id=media_id, details=details)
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
            step="",
        )
