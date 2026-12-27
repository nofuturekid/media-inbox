"""Loads a list of images."""

import json
import subprocess
import time
from pathlib import Path

from .. import net
from . import Task
from .options import check_options

TYPES = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "image/avif": ".avif",
}  # fmt: skip
ATTEMPTS = 3


class ImageLoader:
    """Downloads images one after another; finished ones are not loaded again."""

    retry_delay = 2.0

    def load(self, task: Task) -> list[Path]:
        """Download into the work folder and return the finished files."""
        urls = self._urls(task)
        width = max(3, len(str(len(urls))))
        wanted = check_options("images", task.options)["format"]
        files: list[Path] = []
        for number, url in enumerate(urls, 1):
            task.check_stop()
            name = f"{number:0{width}}"
            found = [path for path in task.work.glob(f"{name}.*") if path.suffix != ".part"]
            path = found[0] if found else self._load_one(task, url, name)
            files.append(path if wanted == "original" else self._convert(path, f".{wanted}"))
            task.report(progress=number / len(urls), step="")
        return files

    @staticmethod
    def _convert(path: Path, suffix: str) -> Path:
        """Convert an image. Animations stay as they are, they would lose all but one frame."""
        if path.suffix in (suffix, ".gif"):
            return path
        target = path.with_suffix(suffix)
        temporary = path.with_name(f"converted{suffix}")
        done = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-frames:v", "1", "-q:v", "2",
             str(temporary)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=False,
        )  # fmt: skip
        if done.returncode:
            raise ValueError(f"Image {path.stem} cannot be converted.")
        path.unlink()
        return temporary.replace(target)

    @staticmethod
    def _urls(task: Task) -> list[str]:
        """Keep the first list, so numbers still match after a restart."""
        stored = task.work / "images.json"
        if stored.exists():
            urls: list[str] = json.loads(stored.read_text("utf-8"))
            return urls
        if task.item is None or not task.item.images:
            raise ValueError("No images were found.")
        temporary = stored.with_suffix(".part")
        temporary.write_text(json.dumps(task.item.images), "utf-8")
        temporary.replace(stored)
        return task.item.images

    def _load_one(self, task: Task, url: str, name: str) -> Path:
        headers = {"Referer": task.url, **(task.item.headers if task.item else {})}
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._fetch(task, url, name, headers)
            except OSError as error:
                task.log(f"{url}: {error}")
                if attempt == ATTEMPTS:
                    raise ValueError(f"Image {int(name)} cannot be loaded: {error}") from error
                task.stop.wait(self.retry_delay * attempt)
                task.check_stop()
        raise AssertionError("unreachable")

    @staticmethod
    def _fetch(task: Task, url: str, name: str, headers: dict[str, str]) -> Path:
        part = task.work / f"{name}.part"
        with net.open_url(url, headers, task.allow_private) as response:
            suffix = TYPES.get(response.headers.get_content_type())
            if suffix is None:
                raise ValueError(f"Image {int(name)} is not an image.")
            expected = int(response.headers.get("Content-Length") or 0)
            started, size = time.monotonic(), 0
            with part.open("wb") as file:
                while chunk := response.read(256 * 1024):
                    task.check_stop()
                    file.write(chunk)
                    size += len(chunk)
            if expected and size != expected:
                raise OSError("The connection was interrupted.")
        task.report(speed=size / max(time.monotonic() - started, 0.001), step="")
        return part.replace(task.work / f"{name}{suffix}")
