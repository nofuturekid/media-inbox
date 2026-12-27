"""Converts audio to a fixed bitrate.

yt-dlp copies a source that already has the wanted format and ignores the bitrate then. With a
fixed bitrate it therefore only extracts the audio, and the conversion happens here, exactly once.
"""

import json
import subprocess
from pathlib import Path

from . import Task

ENCODERS = {
    # Version 3 tags are the ones older players and car radios understand.
    "mp3": ["-c:a", "libmp3lame", "-id3v2_version", "3"],
    "m4a": ["-c:a", "aac", "-movflags", "+faststart"],
    "opus": ["-c:a", "libopus", "-vbr", "off"],
}
# MP3 knows the higher bitrates only at these sample rates.
MP3_RATES = (32000, 44100, 48000)


def finished_file(work: Path, audio_format: str) -> Path:
    """Return where the converted file is, or will be."""
    return work / f"audio.{audio_format}"


def convert(task: Task, source: Path, audio_format: str, bitrate: str) -> Path:
    """Convert a file; it can be stopped at any time."""
    task.converting()
    extra = []
    if audio_format == "mp3" and (rate := _sample_rate(source)) and rate < min(MP3_RATES):
        extra = ["-ar", "44100"]
    # Ogg files keep their tags at the audio stream, all others at the file.
    tags = "0:s:a:0" if source.suffix in (".opus", ".ogg") else "0"
    target = finished_file(task.work, audio_format)
    partial = target.with_name(f"converting.{audio_format}")
    command = [
        "ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0", "-map_metadata", tags,
        *ENCODERS[audio_format], "-b:a", f"{bitrate}k", *extra, str(partial),
    ]  # fmt: skip
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    ) as process:
        while True:
            try:
                _, errors = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if task.stop.is_set():
                    process.kill()
    task.check_stop()
    if process.returncode:
        lines = errors.decode("utf-8", "replace").strip().splitlines() or ["unknown error"]
        raise ValueError(f"The audio cannot be converted: {lines[-1]}")
    source.unlink()
    return partial.replace(target)


def _sample_rate(source: Path) -> int:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=sample_rate", "-of", "json", str(source)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False,
    )  # fmt: skip
    try:
        return int(json.loads(done.stdout)["streams"][0]["sample_rate"])
    except (ValueError, LookupError):
        return 0
