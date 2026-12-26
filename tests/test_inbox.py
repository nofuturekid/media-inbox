import io
import json
import socket
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from media_inbox.config import default_config
from media_inbox.inbox import Inbox


def wait_until(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class InboxTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root
        self.config = default_config()
        self.config.update(
            {
                "bases": {"default": {"label": "Downloads", "path": str(root / "downloads")}},
                "output_base": "default",
                "output_path": "",
                "parallel_jobs": 1,
                "port": 0,
            }
        )
        self.config_path = root / "config.json"
        self.config_path.write_text(json.dumps(self.config, indent=2))
        real_getaddrinfo = socket.getaddrinfo
        public_records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "example.test":
                return public_records
            return real_getaddrinfo(host, port, *args, **kwargs)

        self.dns_patch = mock.patch.object(socket, "getaddrinfo", side_effect=fake_getaddrinfo)
        self.dns_patch.start()
        self.addCleanup(self.dns_patch.stop)
        self.inbox = Inbox(
            self.config,
            history_file=root / "history.json",
            queue_file=root / "queue.json",
            config_path=self.config_path,
        )

    def blocked_runner(self, started, release, out_path):
        def runner(inbox, job_id, url, subfolder="", preset=""):
            started.set()
            release.wait(3)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(b"x")
            inbox.update(job_id, status="done", progress=1.0, path=str(out_path), message="Saved")

        return runner


class QueueTests(InboxTestCase):
    def test_add_rejects_private_destination(self):
        with self.assertRaisesRegex(ValueError, "not allowed"):
            self.inbox.add("http://127.0.0.1/video/1")
        with self.inbox.lock:
            self.assertEqual(self.inbox.jobs, {})
            self.assertEqual(self.inbox.order, [])

    def test_active_duplicate_and_different_subfolder(self):
        started = threading.Event()
        release = threading.Event()
        out = self.root / "downloads" / "video.mp4"
        runner = self.blocked_runner(started, release, out)
        with mock.patch.object(Inbox, "run_ytdlp", runner):
            first = self.inbox.add("https://example.test/watch?v=1")
            self.assertTrue(started.wait(2))
            duplicate = self.inbox.add("https://example.test/watch?v=1")
            self.assertEqual(first["id"], duplicate["id"])
            other = self.inbox.add("https://example.test/watch?v=1", subfolder="Other")
            self.assertNotEqual(first["id"], other["id"])
            self.assertEqual(len(self.inbox.jobs), 2)
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))

    def test_move_job_changes_order_and_persists(self):
        started = threading.Event()
        release = threading.Event()
        out = self.root / "downloads" / "video.mp4"
        runner = self.blocked_runner(started, release, out)
        with mock.patch.object(Inbox, "run_ytdlp", runner):
            first = self.inbox.add("https://example.test/watch?v=a")
            second = self.inbox.add("https://example.test/watch?v=b")
            self.assertTrue(started.wait(2))
            self.inbox.move_job(second["id"], -1)
            with self.inbox.lock:
                order = list(self.inbox.order)
            self.assertEqual(order[0], second["id"])
            self.assertIn(first["id"], order)
            saved = json.loads((self.root / "queue.json").read_text())
            self.assertEqual([job["id"] for job in saved], order)
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))

    def test_move_job_reorders_live_worker_execution(self):
        started = threading.Event()
        release = threading.Event()
        executed = []

        def runner(inbox, job_id, url, subfolder="", preset=""):
            executed.append(url)
            if url.endswith("=a"):
                started.set()
                release.wait(3)
            inbox.update(job_id, status="done", progress=1.0, message="Saved")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            first = self.inbox.add("https://example.test/watch?v=a")
            self.assertTrue(started.wait(2))
            second = self.inbox.add("https://example.test/watch?v=b")
            third = self.inbox.add("https://example.test/watch?v=c")
            self.inbox.move_job(third["id"], -1)
            with self.inbox.lock:
                self.assertEqual(self.inbox.order, [first["id"], third["id"], second["id"]])
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 3))
        self.assertEqual(
            executed,
            [
                "https://example.test/watch?v=a",
                "https://example.test/watch?v=c",
                "https://example.test/watch?v=b",
            ],
        )

    def test_load_queue_preserves_fields_and_duplicate_detection(self):
        persisted = [
            {
                "id": "persisted1",
                "url": "https://example.test/watch?v=keep",
                "kind": "yt-dlp",
                "preset": "audio",
                "subfolder": "Music",
                "status": "paused",
                "progress": 0.42,
                "message": "Paused at 42%",
                "path": "/tmp/partial.mp4",
                "log": ["line one", "line two"],
                "created": 1234.5,
            }
        ]
        (self.root / "queue.json").write_text(json.dumps(persisted))
        with mock.patch.object(Inbox, "run_ytdlp", side_effect=AssertionError("must not run")):
            reloaded = Inbox(
                self.config,
                history_file=self.root / "history.json",
                queue_file=self.root / "queue.json",
                config_path=self.config_path,
            )
        job = reloaded.jobs["persisted1"]
        self.assertEqual(job["preset"], "audio")
        self.assertEqual(job["subfolder"], "Music")
        self.assertEqual(job["progress"], 0.42)
        self.assertEqual(job["message"], "Paused at 42%")
        self.assertEqual(job["path"], "/tmp/partial.mp4")
        self.assertEqual(job["log"], ["line one", "line two"])
        self.assertEqual(job["created"], 1234.5)
        duplicate = reloaded.add("https://example.test/watch?v=keep", "Music", "audio")
        self.assertEqual(duplicate["id"], "persisted1")
        self.assertEqual(len(reloaded.jobs), 1)

    def test_load_queue_queued_job_uses_persisted_preset_and_subfolder(self):
        persisted = [
            {
                "id": "queued1",
                "url": "https://example.test/watch?v=restart",
                "kind": "yt-dlp",
                "preset": "audio",
                "subfolder": "Music",
                "status": "queued",
                "progress": 0.1,
                "message": "Queued",
                "path": "",
                "log": ["old log"],
                "created": 42.0,
            }
        ]
        (self.root / "queue.json").write_text(json.dumps(persisted))
        calls = []

        def runner(inbox, job_id, url, subfolder="", preset=""):
            calls.append((job_id, url, subfolder, preset))
            inbox.update(job_id, status="done", progress=1.0, message="Saved")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            reloaded = Inbox(
                self.config,
                history_file=self.root / "history.json",
                queue_file=self.root / "queue.json",
                config_path=self.config_path,
            )
            self.assertTrue(wait_until(lambda: len(reloaded.history) >= 1))
        self.assertEqual(
            calls,
            [
                (
                    "queued1",
                    "https://example.test/watch?v=restart",
                    "Music",
                    "audio",
                )
            ],
        )

    def test_pause_resume_before_dequeue_does_not_duplicate_execution(self):
        started = threading.Event()
        release = threading.Event()
        calls = []
        calls_lock = threading.Lock()

        def runner(inbox, job_id, url, subfolder="", preset=""):
            with calls_lock:
                calls.append(url)
            if url.endswith("=a"):
                started.set()
                release.wait(3)
            else:
                time.sleep(0.05)
            inbox.update(job_id, status="done", progress=1.0, message="Saved")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            self.inbox.add("https://example.test/watch?v=a")
            self.assertTrue(started.wait(2))
            second = self.inbox.add("https://example.test/watch?v=b")
            for _ in range(3):
                self.inbox.pause_job(second["id"])
                self.inbox.resume_job(second["id"])
            self.inbox.set_parallel_jobs(4)
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))
            time.sleep(0.1)
        self.assertEqual(calls.count("https://example.test/watch?v=b"), 1)
        self.assertEqual(len(calls), 2)

    def test_cancel_queued_job_never_runs(self):
        started = threading.Event()
        release = threading.Event()
        calls = []

        def runner(inbox, job_id, url, subfolder="", preset=""):
            calls.append(url)
            if url.endswith("=a"):
                started.set()
                release.wait(3)
            inbox.update(job_id, status="done", progress=1.0, message="Saved")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            self.inbox.add("https://example.test/watch?v=a")
            self.assertTrue(started.wait(2))
            second = self.inbox.add("https://example.test/watch?v=b")
            self.inbox.pause_job(second["id"])
            self.inbox.resume_job(second["id"])
            self.inbox.cancel_job(second["id"])
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))
            time.sleep(0.1)
        self.assertEqual(calls, ["https://example.test/watch?v=a"])
        canceled = next(entry for entry in self.inbox.history if entry["id"] == second["id"])
        self.assertEqual(canceled["status"], "canceled")

    def test_cancel_running_persists_cancellation_across_reload(self):
        with self.inbox.lock:
            self.inbox.jobs["jobr"] = {
                "id": "jobr",
                "url": "https://example.test/watch?v=run",
                "kind": "yt-dlp",
                "preset": "audio",
                "subfolder": "Music",
                "status": "running",
                "progress": 0.2,
                "message": "Downloading ...",
                "path": "",
                "log": ["working"],
                "created": time.time(),
            }
            self.inbox.order.append("jobr")
            self.inbox._save_queue_locked()
        self.inbox.cancel_job("jobr")
        saved = json.loads((self.root / "queue.json").read_text())
        self.assertEqual(saved[0]["status"], "canceling")
        ran = []

        def runner(inbox, job_id, url, subfolder="", preset=""):
            ran.append(job_id)
            inbox.update(job_id, status="error", message="must not run")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            reloaded = Inbox(
                self.config,
                history_file=self.root / "history.json",
                queue_file=self.root / "queue.json",
                config_path=self.config_path,
            )
            self.assertNotIn("jobr", reloaded.jobs)
            entry = next((item for item in reloaded.history if item["id"] == "jobr"), None)
            self.assertIsNotNone(entry)
            self.assertEqual(entry["status"], "canceled")
            self.assertFalse(wait_until(lambda: bool(ran), timeout=0.25))

    def test_cancel_paused_process_persists_cancellation_across_reload(self):
        process = mock.Mock()
        process.poll.return_value = None
        process.pid = 424242
        with self.inbox.lock:
            self.inbox.jobs["jobp"] = {
                "id": "jobp",
                "url": "https://example.test/watch?v=paused",
                "kind": "yt-dlp",
                "preset": "video",
                "subfolder": "",
                "status": "paused",
                "progress": 0.3,
                "message": "Paused",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("jobp")
            self.inbox.processes["jobp"] = process
            self.inbox._save_queue_locked()
        with mock.patch("media_inbox.inbox.os.killpg") as killpg:
            self.inbox.cancel_job("jobp")
        self.assertEqual(killpg.call_count, 2)
        saved = json.loads((self.root / "queue.json").read_text())
        self.assertEqual(saved[0]["status"], "canceling")
        ran = []

        def runner(inbox, job_id, url, subfolder="", preset=""):
            ran.append(job_id)

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            reloaded = Inbox(
                self.config,
                history_file=self.root / "history.json",
                queue_file=self.root / "queue.json",
                config_path=self.config_path,
            )
            self.assertNotIn("jobp", reloaded.jobs)
            entry = next((item for item in reloaded.history if item["id"] == "jobp"), None)
            self.assertIsNotNone(entry)
            self.assertEqual(entry["status"], "canceled")
            self.assertFalse(wait_until(lambda: bool(ran), timeout=0.25))

    def test_add_sxypix_all_is_resilient_and_counts_accurately(self):
        done_file = self.root / "downloads" / "done.webp"
        done_file.parent.mkdir(parents=True, exist_ok=True)
        done_file.write_bytes(b"x")
        url_old = "https://sxypix.com/w/" + "1" * 32
        url_active = "https://sxypix.com/w/" + "2" * 32
        url_new = "https://sxypix.com/w/" + "3" * 32
        with self.inbox.lock:
            self.inbox.history.append(
                {
                    "id": "old",
                    "url": url_old,
                    "kind": "sxypix",
                    "preset": "gallery",
                    "subfolder": "",
                    "status": "done",
                    "path": str(done_file),
                    "log": [],
                    "created": time.time(),
                }
            )
            self.inbox._save_history_locked()
            self.inbox.jobs["active"] = {
                "id": "active",
                "url": url_active,
                "kind": "sxypix",
                "preset": "gallery",
                "subfolder": "",
                "status": "paused",
                "progress": 0.0,
                "message": "Paused",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("active")
        data = {
            "pages": 2,
            "total": 3,
            "entries": [
                {"url": url_old},
                {"url": url_active},
                {"url": url_new},
            ],
        }
        started = threading.Event()
        release = threading.Event()

        def runner(inbox, job_id, url, subfolder="", preset=""):
            started.set()
            release.wait(3)
            inbox.update(job_id, status="error", message="test")

        with (
            mock.patch.object(self.inbox, "list_sxypix_all", return_value=data),
            mock.patch.object(Inbox, "run_sxypix", runner),
        ):
            result = self.inbox.add_sxypix_all(url_new, "", "gallery")
            self.assertEqual(result["queued"], 1)
            self.assertEqual(result["skipped"], 2)
            self.assertEqual(result["pages"], 2)
            self.assertEqual(result["total"], 3)
            self.assertTrue(started.wait(2))
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))

    def test_filter_and_pagination_snapshot(self):
        started = threading.Event()
        release = threading.Event()
        out = self.root / "downloads" / "video.mp4"
        runner = self.blocked_runner(started, release, out)
        with mock.patch.object(Inbox, "run_ytdlp", runner):
            alpha = self.inbox.add("https://example.test/watch?v=alpha")
            beta = self.inbox.add("https://example.test/watch?v=beta")
            self.assertTrue(started.wait(2))
            snap = self.inbox.snapshot(q="alpha")
            self.assertEqual(snap["active_total"], 1)
            self.assertIn("alpha", snap["active"][0]["url"])
            self.assertEqual(snap["active_ids"], [alpha["id"], beta["id"]])
            self.assertEqual(snap["active_filtered_ids"], [alpha["id"]])
            snap_all = self.inbox.snapshot(page_size=1)
            self.assertEqual(snap_all["active_pages"], 2)
            self.assertEqual(len(snap_all["active"]), 1)
            release.set()
            self.assertTrue(wait_until(lambda: len(self.inbox.history) >= 2))


class HistoryTests(InboxTestCase):
    def make_done_job(self, url="https://example.test/watch?v=done"):
        out = self.root / "downloads" / "done.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"video")
        nfo = out.with_suffix(".nfo")
        nfo.write_text("<movie/>")
        info = out.with_suffix(".info.json")
        info.write_text("{}")
        with self.inbox.lock:
            self.inbox.jobs["job1"] = {
                "id": "job1",
                "url": url,
                "kind": "yt-dlp",
                "preset": "video",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("job1")
        self.inbox.update("job1", status="done", path=str(out), message="Saved")
        return out, nfo, info

    def test_duplicate_done_job_rejected_while_file_exists(self):
        self.make_done_job()
        with self.assertRaisesRegex(ValueError, "Already downloaded"):
            self.inbox.add("https://example.test/watch?v=done")

    def test_duplicate_allowed_again_after_file_removed(self):
        out, _nfo, _info = self.make_done_job()
        out.unlink()

        def runner(inbox, job_id, url, subfolder="", preset=""):
            inbox.update(job_id, status="error", message="test")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            job = self.inbox.add("https://example.test/watch?v=done")
            self.assertEqual(job["status"], "queued")
            self.assertTrue(wait_until(lambda: job["id"] not in self.inbox.jobs))

    def test_delete_history_with_files_removes_sidecars(self):
        out, nfo, info = self.make_done_job()
        result = self.inbox.delete_history("job1", delete_files=True)
        self.assertTrue(result["files_deleted"])
        self.assertEqual(len(self.inbox.history), 1)
        entry = self.inbox.history[0]
        self.assertEqual(entry["id"], "job1")
        self.assertEqual(entry["message"], "Files deleted.")
        self.assertEqual(entry["path"], "")
        self.assertTrue(entry["files_deleted"])
        self.assertFalse(out.exists())
        self.assertFalse(nfo.exists())
        self.assertFalse(info.exists())

    def test_delete_history_without_files_keeps_files(self):
        out, nfo, info = self.make_done_job()
        self.inbox.delete_history("job1", delete_files=False)
        self.assertEqual(self.inbox.history, [])
        self.assertTrue(out.exists())
        self.assertTrue(nfo.exists())
        self.assertTrue(info.exists())

    def test_canceled_ytdlp_removes_partial_files_immediately(self):
        main = self.inbox.output_dir / "clip.mp4"
        partial = main.with_name(main.name + ".part")
        fragment = main.with_name(main.name + ".part-Frag7.part")
        sidecar = main.with_name("clip.info.json")

        def fake_popen(cmd, **kwargs):
            partial.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(b"partial")
            fragment.write_bytes(b"fragment")
            sidecar.write_text("{}")
            process = mock.Mock()
            process.stdout = io.StringIO(f"media-inbox-before:{main}\n")
            process.wait.return_value = None
            process.returncode = -15
            process.poll.return_value = None
            process.pid = 999999
            return process

        with self.inbox.lock:
            self.inbox.jobs["jobc"] = {
                "id": "jobc",
                "url": "https://example.test/watch?v=cancelclean",
                "kind": "yt-dlp",
                "preset": "video",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("jobc")
            self.inbox.canceled.add("jobc")
        with (
            mock.patch("media_inbox.downloaders.common.subprocess.Popen", side_effect=fake_popen),
            mock.patch("media_inbox.inbox.os.killpg"),
        ):
            self.inbox.run_ytdlp("jobc", "https://example.test/watch?v=cancelclean", "", "video")
        entry = next(item for item in self.inbox.history if item["id"] == "jobc")
        self.assertEqual(entry["status"], "canceled")
        self.assertIn("2 partial files removed", entry["message"])
        self.assertEqual(entry["files"], [])
        self.assertEqual(entry["path"], "")
        self.assertFalse(partial.exists())
        self.assertFalse(fragment.exists())
        self.assertFalse(sidecar.exists())
        self.assertTrue(any("Removed partial files:" in line for line in entry["log"]))

    def test_canceled_audio_conversion_removes_mp3(self):
        output = self.inbox.output_dir / "Auto" / "clip.mp3"
        source = output.with_suffix(".mp4")

        def fake_popen(cmd, **kwargs):
            self.assertIn("--extract-audio", cmd)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"converted")
            process = mock.Mock()
            process.stdout = io.StringIO(
                f"media-inbox-before:{source}\n[download] 100.0% of 1MiB\n"
            )
            process.wait.return_value = None
            process.returncode = -15
            process.poll.return_value = None
            process.pid = 999997
            return process

        with self.inbox.lock:
            self.inbox.jobs["jobm"] = {
                "id": "jobm",
                "url": "https://example.test/watch?v=audiocancel",
                "kind": "yt-dlp",
                "preset": "audio",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("jobm")
            self.inbox.canceled.add("jobm")
        with (
            mock.patch("media_inbox.downloaders.common.subprocess.Popen", side_effect=fake_popen),
            mock.patch("media_inbox.inbox.os.killpg"),
        ):
            self.inbox.run_ytdlp("jobm", "https://example.test/watch?v=audiocancel", "", "audio")
        entry = next(item for item in self.inbox.history if item["id"] == "jobm")
        self.assertEqual(entry["status"], "canceled")
        self.assertIn("partial file removed", entry["message"])
        self.assertFalse(output.exists())
        self.assertFalse(source.exists())

    def test_audio_download_shows_converting_after_download(self):
        output = self.inbox.output_dir / "Auto" / "clip.mp3"

        def fake_popen(cmd, **kwargs):
            self.assertIn("--extract-audio", cmd)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"mp3")
            process = mock.Mock()
            process.stdout = io.StringIO(
                f"media-inbox-before:{output.with_suffix('.mp4')}\n"
                + "[download]  50.0% of 1MiB\n"
                + "[download] 100.0% of 1MiB\n"
                + f"media-inbox-after:{output}\n"
            )
            process.wait.return_value = 0
            process.returncode = 0
            process.poll.return_value = 0
            process.pid = 999998
            return process

        calls = []
        original_update = self.inbox.update

        def spy(job_id, **fields):
            calls.append(fields)
            return original_update(job_id, **fields)

        with self.inbox.lock:
            self.inbox.jobs["joba"] = {
                "id": "joba",
                "url": "https://example.test/watch?v=audio",
                "kind": "yt-dlp",
                "preset": "audio",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("joba")
        with (
            mock.patch("media_inbox.downloaders.common.subprocess.Popen", side_effect=fake_popen),
            mock.patch.object(self.inbox, "update", side_effect=spy),
        ):
            self.inbox.run_ytdlp("joba", "https://example.test/watch?v=audio", "", "audio")
        messages = [call.get("message", "") for call in calls]
        self.assertIn("Downloading ...", messages)
        self.assertIn("Converting audio ...", messages)
        self.assertTrue(any("Saved to" in message for message in messages))

    def test_failed_ytdlp_records_partial_files_for_deletion(self):
        main = self.inbox.output_dir / "clip.mp4"
        partial = main.with_name(main.name + ".part")
        sidecar = main.with_name("clip.info.json")

        def fake_popen(cmd, **kwargs):
            self.assertIn("before_dl:media-inbox-before:%(filename)s", cmd)
            partial.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(b"partial")
            sidecar.write_text("{}")
            process = mock.Mock()
            process.stdout = io.StringIO(f"media-inbox-before:{main}\nERROR: network failed\n")
            process.wait.return_value = 1
            process.returncode = 1
            process.poll.return_value = 1
            process.pid = 12345
            return process

        with self.inbox.lock:
            self.inbox.jobs["jobx"] = {
                "id": "jobx",
                "url": "https://example.test/watch?v=partial",
                "kind": "yt-dlp",
                "preset": "video",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("jobx")
        with mock.patch("media_inbox.downloaders.common.subprocess.Popen", side_effect=fake_popen):
            self.inbox.run_ytdlp("jobx", "https://example.test/watch?v=partial", "", "video")
        entry = next(item for item in self.inbox.history if item["id"] == "jobx")
        self.assertEqual(entry["status"], "error")
        self.assertIn(str(main), entry["files"])
        self.assertIn(str(partial), entry["files"])
        self.inbox.delete_history("jobx", True)
        self.assertFalse(partial.exists())
        self.assertFalse(sidecar.exists())

    def test_delete_canceled_job_removes_partial_files(self):
        main = self.root / "downloads" / "clip [mavar5e].mp4"
        partial = main.with_name(main.name + ".part")
        fragment = main.with_name(main.name + ".part-Frag28.part")
        format_partial = main.with_name("clip [mavar5e].f140.m4a.part")
        sidecar = main.with_name("clip [mavar5e].info.json")
        partial.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(b"partial")
        fragment.write_bytes(b"fragment")
        format_partial.write_bytes(b"audio")
        sidecar.write_text("{}")
        with self.inbox.lock:
            self.inbox.history.append(
                {
                    "id": "canceled1",
                    "url": "https://example.test/watch?v=cancel",
                    "kind": "yt-dlp",
                    "preset": "video",
                    "subfolder": "",
                    "status": "canceled",
                    "path": "",
                    "files": [str(main)],
                    "log": [],
                }
            )
            self.inbox._save_history_locked()
        self.inbox.delete_history("canceled1", True)
        self.assertFalse(partial.exists())
        self.assertFalse(fragment.exists())
        self.assertFalse(format_partial.exists())
        self.assertFalse(sidecar.exists())

    def test_retry_requeues_failed_job(self):
        with self.inbox.lock:
            self.inbox.jobs["job2"] = {
                "id": "job2",
                "url": "https://example.test/watch?v=retry",
                "kind": "yt-dlp",
                "preset": "video",
                "subfolder": "",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("job2")
        self.inbox.update("job2", status="error", message="boom")

        def runner(inbox, job_id, url, subfolder="", preset=""):
            inbox.update(job_id, status="error", message="test")

        with mock.patch.object(Inbox, "run_ytdlp", runner):
            job = self.inbox.retry_job("job2")
            self.assertTrue(
                wait_until(
                    lambda: (
                        job["id"] not in self.inbox.jobs
                        and any(h["url"] == job["url"] for h in self.inbox.history)
                    )
                )
            )


class SettingsTests(InboxTestCase):
    def test_partial_settings_save_preserves_presets(self):
        result = self.inbox.save_settings(
            {
                "page_size": 25,
                "jobs_page_size": 0,
                "clean_names": False,
            }
        )
        self.assertEqual(result["page_size"], 25)
        self.assertEqual(result["jobs_page_size"], 0)
        self.assertFalse(result["clean_names"])
        self.assertTrue(result["detect_lists"])
        self.assertEqual(set(result["presets"]), {"video", "audio", "gallery"})
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["page_size"], 25)
        self.assertEqual(saved["jobs_page_size"], 0)
        self.assertNotIn("presets", saved)
        self.assertNotIn("default_preset", saved)
        presets_saved = json.loads((self.root / "presets.json").read_text())
        self.assertEqual(presets_saved["schema_version"], 2)
        self.assertEqual(set(presets_saved["presets"]), {"video", "audio", "gallery"})
        self.assertEqual(
            presets_saved["default_presets"],
            {"video": "video", "audio": "audio", "gallery": "gallery"},
        )

    def test_partial_presets_save_preserves_general_settings(self):
        self.inbox.save_settings({"page_size": 50, "clean_names": False})
        result = self.inbox.save_settings(
            {
                "presets": {
                    "only": {
                        "label": "Only",
                        "format": "best",
                        "subfolder": "Sub",
                        "args": ["--no-mtime"],
                    }
                }
            }
        )
        self.assertEqual(list(result["presets"]), ["only"])
        self.assertEqual(result["default_presets"], {"video": "only"})
        self.assertEqual(result["page_size"], 50)
        self.assertFalse(result["clean_names"])
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["page_size"], 50)
        self.assertNotIn("presets", saved)
        self.assertNotIn("default_preset", saved)
        presets_saved = json.loads((self.root / "presets.json").read_text())
        self.assertEqual(list(presets_saved["presets"]), ["only"])
        self.assertEqual(presets_saved["default_presets"], {"video": "only"})

    def test_preset_order_persists(self):
        result = self.inbox.save_settings(
            {
                "presets": {
                    "z": {"label": "Z", "format": "best"},
                    "a": {"label": "A", "format": "best"},
                    "m": {"label": "M", "format": "best"},
                }
            }
        )
        self.assertEqual(list(result["presets"]), ["z", "a", "m"])
        saved = json.loads((self.root / "presets.json").read_text())
        self.assertEqual(list(saved["presets"]), ["z", "a", "m"])
        self.assertEqual(saved["default_presets"], {"video": "z"})

    def test_gallery_preset_saved_with_kind_and_defaults(self):
        result = self.inbox.save_settings(
            {
                "presets": {
                    "vid": {"label": "V", "kind": "video", "format": "best"},
                    "gal": {
                        "label": "G",
                        "kind": "gallery",
                        "image_format": "png",
                        "subfolder": "Pics",
                    },
                },
                "default_presets": {"video": "vid", "gallery": "gal"},
            }
        )
        self.assertEqual(result["presets"]["gal"]["kind"], "gallery")
        self.assertEqual(result["presets"]["gal"]["image_format"], "png")
        self.assertEqual(result["presets"]["gal"]["subfolder"], "Pics")
        self.assertNotIn("format", result["presets"]["gal"])
        self.assertEqual(result["default_presets"], {"video": "vid", "gallery": "gal"})
        saved = json.loads((self.root / "presets.json").read_text())
        self.assertEqual(saved["schema_version"], 2)
        self.assertEqual(saved["default_presets"], {"video": "vid", "gallery": "gal"})

    def test_sxypix_uses_gallery_preset_format_and_folder(self):
        self.inbox.save_settings(
            {
                "presets": {
                    "gal": {
                        "label": "Gallery PNG",
                        "kind": "gallery",
                        "image_format": "png",
                        "base": "default",
                        "path": "Pics",
                        "subfolder": "PresetSub",
                    }
                },
                "default_presets": {"gallery": "gal"},
            }
        )
        captured = {}

        def fake_popen(cmd, **kwargs):
            captured["cmd"] = cmd
            process = mock.Mock()
            process.stdout = io.StringIO("")
            process.wait.return_value = 0
            process.returncode = 0
            process.poll.return_value = 0
            process.pid = 999996
            return process

        with self.inbox.lock:
            self.inbox.jobs["jobs"] = {
                "id": "jobs",
                "url": "https://sxypix.com/w/" + "a" * 32,
                "kind": "sxypix",
                "preset": "gal",
                "subfolder": "JobSub",
                "status": "running",
                "progress": 0.0,
                "message": "",
                "path": "",
                "log": [],
                "created": time.time(),
            }
            self.inbox.order.append("jobs")
        with mock.patch("media_inbox.downloaders.common.subprocess.Popen", side_effect=fake_popen):
            self.inbox.run_sxypix("jobs", "https://sxypix.com/w/" + "a" * 32, "JobSub", "gal")
        cmd = captured["cmd"]
        self.assertEqual(cmd[cmd.index("--format") + 1], "png")
        expected_dir = self.inbox.output_dir / "Pics" / "PresetSub" / "JobSub"
        self.assertEqual(cmd[cmd.index("--output") + 1], str(expected_dir))
        self.assertTrue(expected_dir.is_dir())

    def test_auth_settings_save_preserves_secret_and_exposes_token(self):
        result = self.inbox.save_settings(
            {
                "auth": {
                    "enabled": True,
                    "public_url": "https://media-inbox.example.test",
                    "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
                    "oidc_client_id": "client",
                    "oidc_client_secret": "secret",
                    "oidc_allowed_groups": ["media-inbox"],
                    "oidc_allowed_users": [],
                    "session_days": 90,
                    "api_token": "fixed-token",
                    "rotate_session_secret": False,
                }
            }
        )
        auth = result["auth"]
        self.assertTrue(auth["enabled"])
        self.assertTrue(auth["oidc_client_secret_set"])
        self.assertTrue(auth["session_secret_set"])
        self.assertEqual(auth["api_token"], "fixed-token")
        self.assertEqual(auth["session_days"], 90)
        saved = json.loads(self.config_path.read_text())
        secret_before = saved["auth"]["oidc_client_secret"]
        session_secret = saved["auth"]["session_secret"]
        self.assertEqual(secret_before, "secret")
        self.assertNotIn("session_secret", auth)

        second = self.inbox.save_settings(
            {
                "auth": {
                    "enabled": True,
                    "public_url": "https://media-inbox.example.test",
                    "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
                    "oidc_client_id": "client",
                    "oidc_client_secret": "",
                    "api_token": "fixed-token",
                    "rotate_session_secret": True,
                }
            }
        )
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["auth"]["oidc_client_secret"], "secret")
        self.assertNotEqual(saved["auth"]["session_secret"], session_secret)
        self.assertTrue(second["auth"]["oidc_client_secret_set"])

    def test_parallel_jobs_setting_updates_runtime_and_persists(self):
        with self.inbox.lock:
            self.assertEqual(self.inbox._worker_count, 1)  # pylint: disable=protected-access
        result = self.inbox.save_settings({"parallel_jobs": 3})
        self.assertEqual(result["parallel_jobs"], 3)
        self.assertEqual(self.inbox.parallel_jobs, 3)
        with self.inbox.lock:
            self.assertEqual(self.inbox._worker_count, 3)  # pylint: disable=protected-access
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["parallel_jobs"], 3)
        self.assertEqual(stat.S_IMODE(self.config_path.stat().st_mode), 0o600)

        self.inbox.save_settings({"parallel_jobs": 2})
        self.assertEqual(self.inbox.parallel_jobs, 2)
        self.assertTrue(
            wait_until(lambda: (self.inbox._worker_count == 2))  # pylint: disable=protected-access
        )
        for bad in (0, 9, "abc", None):
            with self.assertRaisesRegex(ValueError, "Parallel downloads"):
                self.inbox.save_settings({"parallel_jobs": bad})

    def test_invalid_settings_rejected(self):
        with self.assertRaisesRegex(ValueError, "preset id"):
            self.inbox.save_settings({"presets": {"bad id": {"format": "best"}}})
        with self.assertRaisesRegex(ValueError, "needs a format"):
            self.inbox.save_settings({"presets": {"ok": {"format": ""}}})
        with self.assertRaisesRegex(ValueError, "At least one preset"):
            self.inbox.save_settings({"presets": {}})


class MetadataTests(InboxTestCase):
    def test_sxypix_nfo_and_uploader(self):
        folder = self.root / "downloads" / "gallery"
        folder.mkdir(parents=True)
        (folder / ".sxypix.json").write_text(
            json.dumps(
                {
                    "title": "#SexArt - Betzz - Plan B by bart187 (28.12.2025)",
                    "url": "https://sxypix.com/w/abc",
                    "ghash": "abc",
                }
            )
        )
        self.inbox._write_sxypix_nfo(folder, "https://sxypix.com/w/abc")
        nfo = (folder / "gallery.nfo").read_text()
        self.assertIn("<premiered>2025-12-28</premiered>", nfo)
        self.assertIn("<studio>SexArt</studio>", nfo)
        self.assertIn("<tag>SexArt</tag>", nfo)
        self.assertIn("<website>https://sxypix.com/w/abc</website>", nfo)
        self.assertEqual((folder / "uploader.txt").read_text().strip(), "bart187")

    def test_video_nfo_from_info_json(self):
        media = self.root / "downloads" / "clip.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        media.write_bytes(b"video")
        media.with_suffix(".info.json").write_text(
            json.dumps(
                {
                    "title": "Clip Title",
                    "description": "Line one",
                    "upload_date": "20260102",
                    "uploader": "Uploader",
                    "tags": ["TagA"],
                    "webpage_url": "https://example.test/watch?v=1",
                    "id": "vid1",
                }
            )
        )
        self.inbox._write_video_nfo(media, "https://example.test/watch?v=1")
        nfo = media.with_suffix(".nfo").read_text()
        self.assertIn("<title>Clip Title</title>", nfo)
        self.assertIn("<premiered>2026-01-02</premiered>", nfo)
        self.assertIn("<studio>Uploader</studio>", nfo)
        self.assertIn("<tag>TagA</tag>", nfo)
        self.assertIn("vid1", nfo)


class FilesystemTests(InboxTestCase):
    def test_make_dir_browse_dirs_and_set_output_dir(self):
        base = self.root / "browse"
        (base / "Beta").mkdir(parents=True)
        (base / "alpha").mkdir()
        (base / ".hidden").mkdir()
        bases = {**self.inbox.config["bases"], "browse": {"label": "Browse", "path": str(base)}}
        self.inbox.save_settings({"bases": bases})
        listing = self.inbox.browse_dirs(base="browse")
        self.assertEqual(listing["base"], "browse")
        self.assertEqual(listing["path"], str(base.resolve()))
        self.assertEqual(listing["relative"], "")
        self.assertIsNone(listing["parent"])
        self.assertEqual([item["name"] for item in listing["dirs"]], ["alpha", "Beta"])
        listing = self.inbox.browse_dirs("Beta", base="browse")
        self.assertEqual(listing["relative"], "Beta")
        self.assertEqual(listing["parent"], str(base.resolve()))
        created = self.inbox.make_dir(str(base), "New Folder", base="browse")
        self.assertTrue(Path(created["path"]).is_dir())
        self.assertEqual(created["relative"], "New Folder")
        cleaned = self.inbox.make_dir(str(base), "Bad: Name [x]", base="browse")
        self.assertEqual(cleaned["relative"], "Bad Name x")
        self.assertTrue(Path(cleaned["path"]).is_dir())
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.inbox.make_dir(str(base), "New Folder", base="browse")
        with self.assertRaisesRegex(ValueError, "Invalid folder name"):
            self.inbox.make_dir(str(base), "../escape", base="browse")
        with self.assertRaisesRegex(ValueError, "Not a directory"):
            self.inbox.browse_dirs("missing", base="browse")

        result = self.inbox.set_output_dir("new-output", base="browse")
        target = base / "new-output"
        self.assertEqual(result, str(target.resolve()))
        self.assertTrue(target.is_dir())
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["output_base"], "browse")
        self.assertEqual(saved["output_path"], "new-output")
        self.assertNotIn("output_dir", saved)
        self.assertEqual(self.inbox.snapshot()["output_display"], "new-output")

    def test_base_folders_limit_browser_and_output(self):
        base = self.root / "jail"
        (base / "Sub").mkdir(parents=True)
        outside = self.root / "outside"
        outside.mkdir()
        bases = {**self.inbox.config["bases"], "jail": {"label": "Jail", "path": str(base)}}
        self.inbox.save_settings({"bases": bases})
        listing = self.inbox.browse_dirs(str(outside), base="jail")
        self.assertEqual(listing["path"], str(base.resolve()))
        self.assertIsNone(listing["parent"])
        with self.assertRaisesRegex(ValueError, "outside the selected base folder"):
            self.inbox.make_dir(str(outside), "New", base="jail")
        with self.assertRaisesRegex(ValueError, "inside the selected base folder"):
            self.inbox.set_output_dir(str(outside / "out"), base="jail")
        result = self.inbox.browse_dirs(base="jail")
        self.assertEqual([item["name"] for item in result["dirs"]], ["Sub"])
        with self.assertRaisesRegex(ValueError, "existing directory"):
            self.inbox.save_settings(
                {
                    "bases": {
                        **self.inbox.config["bases"],
                        "bad": {"label": "Bad", "path": str(self.root / "missing")},
                    }
                }
            )
        with self.assertRaisesRegex(ValueError, "Unknown default base folder"):
            self.inbox.save_settings({"bases": {"other": {"label": "Other", "path": str(base)}}})
        self.inbox.set_output_dir("Sub", base="jail")
        self.assertEqual(self.inbox.snapshot()["output_display"], "Sub")
        self.inbox.set_output_dir("Sub/Nested", base="jail")
        self.assertEqual(self.inbox.output_dir, (base / "Sub" / "Nested").resolve())
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["output_base"], "jail")
        self.assertEqual(saved["output_path"], "Sub/Nested")
        self.assertNotIn("browse_root", saved)

    def test_symlink_escape_rejected_for_relative_destinations(self):
        base = self.root / "base"
        base.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (base / "link").symlink_to(outside, target_is_directory=True)
        self.inbox.save_settings(
            {
                "bases": {"default": {"label": "Base", "path": str(base)}},
                "output_base": "default",
                "output_path": "",
            }
        )
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox.set_output_dir("link/out", base="default")
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox.set_output_dir("link/out")
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox.save_settings({"output_path": "link/out"})
        self.assertFalse((outside / "out").exists())
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox.save_settings(
                {
                    "presets": {
                        "video": {
                            "label": "V",
                            "kind": "video",
                            "format": "best",
                            "base": "default",
                            "path": "link",
                        }
                    }
                }
            )
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox._preset_base_dir({"base": "default", "path": "link"})
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox.gallery_target(
                {"kind": "gallery", "base": "default", "path": ""}, "link/out"
            )
        self.inbox.config["output_path"] = "link"
        with self.assertRaisesRegex(ValueError, "inside"):
            self.inbox._global_output_dir()

    def test_non_string_path_values_raise_value_error(self):
        base = self.root / "downloads"
        self.inbox.save_settings(
            {
                "bases": {"default": {"label": "D", "path": str(base)}},
                "output_base": "default",
                "output_path": "",
            }
        )
        for bad in (123, ["x"], {"a": "b"}):
            with self.assertRaises(ValueError):
                self.inbox.make_dir(str(base), bad, base="default")
            with self.assertRaises(ValueError):
                self.inbox.make_dir(bad, "New", base="default")
            with self.assertRaises(ValueError):
                self.inbox.browse_dirs(bad, base="default")
            with self.assertRaises(ValueError):
                self.inbox.set_output_dir(bad)
            with self.assertRaises(ValueError):
                self.inbox.set_output_dir("Sub", base=bad)
            with self.assertRaises(ValueError):
                self.inbox.save_settings({"output_path": bad})

    def test_make_dir_with_long_utf8_name(self):
        base = self.root / "downloads"
        created = self.inbox.make_dir(str(base), "漢" * 200, base="default")
        target = Path(created["path"])
        self.assertTrue(target.is_dir())
        self.assertLessEqual(len(target.name.encode("utf-8")), 255)

    def test_presets_resolve_against_bases_and_follow_base_move(self):
        old = self.root / "old"
        new = self.root / "new"
        (old / "Videos").mkdir(parents=True)
        (new / "Videos").mkdir(parents=True)
        music = self.root / "music"
        music.mkdir()
        bases = {
            "default": {"label": "Media", "path": str(old)},
            "music": {"label": "Music", "path": str(music)},
        }
        self.inbox.save_settings(
            {
                "bases": bases,
                "output_base": "default",
                "output_path": "Out",
                "default_preset": "video",
                "presets": {
                    "video": {
                        "label": "Video",
                        "format": "best",
                        "base": "default",
                        "path": "Videos",
                        "subfolder": "Sub",
                    },
                    "audio": {
                        "label": "Audio",
                        "format": "bestaudio/best",
                        "base": "music",
                        "path": "Auto",
                    },
                    "fallback": {"label": "Fallback", "format": "best"},
                },
            }
        )
        presets = self.inbox.config["presets"]
        self.assertEqual(self.inbox._preset_base_dir(presets["video"]), (old / "Videos").resolve())
        self.assertEqual(self.inbox._preset_base_dir(presets["audio"]), (music / "Auto").resolve())
        self.assertEqual(self.inbox._preset_base_dir(presets["fallback"]), (old / "Out").resolve())
        self.assertEqual(self.inbox.output_dir, (old / "Out").resolve())

        moved_bases = {**bases, "default": {"label": "Media", "path": str(new)}}
        self.inbox.save_settings({"bases": moved_bases})
        self.assertEqual(self.inbox.output_dir, (new / "Out").resolve())
        self.assertEqual(
            self.inbox._preset_base_dir(self.inbox.config["presets"]["video"]),
            (new / "Videos").resolve(),
        )
        self.assertEqual(
            self.inbox._preset_base_dir(self.inbox.config["presets"]["audio"]),
            (music / "Auto").resolve(),
        )
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["bases"]["default"]["path"], str(new.resolve()))
        self.assertEqual(saved["output_base"], "default")
        self.assertEqual(saved["output_path"], "Out")
        self.assertNotIn("output_dir", saved)

        with self.assertRaisesRegex(ValueError, "unknown base folder"):
            self.inbox.save_settings({"bases": {"default": {"label": "Media", "path": str(new)}}})


if __name__ == "__main__":
    unittest.main()
