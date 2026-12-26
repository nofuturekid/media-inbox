"""Sxypix gallery downloader runner."""

import os
import re
from pathlib import Path

from ..config import SXYPIX_DL, write_kodi_nfo
from .common import read_json_file, resolve_contained_path


class SxypixDownloaderMixin:
    """Run sxypix-dl for gallery jobs."""

    config: dict
    output_dir: Path

    @staticmethod
    def _sxypix_partials(folder):
        """Return temporary sxypix image files inside a gallery folder."""
        folder = Path(folder)
        if not folder.is_dir():
            return []
        return [
            str(item)
            for item in sorted(folder.iterdir())
            if item.is_file() and item.name.endswith(".part")
        ]

    @staticmethod
    def _remove_sxypix_partials(folder):
        """Remove temporary sxypix image files and return the removed paths."""
        removed = []
        for item in Path(folder).glob("*.part"):
            if not item.is_file():
                continue
            try:
                item.unlink()
            except OSError:
                continue
            removed.append(str(item))
        return removed

    def _finish_sxypix_canceled(self, job_id, path):
        """Clean partial sxypix files and record the folder for later deletion."""
        folder = Path(path) if path else None
        removed = self._remove_sxypix_partials(folder) if folder and folder.is_dir() else []
        remaining_path = str(folder) if folder and folder.exists() else ""
        files = [remaining_path] if remaining_path else []
        if removed:
            noun = "partial file" if len(removed) == 1 else "partial files"
            message = f"Canceled; {len(removed)} {noun} removed."
            self._append_log(
                job_id,
                "Removed partial files: " + ", ".join(Path(item).name for item in removed),
            )
        else:
            message = "Canceled."
        self.update(job_id, status="canceled", message=message, path=remaining_path, files=files)

    def _finish_sxypix_result(self, job_id, url, path, returncode, errors):
        """Finalize a gallery job after sxypix-dl has exited."""
        existing = Path(path) if path and Path(path).exists() else None
        if returncode == 0 and existing and existing.is_dir():
            try:
                self.write_sxypix_nfo(str(existing), url)
            except OSError as error:
                self._append_log(job_id, f"NFO warning: {error}")
            self.update(
                job_id,
                status="done",
                progress=1.0,
                path=str(existing),
                message=f"Saved to {existing}",
            )
            return
        if returncode != 0:
            detail = errors[-1] if errors else f"sxypix-dl exited with code {returncode}"
            message = f"Incomplete download: {detail}"
        else:
            detail = errors[-1] if errors else "sxypix-dl did not produce a gallery folder."
            message = detail
        if existing:
            partials = self._sxypix_partials(existing)
            files = partials if partials else [str(existing)]
            self.update(
                job_id,
                status="error",
                message=message,
                path=str(existing),
                files=files,
            )
        else:
            self.update(job_id, status="error", message=message)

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
                contained = resolve_contained_path(target_dir, match.group(2))
                if contained is not None and (not contained.exists() or contained.is_dir()):
                    path = str(contained)
                self.update(job_id, message=f"Downloading: {match.group(1)}")
                continue
            match = re.search(r"\[(\d+)/(\d+)\] downloaded", line)
            if match:
                total = int(match.group(2))
                fraction = int(match.group(1)) / total if total else 0.0
                self.update(job_id, progress=min(0.99, fraction))
                continue
            if "ERROR:" in line:
                errors.append(line.strip())
        canceled = self._finish_process(job_id, process)
        returncode = process.returncode
        if canceled:
            self._finish_sxypix_canceled(job_id, path)
            return
        self._finish_sxypix_result(job_id, url, path, returncode, errors)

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
