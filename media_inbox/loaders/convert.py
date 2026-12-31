"""Converts audio to another format or to a fixed bitrate.

yt-dlp only extracts the audio, and the conversion happens here. So the queue decides when it
starts, its progress is known, and a source that already has the wanted format is converted
nevertheless if a fixed bitrate is wanted; yt-dlp would only copy it.
"""

import json
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from . import Task

ENCODERS = {
    # Version 3 tags are the ones older players and car radios understand.
    "mp3": ["-c:a", "libmp3lame", "-id3v2_version", "3"],
    "m4a": ["-c:a", "aac", "-movflags", "+faststart"],
    "opus": ["-c:a", "libopus"],
    "ogg": ["-c:a", "libvorbis"],
    "flac": ["-c:a", "flac"],
}
# The variable bitrate. MP3 and M4A as yt-dlp chooses it. Vorbis quality 6 is meant for about
# 192 kbit/s; yt-dlp would take 10, which gives files of up to 500 kbit/s. Opus has no quality
# scale, only a target, see OPUS_TARGET. FLAC loses nothing, so it has nothing to choose.
BEST = {"mp3": ["-q:a", "0"], "m4a": ["-q:a", "4"], "opus": [], "ogg": ["-q:a", "6"], "flac": []}
CODECS = {"mp3": "mp3", "m4a": "aac", "opus": "opus", "ogg": "vorbis", "flac": "flac"}
# kbit/s per channel, so 160 for stereo. Without a target libopus chooses far less for some
# sound: about 65 for stereo noise.
OPUS_TARGET = 80
# The encoders refuse more than this for a single channel.
MONO_MAX = {"opus": 256, "ogg": 240}
# The channel layouts the encoders can write; everything else is mapped to the closest one.
LAYOUTS = {"opus": "7.1|5.1|stereo|mono", "ogg": "5.1|stereo|mono"}
# MP3 knows the higher bitrates only at these sample rates.
MP3_RATES = (32000, 44100, 48000)


def finished_file(work: Path, audio_format: str) -> Path:
    """Return where the converted file is, or will be."""
    return work / f"audio.{audio_format}"


def has_codec(source: Path, audio_format: str) -> bool:
    """Whether a file holds the codec of a format; an .ogg file may hold others than Vorbis."""
    return _probe(source)[0] == CODECS[audio_format]


def convert(task: Task, source: Path, audio_format: str, bitrate: str) -> Path:
    """Convert a file; it can be stopped at any time. The bitrate "best" is a variable one."""
    task.converting()
    codec, rate, channels, duration = _probe(source)
    encoder = ENCODERS[audio_format]
    if bitrate == "best":
        quality = BEST[audio_format]
        if audio_format == "opus":
            quality = ["-b:a", f"{OPUS_TARGET * min(channels or 2, 6)}k"]
    else:
        kbit = int(bitrate)
        if channels == 1:
            kbit = min(kbit, MONO_MAX.get(audio_format, kbit))
        quality = ["-b:a", f"{kbit}k"]
        if audio_format == "opus":
            quality += ["-vbr", "off"]
        if audio_format == "ogg":
            # Only with both limits libvorbis keeps the bitrate; "-b:a" alone is an average it
            # misses by far. It can do so for every bitrate only at 44.1 and 48 kHz.
            quality += ["-minrate", f"{kbit}k", "-maxrate", f"{kbit}k"]
            if rate and not 44100 <= rate <= 48000:
                quality += ["-ar", "44100" if rate < 44100 else "48000"]
        if audio_format == "mp3" and rate and rate < min(MP3_RATES):
            quality += ["-ar", "44100"]
    if audio_format in LAYOUTS:
        quality = [*quality, "-af", f"aformat=channel_layouts={LAYOUTS[audio_format]}"]
    if bitrate == "best" and codec == CODECS[audio_format]:
        encoder, quality = ["-c:a", "copy", *encoder[2:]], []
    # Ogg files keep their tags at the audio stream, all others at the file.
    tags = "0:s:a:0" if source.suffix in (".opus", ".ogg") else "0"
    target = finished_file(task.work, audio_format)
    partial = target.with_name(f"converting.{audio_format}")
    command = [
        "ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", str(source),
        "-map", "0:a:0", "-map_metadata", tags, *encoder, *quality, str(partial),
    ]  # fmt: skip
    _run(task, command, duration)
    source.unlink()
    return partial.replace(target)


def _run(task: Task, command: list[str], duration: float) -> None:
    done = threading.Event()
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, text=True
        ) as process,
    ):

        def watch() -> None:
            while not done.is_set():
                if task.stop.wait(0.2):
                    process.kill()
                    return

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            assert process.stdout is not None
            for line in process.stdout:
                name, _, value = line.strip().partition("=")
                if name == "out_time_us" and value.isdigit() and duration:
                    task.report(step_progress=min(int(value) / 1_000_000 / duration, 1))
            process.wait()
        finally:
            done.set()
            watcher.join()
        errors.seek(0)
        lines = errors.read().decode("utf-8", "replace").strip().splitlines() or ["unknown error"]
    task.check_stop()
    if process.returncode:
        raise ValueError(f"The audio cannot be converted: {lines[-1]}")


def _probe(source: Path) -> tuple[str, int, int, float]:
    """Return codec, sample rate, channels and length in seconds, as far as they are known."""
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name,sample_rate,channels:format=duration", "-of", "json", str(source)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False,
    )  # fmt: skip
    try:
        data: dict[str, Any] = json.loads(done.stdout)
        stream = data["streams"][0]
        duration = float(data.get("format", {}).get("duration") or 0)
        rate, channels = int(stream["sample_rate"]), int(stream["channels"])
        return stream["codec_name"], rate, channels, duration
    except (ValueError, LookupError):
        return "", 0, 0, 0
