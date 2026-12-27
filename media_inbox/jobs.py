"""The download queue. It survives restarts, including downloads that were running."""

import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from . import net
from .config import Config
from .db import Database
from .events import EventHub
from .loaders import Stopped, Task
from .loaders.video import check_options
from .sites import KINDS, Context, Item, SiteRegistry

QUEUED, RUNNING, FINISHING, PAUSED = "queued", "running", "finishing", "paused"
DONE, FAILED, CANCELED = "done", "failed", "canceled"
ACTIVE = (QUEUED, RUNNING, FINISHING, PAUSED)
FINISHED = (DONE, FAILED, CANCELED)
LOG_LIMIT = 20_000


class Loader(Protocol):
    """What the queue expects from a loader."""

    def load(self, task: Task) -> list[Path]:
        """Download into the work folder and return the finished files."""


class AlreadyLoaded(Exception):
    """The link was downloaded before."""

    def __init__(self, user_name: str, created_at: float):
        super().__init__("This link was downloaded before.")
        self.user_name = user_name
        self.created_at = created_at


class _Run:
    """State of a running job that is not worth storing."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.then = QUEUED
        self.speed = 0.0
        self.eta: float | None = None
        self.log: list[str] = []
        self.published = 0.0
        self.saved = 0.0
        self.started = time.monotonic()


class JobQueue:
    """Runs downloads in the background."""

    def __init__(
        self, db: Database, config: Config, registry: SiteRegistry, context: Context,
        events: EventHub, loaders: dict[str, Loader],
    ):  # fmt: skip
        self.db = db
        self.config = config
        self.registry = registry
        self.context = context
        self.events = events
        self.loaders = loaders
        self._runs: dict[int, _Run] = {}
        self._threads: dict[int, threading.Thread] = {}
        self._wake = threading.Condition(threading.RLock())
        self._closing = False
        self._scheduler: threading.Thread | None = None

    # Lifecycle

    def start(self) -> None:
        """Recover after a restart and begin downloading."""
        self.config.work_dir.mkdir(parents=True, exist_ok=True)
        # The order is kept, so interrupted downloads are the first to continue.
        self.db.run("UPDATE jobs SET status = ? WHERE status = ?", QUEUED, RUNNING)
        for row in self.db.all("SELECT * FROM jobs WHERE status = ?", FINISHING):
            self._guard_finish(row["id"], 0)
        self._remove_leftovers()
        self._scheduler = threading.Thread(target=self._schedule, name="scheduler", daemon=True)
        self._scheduler.start()

    def close(self) -> None:
        """Stop all downloads; they continue after the next start."""
        with self._wake:
            self._closing = True
            for run in self._runs.values():
                run.stop.set()
            self._wake.notify_all()
            threads = list(self._threads.values())
        for thread in threads:
            thread.join(12)
        if self._scheduler:
            self._scheduler.join(5)

    def _remove_leftovers(self) -> None:
        keep = {
            row["work_id"]
            for row in self.db.all(
                "SELECT work_id FROM jobs WHERE status NOT IN ('done','canceled')"
            )
        }
        for folder in self.config.work_dir.iterdir():
            if folder.name not in keep:
                shutil.rmtree(folder, ignore_errors=True)

    # Commands

    def add(
        self, user_id: int, url: str, kind: str, options: dict[str, Any] | None = None,
        folder: str = "", title: str = "", again: bool = False,
    ) -> dict[str, Any]:  # fmt: skip
        """Queue a download. Raises AlreadyLoaded unless ``again`` is set."""
        if kind not in KINDS:
            raise ValueError("Please choose video, audio or images.")
        options = check_options(kind, options or {})
        folder = net.clean_folder(folder)
        url = net.check_url(url, self.config.allow_private_urls)
        site = self.registry.find(url)
        if kind not in site.kinds:
            raise ValueError(f"{site.name or 'This site'} does not offer this kind.")
        if not again:
            self._check_known(url, kind)
        with self._wake:
            job_id = self.db.insert(
                "INSERT INTO jobs (work_id, user_id, url, site_id, kind, options, folder, title, "
                "status, position, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "(SELECT COALESCE(MAX(position), 0) + 1 FROM jobs), ?)",
                uuid.uuid4().hex, user_id, url, site.id, kind, json.dumps(options), folder,
                title.strip()[:500], QUEUED, time.time(),
            )  # fmt: skip
            self._wake.notify_all()
        return self._changed(job_id)

    def _check_known(self, url: str, kind: str) -> None:
        known = self.db.one(
            "SELECT m.created_at, u.name FROM memory m LEFT JOIN users u ON u.id = m.user_id "
            "WHERE m.url = ? AND m.kind = ? ORDER BY m.created_at DESC",
            url, kind,
        )  # fmt: skip
        if known is not None:
            raise AlreadyLoaded(known["name"] or "", known["created_at"])

    def pause(self, job_id: int) -> dict[str, Any]:
        """Pause a download and keep its partial files."""
        return self._stop(job_id, PAUSED, (QUEUED, RUNNING))

    def cancel(self, job_id: int) -> dict[str, Any]:
        """Cancel a download and remove its partial files."""
        return self._stop(job_id, CANCELED, (QUEUED, RUNNING, PAUSED))

    def _stop(self, job_id: int, then: str, allowed: tuple[str, ...]) -> dict[str, Any]:
        with self._wake:
            row = self._row(job_id)
            if row["status"] not in allowed:
                raise ValueError("This is not possible right now.")
            if run := self._runs.get(job_id):
                # The worker sets the final state once the loader has stopped.
                run.then = then
                run.stop.set()
                return self.get(job_id)
            self._set_stopped(row, then)
        return self._changed(job_id)

    def _set_stopped(self, row: sqlite3.Row, status: str) -> None:
        finished = time.time() if status == CANCELED else None
        self.db.run(
            "UPDATE jobs SET status = ?, finished_at = ? WHERE id = ?", status, finished, row["id"]
        )
        if status == CANCELED:
            shutil.rmtree(self.config.work_dir / row["work_id"], ignore_errors=True)

    def resume(self, job_id: int) -> dict[str, Any]:
        """Continue a paused download or retry a failed or canceled one."""
        with self._wake:
            if self._row(job_id)["status"] not in (PAUSED, FAILED, CANCELED):
                raise ValueError("This is not possible right now.")
            if job_id in self._runs:
                raise ValueError("The download is still stopping. Please try again.")
            self.db.run(
                "UPDATE jobs SET status = ?, error = '', finished_at = NULL WHERE id = ?",
                QUEUED, job_id,
            )  # fmt: skip
            self._wake.notify_all()
        return self._changed(job_id)

    def move_to_front(self, job_id: int) -> dict[str, Any]:
        """Download this job next."""
        self._row(job_id)
        self.db.run(
            "UPDATE jobs SET position = (SELECT MIN(position) - 1 FROM jobs) WHERE id = ?", job_id
        )
        return self._changed(job_id)

    def delete(self, job_id: int, files: bool = False, forget: bool = False) -> None:
        """Remove a finished job from the history, optionally with its files."""
        with self._wake:
            row = self._row(job_id)
            if row["status"] not in FINISHED or job_id in self._runs:
                raise ValueError("Please cancel the download first.")
            if files:
                self._delete_files(row)
            if forget:
                self.db.run(
                    "DELETE FROM memory WHERE kind = ? AND (url = ? OR "
                    "(site_id = ? AND media_id = ?))",
                    row["kind"], row["url"], row["site_id"], row["media_id"],
                )  # fmt: skip
            self.db.run("DELETE FROM jobs WHERE id = ?", job_id)
            shutil.rmtree(self.config.work_dir / row["work_id"], ignore_errors=True)
        self.events.publish({"type": "deleted", "id": job_id, "user_id": row["user_id"]})

    def _delete_files(self, row: sqlite3.Row) -> None:
        root = self.config.download_dir
        folders = set()
        for _, name in json.loads(row["moves"]):
            path = root / name
            if path.resolve().is_relative_to(root):
                path.unlink(missing_ok=True)
                folders.add(path.parent)
        if row["kind"] == "images":
            for folder in folders - {root}:
                try:
                    folder.rmdir()
                except OSError:
                    pass  # Not empty: the user keeps other files there.

    def wake(self) -> None:
        """Look at the queue again, for example after a setting changed."""
        with self._wake:
            self._wake.notify_all()

    # Queries

    def _row(self, job_id: int) -> sqlite3.Row:
        row = self.db.one("SELECT * FROM jobs WHERE id = ?", job_id)
        if row is None:
            raise LookupError("Download not found.")
        return row

    def get(self, job_id: int) -> dict[str, Any]:
        """Return one job for the API."""
        return self._public(self._row(job_id))

    def log(self, job_id: int) -> str:
        """Return the log of a job."""
        with self._wake:
            run = self._runs.get(job_id)
            return "\n".join(run.log) if run else str(self._row(job_id)["log"])

    def find(
        self, statuses: tuple[str, ...], user_id: int | None = None, search: str = "",
        limit: int = 100, before: int | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """Return jobs; the queue in download order, the history newest first."""
        where = [f"status IN ({','.join('?' * len(statuses))})"]
        args: list[Any] = [*statuses]
        if user_id is not None:
            where.append("user_id = ?")
            args.append(user_id)
        if search:
            where.append("(instr(lower(title), lower(?)) OR instr(lower(url), lower(?)))")
            args += [search, search]
        if before is not None:
            where.append("id < ?")
            args.append(before)
        order = "position, id" if statuses == ACTIVE else "id DESC"
        rows = self.db.all(
            f"SELECT * FROM jobs WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?",
            *args, limit,
        )  # fmt: skip
        return [self._public(row) for row in rows]

    def _public(self, row: sqlite3.Row) -> dict[str, Any]:
        run = self._runs.get(row["id"])
        result = {
            key: row[key]
            for key in (
                "id", "user_id", "url", "site_id", "kind", "folder", "title", "status",
                "progress", "size", "seconds", "error", "created_at", "finished_at",
            )
        }  # fmt: skip
        result["options"] = json.loads(row["options"])
        result["files"] = [name for _, name in json.loads(row["moves"])]
        result["speed"] = run.speed if run else 0
        result["eta"] = run.eta if run else None
        return result

    def _changed(self, job_id: int) -> dict[str, Any]:
        job = self.get(job_id)
        self.events.publish({"type": "job", "job": job, "user_id": job["user_id"]})
        return job

    # Running

    def _schedule(self) -> None:
        while True:
            with self._wake:
                if self._closing:
                    return
                row = None
                if len(self._runs) < self.db.setting("parallel"):
                    row = self.db.one(
                        "SELECT id FROM jobs WHERE status = ? ORDER BY position, id LIMIT 1", QUEUED
                    )
                if row is None:
                    self._wake.wait()
                    continue
                job_id = row["id"]
                self.db.run("UPDATE jobs SET status = ? WHERE id = ?", RUNNING, job_id)
                run = self._runs[job_id] = _Run()
                thread = threading.Thread(
                    target=self._run, args=(job_id, run), name=f"job-{job_id}", daemon=True
                )
                self._threads[job_id] = thread
                thread.start()

    def _run(self, job_id: int, run: _Run) -> None:
        self._changed(job_id)
        try:
            self._load(job_id, run)
        except Stopped:
            with self._wake:
                self._set_stopped(self._row(job_id), run.then)
        except Exception as error:  # pylint: disable=broad-exception-caught
            # Loaders and site modules may fail in any way; one job must not stop the queue.
            self._fail(job_id, str(error) or type(error).__name__)
        finally:
            with self._wake:
                self.db.run(
                    "UPDATE jobs SET log = ?, seconds = seconds + ? WHERE id = ?",
                    "\n".join(run.log)[-LOG_LIMIT:], time.monotonic() - run.started, job_id,
                )  # fmt: skip
                del self._runs[job_id]
                del self._threads[job_id]
                self._wake.notify_all()
            self._changed(job_id)

    def _load(self, job_id: int, run: _Run) -> None:
        row = self._row(job_id)
        work = self.config.work_dir / row["work_id"]
        work.mkdir(parents=True, exist_ok=True)

        def report(**values: Any) -> None:
            self._report(job_id, run, values)

        site = self.registry.find(row["url"])
        item: Item | None = None
        if site.module is not None:
            item = site.inspect(self.context, row["url"])
            if item.entries:
                raise ValueError("This is an overview. Please choose single entries.")
            report(title=item.title, media_id=item.id)
        if run.stop.is_set():
            raise Stopped
        files = self.loaders[row["kind"]].load(
            Task(
                row["url"], row["kind"], json.loads(row["options"]), work, item, run.stop,
                report, run.log.append, self.config.allow_private_urls,
            )
        )  # fmt: skip
        with self._wake:
            if run.stop.is_set():
                raise Stopped
            self._plan_moves(job_id, work, files)
        self._changed(job_id)
        self._finish(job_id, time.monotonic() - run.started)

    def _report(self, job_id: int, run: _Run, values: dict[str, Any]) -> None:
        now = time.monotonic()
        run.speed = values.pop("speed", run.speed)
        run.eta = values.pop("eta", run.eta)
        values = {key: value for key, value in values.items() if value != ""}
        # Progress arrives many times per second and is only stored now and then.
        if set(values) <= {"progress"} and now - run.saved < 1:
            return
        run.saved = now
        for key, value in values.items():
            assert key in ("title", "media_id", "progress")
            self.db.run(f"UPDATE jobs SET {key} = ? WHERE id = ?", value, job_id)
        self._changed(job_id)

    def _fail(self, job_id: int, message: str) -> None:
        with self.db.transaction():
            self.db.run(
                "UPDATE jobs SET status = ?, error = ?, finished_at = ? WHERE id = ?",
                FAILED, message[:500], time.time(), job_id,
            )  # fmt: skip
            self._count(self._row(job_id), 0, failed=1)

    # Finishing: plan the moves, store the plan, move. A crash at any point can be completed.

    def _plan_moves(self, job_id: int, work: Path, files: list[Path]) -> None:
        row = self._row(job_id)
        title = net.safe_name(row["title"])
        folder = Path(row["folder"])
        if row["kind"] == "images":
            folder = self._free(folder / title)
            moves = [[path.name, str(folder / path.name)] for path in files]
        else:
            moves = [
                [
                    str(path.relative_to(work)),
                    str(self._free(folder / (title + path.suffix), path.suffix)),
                ]
                for path in files
            ]
        self.db.run(
            "UPDATE jobs SET status = ?, progress = 1, moves = ? WHERE id = ?",
            FINISHING, json.dumps(moves), job_id,
        )  # fmt: skip

    def _free(self, path: Path, suffix: str = "") -> Path:
        """Return the path, with a number added if the name is taken."""
        stem = path.name.removesuffix(suffix)
        candidate, number = path, 2
        while (self.config.download_dir / candidate).exists():
            candidate = path.with_name(f"{stem} ({number}){suffix}")
            number += 1
        return candidate

    def _guard_finish(self, job_id: int, seconds: float) -> None:
        try:
            self._finish(job_id, seconds)
        except OSError as error:
            self._fail(job_id, str(error))

    def _finish(self, job_id: int, seconds: float) -> None:
        row = self._row(job_id)
        work = self.config.work_dir / row["work_id"]
        root = self.config.download_dir
        moves = json.loads(row["moves"])
        for move in moves:
            source = work / move[0]
            while source.exists():
                target = root / move[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    # Reserve the name first, so nothing is ever overwritten.
                    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
                except FileExistsError:
                    if target.stat().st_size:
                        move[1] = str(self._free(Path(move[1]), target.suffix))
                        self.db.run(
                            "UPDATE jobs SET moves = ? WHERE id = ?", json.dumps(moves), job_id
                        )
                        continue
                try:
                    _move(source, target)
                except OSError:
                    target.unlink()  # Only the reserved, empty name.
                    raise
        size = sum((root / name).stat().st_size for _, name in moves if (root / name).exists())
        with self.db.transaction():
            now = time.time()
            self.db.run(
                "UPDATE jobs SET status = ?, size = ?, finished_at = ? WHERE id = ?",
                DONE, size, now, job_id,
            )  # fmt: skip
            self.db.run(
                "INSERT INTO memory VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
                "url = excluded.url, user_id = excluded.user_id, created_at = excluded.created_at",
                row["site_id"], row["media_id"] or row["url"], row["kind"], row["url"],
                row["user_id"], now,
            )  # fmt: skip
            self._count(row, size, seconds=row["seconds"] + seconds)
        shutil.rmtree(work, ignore_errors=True)

    def _count(self, row: sqlite3.Row, size: int, seconds: float = 0, failed: int = 0) -> None:
        self.db.run(
            "INSERT INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
            "downloads = downloads + excluded.downloads, failed = failed + excluded.failed, "
            "bytes = bytes + excluded.bytes, seconds = seconds + excluded.seconds",
            date.today().isoformat(), row["user_id"], row["site_id"], row["kind"],
            0 if failed else 1, failed, size, seconds,
        )  # fmt: skip


def _move(source: Path, target: Path) -> None:
    try:
        os.replace(source, target)
    except OSError:
        # The target folder is another file system: copy next to it, then swap in.
        temporary = target.with_name(f".{source.parent.name}-{source.name}.part")
        shutil.copyfile(source, temporary)
        os.replace(temporary, target)
        source.unlink()
