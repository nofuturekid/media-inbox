"""Inbox state: queue, history, downloads, filesystem helpers."""

import contextlib
import json
import os
import queue
import signal
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from . import sites
from .config import MAX_PARALLEL_JOBS, normalize_subfolder
from .downloaders import (
    DownloadHelpersMixin,
    SxypixDownloaderMixin,
    YtDlpDownloaderMixin,
)
from .settings import SettingsMixin
from .sites import sxypix
from .storage import StorageMixin


class Inbox(  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    StorageMixin,
    SettingsMixin,
    DownloadHelpersMixin,
    SxypixDownloaderMixin,
    YtDlpDownloaderMixin,
):
    """Thread-safe download queue, history and configuration state."""

    def __init__(self, config, history_file=None, config_path=None, queue_file=None):
        """Initialize the inbox state and start the worker threads."""
        self.config = config
        self.config_path = Path(config_path).expanduser() if config_path else None
        self.output_dir = self._global_output_dir()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        base_config = Path.home() / ".config" / "media-inbox"
        self.history_file = Path(history_file or base_config / "history.json").expanduser()
        self.queue_file = Path(queue_file or base_config / "queue.json").expanduser()
        self.jobs = {}
        self.order = []
        self.history = self._load_history()
        self._load_queue()
        self.processes = {}
        self.canceled = set()
        self.lock = threading.Lock()
        self.queue = queue.Queue()
        self._worker_count = 0
        try:
            workers = int(config.get("parallel_jobs", 5))
        except (TypeError, ValueError):
            workers = 5
        self.parallel_jobs = max(1, min(workers, MAX_PARALLEL_JOBS))
        self.set_parallel_jobs(self.parallel_jobs)
        for job_id in self.order:
            if self.jobs[job_id]["status"] == "queued":
                self.queue.put(job_id)

    def _load_queue(self):
        """Load persisted queue entries from disk."""
        try:
            data = json.loads(self.queue_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, list):
            return
        dirty = False
        seen = set()
        for item in data:
            if not isinstance(item, dict):
                continue
            job_id = item.get("id")
            url = item.get("url")
            if not isinstance(job_id, str) or not job_id or job_id in seen:
                continue
            if not isinstance(url, str) or not url:
                continue
            seen.add(job_id)
            status = item.get("status")
            if status in ("canceled", "canceling"):
                self._load_canceled_item(item, job_id)
                dirty = True
                continue
            if status == "running":
                status = "queued"
            if status not in ("queued", "paused"):
                continue
            self.jobs[job_id] = self._load_queue_job(item, job_id, url, status)
            self.order.append(job_id)
        if dirty:
            self._save_queue_locked()

    def _load_canceled_item(self, item, job_id):
        """Move a persisted cancellation into history so it never reruns."""
        if any(entry.get("id") == job_id for entry in self.history):
            return
        canceled = dict(item)
        canceled["status"] = "canceled"
        message = item.get("message")
        canceled["message"] = (
            "Canceled." if not isinstance(message, str) or message == "Canceling ..." else message
        )
        canceled["finished"] = canceled.get("finished") or time.time()
        self.history.insert(0, canceled)
        del self.history[1000:]
        self._save_history_locked()

    @staticmethod
    def _load_queue_job(item, job_id, url, status):
        """Build an active job dict from a persisted queue entry."""
        try:
            subfolder = normalize_subfolder(item.get("subfolder", ""))
        except ValueError:
            subfolder = ""
        log = item.get("log")
        log = [str(line) for line in log] if isinstance(log, list) else []
        try:
            progress = float(item.get("progress", 0.0))
        except (TypeError, ValueError):
            progress = 0.0
        message = item.get("message")
        if not isinstance(message, str) or not message.strip():
            message = "Paused" if status == "paused" else "Queued"
        kind = item.get("kind")
        if not isinstance(kind, str) or not kind:
            kind = "yt-dlp"
        preset = item.get("preset")
        if not isinstance(preset, str):
            preset = ""
        path = item.get("path")
        if not isinstance(path, str):
            path = ""
        created = item.get("created")
        if not isinstance(created, (int, float)):
            created = time.time()
        job = {
            "id": job_id,
            "url": url,
            "kind": kind,
            "preset": preset,
            "subfolder": subfolder,
            "status": status,
            "progress": progress,
            "message": message,
            "path": path,
            "log": log,
            "created": created,
        }
        if isinstance(item.get("files"), list):
            job["files"] = item["files"]
        return job

    def _save_queue_locked(self):
        """Persist the active queue while holding the lock."""
        try:
            self.queue_file.parent.mkdir(parents=True, exist_ok=True)
            jobs = [dict(self.jobs[jid]) for jid in self.order if jid in self.jobs]
            tmp = self.queue_file.with_name(self.queue_file.name + ".tmp")
            tmp.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
            os.replace(tmp, self.queue_file)
        except OSError as error:
            print(f"Warning: could not save queue: {error}", file=sys.stderr, flush=True)

    def _load_history(self):
        """Load persisted history entries from disk."""
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_history_locked(self):
        """Persist history entries while holding the lock."""
        try:
            self.history_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.history_file.with_name(self.history_file.name + ".tmp")
            tmp.write_text(json.dumps(self.history, indent=2), encoding="utf-8")
            os.replace(tmp, self.history_file)
        except OSError as error:
            print(f"Warning: could not save history: {error}", file=sys.stderr, flush=True)

    def add(self, url, subfolder="", preset=None):  # pylint: disable=too-many-branches
        """Add a tag, job or entry."""
        url = url.strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Please enter a valid http(s) URL.")
        subfolder = normalize_subfolder(subfolder)
        module = sites.match(url)
        if module is None:
            raise ValueError("Unsupported URL.")
        validator = getattr(module, "validate_add_url", None)
        if validator:
            validator(url)
        kind = module.SPEC.get("job_kind", "yt-dlp")
        preset = self.resolve_preset_id(kind, preset)
        with self.lock:
            for job in self.jobs.values():
                if (
                    job["url"] == url
                    and job.get("subfolder", "") == subfolder
                    and job.get("preset", "") == preset
                    and job["status"] in ("queued", "running", "paused")
                ):
                    return dict(job)
            for old in self.history:
                if (
                    old.get("status") == "done"
                    and old.get("url") == url
                    and old.get("subfolder", "") == subfolder
                    and old.get("preset", "") == preset
                ):
                    old_path = old.get("path") or ""
                    if old_path and Path(old_path).exists():
                        raise ValueError(f"Already downloaded: {url}")
            job_id = uuid.uuid4().hex[:10]
            job = {
                "id": job_id,
                "url": url,
                "kind": kind,
                "preset": preset,
                "subfolder": subfolder,
                "status": "queued",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.jobs[job_id] = job
            self.order.append(job_id)
            self._save_queue_locked()
        self.queue.put(job_id)
        return job

    def _has_active_job(self, url, subfolder, preset):
        """Return whether an active job already matches the destination."""
        with self.lock:
            for job in self.jobs.values():
                if (
                    job.get("url") == url
                    and job.get("subfolder", "") == subfolder
                    and job.get("preset", "") == preset
                    and job.get("status") in ("queued", "running", "paused")
                ):
                    return True
        return False

    # pylint: disable-next=too-many-locals
    def snapshot(self, active_page=1, history_page=1, page_size=10, q=""):
        """Return paginated active jobs and history, optionally filtered."""
        try:
            requested_size = int(page_size)
        except (TypeError, ValueError):
            requested_size = 10
        page_size = 10**6 if requested_size <= 0 else max(1, min(requested_size, 100))
        display_size = 0 if requested_size <= 0 else page_size
        needle = (q or "").strip().lower()
        with self.lock:
            all_active = [dict(self.jobs[jid]) for jid in self.order if jid in self.jobs]
            all_history = [dict(job) for job in self.history]
        if needle:

            def matches(job):
                """Return whether a job matches the current text filter."""
                hay = " ".join(
                    str(job.get(key, ""))
                    for key in ("url", "subfolder", "preset", "message", "path", "status")
                ).lower()
                return needle in hay

            all_active = [job for job in all_active if matches(job)]
            all_history = [job for job in all_history if matches(job)]

        def paginate(items, page):
            """Slice a list for the requested page and page size."""
            pages = max(1, (len(items) + page_size - 1) // page_size)
            try:
                page = int(page)
            except (TypeError, ValueError):
                page = 1
            page = max(1, min(page, pages))
            start = (page - 1) * page_size
            return items[start : start + page_size], page, pages, len(items)

        active, active_page, active_pages, active_total = paginate(all_active, active_page)
        history, history_page, history_pages, history_total = paginate(all_history, history_page)
        return {
            "active": active,
            "active_page": active_page,
            "active_pages": active_pages,
            "active_total": active_total,
            "active_queued": sum(1 for j in all_active if j["status"] == "queued"),
            "active_running": sum(1 for j in all_active if j["status"] == "running"),
            "active_paused": sum(1 for j in all_active if j["status"] == "paused"),
            "active_ids": [jid for jid in self.order if jid in self.jobs],
            "active_filtered_ids": [job["id"] for job in all_active],
            "history": history,
            "history_page": history_page,
            "history_pages": history_pages,
            "history_total": history_total,
            "page_size": display_size,
            "output_base": self.config.get("output_base", ""),
            "output_path": self.config.get("output_path", ""),
            "output_dir": str(self.output_dir),
            "output_display": self._output_display(),
        }

    def clear_history(self):
        """Remove all finished jobs from history."""
        with self.lock:
            cleared = len(self.history)
            self.history = []
            self._save_history_locked()
        return {"cleared": cleared}

    def list_sxypix(self, url, page=None, page_size=None):
        """Return one page of a sxypix overview with thumbnails."""
        return sxypix.list_sxypix(url, page, page_size, self.config.get("page_size", 10))

    def list_sxypix_all(self, url):
        """Return every gallery entry from a sxypix overview."""
        return sxypix.list_sxypix_all(url)

    def _video_page_size(self, page_size):
        if page_size is None:
            return int(self.config.get("page_size", 10))
        try:
            return int(page_size)
        except (TypeError, ValueError):
            return int(self.config.get("page_size", 10))

    def resolve_url(self, url, page=None, page_size=None):
        """Classify a URL as single video/gallery or a picker list."""
        return sites.resolve_url(
            url,
            self.config.get("detect_lists", True),
            page=1 if page is None else int(page),
            page_size=self._video_page_size(page_size),
        )

    def list_video_page(self, url, page=None, page_size=None):
        """Return one page of a video list or profile."""
        if not self.config.get("detect_lists", True):
            return {"kind": "single"}
        return sites.resolve_url(
            url,
            True,
            page=1 if page is None else int(page),
            page_size=self._video_page_size(page_size),
        )

    def list_page(self, url, page=None, page_size=None):
        """Return one picker page using the matching site module."""
        page_arg = None if page is None else int(page)
        size_arg = None if page_size is None else int(page_size)
        return sites.list_page(
            url,
            page=page_arg,
            page_size=size_arg,
            default_page_size=int(self.config.get("page_size", 10)),
        )

    def list_video_all(self, url):
        """Return all entries from a video overview page."""
        if not self.config.get("detect_lists", True):
            return {"kind": "single"}
        return sites.list_all(url)

    def list_all(self, url):
        """Return all picker entries using the matching site module."""
        return sites.list_all(url)

    def add_sxypix_all(self, url, subfolder="", preset=None):
        """Queue every gallery from a sxypix overview."""
        subfolder = normalize_subfolder(subfolder)
        resolved_preset = self.resolve_preset_id("sxypix", preset)
        data = self.list_sxypix_all(url)
        queued = 0
        skipped = 0
        for entry in data["entries"]:
            entry_url = entry.get("url") if isinstance(entry, dict) else None
            if not isinstance(entry_url, str) or not entry_url.strip():
                skipped += 1
                continue
            entry_url = entry_url.strip()
            if self._has_active_job(entry_url, subfolder, resolved_preset):
                skipped += 1
                continue
            try:
                self.add(entry_url, subfolder, resolved_preset)
            except ValueError:
                skipped += 1
                continue
            queued += 1
        return {
            "queued": queued,
            "skipped": skipped,
            "pages": data["pages"],
            "total": data["total"],
        }

    def update(self, job_id, **fields):
        """Update a job and finalize it when it reaches a terminal state."""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            old_status = job["status"]
            job.update(fields)
            if job["status"] in ("done", "error", "canceled"):
                self.jobs.pop(job_id, None)
                if job_id in self.order:
                    self.order.remove(job_id)
                job["finished"] = time.time()
                self.history.insert(0, job)
                del self.history[1000:]
                self._save_history_locked()
                self._save_queue_locked()
            elif job["status"] != old_status or "status" in fields:
                self._save_queue_locked()

    def pause_job(self, job_id):
        """Pause a queued or running job."""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                raise ValueError("Job not found or already finished.")
            if job["status"] == "queued":
                job["status"] = "paused"
                job["message"] = "Paused"
                self._save_queue_locked()
                return dict(job)
            if job["status"] != "running":
                raise ValueError("Job is not running.")
            process = self.processes.get(job_id)
            if not process or process.poll() is not None:
                raise ValueError("Job is not running yet.")
            job["status"] = "paused"
            job["message"] = "Paused"
            self._save_queue_locked()
        try:
            os.killpg(process.pid, signal.SIGSTOP)
        except OSError as error:
            self.update(job_id, status="running", message="")
            raise ValueError(f"Cannot pause job: {error}") from error
        return self._job_copy(job_id)

    def resume_job(self, job_id):
        """Resume a paused job."""
        requeue = False
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                raise ValueError("Job not found or already finished.")
            if job["status"] != "paused":
                raise ValueError("Job is not paused.")
            process = self.processes.get(job_id)
            if not process or process.poll() is not None:
                job["status"] = "queued"
                job["message"] = "Queued"
                requeue = True
            else:
                job["status"] = "running"
                job["message"] = "Downloading ..."
            self._save_queue_locked()
        if requeue:
            self.queue.put(job_id)
            return self._job_copy(job_id)
        try:
            os.killpg(process.pid, signal.SIGCONT)
        except OSError as error:
            raise ValueError(f"Cannot resume job: {error}") from error
        return self._job_copy(job_id)

    def pause_all(self):
        """Pause all active queue jobs."""
        with self.lock:
            ids = list(self.order)
        count = 0
        for job_id in ids:
            try:
                self.pause_job(job_id)
                count += 1
            except ValueError:
                continue
        return {"count": count}

    def resume_all(self):
        """Resume all paused queue jobs."""
        with self.lock:
            ids = [jid for jid in self.order if self.jobs.get(jid, {}).get("status") == "paused"]
        count = 0
        for job_id in ids:
            try:
                self.resume_job(job_id)
                count += 1
            except ValueError:
                continue
        return {"count": count}

    def cancel_job(self, job_id):
        """Cancel a queued, paused or running job."""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                raise ValueError("Job not found or already finished.")
            process = self.processes.get(job_id)
            if job["status"] == "queued" or (
                job["status"] == "paused" and (not process or process.poll() is not None)
            ):
                self.jobs.pop(job_id, None)
                if job_id in self.order:
                    self.order.remove(job_id)
                job["status"] = "canceled"
                job["message"] = "Canceled."
                job["finished"] = time.time()
                self.history.insert(0, job)
                del self.history[1000:]
                self._save_history_locked()
                self._save_queue_locked()
                return dict(job)
            self.canceled.add(job_id)
            job["status"] = "canceling"
            job["message"] = "Canceling ..."
            self._save_queue_locked()
        if process and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGCONT)
                os.killpg(process.pid, signal.SIGTERM)
            except OSError:
                pass
        return self._job_copy(job_id)

    def cancel_all(self):
        """Cancel all active queue jobs."""
        with self.lock:
            ids = list(self.order)
        count = 0
        for job_id in ids:
            try:
                self.cancel_job(job_id)
                count += 1
            except ValueError:
                continue
        return {"count": count}

    def retry_job(self, job_id):
        """Queue a new job from an existing history entry."""
        with self.lock:
            entry = next((job for job in self.history if job.get("id") == job_id), None)
            entry = dict(entry) if entry else None
        if not entry:
            raise ValueError("Job not found in history.")
        return self.add(entry["url"], entry.get("subfolder", ""), entry.get("preset", ""))

    def delete_history(self, job_id, delete_files=False):
        """Remove a history entry, or delete its files while keeping the entry."""
        with self.lock:
            entry = next((job for job in self.history if job.get("id") == job_id), None)
            if not entry:
                raise ValueError("Job not found in history.")
            if not delete_files:
                self.history = [job for job in self.history if job.get("id") != job_id]
                self._save_history_locked()
                return {"deleted": job_id, "files": False}
            entry = dict(entry)
        targets = []
        for raw in [*(entry.get("files") or []), entry.get("path")]:
            if raw:
                target = Path(raw)
                if target not in targets:
                    targets.append(target)
        try:
            for target in targets:
                self.remove_history_path(target)
        except OSError as error:
            raise ValueError(f"Cannot delete files: {error}") from error
        with self.lock:
            current = next((job for job in self.history if job.get("id") == job_id), None)
            if current is not None and targets:
                current["path"] = ""
                current["files"] = []
                current["message"] = "Files deleted."
                current["files_deleted"] = True
                self._save_history_locked()
        return {"kept": job_id, "files_deleted": bool(targets)}

    def move_job(self, job_id, direction):
        """Move a queued job up or down in the queue."""
        with self.lock:
            if job_id not in self.jobs:
                raise ValueError("Job not found or already finished.")
            index = self.order.index(job_id)
            new_index = index + direction
            if 0 <= new_index < len(self.order):
                self.order[index], self.order[new_index] = (
                    self.order[new_index],
                    self.order[index],
                )
                self._save_queue_locked()
            return dict(self.jobs[job_id])

    def apply_jobs(self, ids, method):
        """Apply an action method to a list of job IDs."""
        count = 0
        for job_id in ids or []:
            if not isinstance(job_id, str):
                continue
            try:
                method(job_id)
                count += 1
            except ValueError:
                continue
        return {"count": count}

    def _job_copy(self, job_id):
        """Return a thread-safe copy of an active job."""
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else {}

    def _append_log(self, job_id, line):
        """Append a line to a job log, keeping the tail."""
        text = str(line).strip()
        if not text:
            return
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            log = job.setdefault("log", [])
            log.append(text)
            if len(log) > 200:
                del log[:-200]

    def _write_sxypix_nfo(self, folder, url=""):
        """Compatibility wrapper for gallery sidecar metadata."""
        return self.write_sxypix_nfo(folder, url)

    def _write_video_nfo(self, media_path, url=""):
        """Compatibility wrapper for video sidecar metadata."""
        return self.write_video_nfo(media_path, url)

    def _register_process(self, job_id, process):
        """Track a subprocess and cancel it if requested."""
        with self.lock:
            self.processes[job_id] = process
            canceled = job_id in self.canceled
        if canceled:
            with contextlib.suppress(OSError):
                os.killpg(process.pid, signal.SIGTERM)

    def _finish_process(self, job_id, process):
        """Wait for a subprocess and clean up cancellation state."""
        process.wait()
        with self.lock:
            if self.processes.get(job_id) is process:
                self.processes.pop(job_id, None)
            canceled = job_id in self.canceled
            self.canceled.discard(job_id)
        return canceled

    def set_parallel_jobs(self, value):
        """Adjust the number of active download worker threads."""
        try:
            workers = int(value)
        except (TypeError, ValueError):
            workers = 5
        target = max(1, min(workers, MAX_PARALLEL_JOBS))
        with self.lock:
            self.parallel_jobs = target
            while self._worker_count < target:
                self._worker_count += 1
                threading.Thread(target=self._worker, daemon=True).start()

    def _claim_next_job_locked(self):
        """Atomically mark and return the next queued job in queue order."""
        for job_id in self.order:
            job = self.jobs.get(job_id)
            if job and job.get("status") == "queued":
                job["status"] = "running"
                job["message"] = "Starting ..."
                self._save_queue_locked()
                return job_id
        return None

    def _run_job(self, job_id, job):
        """Run one claimed job and record terminal state on failure."""
        url = job["url"]
        kind = job["kind"]
        subfolder = job.get("subfolder", "")
        preset = job.get("preset", "")
        try:
            if kind == "sxypix":
                self.run_sxypix(job_id, url, subfolder, preset)
            else:
                self.run_ytdlp(job_id, url, subfolder, preset)
        except Exception as error:  # pylint: disable=broad-exception-caught
            with self.lock:
                canceled = job_id in self.canceled
                self.canceled.discard(job_id)
            if canceled:
                self.update(job_id, status="canceled", message="Canceled.")
            else:
                self.update(job_id, status="error", message=str(error) or "Download failed.")

    def _worker(self):
        """Process download jobs from the queue concurrently."""
        while True:
            with self.lock:
                if self._worker_count > self.parallel_jobs:
                    self._worker_count -= 1
                    return
            try:
                self.queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                with self.lock:
                    job_id = self._claim_next_job_locked()
                    if job_id is None:
                        continue
                    job = dict(self.jobs[job_id])
                self._run_job(job_id, job)
            finally:
                self.queue.task_done()
