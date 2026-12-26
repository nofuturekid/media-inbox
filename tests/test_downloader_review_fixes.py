import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from media_inbox.config import default_config
from media_inbox.downloaders import yt_dlp as yt_dlp_downloader
from media_inbox.downloaders.common import DownloadHelpersMixin, resolve_contained_path
from media_inbox.inbox import Inbox
from media_inbox.sites import sxypix_dl


class FakeProcess:
    def __init__(self, lines=(), returncode=0, on_wait=None):
        self.stdout = iter(lines)
        self.returncode = None
        self._returncode = returncode
        self.pid = 2_147_000_000
        self._on_wait = on_wait

    def wait(self):
        if self._on_wait:
            self._on_wait()
        self.returncode = self._returncode
        return self.returncode

    def poll(self):
        return self.returncode


def make_inbox(testcase):
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    testcase.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    config = default_config()
    config.update(
        {
            "bases": {"default": {"label": "Downloads", "path": str(root / "downloads")}},
            "output_base": "default",
            "output_path": "",
            "parallel_jobs": 1,
            "port": 0,
        }
    )
    with mock.patch.object(Inbox, "_worker", lambda self: None):
        inbox = Inbox(
            config,
            history_file=root / "history.json",
            queue_file=root / "queue.json",
            config_path=root / "config.json",
        )
    return inbox, root


def add_running_job(inbox, url="https://example.test/video/1"):
    job_id = "job1"
    inbox.jobs[job_id] = {
        "id": job_id,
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
    inbox.order.append(job_id)
    return job_id


class DownloadHelpersTests(unittest.TestCase):
    def test_partial_matching_is_scoped_to_exact_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "clip.mp4"
            target.write_bytes(b"video")
            owned = [
                root / "clip.mp4.part",
                root / "clip.mp4.ytdl",
                root / "clip.mp4.part-Frag1",
                root / "clip.f137.mp4.part",
                root / "clip.f137.mp4.part-Frag1",
            ]
            unrelated = [
                root / "clipboard.txt.part",
                root / "clip 2.mp4.part",
                root / "clip.other.part",
                root / "clip.mp4.bak",
            ]
            for item in owned + unrelated:
                item.write_bytes(b"temp")
            files = DownloadHelpersMixin._candidate_files([target])
            self.assertIn(str(target), files)
            for item in owned:
                self.assertIn(str(item), files)
            for item in unrelated:
                self.assertNotIn(str(item), files)

            DownloadHelpersMixin.remove_history_path(target)
            self.assertFalse(target.exists())
            for item in owned:
                self.assertFalse(item.exists(), item)
            for item in unrelated:
                self.assertTrue(item.exists(), item)

    def test_resolve_contained_path_rejects_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            outside = root / "outside"
            target.mkdir()
            outside.mkdir()
            victim = outside / "victim.mp4"
            victim.write_text("x")
            link = target / "link.mp4"
            link.symlink_to(victim)
            self.assertIsNone(resolve_contained_path(target, victim))
            self.assertIsNone(
                resolve_contained_path(target, target / ".." / "outside" / "victim.mp4")
            )
            self.assertIsNone(resolve_contained_path(target, link))
            self.assertIsNone(resolve_contained_path(target, target))
            self.assertEqual(
                resolve_contained_path(target, target / "ok.mp4"), (target / "ok.mp4").resolve()
            )


class YtDlpDownloaderTests(unittest.TestCase):
    def test_clean_names_plugin_resolves_from_package_root(self):
        inbox, root = make_inbox(self)
        output = root / "downloads" / "Video - abc.mp4"
        captured = {}

        def spawn(cmd, env):
            captured["cmd"] = cmd
            captured["env"] = env
            output.write_bytes(b"video")
            return FakeProcess([f"media-inbox-after:{output}\n"])

        job_id = add_running_job(inbox)
        with mock.patch.object(inbox, "spawn_process", side_effect=spawn):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        plugin_root = Path(yt_dlp_downloader.__file__).resolve().parents[2]
        clean_plugin = plugin_root / "yt_dlp_plugins" / "postprocessor" / "clean_names.py"
        self.assertTrue(clean_plugin.is_file())
        self.assertIn("--use-postprocessor", captured["cmd"])
        self.assertIn("CleanNames:when=pre_process", captured["cmd"])
        self.assertEqual(
            captured["env"]["PYTHONPATH"].split(os.pathsep)[0],
            str(plugin_root),
        )
        self.assertEqual(inbox.history[0]["status"], "done")

    def test_rejects_outside_paths_and_arbitrary_output_lines(self):
        inbox, root = make_inbox(self)
        target_dir = root / "downloads"
        target_dir.mkdir(exist_ok=True)
        outside = root / "outside"
        outside.mkdir()
        victim = outside / "victim.mp4"
        victim.write_bytes(b"victim")
        other = target_dir / "other-job.mp4"

        lines = [
            f"[download] Destination: {victim}\n",
            f'[Merger] Merging formats into "{victim}"\n',
            f"{victim}\n",
            f"[download] Destination: {target_dir}/../outside/victim.mp4\n",
            f"media-inbox-after:{victim}\n",
            f"media-inbox-before:{target_dir}/../outside/victim.mp4\n",
        ]

        def on_wait():
            other.write_bytes(b"other")

        job_id = add_running_job(inbox)
        with mock.patch.object(inbox, "spawn_process", return_value=FakeProcess(lines, 0, on_wait)):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "error")
        self.assertNotEqual(entry["path"], str(other))
        self.assertTrue(victim.exists())
        self.assertTrue(other.exists())

    def test_cancel_does_not_remove_outside_paths(self):
        inbox, root = make_inbox(self)
        target_dir = root / "downloads"
        target_dir.mkdir(exist_ok=True)
        outside = root / "outside"
        outside.mkdir()
        victim = outside / "victim.mp4"
        victim.write_bytes(b"victim")
        inside = target_dir / "job.mp4"
        partial = target_dir / "job.mp4.part"
        partial.write_bytes(b"partial")
        lines = [
            f"[download] Destination: {victim}\n",
            f"{victim}\n",
            f"[download] Destination: {inside}\n",
        ]
        job_id = add_running_job(inbox)
        inbox.canceled.add(job_id)
        with mock.patch.object(inbox, "spawn_process", return_value=FakeProcess(lines, 1)):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "canceled")
        self.assertTrue(victim.exists())
        self.assertFalse(partial.exists())
        self.assertNotIn(str(victim), entry.get("files") or [])

    def test_exit_zero_without_output_is_error(self):
        inbox, root = make_inbox(self)
        target_dir = root / "downloads"
        target_dir.mkdir(exist_ok=True)
        other = target_dir / "other-job.mp4"

        def on_wait():
            other.write_bytes(b"other")

        job_id = add_running_job(inbox)
        with mock.patch.object(
            inbox,
            "spawn_process",
            return_value=FakeProcess([f"{other}\n"], 0, on_wait),
        ):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "error")
        self.assertNotEqual(entry["path"], str(other))
        self.assertTrue(other.exists())

    def test_prefers_after_move_path_over_newer_unrelated_file(self):
        inbox, root = make_inbox(self)
        output = root / "downloads" / "Job - abc.mp4"
        other = root / "downloads" / "Other - xyz.mp4"

        def spawn(_cmd, _env):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"job")
            other.write_bytes(b"other")
            newer = time.time() + 5
            os.utime(other, (newer, newer))
            return FakeProcess([f"media-inbox-after:{output}\n"])

        job_id = add_running_job(inbox)
        with mock.patch.object(inbox, "spawn_process", side_effect=spawn):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "done")
        self.assertEqual(entry["path"], str(output.resolve()))
        self.assertTrue(other.exists())

    def test_rejects_symlink_subfolder_escape(self):
        inbox, root = make_inbox(self)
        base = root / "downloads"
        base.mkdir(parents=True, exist_ok=True)
        outside = root / "outside"
        outside.mkdir()
        (base / "link").symlink_to(outside, target_is_directory=True)
        job_id = add_running_job(inbox)
        with (
            mock.patch.object(inbox, "spawn_process") as spawn,
            self.assertRaisesRegex(ValueError, "inside"),
        ):
            inbox.run_ytdlp(
                job_id,
                "https://example.test/video/1",
                subfolder="link",
            )
        spawn.assert_not_called()
        self.assertEqual(list(outside.iterdir()), [])

    def test_rejects_stale_after_move_output(self):
        inbox, root = make_inbox(self)
        output = root / "downloads" / "Old - abc.mp4"

        def spawn(_cmd, _env):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"old")
            old = time.time() - 120
            os.utime(output, (old, old))
            return FakeProcess([f"media-inbox-after:{output}\n"])

        job_id = add_running_job(inbox)
        with mock.patch.object(inbox, "spawn_process", side_effect=spawn):
            inbox.run_ytdlp(job_id, "https://example.test/video/1")
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "error")
        self.assertNotEqual(entry["path"], str(output.resolve()))


class SxypixDownloaderTests(unittest.TestCase):
    def test_nonzero_exit_is_error_and_retry_is_allowed(self):
        inbox, root = make_inbox(self)
        folder = root / "downloads" / "Gallery"
        folder.mkdir(parents=True)
        (folder / ".sxypix.json").write_text(json.dumps({"ghash": "a" * 32}))
        partial = folder / "001.webp.part"
        partial.write_bytes(b"partial")
        lines = [
            "Gallery  ->  " + str(folder) + "  (2 images)\n",
            "  [1/2] downloaded\n",
            "  [2/2] downloaded\n",
            "  [2/2] ERROR: boom\n",
        ]
        job_id = add_running_job(inbox, url="https://sxypix.com/w/" + "a" * 32)
        with mock.patch.object(inbox, "spawn_process", return_value=FakeProcess(lines, 1)):
            inbox.run_sxypix(job_id, "https://sxypix.com/w/" + "a" * 32)
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "error")
        self.assertLess(entry["progress"], 1.0)
        self.assertEqual(entry["path"], str(folder.resolve()))
        self.assertIn(str(partial.resolve()), entry["files"])
        queued = inbox.retry_job(entry["id"])
        self.assertEqual(queued["status"], "queued")

    def test_cancel_removes_partials_and_records_folder_for_delete(self):
        inbox, root = make_inbox(self)
        folder = root / "downloads" / "Gallery"
        folder.mkdir(parents=True)
        (folder / ".sxypix.json").write_text(json.dumps({"ghash": "a" * 32}))
        partial = folder / "001.webp.part"
        partial.write_bytes(b"partial")
        keep = folder / "002.webp"
        keep.write_bytes(b"image")
        lines = ["Gallery  ->  " + str(folder) + "  (2 images)\n"]
        job_id = add_running_job(inbox, url="https://sxypix.com/w/" + "a" * 32)
        inbox.canceled.add(job_id)
        with mock.patch.object(inbox, "spawn_process", return_value=FakeProcess(lines, 1)):
            inbox.run_sxypix(job_id, "https://sxypix.com/w/" + "a" * 32)
        entry = inbox.history[0]
        self.assertEqual(entry["status"], "canceled")
        self.assertFalse(partial.exists())
        self.assertTrue(keep.exists())
        self.assertEqual(entry["path"], str(folder.resolve()))
        self.assertTrue(entry["files"])
        inbox.delete_history(entry["id"], delete_files=True)
        self.assertFalse(folder.exists())


class SxypixDlTests(unittest.TestCase):
    def test_fetch_listing_exposes_actual_gpp(self):
        ghash = "a" * 32
        page = "var pp_obj = {mode:'s',param:{page:1},total:50,gpp:24,"
        response = json.dumps(
            {
                "r": [f"<a href='/w/{ghash}' title='Gallery'>"],
                "info": {"total": 50},
            }
        )
        with (
            mock.patch.object(sxypix_dl, "get_text", return_value=page),
            mock.patch.object(sxypix_dl, "post_text", return_value=response),
        ):
            entries, page_no, pages, total, _title, gpp = sxypix_dl.fetch_listing(
                "https://sxypix.com/s/Test"
            )
        self.assertEqual(gpp, 24)
        self.assertEqual(page_no, 1)
        self.assertEqual(pages, 3)
        self.assertEqual(total, 50)
        self.assertEqual(entries, [(ghash, "Gallery")])

    def test_gallery_id_is_case_insensitive_and_normalized(self):
        upper = "ABCDEF0123456789ABCDEF0123456789"
        self.assertEqual(
            sxypix_dl.gallery_id_from_url("https://sxypix.com/w/" + upper), upper.lower()
        )
        self.assertEqual(sxypix_dl.gallery_id_from_url(upper), upper.lower())
        with self.assertRaises(ValueError):
            sxypix_dl.gallery_id_from_url("https://sxypix.com/w/not-a-hash")

    def test_convert_writes_atomically_and_cleans_failed_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest_jpg = root / "001.jpg"
            with (
                mock.patch.object(sxypix_dl, "http", return_value=b"not an image"),
                mock.patch.object(sxypix_dl.time, "sleep"),
            ):
                result = sxypix_dl.download_one(
                    (1, 1, "https://img.test/1.webp", str(dest_jpg), "ref", "jpg")
                )
            self.assertEqual(result[1], "fail")
            self.assertFalse(dest_jpg.exists())
            self.assertEqual(list(root.glob("*.part")), [])

            image_bytes = io.BytesIO()
            from PIL import Image

            Image.new("RGB", (2, 2), (255, 0, 0)).save(image_bytes, "PNG")
            for fmt in ("jpg", "png", "webp"):
                dest = root / ("image." + fmt)
                replaced = []
                real_replace = os.replace

                def capture_replace(src, dst, replaced=replaced, real_replace=real_replace):
                    self.assertTrue(str(src).endswith(".part"))
                    self.assertFalse(os.path.exists(dst))
                    replaced.append((src, dst))
                    real_replace(src, dst)

                with (
                    mock.patch.object(sxypix_dl, "http", return_value=image_bytes.getvalue()),
                    mock.patch.object(sxypix_dl.os, "replace", side_effect=capture_replace),
                ):
                    result = sxypix_dl.download_one(
                        (1, 1, "https://img.test/1.webp", str(dest), "ref", fmt)
                    )
                self.assertEqual(result[1], "ok")
                self.assertTrue(dest.is_file())
                self.assertEqual(len(replaced), 1)
                self.assertEqual(list(root.glob("*.part")), [])

    def test_prepare_gallery_reuses_only_matching_sentinel(self):
        out_root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out_root, ignore_errors=True)
        ghash = "a" * 32

        with (
            mock.patch.object(
                sxypix_dl,
                "fetch_gallery_info",
                return_value=("Gallery", "aid", "pid", "ref"),
            ),
            mock.patch.object(
                sxypix_dl, "fetch_image_list", return_value=[("pid", "https://img.test/1.webp")]
            ),
            mock.patch("builtins.print"),
        ):
            first = sxypix_dl.prepare_gallery(
                "https://sxypix.com/w/" + ghash, str(out_root), "webp"
            )
            self.assertEqual(Path(first["tasks"][0][3]).parent.name, "Gallery")
            folder = Path(first["tasks"][0][3]).parent

            reused = sxypix_dl.prepare_gallery(
                "https://sxypix.com/w/" + ghash.upper(), str(out_root), "webp"
            )
            self.assertEqual(Path(reused["tasks"][0][3]).parent, folder)

            (folder / "existing.txt").write_text("keep")
            other = "b" * 32
            with mock.patch.object(
                sxypix_dl,
                "fetch_gallery_info",
                return_value=("Gallery", "aid", "pid", "ref"),
            ):
                second = sxypix_dl.prepare_gallery(
                    "https://sxypix.com/w/" + other, str(out_root), "webp"
                )
            other_folder = Path(second["tasks"][0][3]).parent
            self.assertNotEqual(other_folder, folder)
            self.assertEqual((folder / "existing.txt").read_text(), "keep")
            self.assertEqual(
                json.loads((other_folder / ".sxypix.json").read_text())["ghash"], other
            )

            unsentinelled = out_root / "NoSentinel"
            unsentinelled.mkdir()
            (unsentinelled / "keep.txt").write_text("keep")
            third_hash = "c" * 32
            with mock.patch.object(
                sxypix_dl,
                "fetch_gallery_info",
                return_value=("NoSentinel", "aid", "pid", "ref"),
            ):
                third = sxypix_dl.prepare_gallery(
                    "https://sxypix.com/w/" + third_hash, str(out_root), "webp"
                )
            third_folder = Path(third["tasks"][0][3]).parent
            self.assertNotEqual(third_folder, unsentinelled)
            self.assertEqual((unsentinelled / "keep.txt").read_text(), "keep")
            self.assertEqual(
                json.loads((third_folder / ".sxypix.json").read_text())["ghash"], third_hash
            )

    def test_prepare_gallery_avoids_suffixed_folder_collision(self):
        out_root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out_root, ignore_errors=True)
        ghash = "d" * 32
        base = out_root / "Gallery"
        base.mkdir()
        first_suffix = out_root / ("Gallery " + ghash[:8])
        first_suffix.mkdir()
        (first_suffix / ".sxypix.json").write_text(json.dumps({"ghash": "e" * 32}))
        with (
            mock.patch.object(
                sxypix_dl,
                "fetch_gallery_info",
                return_value=("Gallery", "aid", "pid", "ref"),
            ),
            mock.patch.object(
                sxypix_dl, "fetch_image_list", return_value=[("pid", "https://img.test/1.webp")]
            ),
            mock.patch("builtins.print"),
        ):
            result = sxypix_dl.prepare_gallery(
                "https://sxypix.com/w/" + ghash, str(out_root), "webp"
            )
        folder = Path(result["tasks"][0][3]).parent
        self.assertNotEqual(folder, base)
        self.assertNotEqual(folder, first_suffix)
        self.assertTrue(folder.is_dir())
        self.assertEqual(json.loads((folder / ".sxypix.json").read_text())["ghash"], ghash)


if __name__ == "__main__":
    unittest.main()
