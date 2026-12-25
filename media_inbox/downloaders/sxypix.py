"""Sxypix gallery downloader runner."""

import os
import re
from pathlib import Path

from ..config import SXYPIX_DL, write_kodi_nfo
from .common import read_json_file


class SxypixDownloaderMixin:
    """Run sxypix-dl for gallery jobs."""

    config: dict
    output_dir: Path

    def run_sxypix(self, job_id, url, subfolder="", preset=""):  # pylint: disable=too-many-locals
        """Run sxypix-dl for one gallery job."""
        if not SXYPIX_DL.exists():
            raise RuntimeError(f"sxypix-dl not found at {SXYPIX_DL}")
        preset_cfg = (self.config.get("presets") or {}).get(preset) or {}
        if preset_cfg.get("kind") != "gallery":
            preset_cfg = {}
        image_format, target_dir = self.gallery_target(preset_cfg, subfolder)
        target_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(SXYPIX_DL),
            "--parallel",
            "8",
            "--output",
            str(target_dir),
            "--format",
            image_format,
            url,
        ]
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        process = self.spawn_process(cmd, env)
        self._register_process(job_id, process)
        path = ""
        errors = []
        for line in process.stdout:
            line = line.rstrip("\n")
            self._append_log(job_id, line)
            match = re.match(r"^(.+?)  ->  (.+)  \((\d+) images\)$", line)
            if match:
                path = match.group(2)
                self.update(job_id, message=f"Downloading: {match.group(1)}")
                continue
            match = re.search(r"\[(\d+)/(\d+)\] downloaded", line)
            if match:
                self.update(job_id, progress=int(match.group(1)) / int(match.group(2)))
                continue
            if "ERROR:" in line:
                errors.append(line.strip())
        canceled = self._finish_process(job_id, process)
        returncode = process.returncode
        if canceled:
            self.update(job_id, status="canceled", message="Canceled.")
            return
        if path and Path(path).is_dir():
            try:
                self.write_sxypix_nfo(path, url)
            except OSError as error:
                self._append_log(job_id, f"NFO warning: {error}")
            if returncode == 0:
                self.update(
                    job_id,
                    status="done",
                    progress=1.0,
                    path=path,
                    message=f"Saved to {path}",
                )
            else:
                note = errors[-1] if errors else "some files failed"
                self.update(
                    job_id,
                    status="done",
                    progress=1.0,
                    path=path,
                    message=f"Saved to {path} (with errors: {note})",
                )
        else:
            detail = errors[-1] if errors else f"sxypix-dl exited with code {returncode}"
            self.update(job_id, status="error", message=detail)

    def write_sxypix_nfo(self, folder, url=""):
        """Write gallery metadata sidecars for a finished gallery."""
        folder = Path(folder)
        data = read_json_file(folder / ".sxypix.json")
        raw = str(data.get("title") or folder.name)
        date = ""
        match = re.search(r"\((\d{1,2})\.(\d{1,2})\.(\d{4})\)", raw)
        if match:
            day, month, year = match.groups()
            date = f"{year}-{int(month):02d}-{int(day):02d}"
        uploader = ""
        match = re.search(r"\bby\s+([^()]+?)\s*(?:\(|$)", raw)
        if match:
            uploader = match.group(1).strip()
        tags = list(dict.fromkeys(re.findall(r"#([\w-]+)", raw)))
        studio = ""
        match = re.match(r"#([\w-]+)", raw)
        if match:
            studio = match.group(1)
        title = re.sub(r"\s+by\s+[^()]+?\s*(?:\(|$)", "", raw).strip()
        title = re.sub(r"\s*\(\d{1,2}\.\d{1,2}\.\d{4}\)\s*$", "", title).strip()
        write_kodi_nfo(
            folder / "gallery.nfo",
            title=title or raw,
            date=date,
            studio=studio,
            tags=tags,
            website=str(data.get("url") or url),
            plot=raw,
            uniqueid=str(data.get("ghash") or ""),
        )
        if uploader:
            (folder / "uploader.txt").write_text(uploader + "\n")
