"""Runs yt-dlp and updates it independently of the container image.

Updates are installed into their own folder below the config directory and are checked
before they are used. Running downloads keep the version they were started with.
"""

import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

from . import net
from .db import Database
from .sites import parse_json

INTERVALS = {"daily": 86400, "weekly": 7 * 86400}
PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
# The process ends together with the app thread that started it (Linux only).
_START = (
    "import sys\n"
    "if sys.platform == 'linux':\n"
    "    import ctypes, signal\n"
    "    ctypes.CDLL(None).prctl(1, signal.SIGTERM)\n"
    "import yt_dlp\n"
    "yt_dlp.main()\n"
)


def newest_version(data: dict[str, Any], channel: str) -> str:
    """Pick the newest usable version from the PyPI answer."""
    versions: list[tuple[Version, str]] = []
    for name, files in data["releases"].items():
        try:
            version = Version(name)
        except InvalidVersion:
            continue
        usable = files and not all(entry.get("yanked") for entry in files)
        if usable and (channel == "nightly" or not version.is_prerelease):
            versions.append((version, name))
    if not versions:
        raise ValueError("No yt-dlp version was found.")
    return max(versions)[1]


class YtDlp:
    """Access to the active yt-dlp version."""

    def __init__(self, db: Database, config_dir: Path):
        self.db = db
        self.root = config_dir / "yt-dlp"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._usage_lock = threading.Lock()
        self._used: dict[str, int] = {}
        self.updating = False
        self.error = ""
        try:
            self.bundled = importlib.metadata.version("yt-dlp")
        except importlib.metadata.PackageNotFoundError:
            self.bundled = ""
        self._prefer_newer_bundled()

    def _prefer_newer_bundled(self) -> None:
        """Use the version of a new image if it is newer than the last update."""
        if self.bundled == self.db.setting("ytdlp_bundled_seen"):
            return
        self.db.save_setting("ytdlp_bundled_seen", self.bundled)
        active = self.db.setting("ytdlp_active")
        if active and self.bundled and Version(self.bundled) > Version(active):
            self.db.save_setting("ytdlp_active", "")
            self.db.save_setting("ytdlp_previous", None)

    # Running

    @property
    def active(self) -> str:
        """The installed update in use; empty means the bundled version."""
        name = self.db.setting("ytdlp_active") or ""
        return name if name and (self.root / name).is_dir() else ""

    @property
    def version(self) -> str:
        """The version in use."""
        return self.active or self.bundled

    def _environment(self, name: str) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        # Deno, which yt-dlp needs for YouTube, is installed next to Python.
        env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
        if name:
            env["PYTHONPATH"] = str(self.root / name)
        return env

    @staticmethod
    def _command(args: list[str]) -> list[str]:
        # -P keeps the working folder, which holds downloaded files, off the import path.
        return [sys.executable, "-P", "-c", _START, "--ignore-config", *args]

    def start(self, args: list[str], cwd: Path) -> "Process":
        """Start yt-dlp for a download."""
        return Process(self, args, cwd)

    def acquire(self) -> str:
        """Mark the active version as used, so an update does not delete it."""
        with self._usage_lock:
            name = self.active
            self._used[name] = self._used.get(name, 0) + 1
            return name

    def release(self, name: str) -> None:
        """Counterpart of acquire."""
        with self._usage_lock:
            self._used[name] -= 1

    def read(self, url: str, *faster: str, single: bool = False) -> dict[str, Any]:
        """Return the metadata of a link.

        With ``single``, only the item is read if the link also names a list.
        ``faster`` are arguments that save time but may fail; then it is read without them.
        """
        always = ["--no-playlist"] if single else []
        if faster:
            try:
                return self._read(url, *always, *faster)
            except ValueError:
                pass
        return self._read(url, *always)

    def _read(self, url: str, *extra: str) -> dict[str, Any]:
        name = self.acquire()
        try:
            done = subprocess.run(
                self._command(["-J", "--flat-playlist", "--no-warnings", *extra, "--", url]),
                env=self._environment(name),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise ValueError("The site did not respond in time.") from error
        finally:
            self.release(name)
        if done.returncode:
            raise ValueError(error_message(done.stderr))
        return parse_json(done.stdout)

    # Updating

    def status(self) -> dict[str, Any]:
        """Return the update state for the settings page."""
        latest = self.db.setting("ytdlp_latest") or ""
        return {
            "version": self.version,
            "bundled": self.bundled,
            "latest": latest,
            "update_available": bool(
                latest and (not self.version or Version(latest) > Version(self.version))
            ),
            "can_roll_back": self.db.setting("ytdlp_previous") is not None,
            "updating": self.updating,
            "error": self.error,
            "checked_at": self.db.setting("ytdlp_checked_at"),
        }

    def check(self) -> str:
        """Ask PyPI for the newest version of the chosen channel."""
        try:
            with net.open_url(PYPI_URL) as response:
                latest = newest_version(json.load(response), self.db.setting("ytdlp_channel"))
        except (OSError, KeyError) as error:
            self.error = "The yt-dlp version cannot be checked right now."
            raise ValueError(self.error) from error
        self.error = ""
        self.db.save_setting("ytdlp_latest", latest)
        self.db.save_setting("ytdlp_checked_at", time.time())
        return latest

    def update(self) -> None:
        """Install the newest version next to the current one, test it, then switch."""
        if not self._lock.acquire(blocking=False):
            raise ValueError("An update is already running.")
        self.updating, self.error = True, ""
        try:
            latest = self.check()
            if self.version and Version(latest) <= Version(self.version):
                return
            if not (self.root / latest).is_dir():
                self._install(latest)
            previous = self.active
            self.db.save_setting("ytdlp_previous", previous)
            self.db.save_setting("ytdlp_active", latest)
            self.db.save_setting("ytdlp_skip", "")
            self._clean({previous, latest})
        except ValueError as error:
            self.error = str(error)
            raise
        finally:
            self.updating = False
            self._lock.release()

    def update_if_due(self) -> None:
        """Automatic update. A version the user rolled back from is not installed again."""
        interval = INTERVALS.get(self.db.setting("ytdlp_auto_update"))
        if interval is None or time.time() - (self.db.setting("ytdlp_checked_at") or 0) < interval:
            return
        latest = self.check()
        if latest == self.db.setting("ytdlp_skip"):
            return
        try:
            self.update()
        except ValueError:
            self.db.save_setting("ytdlp_checked_at", 0)  # Try again soon.
            raise

    def roll_back(self) -> None:
        """Switch to the version used before."""
        with self._lock:
            previous = self.db.setting("ytdlp_previous")
            if previous is None or (previous and not (self.root / previous).is_dir()):
                raise ValueError("There is no previous version.")
            self.db.save_setting("ytdlp_skip", self.active)
            self.db.save_setting("ytdlp_active", previous)
            self.db.save_setting("ytdlp_previous", None)

    def _install(self, version: str) -> None:
        with tempfile.TemporaryDirectory(dir=self.root, prefix=".new-") as temp:
            folder = Path(temp) / "install"
            self._run_step(
                [
                    sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir",
                    "--disable-pip-version-check", "--only-binary", ":all:",
                    "--target", str(folder), f"yt-dlp[default,curl-cffi]=={version}",
                ],
                "The update could not be installed",
                self._environment(""),
            )  # fmt: skip
            env = {**self._environment(""), "PYTHONPATH": str(folder)}
            self._run_step(
                self._command(["--list-extractors"]), "The new version does not start", env
            )
            os.replace(folder, self.root / version)

    @staticmethod
    def _run_step(command: list[str], message: str, env: dict[str, str]) -> None:
        try:
            done = subprocess.run(
                command, env=env, capture_output=True, text=True, timeout=600, check=False
            )
        except subprocess.TimeoutExpired as error:
            raise ValueError(f"{message}: timeout.") from error
        if done.returncode:
            raise ValueError(f"{message}: {error_message(done.stderr)}")

    def _clean(self, keep: set[str]) -> None:
        with self._usage_lock:
            keep = keep | {name for name, count in self._used.items() if count}
            for folder in self.root.iterdir():
                if folder.name not in keep and not folder.name.startswith("."):
                    shutil.rmtree(folder, ignore_errors=True)


class Process:
    """A running download."""

    def __init__(self, owner: YtDlp, args: list[str], cwd: Path):
        self._owner = owner
        self._name = owner.acquire()
        try:
            self.popen = subprocess.Popen(  # pylint: disable=consider-using-with
                owner._command(args),
                env=owner._environment(self._name),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                # Own process group, so ffmpeg is stopped as well.
                start_new_session=True,
            )
        except BaseException:
            owner.release(self._name)
            raise

    def stop(self) -> None:
        """End yt-dlp and everything it started. Partial files stay."""
        for number in (15, 9):
            try:
                os.killpg(self.popen.pid, number)
                self.popen.wait(5)
            except subprocess.TimeoutExpired:
                continue
            except ProcessLookupError:
                pass
            return

    def close(self) -> int:
        """Wait for the end and return the exit code."""
        try:
            if self.popen.stdout:
                self.popen.stdout.close()
            return self.popen.wait()
        finally:
            self._owner.release(self._name)


def error_message(output: str) -> str:
    """Return the most useful line of a yt-dlp or pip error."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith("ERROR:")]
    message = (errors or lines or ["Unknown error"])[-1].removeprefix("ERROR:").strip()
    if re.search("anti-bot challenge|not a bot", message):
        # The hints that follow are about options for the command line.
        return "The site blocks automatic access. It may work later."
    return re.sub(r"; please report this issue.*", "", message)[:500]
