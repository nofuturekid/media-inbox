"""The download queue. It survives restarts, including downloads that were running."""

import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from . import net
from .config import Config
from .db import Database
from .events import EventHub
from .loaders import Stopped, Task
from .loaders.options import check_options
from .naming import split_title, video_height, video_name
from .nfo import write_nfo
from .sites import GENERIC, KINDS, Context, Item, SiteRegistry

QUEUED, RUNNING, FINISHING, PAUSED = "queued", "running", "finishing", "paused"
DONE, FAILED, CANCELED = "done", "failed", "canceled"
ACTIVE = (QUEUED, RUNNING, FINISHING, PAUSED)
FINISHED = (DONE, FAILED, CANCELED)
LOG_LIMIT = 20_000
# What a running job occupies. Files that are moved to their folder occupy nothing.
LOADING, WAITING, CONVERTING, NOTHING = "loading", "waiting", "converting", ""


class Loader(Protocol):
    """What the queue expects from a loader."""

    def load(self, task: Task) -> list[Path]:
        """Download into the work folder and return the finished files."""


class AlreadyLoaded(Exception):
    """The link was downloaded before or is already in the queue."""

    def __init__(self, user_name: str, created_at: float, queued: bool):
        super().__init__(
            "This link is already in the queue." if queued else "This link was downloaded before."
        )
        self.queued = queued
        self.user_name = user_name
        self.created_at = created_at


@dataclass(frozen=True)
class Target:
    """Where a download goes and what is written there.

    A download keeps all of it, so changing or deleting a folder never changes the queue.
    """

    path: str = ""
    # The folder of the app this comes from.
    folder_id: int | None = None
    # Write an .nfo file next to the download.
    nfo: bool = False
    # Name videos "Performer_-_Title_[1080p]" instead of "Title".
    detailed_names: bool = False


class _Run:
    """State of a running job that is not worth storing."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.then = QUEUED
        self.reason = ""
        self.speed = 0.0
        self.eta: float | None = None
        self.place = LOADING
        # What happens before and after the download itself: preparing, waiting or converting.
        self.step = "preparing"
        self.step_progress: float | None = None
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
        # Jobs that shall start even if many others still wait for their conversion.
        self._urgent: set[int] = set()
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
        target: Target = Target(), title: str = "", again: bool = False, thumbnail: str = "",
    ) -> dict[str, Any]:  # fmt: skip
        """Queue a download. Raises AlreadyLoaded unless ``again`` is set."""
        options = self._check_request(kind, options)
        url = self.registry.check(url, self.config.allow_private_urls)
        site_id = self._site_id(url, kind)
        # Checking and adding belong together: the same link may be shared twice at once.
        with self._wake:
            if not again and (known := self._known(url, kind)):
                raise AlreadyLoaded(known["name"] or "", known["created_at"], known["queued"])
            job_id = self._insert(
                user_id,
                url,
                site_id,
                kind,
                options,
                target,
                title,
                None,
                again,
                thumbnail,
            )
            self._wake.notify_all()
        return self._changed(job_id)

    def add_group(
        self, user_id: int, url: str, title: str, entries: list[tuple[str, str, str]], kind: str,
        options: dict[str, Any] | None = None, target: Target = Target(), again: bool = False,
    ) -> dict[str, Any]:  # fmt: skip
        """Queue several entries (address, title, picture) as one group; known ones are skipped."""
        options = self._check_request(kind, options)
        new: dict[str, tuple[str, str, str]] = {}
        hosts: set[str] = set()
        for entry_url, entry_title, thumbnail in entries:
            # A playlist repeats the same host, so its address is looked up only once.
            host = urlsplit(entry_url.strip()).netloc
            clean = self.registry.check(entry_url, self.config.allow_private_urls or host in hosts)
            hosts.add(host)
            site_id = self._site_id(clean, kind)
            new[clean] = (site_id, entry_title, thumbnail)
        result: dict[str, Any] = {"group": None}
        with self._wake, self.db.transaction():
            if not again:
                new = {clean: v for clean, v in new.items() if not self._known(clean, kind)}
            result["skipped"] = len(entries) - len(new)
            if not new:
                return result
            group_id = self.db.insert(
                "INSERT INTO groups (user_id, title, url, created_at) VALUES (?, ?, ?, ?)",
                user_id, title.strip()[:500] or url, url, time.time(),
            )  # fmt: skip
            for clean, (site_id, entry_title, thumbnail) in new.items():
                self._insert(
                    user_id, clean, site_id, kind, options, target, entry_title, group_id, again,
                    thumbnail,
                )  # fmt: skip
            self._wake.notify_all()
        result["group"] = self.group(group_id)
        self._queue_changed()
        return result

    @staticmethod
    def _check_request(kind: str, options: dict[str, Any] | None) -> dict[str, Any]:
        if kind not in KINDS:
            raise ValueError("Please choose video, audio or images.")
        return check_options(kind, options or {})

    def _site_id(self, url: str, kind: str) -> str:
        site = self.registry.find(url)
        if kind not in site.kinds:
            raise ValueError(f"{site.name or 'This site'} does not offer this kind.")
        return site.id

    def _insert(
        self, user_id: int, url: str, site_id: str, kind: str, options: dict[str, Any],
        target: Target, title: str, group_id: int | None, again: bool, thumbnail: str,
    ) -> int:  # fmt: skip
        return self.db.insert(
            "INSERT INTO jobs (work_id, user_id, url, site_id, kind, options, folder, title, "
            "status, position, created_at, group_id, folder_id, nfo, detailed_names, again, "
            "details) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "(SELECT COALESCE(MAX(position), 0) + 1 FROM jobs), ?, ?, "
            # The folder may have been deleted a moment ago; its path and switches still count.
            "(SELECT id FROM folders WHERE id = ?), ?, ?, ?, ?)",
            uuid.uuid4().hex, user_id, url, site_id, kind, json.dumps(options),
            net.clean_folder(target.path), title.strip()[:500], QUEUED, time.time(), group_id,
            target.folder_id, target.nfo, target.detailed_names, again,
            json.dumps({"thumbnail": thumbnail} if thumbnail else {}),
        )  # fmt: skip

    def known_kinds(self, urls: list[str]) -> dict[str, list[str]]:
        """Return which kinds of these links were downloaded before or are in the queue."""
        result: dict[str, list[str]] = {}
        for start in range(0, len(urls), 500):
            part = tuple(urls[start : start + 500])
            for row in self.db.all(
                f"SELECT url, kind FROM memory WHERE url IN ({_marks(part)}) UNION "
                f"SELECT url, kind FROM jobs WHERE url IN ({_marks(part)}) "
                f"AND status IN ({_marks(ACTIVE)})",
                *part, *part, *ACTIVE,
            ):  # fmt: skip
                result.setdefault(row["url"], []).append(row["kind"])
        return result

    def known_media(self, site_id: str, links: list[tuple[str, str]]) -> list[list[str]]:
        """Like known_kinds, but by the ids a site uses; this finds other addresses too.

        Takes address and id of each link and returns the kinds in the same order.
        """
        result: dict[str, list[str]] = {}
        names = [media_id and _media_key(site_id, url, media_id) for url, media_id in links]
        keys = list({name for name in names if name})
        for start in range(0, len(keys), 500):
            part = tuple(keys[start : start + 500])
            for row in self.db.all(
                f"SELECT media_id, kind FROM memory WHERE site_id = ? AND media_id IN "
                f"({_marks(part)}) UNION SELECT media_id, kind FROM jobs WHERE site_id = ? "
                f"AND media_id IN ({_marks(part)}) AND status IN ({_marks(ACTIVE)})",
                site_id, *part, site_id, *part, *ACTIVE,
            ):  # fmt: skip
                result.setdefault(row["media_id"], []).append(row["kind"])
        return [result.get(name, []) for name in names]

    def _known(self, url: str, kind: str) -> sqlite3.Row | None:
        """Find an earlier or unfinished download of the same address."""
        return self.db.one(
            "SELECT k.*, COALESCE(NULLIF(u.display_name, ''), u.username) AS name FROM ("
            "SELECT user_id, created_at, 1 AS queued FROM jobs WHERE url = ? AND kind = ? "
            f"AND status IN ({_marks(ACTIVE)}) UNION ALL "
            "SELECT user_id, created_at, 0 FROM memory WHERE url = ? AND kind = ?"
            ") k LEFT JOIN users u ON u.id = k.user_id ORDER BY queued DESC, created_at DESC",
            url, kind, *ACTIVE, url, kind,
        )  # fmt: skip

    def _twin(self, row: sqlite3.Row) -> str:
        """Find the same media under another address and say why this job is not needed.

        Two unfinished jobs would otherwise give way to each other, so only the newer one does.
        """
        same = (row["site_id"], row["media_id"], row["kind"])
        if self.db.one(
            f"SELECT 1 FROM jobs WHERE site_id = ? AND media_id = ? AND kind = ? AND id < ? "
            f"AND status IN ({_marks(ACTIVE)})",
            *same, row["id"], *ACTIVE,
        ):  # fmt: skip
            return "Already in the queue under another address."
        if self.db.one(
            "SELECT 1 FROM memory WHERE site_id = ? AND media_id = ? AND kind = ?", *same
        ):
            return "Already downloaded under another address."
        return ""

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
                self._wake.notify_all()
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
            # Bringing back a canceled download, for example a duplicate, is a clear decision.
            self.db.run(
                "UPDATE jobs SET again = again OR status = ?, status = ?, error = '', "
                "finished_at = NULL WHERE id = ?",
                CANCELED, QUEUED, job_id,
            )  # fmt: skip
            self._wake.notify_all()
        return self._changed(job_id)

    def move_to_front(self, job_id: int) -> dict[str, Any]:
        """Download this job as soon as a place is free."""
        self._row(job_id)
        self._to_front(job_id)
        return self._changed(job_id)

    def _to_front(self, job_id: int) -> None:
        self.db.run(
            "UPDATE jobs SET position = (SELECT MIN(position) - 1 FROM jobs) WHERE id = ?", job_id
        )

    def load_now(self, job_id: int) -> dict[str, Any]:
        """Start a job immediately.

        If every place is taken, the running download that is last in the order makes room. It
        goes back to the queue and later continues where it stopped.
        """
        with self._wake:
            if job_id not in self._runs:
                if self._row(job_id)["status"] != QUEUED:
                    self.resume(job_id)
                self._to_front(job_id)
                self._make_room()
                self._urgent.add(job_id)
                self._wake.notify_all()
        return self._changed(job_id)

    def _make_room(self) -> None:
        if self._count_places(LOADING) < self.db.setting("parallel"):
            return
        rows = self.db.all("SELECT id FROM jobs WHERE status = ? ORDER BY position DESC", RUNNING)
        for row in rows:
            run = self._runs.get(row["id"])
            if run is not None and run.place == LOADING and not run.stop.is_set():
                run.stop.set()  # The default for a stopped run is to be queued again.
                return

    def move(self, job_ids: list[int], before: int | None = None) -> None:
        """Move unfinished jobs, in the given order, before another one or to the end."""
        with self._wake, self.db.transaction():
            order = [
                row["id"]
                for row in self.db.all(
                    f"SELECT id FROM jobs WHERE status IN ({_marks(ACTIVE)}) ORDER BY position, id",
                    *ACTIVE,
                )
            ]
            moved = list(dict.fromkeys(job_ids))
            if before in moved:
                return
            if not set(moved) <= set(order) or (before is not None and before not in order):
                raise LookupError("One of the downloads is already finished.")
            rest = [job_id for job_id in order if job_id not in set(moved)]
            index = len(rest) if before is None else rest.index(before)
            for position, job_id in enumerate([*rest[:index], *moved, *rest[index:]], 1):
                self.db.run("UPDATE jobs SET position = ? WHERE id = ?", position, job_id)
        self._queue_changed()

    # Groups

    def group(self, group_id: int) -> dict[str, Any]:
        """Return a summary of one group."""
        found = self.groups(group_id=group_id)
        if not found:
            raise LookupError("Group not found.")
        return found[0]

    def groups(
        self, user_id: int | None = None, group_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Summarize groups, so a long playlist is one line until it is opened."""
        rows = self.db.all(
            "SELECT g.*, COUNT(*) AS total, AVG(CASE j.status WHEN 'done' THEN 1 ELSE j.progress "
            "END) AS progress, SUM(j.size) AS size, "
            "MAX(j.finished_at) AS finished_at, "
            + ", ".join(f"SUM(j.status = '{name}') AS {name}" for name in (*ACTIVE, *FINISHED))
            + ", MIN(CASE WHEN j.status IN ('queued', 'paused') THEN j.position END) AS position "
            "FROM groups g JOIN jobs j ON j.group_id = g.id "
            "WHERE (?1 IS NULL OR g.user_id = ?1) AND (?2 IS NULL OR g.id = ?2) "
            "GROUP BY g.id ORDER BY g.id",
            user_id, group_id,
        )  # fmt: skip
        return [dict(row) for row in rows]

    def group_jobs(self, group_id: int, statuses: tuple[str, ...] = ACTIVE) -> list[int]:
        """Return the job ids of a group in download order."""
        rows = self.db.all(
            f"SELECT id FROM jobs WHERE group_id = ? AND status IN ({_marks(statuses)}) "
            "ORDER BY position, id",
            group_id, *statuses,
        )  # fmt: skip
        return [row["id"] for row in rows]

    def first_waiting(self, group_id: int) -> int:
        """Return the job that marks the place of a group in the queue."""
        jobs = self.group_jobs(group_id, (QUEUED, PAUSED)) or self.group_jobs(group_id)
        if not jobs:
            raise LookupError("This group is already finished.")
        return jobs[0]

    def change_group(self, group_id: int, action: str) -> dict[str, Any]:
        """Apply an action to every job of a group it fits."""
        with self._wake, self.db.transaction():
            if action == "front":
                jobs = self.group_jobs(group_id, (QUEUED, PAUSED))
                for job_id in reversed(jobs):
                    self._to_front(job_id)
            else:
                command, statuses = {
                    "pause": (self.pause, (QUEUED, RUNNING)),
                    "resume": (self.resume, (PAUSED,)),
                    "retry": (self.resume, (FAILED,)),
                    "cancel": (self.cancel, (QUEUED, RUNNING, PAUSED)),
                }[action]
                for job_id in self.group_jobs(group_id, statuses):
                    if statuses == (PAUSED,) and job_id in self._runs:
                        continue
                    command(job_id)
        self._queue_changed()
        return self.group(group_id)

    def change_all(self, action: str, user_id: int | None) -> None:
        """Pause or resume the whole queue."""
        command, statuses = {
            "pause": (self.pause, (QUEUED, RUNNING)),
            "resume": (self.resume, (PAUSED,)),
        }[action]
        with self._wake, self.db.transaction():
            for job in self.find(statuses, user_id, limit=100_000):
                if action == "pause" or job["id"] not in self._runs:
                    command(job["id"])
        self._queue_changed()

    def clean_history(self, days: int) -> None:
        """Remove old entries from the history. Files are never touched."""
        limit = time.time() - days * 86400
        for row in self.db.all(
            "SELECT id FROM jobs WHERE status IN ('done', 'failed', 'canceled') "
            "AND finished_at < ?",
            limit,
        ):
            self.delete(row["id"])

    def delete_group(self, group_id: int, files: bool = False, forget: bool = False) -> None:
        """Remove the finished jobs of a group from the history."""
        for job_id in self.group_jobs(group_id, FINISHED):
            self.delete(job_id, files, forget)

    def _queue_changed(self) -> None:
        """Tell browsers to load the queue again; cheaper than one event per job."""
        self.events.publish({"type": "queue"})

    def delete(self, job_id: int, files: bool = False, forget: bool = False) -> None:
        """Remove a finished job from the history, optionally with its files.

        ``forget``, or removing the files, also forgets that the link was loaded.
        """
        with self._wake:
            row = self._row(job_id)
            if row["status"] not in FINISHED or job_id in self._runs:
                raise ValueError("Please cancel the download first.")
            if files:
                self._delete_files(row)
            # Without its files, the download can be wanted again.
            if forget or files:
                self.db.run(
                    "DELETE FROM memory WHERE kind = ? AND (url = ? OR "
                    "(site_id = ? AND media_id = ?))",
                    row["kind"], row["url"], row["site_id"], row["media_id"],
                )  # fmt: skip
            self.db.run("DELETE FROM jobs WHERE id = ?", job_id)
            self.db.run(
                "DELETE FROM groups WHERE id = ? AND id NOT IN "
                "(SELECT group_id FROM jobs WHERE group_id IS NOT NULL)",
                row["group_id"],
            )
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
                _remove_if_empty(folder)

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
        limit: int = 100, before: int | None = None, group: int | None = None,
        filters: dict[str, Any] | None = None, folder: str | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """Return jobs; the queue in download order, the history newest first.

        ``group`` limits the list to one group; 0 means jobs without a group. ``folder`` is a
        path and includes everything below it.
        """
        where = [f"status IN ({_marks(statuses)})"]
        args: list[Any] = [*statuses]
        if user_id is not None:
            where.append("user_id = ?")
            args.append(user_id)
        if search:
            where.append("(instr(lower(title), lower(?)) OR instr(lower(url), lower(?)))")
            args += [search, search]
        for name, value in (filters or {}).items():
            assert name in ("kind", "status", "user_id")
            where.append(f"{name} = ?")
            args.append(value)
        if folder is not None:
            where.append("(folder = ? OR substr(folder, 1, ?) = ?)")
            args += [folder, len(folder) + 1, f"{folder}/"]
        if group is not None:
            where.append("COALESCE(group_id, 0) = ?")
            args.append(group)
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
                "group_id", "position", "folder_id",
            )
        }  # fmt: skip
        result["site_name"] = self.registry.name(row["site_id"], row["url"])
        result["options"] = json.loads(row["options"])
        result["thumbnail"] = json.loads(row["details"]).get("thumbnail", "")
        result["files"] = [name for _, name in json.loads(row["moves"])]
        result["speed"] = run.speed if run else 0
        result["eta"] = run.eta if run else None
        result["step"] = run.step if run else ""
        result["step_progress"] = run.step_progress if run else None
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
                row = self._next()
                if row is None:
                    self._wake.wait()
                    continue
                job_id = row["id"]
                self._urgent.discard(job_id)
                self.db.run("UPDATE jobs SET status = ? WHERE id = ?", RUNNING, job_id)
                run = self._runs[job_id] = _Run()
                thread = threading.Thread(
                    target=self._run, args=(job_id, run), name=f"job-{job_id}", daemon=True
                )
                self._threads[job_id] = thread
                thread.start()

    def _count_places(self, place: str) -> int:
        return sum(run.place == place for run in self._runs.values())

    def _next(self) -> sqlite3.Row | None:
        """Return the job to start now, if there is a place for it."""
        limit = self.db.setting("parallel")
        if self._count_places(LOADING) >= limit:
            return None
        row = self.db.one(
            "SELECT id FROM jobs WHERE status = ? ORDER BY position, id LIMIT 1", QUEUED
        )
        # Without this limit, a fast connection would fill the disk with unconverted files.
        if row and self._count_places(WAITING) >= limit and row["id"] not in self._urgent:
            return None
        return row

    @contextmanager
    def _conversion(self, job_id: int, run: _Run) -> Iterator[None]:
        """Give the place of a download to the next one and wait for a place to convert."""
        with self._wake:
            run.place = WAITING
            self._wake.notify_all()
            since = time.monotonic()
            while not run.stop.is_set() and not self._may_convert(job_id):
                if run.step != "waiting":
                    run.step, run.speed, run.eta = "waiting", 0, None
                    self._changed(job_id)
                self._wake.wait()
            # Waiting is not work and must not count as such.
            run.started += time.monotonic() - since
            if run.stop.is_set():
                raise Stopped
            run.place = CONVERTING
            self._wake.notify_all()
        try:
            yield
        finally:
            with self._wake:
                run.place = NOTHING
                self._wake.notify_all()

    def _may_convert(self, job_id: int) -> bool:
        if self._count_places(CONVERTING) >= self.db.setting("conversions"):
            return False
        waiting = tuple(number for number, run in self._runs.items() if run.place == WAITING)
        first = self.db.one(
            f"SELECT id FROM jobs WHERE id IN ({_marks(waiting)}) ORDER BY position, id LIMIT 1",
            *waiting,
        )
        return first is not None and first["id"] == job_id

    def _run(self, job_id: int, run: _Run) -> None:
        self._changed(job_id)
        try:
            self._load(job_id, run)
        except Stopped:
            with self._wake:
                self._set_stopped(self._row(job_id), run.then)
                if run.then == CANCELED:
                    self.db.run("UPDATE jobs SET error = ? WHERE id = ?", run.reason, job_id)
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
                # Inside the lock: a moment later the user may have deleted the download.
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
            report(title=item.title, media_id=item.id, details=item.details())
        if run.stop.is_set():
            raise Stopped
        files = self.loaders[row["kind"]].load(
            Task(
                row["url"], row["kind"], json.loads(row["options"]), work, item, run.stop,
                report, run.log.append, self.config.allow_private_urls,
                lambda: self._conversion(job_id, run),
            )
        )  # fmt: skip
        row = self._row(job_id)
        details = json.loads(row["details"])
        performers = details.get("performers") or []
        title, name = row["title"], ""
        if row["kind"] == "video":
            title = split_title(title, performers)
            if row["detailed_names"]:
                name = video_name(title, performers, video_height(files[0]))
            else:
                name = video_name(row["title"], [], None)
        if row["nfo"]:
            nfo = "gallery.nfo" if row["kind"] == "images" else "media.nfo"
            files.append(write_nfo(work / nfo, title, row["url"], details))
        with self._wake:
            if run.stop.is_set():
                raise Stopped
            self._plan_moves(job_id, work, files, name)
        self._changed(job_id)
        self._finish(job_id, time.monotonic() - run.started)

    def _report(self, job_id: int, run: _Run, values: dict[str, Any]) -> None:
        now = time.monotonic()
        run.speed = values.pop("speed", run.speed)
        run.eta = values.pop("eta", run.eta)
        run.step_progress = values.pop("step_progress", run.step_progress)
        step = values.pop("step", run.step)
        # These must never be dropped, or the display stands still until the next step.
        urgent = step != run.step or values.get("progress") == 1
        run.step = step
        values = {key: value for key, value in values.items() if value != ""}
        if "details" in values or "media_id" in values:
            row = self._row(job_id)
            # The site module and yt-dlp may both know something.
            details = {**json.loads(row["details"]), **values.get("details", {})}
            if "details" in values:
                values["details"] = json.dumps(details)
            if "media_id" in values:
                address = details.get("address") or row["url"]
                values["media_id"] = _media_key(row["site_id"], address, values["media_id"])
        # Progress arrives many times per second and is only stored now and then.
        if set(values) <= {"progress"} and not urgent and now - run.saved < 1:
            return
        run.saved = now
        if "title" in values:
            site = self.registry.find(self._row(job_id)["url"])
            values["title"] = site.clean_title(values["title"])
        for key, value in values.items():
            assert key in ("title", "media_id", "progress", "details")
            self.db.run(f"UPDATE jobs SET {key} = ? WHERE id = ?", value, job_id)
        if "media_id" in values:
            with self._wake:
                row = self._row(job_id)
                if not row["again"] and not run.stop.is_set() and (reason := self._twin(row)):
                    run.then, run.reason = CANCELED, reason
                    run.stop.set()
        self._changed(job_id)

    def _fail(self, job_id: int, message: str) -> None:
        with self.db.transaction():
            self.db.run(
                "UPDATE jobs SET status = ?, error = ?, finished_at = ? WHERE id = ?",
                FAILED, message[:500], time.time(), job_id,
            )  # fmt: skip
            self._count(self._row(job_id), 0, failed=1)

    # Finishing: plan the moves, store the plan, move. A crash at any point can be completed.

    def _plan_moves(self, job_id: int, work: Path, files: list[Path], name: str) -> None:
        """Choose free names. ``name`` is the wanted name of a video, empty for other kinds."""
        row = self._row(job_id)
        folder = Path(row["folder"])
        if row["kind"] == "images":
            folder = self._free(folder / net.safe_name(row["title"]))
            moves = [[path.name, str(folder / path.name)] for path in files]
        else:
            stem = folder / (name or net.safe_name(row["title"]))
            stem = self._free_stem(stem, [path.suffix for path in files], bool(name))
            moves = [[str(path.relative_to(work)), f"{stem}{path.suffix}"] for path in files]
        self.db.run(
            "UPDATE jobs SET status = ?, progress = 1, moves = ?, file_name = ? WHERE id = ?",
            FINISHING, json.dumps(moves), name, job_id,
        )  # fmt: skip

    def _taken(self) -> Callable[[Path], bool]:
        """Return a check for names that exist or that a finishing download is about to use."""
        planned: set[Path] = set()
        for row in self.db.all("SELECT kind, moves FROM jobs WHERE status = ?", FINISHING):
            targets = [Path(name) for _, name in json.loads(row["moves"])]
            planned.update(targets)
            if row["kind"] == "images":
                planned.update(target.parent for target in targets)
        return lambda path: path in planned or (self.config.download_dir / path).exists()

    def _free(self, path: Path) -> Path:
        """Return the path of a folder, with a number added if the name is taken."""
        return self._free_stem(path, [""])

    def _free_stem(self, stem: Path, endings: list[str], video: bool = False) -> Path:
        """Return a name that is free with every ending, with a number added if needed.

        A video also avoids names that belong to another video or its .nfo file.
        """
        taken = self._taken()
        if video:
            endings = list({*endings, ".mp4", ".mkv", ".webm", ".nfo"})
        candidate, number = stem, 2
        # Older files may have spaces in their names.
        space = " " if " " in stem.name else "_"
        while any(taken(Path(f"{candidate}{ending}")) for ending in endings):
            candidate = stem.with_name(f"{stem.name}{space}({number})")
            number += 1
        return candidate

    def _guard_finish(self, job_id: int, seconds: float) -> None:
        try:
            self._finish(job_id, seconds, recovered=True)
        except OSError as error:
            self._fail(job_id, str(error))

    def _reserve_all(self, row: sqlite3.Row, work: Path, recovered: bool) -> list[list[str]]:
        """Claim every planned name before the first file moves, so they stay together."""
        root = self.config.download_dir
        moves: list[list[str]] = json.loads(row["moves"])
        while True:
            waiting = [root / name for source, name in moves if (work / source).exists()]
            created: list[Path] = []
            for target in waiting:
                # After a crash, an empty file is the name this job had claimed before.
                if _create(target):
                    created.append(target)
                elif not (recovered and target.is_file() and target.stat().st_size == 0):
                    break
            else:
                return moves
            # Somebody else just took one of the names: choose new ones for all files.
            for target in created:
                target.unlink()
            with self._wake:
                moves = self._rename_plan(row, moves, work)
                self._save_moves(row["id"], moves)

    def _rename_plan(self, row: sqlite3.Row, moves: list[list[str]], work: Path) -> list[list[str]]:
        root = self.config.download_dir
        old = Path(moves[0][1])
        if row["kind"] == "images":
            folder = self._free(old.parent)
            result = [[source, str(folder / Path(name).name)] for source, name in moves]
        else:
            stem = old.with_name(row["file_name"] or old.stem)
            endings = [Path(name).suffix for _, name in moves]
            stem = self._free_stem(stem, endings, bool(row["file_name"]))
            result = [[source, f"{stem}{Path(name).suffix}"] for source, name in moves]
        for (source, name), (_, new) in zip(moves, result, strict=True):
            # After a crash, a part of the files may already be in place.
            if not (work / source).exists() and (root / name).is_file() and _create(root / new):
                _move_reserved(root / name, root / new)
        return result

    def _finish(self, job_id: int, seconds: float, recovered: bool = False) -> None:
        row = self._row(job_id)
        work = self.config.work_dir / row["work_id"]
        root = self.config.download_dir
        moves = self._reserve_all(row, work, recovered)
        try:
            for source, name in moves:
                if (work / source).exists():
                    _move(work / source, root / name)
        except OSError:
            for source, name in moves:
                if (work / source).exists():
                    (root / name).unlink(missing_ok=True)  # Only the reserved, empty name.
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

    def _save_moves(self, job_id: int, moves: list[list[str]]) -> None:
        self.db.run("UPDATE jobs SET moves = ? WHERE id = ?", json.dumps(moves), job_id)

    def change_folder(self, job_ids: list[int], target: Target) -> None:
        """Change the target of downloads; files that are already there move along."""
        with self._wake:
            status = {job_id: self._row(job_id)["status"] for job_id in job_ids}
            if FINISHING in status.values():
                raise ValueError("The download is being finished. Please try again.")
            # In the same lock, because one of these may start finishing right after it.
            for job_id, before in status.items():
                if before != DONE:
                    self._set_target(job_id, target)
        # What is done stays done, so the queue can go on between the files.
        for job_id, before in status.items():
            if before == DONE:
                self._set_target(job_id, target)

    def _set_target(self, job_id: int, target: Target) -> None:
        with self._wake:
            row = self._row(job_id)
            if row["status"] == DONE and row["folder"] != target.path:
                self._relocate(row, Path(target.path))
            self.db.run(
                "UPDATE jobs SET folder = ?, folder_id = (SELECT id FROM folders WHERE id = ?), "
                "nfo = ?, detailed_names = ? WHERE id = ?",
                target.path, target.folder_id, target.nfo, target.detailed_names, job_id,
            )  # fmt: skip
        self._changed(job_id)

    def _relocate(self, row: sqlite3.Row, folder: Path) -> None:
        root = self.config.download_dir
        moves = json.loads(row["moves"])
        # Files the user moved or deleted are left alone.
        present = [move for move in moves if (root / move[1]).is_file()]
        if not present:
            return
        old = Path(present[0][1])
        while True:
            if row["kind"] == "images":
                target = self._free(folder / old.parent.name)
                names = [target / Path(name).name for _, name in present]
            else:
                endings = [Path(name).suffix for _, name in present]
                stem = folder / (row["file_name"] or old.stem)
                stem = self._free_stem(stem, endings, bool(row["file_name"]))
                names = [Path(f"{stem}{ending}") for ending in endings]
            created = []
            for name in names:
                if not _create(root / name):
                    break
                created.append(name)
            else:
                break
            for name in created:
                (root / name).unlink()
        for move, name in zip(present, names, strict=True):
            _move_reserved(root / move[1], root / name)
            move[1] = str(name)
            self._save_moves(row["id"], moves)
        if row["kind"] == "images":
            _remove_if_empty(root / old.parent)

    def _count(self, row: sqlite3.Row, size: int, seconds: float = 0, failed: int = 0) -> None:
        site_id = row["site_id"]
        if site_id == GENERIC.id:
            # Without a package, the host tells the sites apart.
            address = json.loads(row["details"]).get("address") or row["url"]
            site_id = net.host(address) or site_id
        self.db.run(
            "INSERT INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
            "downloads = downloads + excluded.downloads, failed = failed + excluded.failed, "
            "bytes = bytes + excluded.bytes, seconds = seconds + excluded.seconds",
            date.today().isoformat(), row["user_id"], site_id, row["kind"],
            0 if failed else 1, failed, size, seconds,
        )  # fmt: skip


def _marks(values: tuple[Any, ...]) -> str:
    return ",".join("?" * len(values))


def _media_key(site_id: str, url: str, media_id: str) -> str:
    """Links without a package share one site id, so their media ids are only unique per host."""
    return f"{net.host(url)}:{media_id}" if site_id == GENERIC.id else media_id


def _create(target: Path) -> bool:
    """Claim a file name with an empty file, so nothing is ever overwritten."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    except FileExistsError:
        return False
    return True


def _move_reserved(source: Path, target: Path) -> None:
    try:
        _move(source, target)
    except OSError:
        target.unlink()  # Only the reserved, empty name.
        raise


def _remove_if_empty(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass  # The user keeps other files there.


def _move(source: Path, target: Path) -> None:
    try:
        os.replace(source, target)
    except OSError:
        # The target folder is another file system: copy next to it, then swap in.
        temporary = target.with_name(f".{source.parent.name}-{source.name}.part")
        try:
            shutil.copyfile(source, temporary)
            os.replace(temporary, target)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise
        source.unlink()
