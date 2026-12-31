"""Runs the real server with the real yt-dlp against a local web server."""

import base64
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from .conftest import wait_for

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
# One white pixel.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


class Media(ThreadingHTTPServer):
    daemon_threads = True
    video = b""
    slow = False
    gone = False
    ranges: list[int]
    files: dict[str, bytes]


class Handler(BaseHTTPRequestHandler):
    server: Media

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if self.server.gone:
            self.send_error(403)
            return
        image = self.path.endswith(".png")
        body = PNG if image else self.server.files.get(self.path, self.server.video)
        found = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        start = int(found[1]) if found else 0
        self.send_response(206 if found else 200)
        kinds = {".mp3": "audio/mpeg", ".ogv": "video/ogg", ".mpd": "application/dash+xml"}
        kind = kinds.get(Path(self.path).suffix, "video/mp4")
        self.send_header("Content-Type", "image/png" if image else kind)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body) - start))
        if found:
            self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        self.end_headers()
        if self.command == "HEAD":
            return
        if start:
            self.server.ranges.append(start)
        try:
            for position in range(start, len(body), 8192):
                self.wfile.write(body[position : position + 8192])
                if self.server.slow:
                    time.sleep(0.03)
        except OSError:
            pass

    def log_message(self, *_: Any) -> None:
        pass


@pytest.fixture
def media(tmp_path: Path) -> Iterator[Media]:
    path = tmp_path / "source.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=8",
         "-f", "lavfi", "-i", "sine=d=8", "-shortest", "-b:v", "1500k", str(path)],
        check=True,
    )  # fmt: skip
    server = Media(("127.0.0.1", 0), Handler)
    server.video, server.ranges, server.files = path.read_bytes(), [], {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


class App:
    """The server as its own process."""

    def __init__(self, root: Path):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.root = root
        (root / "config").mkdir()
        (root / "config/config.toml").write_text(
            f'download_dir = "{root / "downloads"}"\nport = {self.port}\n'
            "allow_private_urls = true\n"
        )
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "media_inbox", "--config-dir", str(self.root / "config")]
        )
        wait_for(self.healthy, 20)

    def healthy(self) -> bool:
        try:
            return bool(self.call("GET", "/health"))
        except OSError:
            return False

    def stop(self, number: int) -> None:
        assert self.process is not None
        self.process.send_signal(number)
        self.process.wait(20)

    def call(self, method: str, path: str, body: Any = None) -> Any:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )  # fmt: skip
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)

    def job(self, view: str = "queue") -> Any:
        jobs = self.call("GET", f"/api/jobs?view={view}")
        return jobs[0] if jobs else None


@pytest.fixture
def app(tmp_path: Path) -> Iterator[App]:
    server = App(tmp_path)
    server.start()
    server.call("PATCH", "/api/settings", {"ytdlp_auto_update": "off"})
    yield server
    if server.process and server.process.poll() is None:
        server.stop(signal.SIGTERM)


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGKILL])
def test_download_continues_after_restart(app: App, media: Media, number: int) -> None:
    media.slow = True
    url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
    app.call("POST", "/api/jobs", {"url": url, "kind": "video"})
    wait_for(lambda: app.job()["progress"] > 0.2, 40)
    app.stop(number)
    media.slow = False
    app.start()
    job = wait_for(lambda: app.job("history"), 40)
    assert job["status"] == "done", job
    assert media.ranges and media.ranges[0] > 0
    target = app.root / "downloads" / job["files"][0]
    subprocess.run(["ffprobe", "-v", "error", str(target)], check=True)
    assert target.stat().st_size > len(media.video) * 0.9
    assert os.listdir(app.root / "downloads/.media-inbox") == []


def test_audio(app: App, media: Media) -> None:
    url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
    app.call("POST", "/api/jobs", {"url": url, "kind": "audio"})
    job = wait_for(lambda: app.job("history"), 40)
    assert job["files"] == ["music/clip.mp3"], job


@pytest.mark.parametrize("bitrate", ["best", "192"])
def test_converting_is_announced(app: App, media: Media, bitrate: str) -> None:
    """A long conversion must not look like a download that got stuck."""
    seen = []
    with urllib.request.urlopen(f"http://127.0.0.1:{app.port}/api/events", timeout=40) as stream:
        assert b"ready" in stream.readline() + stream.readline()
        url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
        options = {"format": "mp3", "bitrate": bitrate}
        app.call("POST", "/api/jobs", {"url": url, "kind": "audio", "options": options})
        while not seen or seen[-1][0] != "done":
            line = stream.readline()
            assert line
            if line.startswith(b"data:") and (job := json.loads(line[5:]).get("job")):
                seen.append((job["status"], job["step"], job["progress"]))
    steps = [step for status, step, _ in seen if status == "running"]
    assert ("running", "converting", 1) in seen
    # Nothing claims to be loading before the first bytes arrive.
    assert steps.index("preparing") < steps.index("") < steps.index("converting")
    assert seen[-1] == ("done", "", 1)


def mp3_bitrates(data: bytes) -> list[int]:
    """Read the bitrate of every single frame, the way a simple player does."""
    tables = {
        3: (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),  # MPEG 1
        2: (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),  # MPEG 2
    }
    rates = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000)}
    position = 0
    if data[:3] == b"ID3":
        size = data[6:10]
        position = 10 + (size[0] << 21 | size[1] << 14 | size[2] << 7 | size[3])
    result = []
    while position + 4 <= len(data) and data[position : position + 3] != b"TAG":
        head = data[position : position + 4]
        assert head[0] == 0xFF and head[1] & 0xE6 == 0xE2, "not at the start of a frame"
        version, padding = head[1] >> 3 & 3, head[2] >> 1 & 1
        bitrate = tables[version][(head[2] >> 4) - 1]
        rate = rates[version][head[2] >> 2 & 3]
        result.append(bitrate)
        position += (144 if version == 3 else 72) * bitrate * 1000 // rate + padding
    assert len(result) > 100
    return result


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.mark.parametrize(
    ("source", "bitrate"),
    [
        (("-q:a", "4"), "320"),  # A source with variable bitrate, which yt-dlp would only copy.
        (("-b:a", "128k"), "192"),
        (("-q:a", "4", "-ar", "22050"), "320"),  # Too low for 320 kbit/s in MP3.
        (None, "256"),  # The sound of a video.
    ],
)
def test_fixed_bitrate_is_really_constant(
    app: App, media: Media, tmp_path: Path, source: tuple[str, ...] | None, bitrate: str
) -> None:
    path = "clip.mp4"
    if source:
        # Tone and silence in turn, so that a variable bitrate does vary.
        sound = "aevalsrc='if(lt(mod(t,2),1),random(0)*0.5,0)':d=8:s=44100"
        original = tmp_path / "song.mp3"
        tags = ("-metadata", "title=Song", "-metadata", "artist=Ann Example")
        ffmpeg("-f", "lavfi", "-i", sound, *source, *tags, str(original))
        media.files["/song.mp3"], path = original.read_bytes(), "song.mp3"
        if "-q:a" in source:
            assert len(set(mp3_bitrates(original.read_bytes()))) > 1
    options = {"format": "mp3", "bitrate": bitrate}
    preset = {"name": "Car", "kind": "audio", "options": options}
    number = app.call("POST", "/api/presets", preset)["id"]
    folder = app.call("POST", "/api/folders", {"name": "Car", "kind": "audio"})["id"]
    url = f"http://127.0.0.1:{media.server_port}/{path}"
    body = {"url": url, "kind": "audio", "preset": number, "folder": folder}
    app.call("POST", "/api/jobs", body)
    job = wait_for(lambda: app.job("history"), 40)
    assert job["status"] == "done", job
    assert job["files"] == [f"music/Car/{path[:4]}.mp3"]
    data = (app.root / "downloads" / job["files"][0]).read_bytes()
    assert set(mp3_bitrates(data)) == {int(bitrate)}
    # The length a player calculates from size and bitrate is right.
    assert abs(len(data) * 8 / (int(bitrate) * 1000) - 8) < 0.3
    if source:
        assert b"Ann Example" in data[:2000] or "Ann Example".encode("utf-16-le") in data[:2000]


def test_tags_keep_the_letters_that_file_names_lose(app: App, media: Media) -> None:
    url = f"http://127.0.0.1:{media.server_port}/Niccol%C3%B2.mp4"
    options = {"format": "mp3", "bitrate": "192"}
    app.call("POST", "/api/jobs", {"url": url, "kind": "audio", "options": options})
    job = wait_for(lambda: app.job("history"), 40)
    assert job["files"] == ["music/Niccolo.mp3"], job
    path = app.root / "downloads" / job["files"][0]
    command = ["ffprobe", "-v", "error", "-show_entries", "format_tags=title", "-of", "json"]
    done = subprocess.run([*command, str(path)], capture_output=True, check=True)
    assert json.loads(done.stdout)["format"]["tags"]["title"] == "Niccolò"


@pytest.mark.parametrize("audio_format", ["m4a", "opus"])
def test_fixed_bitrate_of_other_formats(app: App, media: Media, audio_format: str) -> None:
    url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
    options = {"format": audio_format, "bitrate": "128"}
    app.call("POST", "/api/jobs", {"url": url, "kind": "audio", "options": options})
    job = wait_for(lambda: app.job("history"), 40)
    assert job["files"] == [f"music/clip.{audio_format}"], job
    assert (app.root / "downloads" / job["files"][0]).stat().st_size > 20_000


@pytest.mark.parametrize("audio_format", ["mp3", "m4a", "opus"])
def test_best_quality_of_every_format(app: App, media: Media, audio_format: str) -> None:
    url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
    options = {"format": audio_format, "bitrate": "best"}
    app.call("POST", "/api/jobs", {"url": url, "kind": "audio", "options": options})
    job = wait_for(lambda: app.job("history"), 40)
    assert job["files"] == [f"music/clip.{audio_format}"], job
    target = str(app.root / "downloads" / job["files"][0])
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]
    codec = subprocess.run([*command, target], check=True, capture_output=True, text=True).stdout
    assert codec.strip() == {"m4a": "aac"}.get(audio_format, audio_format)


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGKILL])
def test_conversion_continues_after_restart(
    app: App, media: Media, tmp_path: Path, number: int
) -> None:
    """Hours of music take minutes to convert; a restart must not load them again."""
    original = tmp_path / "long.mp3"
    ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=1500", "-b:a", "64k", str(original))
    media.files["/long.mp3"] = original.read_bytes()
    url = f"http://127.0.0.1:{media.server_port}/long.mp3"
    options = {"format": "mp3", "bitrate": "192"}
    app.call("POST", "/api/jobs", {"url": url, "kind": "audio", "options": options})
    seen = wait_for(lambda: (job := app.job()) and job["step_progress"] and job, 40)
    assert seen["step"] == "converting" and 0 < seen["step_progress"] < 1
    app.stop(number)
    # The source is gone, so the download cannot start over.
    media.files["/long.mp3"] = b""
    app.start()
    job = wait_for(lambda: app.job("history"), 60)
    assert job["status"] == "done", job
    assert set(mp3_bitrates((app.root / "downloads" / job["files"][0]).read_bytes())) == {192}


def streams(path: Path) -> tuple[list[str], dict[str, str]]:
    """Return the codecs and the tags of a file."""
    command = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name:format_tags"]
    done = subprocess.run([*command, "-of", "json", str(path)], check=True, capture_output=True)
    data = json.loads(done.stdout)
    return [stream["codec_name"] for stream in data["streams"]], data["format"]["tags"]


def test_video_that_does_not_fit_into_mp4(app: App, media: Media, tmp_path: Path) -> None:
    """It ends as an MP4 file that plays, and a restart does not load it again."""
    original = tmp_path / "old.ogv"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:d=20", "-f", "lavfi", "-i", "sine=d=20",
           "-c:v", "libtheora", "-c:a", "libvorbis", str(original))  # fmt: skip
    media.files["/old.ogv"] = original.read_bytes()
    url = f"http://127.0.0.1:{media.server_port}/old.ogv"
    app.call("POST", "/api/jobs", {"url": url, "kind": "video", "options": {"container": "mp4"}})
    seen = wait_for(lambda: (job := app.job()) and job["step_progress"] and job, 40)
    assert seen["step"] == "converting" and 0 < seen["step_progress"] < 1
    app.stop(signal.SIGTERM)
    media.files["/old.ogv"] = original.read_bytes()[:5000]
    app.start()
    job = wait_for(lambda: app.job("history"), 60)
    assert job["status"] == "done", job
    [name] = job["files"]
    assert name.endswith(".mp4")
    found, tags = streams(app.root / "downloads" / name)
    assert found == ["h264", "vorbis"]
    assert tags["title"] == "old"
    assert os.listdir(app.root / "downloads/.media-inbox") == []


def test_a_link_that_expires_during_the_conversion(app: App, media: Media, tmp_path: Path) -> None:
    """The video is complete by then, so only its details may be missing in the file."""
    original = tmp_path / "old.ogv"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:d=20", "-c:v", "libtheora", str(original))
    media.files["/old.ogv"] = original.read_bytes()
    url = f"http://127.0.0.1:{media.server_port}/old.ogv"
    app.call("POST", "/api/jobs", {"url": url, "kind": "video", "options": {"container": "mp4"}})
    wait_for(lambda: (job := app.job()) and job["step_progress"], 40)
    media.gone = True
    job = wait_for(lambda: app.job("history"), 60)
    assert job["status"] == "done", job
    [name] = job["files"]
    assert name.endswith(".mp4")
    assert streams(app.root / "downloads" / name)[0] == ["h264"]
    assert os.listdir(app.root / "downloads/.media-inbox") == []


def test_separate_tracks_that_do_not_fit_into_mp4(app: App, media: Media, tmp_path: Path) -> None:
    """yt-dlp must be able to put them together before anything can be converted."""
    tracks = {"video": ("testsrc2=s=320x240:d=2", "vp8", "libvpx"),
              "audio": ("sine=d=2", "opus", "libopus")}  # fmt: skip
    sets = ""
    for kind, (source, codec, encoder) in tracks.items():
        path = tmp_path / f"{kind}.webm"
        ffmpeg("-f", "lavfi", "-i", source, "-c", encoder, str(path))
        media.files[f"/{path.name}"] = path.read_bytes()
        sets += (
            f'<AdaptationSet mimeType="{kind}/webm"><Representation id="{kind}" codecs="{codec}"'
            f' bandwidth="1000"><BaseURL>{path.name}</BaseURL></Representation></AdaptationSet>'
        )
    media.files["/clip.mpd"] = (
        '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static"'
        f' mediaPresentationDuration="PT2S"><Period>{sets}</Period></MPD>'
    ).encode()
    url = f"http://127.0.0.1:{media.server_port}/clip.mpd"
    app.call("POST", "/api/jobs", {"url": url, "kind": "video", "options": {"container": "mp4"}})
    job = wait_for(lambda: app.job("history"), 40)
    assert job["status"] == "done", job
    assert streams(app.root / "downloads" / job["files"][0])[0] == ["h264", "opus"]


def test_images_from_a_package(app: App, media: Media) -> None:
    site = app.root / "config/packages/demo/sites/photos"
    site.mkdir(parents=True)
    (site.parent.parent / "package.toml").write_text('id = "demo"\napi = 1\n')
    (site / "site.toml").write_text('name = "Photos"\nurls = ["127.0.0.1"]\nkinds = ["images"]\n')
    (site / "module.py").write_text(
        "from media_inbox.sites import Item\n"
        "def inspect(context, url):\n"
        "    return Item(title='Album', images=[f'{url}/{n}.png' for n in range(3)])\n"
    )
    app.call("POST", "/api/packages/reload")
    url = f"http://127.0.0.1:{media.server_port}/album"
    app.call("POST", "/api/jobs", {"url": url, "kind": "images", "options": {"format": "jpg"}})
    job = wait_for(lambda: app.job("history"), 20)
    assert job["files"] == [
        "pictures/Album/001.jpg",
        "pictures/Album/002.jpg",
        "pictures/Album/003.jpg",
    ], job


def test_direct_media_address(app: App, media: Media) -> None:
    site = app.root / "config/packages/demo/sites/clips"
    site.mkdir(parents=True)
    (site.parent.parent / "package.toml").write_text('id = "demo"\napi = 1\n')
    (site / "site.toml").write_text('name = "Clips"\nurls = ["127.0.0.1"]\nkinds = ["video"]\n')
    base = f"http://127.0.0.1:{media.server_port}"
    (site / "module.py").write_text(
        "from media_inbox.sites import Item\n"
        "def inspect(context, url):\n"
        f"    return Item(title='Real title', id='7', performers=['Ann Example'],\n"
        f"        media_url='{base}/clip.mp4')\n"
    )
    app.call("POST", "/api/packages/reload")
    body = {"name": "Films", "kind": "video", "nfo": True, "detailed_names": True}
    folder = app.call("POST", "/api/folders", body)["id"]
    app.call("POST", "/api/jobs", {"url": f"{base}/watch/7", "kind": "video", "folder": folder})
    job = wait_for(lambda: app.job("history"), 20)
    # The file is 360 lines high, although the preset allows 1080.
    name = "videos/Films/Ann_Example_-_Real_title_[360p]"
    assert job["files"] == [f"{name}.mp4", f"{name}.nfo"], job
    films = app.root / "downloads/videos/Films"
    assert sorted(f"videos/Films/{path.name}" for path in films.iterdir()) == job["files"]


def test_events(app: App, media: Media) -> None:
    with urllib.request.urlopen(f"http://127.0.0.1:{app.port}/api/events", timeout=20) as stream:
        assert b"ready" in stream.readline() + stream.readline()
        url = f"http://127.0.0.1:{media.server_port}/clip.mp4"
        app.call("POST", "/api/jobs", {"url": url, "kind": "video"})
        while b'"job"' not in (line := stream.readline()):
            assert line
