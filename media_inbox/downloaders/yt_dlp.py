"""yt-dlp download and conversion runner."""

import os
import re
import shutil
import time
from pathlib import Path

from ..config import default_presets, normalize_subfolder, write_kodi_nfo
from .common import read_json_file, resolve_contained_path


def _is_owned_output(path, started):
    """Return whether path is a file written by the current download run."""
    try:
        return path.is_file() and path.stat().st_mtime >= started - 2
    except OSError:
        return False


class YtDlpDownloaderMixin:
    """Run yt-dlp for media jobs using presets."""

    config: dict

    # pylint: disable-next=too-many-branches,too-many-locals,too-many-statements
    def run_ytdlp(self, job_id, url, subfolder="", preset=""):
        """Run yt-dlp for one video job using its preset."""
        yt_dlp = shutil.which("yt-dlp") or "/usr/bin/yt-dlp"
        if not shutil.which("yt-dlp") and not Path(yt_dlp).exists():
            raise RuntimeError("yt-dlp is not installed.")
        started = time.time()
        preset_cfg = (self.config.get("presets") or {}).get(preset) or {}
        base_dir = self._preset_base_dir(preset_cfg)
        preset_sub = normalize_subfolder(preset_cfg.get("subfolder", ""))
        parts = [part for part in (preset_sub, subfolder) if part]
        if parts:
            target_dir = resolve_contained_path(
                base_dir,
                str(Path(*parts)),
            )
            if target_dir is None:
                raise ValueError("Output directory must stay inside its base folder.")
        else:
            target_dir = base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        output_template = str(target_dir / "%(title).150B - %(id)s.%(ext)s")
        format_str = (
            preset_cfg.get("format")
            or self.config.get("yt_dlp_format")
            or default_presets()["video"]["format"]
        )
        env = os.environ.copy()
        plugin_dir = Path(__file__).resolve().parents[2]
        clean_plugin = plugin_dir / "yt_dlp_plugins" / "postprocessor" / "clean_names.py"
        use_clean_names = bool(self.config.get("clean_names", True)) and clean_plugin.is_file()
        if use_clean_names:
            old_pythonpath = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                str(plugin_dir) + os.pathsep + old_pythonpath if old_pythonpath else str(plugin_dir)
            )
        cmd = [
            yt_dlp,
            "--ignore-config",
            "--no-playlist",
            "--no-mtime",
            "--windows-filenames",
            "--newline",
            "--progress",
            "--no-overwrites",
            "--write-info-json",
            "--format",
            format_str,
        ]
        if use_clean_names:
            cmd += ["--no-simulate", "--use-postprocessor", "CleanNames:when=pre_process"]
        audio_format = str(preset_cfg.get("audio_format") or "").strip().lower()
        if audio_format:
            cmd.append("--extract-audio")
            if audio_format not in ("best", "auto"):
                cmd += ["--audio-format", audio_format]
            quality = preset_cfg.get("audio_quality")
            if quality not in (None, ""):
                cmd += ["--audio-quality", str(quality)]
        else:
            merge_format = preset_cfg.get("merge_output_format") or "mp4"
            cmd += ["--merge-output-format", merge_format]
        cmd += [
            "--output",
            output_template,
            "--print",
            "before_dl:media-inbox-before:%(filename)s",
            "--print",
            "after_move:media-inbox-after:%(filepath)s",
            *list(preset_cfg.get("args") or []),
            "--",
            url,
        ]
        process = self.spawn_process(cmd, env)
        self._register_process(job_id, process)
        errors = []
        path = ""
        candidates = []
        after_move_candidates = []
        final_candidates = []
        for line in process.stdout:
            line = line.rstrip("\n")
            match = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line)
            if match:
                fraction = float(match.group(1)) / 100.0
                if fraction >= 1.0:
                    if audio_format:
                        message = (
                            "Extracting audio ..."
                            if audio_format in ("best", "auto")
                            else "Converting audio ..."
                        )
                    else:
                        message = "Processing video ..."
                else:
                    message = "Downloading ..."
                self.update(job_id, progress=fraction, message=message)
                continue
            self._append_log(job_id, line)
            if line.startswith("ERROR:"):
                errors.append(line.strip())
                continue
            if line.startswith("[ExtractAudio]"):
                self.update(job_id, message="Extracting audio ...")
            raw_candidate = ""
            is_after_move = False
            is_final = False
            if line.startswith("media-inbox-before:"):
                raw_candidate = line[len("media-inbox-before:") :]
                is_final = True
            elif line.startswith("media-inbox-after:"):
                raw_candidate = line[len("media-inbox-after:") :]
                is_after_move = True
                is_final = True
            else:
                destination = re.match(r"^\[(?:download|ExtractAudio)\] Destination:\s+(.+)$", line)
                merger = re.match(r'^\[Merger\] Merging formats into "(.+)"$', line)
                if destination:
                    raw_candidate = destination.group(1)
                    is_final = True
                elif merger:
                    raw_candidate = merger.group(1)
                    is_final = True
            if raw_candidate:
                resolved = resolve_contained_path(target_dir, raw_candidate)
                if resolved is not None and not resolved.is_dir():
                    if resolved not in candidates:
                        candidates.append(resolved)
                    if is_after_move:
                        if resolved not in after_move_candidates:
                            after_move_candidates.append(resolved)
                    elif is_final and resolved not in final_candidates:
                        final_candidates.append(resolved)
        canceled = self._finish_process(job_id, process)
        returncode = process.returncode
        if audio_format and audio_format not in ("best", "auto"):
            for candidate in list(candidates):
                converted = candidate.with_suffix("." + audio_format)
                if converted not in candidates:
                    candidates.append(converted)
                if converted not in final_candidates and converted not in after_move_candidates:
                    final_candidates.append(converted)
        partial_files = self._candidate_files(candidates)
        existing_partial = next(
            (item for item in partial_files if _is_owned_output(Path(item), started)), ""
        )
        if canceled:
            existing_before = [item for item in partial_files if Path(item).exists()]
            for item in partial_files:
                try:
                    self.remove_history_path(Path(item))
                except OSError as error:
                    self._append_log(job_id, f"Cleanup warning: {error}")
            remaining = [item for item in self._candidate_files(candidates) if Path(item).exists()]
            if remaining:
                message = "Canceled; some partial files could not be removed."
            elif existing_before:
                count = len(existing_before)
                noun = "partial file" if count == 1 else "partial files"
                message = f"Canceled; {count} {noun} removed."
                self._append_log(
                    job_id,
                    "Removed partial files: "
                    + ", ".join(Path(item).name for item in existing_before),
                )
            else:
                message = "Canceled."
            self.update(
                job_id,
                status="canceled",
                message=message,
                path=remaining[0] if remaining else "",
                files=remaining,
            )
            return
        if returncode != 0:
            detail = errors[-1] if errors else f"yt-dlp exited with code {returncode}"
            self.update(
                job_id,
                status="error",
                message=detail,
                path=existing_partial,
                files=partial_files,
            )
            return
        if after_move_candidates:
            chosen = next(
                (
                    candidate
                    for candidate in reversed(after_move_candidates)
                    if _is_owned_output(candidate, started)
                ),
                None,
            )
        else:
            chosen = next(
                (
                    candidate
                    for candidate in reversed(final_candidates)
                    if _is_owned_output(candidate, started)
                ),
                None,
            )
        if chosen is None:
            detail = errors[-1] if errors else "yt-dlp finished without an output file."
            self.update(
                job_id,
                status="error",
                message=detail,
                path=existing_partial,
                files=partial_files,
            )
            return
        path = str(chosen)
        if not audio_format:
            try:
                self.write_video_nfo(path, url)
            except OSError as error:
                self._append_log(job_id, f"NFO warning: {error}")
        self.update(job_id, status="done", progress=1.0, path=path, message=f"Saved to {path}")

    def write_video_nfo(self, media_path, url=""):
        """Write a Kodi-compatible NFO for a finished video."""
        media = Path(media_path)
        data = read_json_file(Path(str(media.with_suffix("")) + ".info.json"))
        raw_date = str(data.get("upload_date") or "")
        date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}" if len(raw_date) == 8 else raw_date
        title = data.get("title") or media.stem
        write_kodi_nfo(
            Path(str(media.with_suffix("")) + ".nfo"),
            title=title,
            plot=data.get("description") or "",
            date=date,
            studio=data.get("channel") or data.get("uploader") or "",
            tags=data.get("tags") or [],
            website=data.get("webpage_url") or url,
            uniqueid=data.get("id") or "",
        )
