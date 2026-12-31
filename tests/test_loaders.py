"""The loaders on their own, with real ffmpeg and files made for each case."""

import json
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from media_inbox.loaders import Stopped, Task
from media_inbox.loaders.convert import convert, convert_to_mp4
from media_inbox.loaders.options import OPTIONS, check_options
from media_inbox.loaders.video import VideoLoader, _NotProcessed, build_args

# Noise and silence in turn, different left and right: an encoder is free to vary its bitrate.
MUSIC = "aevalsrc='(random(0)-0.5)*lt(mod(t,2),1)|(random(1)-0.5)*lt(mod(t,2),1)':s=44100:d=8"
NOISE = "aevalsrc='random(0)-0.5|random(1)-0.5':s=44100:d=8"


def make(path: Path, sound: str, *args: str) -> Path:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", sound, *args, str(path)]
    subprocess.run(command, check=True, timeout=60)
    return path


def probe(path: Path) -> dict[str, Any]:
    entries = "stream=codec_name,sample_rate,channels:stream_tags:format=duration:format_tags"
    command = ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)]
    data = json.loads(subprocess.run(command, check=True, capture_output=True, timeout=60).stdout)
    tags = data["format"].get("tags", {}) | data["streams"][0].get("tags", {})
    return data["streams"][0] | {
        "duration": float(data["format"]["duration"]),
        "tags": {name.lower(): value for name, value in tags.items()},
    }


def packets(path: Path) -> list[tuple[float, int]]:
    command = ["ffprobe", "-v", "error", "-show_entries", "packet=pts_time,size", "-of", "json"]
    done = subprocess.run([*command, str(path)], check=True, capture_output=True, timeout=60)
    return [(float(p["pts_time"]), int(p["size"])) for p in json.loads(done.stdout)["packets"]]


def kbit(path: Path) -> float:
    """The bitrate of the sound alone, without the container."""
    return sum(size for _, size in packets(path)) * 8 / probe(path)["duration"] / 1000


def task(work: Path, **options: str) -> Task:
    return Task(
        url="https://tunes.example/song",
        kind="audio",
        options=options,
        work=work,
        item=None,
        stop=threading.Event(),
        report=lambda **_: None,
        log=lambda _: None,
    )


def converted(tmp_path: Path, source: Path, audio_format: str, bitrate: str) -> Path:
    work = tmp_path / f"work-{audio_format}-{bitrate}"
    work.mkdir()
    copy = work / f"source{source.suffix}"
    copy.write_bytes(source.read_bytes())
    return convert(task(work), copy, audio_format, bitrate)


@pytest.mark.parametrize("audio_format", [f for f in OPTIONS["audio"]["format"] if f != "best"])
def test_every_format_on_offer_can_be_loaded(tmp_path: Path, audio_format: str) -> None:
    """A preset can be made for each of them, so none may fail only when something is loaded."""
    make(tmp_path / "source.wav", "sine=r=48000:d=1", "-ac", "2")
    [result] = VideoLoader(None).load(task(tmp_path, format=audio_format))  # type: ignore[arg-type]
    assert result.suffix == f".{audio_format}"
    codec = {"m4a": "aac", "ogg": "vorbis"}.get(audio_format, audio_format)
    assert probe(result)["codec_name"] == codec


def test_ogg_is_offered_with_variable_and_fixed_bitrates() -> None:
    assert check_options("audio", {"format": "ogg"}) == {"format": "ogg", "bitrate": "best"}
    assert check_options("audio", {"format": "ogg", "bitrate": "192"})["bitrate"] == "192"


def test_variable_opus_has_a_target(tmp_path: Path) -> None:
    """Without one libopus takes about 65 kbit/s of this, which is not what "best" promises."""
    source = make(tmp_path / "noise.wav", NOISE)
    result = converted(tmp_path, source, "opus", "best")
    assert 100 < kbit(result) < 185


def test_variable_vorbis_is_variable_and_of_high_quality(tmp_path: Path) -> None:
    result = converted(tmp_path, make(tmp_path / "music.wav", MUSIC), "ogg", "best")
    assert probe(result)["codec_name"] == "vorbis"
    seconds: dict[int, int] = {}
    for time, size in packets(result):
        seconds[int(time)] = seconds.get(int(time), 0) + size
    assert max(seconds[1], seconds[3]) < 0.8 * min(seconds[2], seconds[4])
    # Quality 6, not the 10 that yt-dlp would choose.
    noise = make(tmp_path / "noise.wav", NOISE)
    (tmp_path / "noise").mkdir()
    assert kbit(converted(tmp_path / "noise", noise, "ogg", "best")) < 300


@pytest.mark.parametrize("bitrate", [128, 192, 320])
def test_fixed_vorbis_keeps_its_bitrate(tmp_path: Path, bitrate: int) -> None:
    """Without limits libvorbis gives a simple sound far less than was asked for."""
    tone = make(tmp_path / "tone.wav", "sine=r=44100:d=8", "-ac", "2")
    result = converted(tmp_path, tone, "ogg", str(bitrate))
    assert abs(kbit(result) - bitrate) < 0.1 * bitrate


@pytest.mark.parametrize("audio_format", ["ogg", "opus"])
@pytest.mark.parametrize(
    ("rate", "layout"),
    [(44100, "mono"), (16000, "mono"), (22050, "stereo"), (96000, "stereo"), (48000, "5.1(side)")],
)
def test_every_source_can_become_the_best_bitrate(
    tmp_path: Path, audio_format: str, rate: int, layout: str
) -> None:
    """The encoders refuse some combinations; a download must not fail for that."""
    source = make(
        tmp_path / "s.wav", f"sine=r={rate}:d=1", "-af", f"aformat=channel_layouts={layout}"
    )
    for bitrate in ("320", "128", "best"):
        channels = probe(converted(tmp_path, source, audio_format, bitrate))["channels"]
        assert channels == {"mono": 1, "stereo": 2}.get(layout, 6)


@pytest.mark.parametrize("name", ["song.mp3", "song.ogg", "song.opus", "song.m4a"])
def test_ogg_takes_over_the_tags(tmp_path: Path, name: str) -> None:
    """Ogg files keep tags at the stream, the others at the file; none may get lost."""
    tags = ["-metadata", "title=Niccolò", "-metadata", "artist=Ann Example"]
    source = make(tmp_path / name, "sine=r=48000:d=1", "-ac", "2", *tags)
    for target in ("ogg", "mp3"):
        found = probe(converted(tmp_path, source, target, "192"))["tags"]
        assert (found["title"], found["artist"]) == ("Niccolò", "Ann Example")


def test_vorbis_in_another_container_is_not_encoded_again(tmp_path: Path) -> None:
    source = make(tmp_path / "s.webm", MUSIC, "-c:a", "libvorbis", "-q:a", "3")
    result = converted(tmp_path, source, "ogg", "best")
    assert [size for _, size in packets(result)] == [size for _, size in packets(source)]


def load(work: Path, codec: str) -> Path:
    """Load an .ogg file that is there already, as after yt-dlp extracted it."""
    work.mkdir()
    make(work / "source.ogg", "sine=r=48000:d=1", "-ac", "2", "-c:a", codec)
    [result] = VideoLoader(None).load(task(work, format="ogg"))  # type: ignore[arg-type]
    return result


def test_an_ogg_file_is_taken_over_unchanged(tmp_path: Path) -> None:
    result = load(tmp_path / "work", "libvorbis")
    assert result.name == "source.ogg"


def test_other_sound_in_an_ogg_file_becomes_vorbis(tmp_path: Path) -> None:
    """A .ogg file may hold Opus or FLAC, which a player that asks for OGG Vorbis cannot play."""
    result = load(tmp_path / "work", "libopus")
    assert probe(result)["codec_name"] == "vorbis"


def test_the_usual_address_is_asked_for(tmp_path: Path) -> None:
    """Short links are only recognised as duplicates if yt-dlp says where they lead."""
    args = build_args(task(tmp_path))
    printed = args[args.index("--print") + 1]
    assert "webpage_url" in printed


PICTURE = "testsrc2=s=160x120:r=25:d=2"


def video(path: Path, vcodec: str, acodec: str, picture: str = PICTURE, *args: str) -> Path:
    sound = ["-f", "lavfi", "-i", "sine=r=48000:d=2", "-ac", "2"]
    return make(path, picture, *sound, "-c:v", vcodec, "-c:a", acodec, *args)


def hashes(path: Path, track: str) -> str:
    """A hash of the content of a track, without the container."""
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{track}", "-c", "copy"]
    done = subprocess.run(
        [*command, "-f", "streamhash", "-"], check=True, capture_output=True, timeout=60
    )
    return done.stdout.decode().splitlines()[-1]


def codecs(path: Path) -> list[str]:
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "json"]
    done = subprocess.run([*command, str(path)], check=True, capture_output=True, timeout=60)
    return [stream["codec_name"] for stream in json.loads(done.stdout)["streams"]]


def as_mp4(source: Path) -> Path:
    job = task(source.parent)
    job.kind = "video"
    copy = source.with_name(f"media{source.suffix}")
    copy.write_bytes(source.read_bytes())
    convert_to_mp4(job, copy)
    result = copy.with_suffix(".mp4")
    # Every picture and sound can be decoded.
    check = ["ffmpeg", "-v", "error", "-xerror", "-i", str(result), "-f", "null", "-"]
    subprocess.run(check, check=True, timeout=60)
    assert abs(probe(result)["duration"] - 2) < 0.2
    return result


@pytest.mark.parametrize(
    ("name", "vcodec", "acodec", "kept"),
    [
        ("s.ogv", "libtheora", "libvorbis", "a"),
        ("s.webm", "libvpx", "libopus", "a"),
        ("s.avi", "mpeg4", "pcm_mulaw", "v"),
        ("s.wmv", "wmv2", "wmav2", ""),
        ("s.mpg", "mpeg2video", "mp2", "va"),
        ("s.mkv", "libx265", "aac", "va"),
        ("s.webm", "libvpx-vp9", "libopus", "va"),
        ("s.mov", "libx264", "pcm_s16le", "va"),
    ],
)
def test_only_what_does_not_fit_into_mp4_is_converted(
    tmp_path: Path, name: str, vcodec: str, acodec: str, kept: str
) -> None:
    """Converting costs quality and time, so a track that fits must stay exactly as it is."""
    source = video(tmp_path / name, vcodec, acodec)
    before, after = codecs(source), codecs(as_mp4(source))
    expected = [codec if "va"[n] in kept else ["h264", "aac"][n] for n, codec in enumerate(before)]
    # MP4 has one name for MP2 and MP3.
    assert [codec.replace("mp3", "mp2") for codec in after] == expected
    for track in kept:
        assert hashes(source, track) == hashes(tmp_path / "media.mp4", track)


@pytest.mark.parametrize(("vcodec", "colours"), [("ffvhuff", "yuv444p"), ("libvpx", "yuv420p")])
def test_odd_sizes_and_rare_colours_become_video_that_plays_everywhere(
    tmp_path: Path, vcodec: str, colours: str
) -> None:
    source = video(
        tmp_path / "s.mkv", vcodec, "aac", "testsrc=s=161x121:d=2",
        "-pix_fmt", colours,
    )  # fmt: skip
    entries = "stream=width,height,pix_fmt"
    command = ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", entries]
    done = subprocess.run(
        [*command, "-of", "csv=p=0", str(as_mp4(source))], check=True, capture_output=True
    )
    assert done.stdout.decode().strip() == "162,122,yuv420p"


def test_subtitles_are_kept_as_text(tmp_path: Path) -> None:
    """They must not make a video fail either."""
    text = tmp_path / "s.srt"
    text.write_text("1\n00:00:01,500 --> 00:00:01,900\nHello\n")
    source = tmp_path / "s.mkv"
    make(source, PICTURE, "-i", str(text), "-c:v", "libvpx", "-c:s", "srt")
    assert codecs(as_mp4(source)) == ["h264", "mov_text"]


def test_a_stopped_video_conversion_can_start_again(tmp_path: Path) -> None:
    """No half file may stay under the name that yt-dlp takes for the finished one."""
    source = video(tmp_path / "media.webm", "libvpx", "libopus")
    (tmp_path / "media.mp4").write_bytes(b"left by yt-dlp")
    job = task(tmp_path)

    def report(**values: Any) -> None:
        if values.get("step_progress") is not None:
            job.stop.set()

    job.report = report
    with pytest.raises(Stopped):
        convert_to_mp4(job, source)
    assert source.is_file() and not (tmp_path / "media.mp4").exists()


def test_video_waits_for_its_place_among_the_conversions(tmp_path: Path) -> None:
    """The limit protects the server, and H.264 needs far more of it than any audio."""
    source = video(tmp_path / "media.webm", "libvpx", "libopus")
    seen: list[str] = []

    class Loader(VideoLoader):
        def _download(self, _: Task) -> list[Path]:
            if source.exists():
                raise _NotProcessed("Conversion failed!")
            seen.append("metadata")
            return [tmp_path / "media.mp4"]

    @contextmanager
    def conversion() -> Iterator[None]:
        seen.append("start" if source.exists() else "too late")
        yield
        seen.append("too early" if source.exists() else "end")

    job = task(tmp_path)
    job.kind, job.conversion = "video", conversion
    assert Loader(None).load(job) == [tmp_path / "media.mp4"]  # type: ignore[arg-type]
    assert seen == ["start", "end", "metadata"]
