import signal
from pathlib import Path
from typing import Any

import pytest

from media_inbox.config import Config
from media_inbox.db import Database
from media_inbox.ytdlp import YtDlp, error_message, newest_version

FILES = [{"yanked": False}]


@pytest.fixture
def ytdlp(db: Database, config: Config, monkeypatch: pytest.MonkeyPatch) -> YtDlp:
    tool = YtDlp(db, config.config_dir)
    tool.bundled = "2026.1.1"
    tool.newest = "2026.2.2"  # type: ignore[attr-defined]

    def check() -> str:
        db.save_setting("ytdlp_latest", tool.newest)  # type: ignore[attr-defined]
        return str(tool.newest)  # type: ignore[attr-defined]

    def install(version: str) -> None:
        (tool.root / version / "yt_dlp").mkdir(parents=True)
        code = f'def main():\n    print(\'{{"title": "{version}"}}\')\n'
        (tool.root / version / "yt_dlp/__init__.py").write_text(code)

    monkeypatch.setattr(tool, "check", check)
    monkeypatch.setattr(tool, "_install", install)
    return tool


def test_newest_version() -> None:
    data: dict[str, Any] = {
        "releases": {
            "2026.1.9": FILES, "2026.1.10": FILES, "2026.3.1": [{"yanked": True}],
            "2026.2.1": [], "2026.1.11.5.dev0": FILES, "odd": FILES,
        }
    }  # fmt: skip
    assert newest_version(data, "stable") == "2026.1.10"
    assert newest_version(data, "nightly") == "2026.1.11.5.dev0"


def test_update_is_used_without_restart_and_can_be_rolled_back(ytdlp: YtDlp) -> None:
    ytdlp.update()
    assert ytdlp.version == "2026.2.2"
    assert ytdlp.read("https://a.example/")["title"] == "2026.2.2"
    ytdlp.roll_back()
    assert ytdlp.version == "2026.1.1"
    # The automatic update does not bring the unwanted version back, but takes the next one.
    ytdlp.db.save_setting("ytdlp_auto_update", "daily")
    ytdlp.update_if_due()
    assert ytdlp.version == "2026.1.1"
    ytdlp.newest = "2026.3.3"  # type: ignore[attr-defined]
    ytdlp.update_if_due()
    assert ytdlp.version == "2026.3.3"


def test_faster_reading_falls_back_to_the_complete_one(
    ytdlp: YtDlp, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    def read(url: str, *extra: str) -> dict[str, Any]:
        asked.append((url, extra))
        if "--fast" in extra and url == "slow":
            raise ValueError("No formats")
        return {}

    monkeypatch.setattr(ytdlp, "_read", read)
    ytdlp.read("quick", "--fast")
    ytdlp.read("slow", "--fast")
    ytdlp.read("other")
    assert asked == [("quick", ("--fast",)), ("slow", ("--fast",)), ("slow", ()), ("other", ())]

    # The complete reading must not turn to the list either.
    asked.clear()
    ytdlp.read("slow", "--fast", single=True)
    assert asked == [("slow", ("--no-playlist", "--fast")), ("slow", ("--no-playlist",))]


EXTRACTORS = """
import re

class Base:
    single = None
    @classmethod
    def ie_key(cls): return cls.__name__
    @classmethod
    def _match_valid_url(cls, url): return re.match(cls.address, url)
    @classmethod
    def suitable(cls, url): return cls._match_valid_url(url) is not None
    @classmethod
    def is_single_video(cls, url): return cls.single

class Clip(Base):
    address, single = r"https://clips.example/\\d+(\\?list=(?P<playlist_id>.+))?$", {clip}
class Channel(Base):
    address, single = "https://clips.example/channel", False
class Old(Base):
    address, is_single_video = "https://old.example/", None
class Generic(Base):
    address, single = "https://", True

def gen_extractor_classes():
    print("noise")
    return [Clip, Channel, Old, Generic]
"""


def write_extractors(tool: YtDlp, clip: bool) -> None:
    folder = tool.root / tool.version / "yt_dlp/extractor"
    folder.mkdir()
    (folder / "__init__.py").write_text(EXTRACTORS.replace("{clip}", str(clip)))


def test_active_version_tells_single_items_from_lists(ytdlp: YtDlp) -> None:
    ytdlp.update()
    write_extractors(ytdlp, clip=True)
    assert ytdlp.is_single("https://clips.example/1") is True
    assert ytdlp.is_single("https://clips.example/channel") is False
    # The item is only one of two things this address names, so it has to be read.
    assert ytdlp.is_single("https://clips.example/1?list=2") is None
    # Reading any page as one item would hide the lists of unknown sites.
    assert ytdlp.is_single("https://elsewhere.example/1") is None
    # Another version may not know the method. That must not stop the next answer.
    assert ytdlp.is_single("https://old.example/1") is None
    assert ytdlp.is_single("https://clips.example/2") is True
    # An update counts at once, also for what was asked before.
    ytdlp.newest = "2026.3.3"  # type: ignore[attr-defined]
    ytdlp.update()
    write_extractors(ytdlp, clip=False)
    assert ytdlp.is_single("https://clips.example/1") is False


def test_judging_survives_broken_versions_and_lost_processes(
    ytdlp: YtDlp, monkeypatch: pytest.MonkeyPatch
) -> None:
    ytdlp.update()  # This version has no extractors at all.
    assert ytdlp.is_single("https://clips.example/1") is None
    ytdlp.newest = "2026.3.3"  # type: ignore[attr-defined]
    ytdlp.update()
    write_extractors(ytdlp, clip=True)
    assert ytdlp.is_single("https://clips.example/1") is True
    first = ytdlp._judge
    assert first is not None
    assert ytdlp.is_single("https://clips.example/2") is True
    assert ytdlp._judge is first  # Starting takes long, so it is not repeated.
    # It ends by itself when nobody asks for a while.
    first.kill()
    first.wait(5)
    assert ytdlp.is_single("https://clips.example/3") is True
    # Someone waits for this answer, so a stuck process must not hold it up.
    assert ytdlp._judge is not None
    ytdlp._judge.send_signal(signal.SIGSTOP)
    monkeypatch.setattr("media_inbox.ytdlp._JUDGE_SECONDS", 0.2)
    assert ytdlp.is_single("https://clips.example/4") is None
    monkeypatch.undo()
    assert ytdlp.is_single("https://clips.example/4") is True


def test_bundled_version_still_offers_what_judging_needs(db: Database, config: Config) -> None:
    from yt_dlp.extractor import gen_extractor_classes

    def suits(extractor: Any, url: str) -> bool:
        return bool(extractor.suitable(url))

    extractors = list(gen_extractor_classes())
    known = (each for each in extractors if each.is_single_video(first_test(each)))
    url = first_test(next(known))
    first = next(each for each in extractors if suits(each, url))
    assert YtDlp(db, config.config_dir).is_single(url) is first.is_single_video(url) is True


def first_test(extractor: Any) -> str:
    return next((str(test["url"]) for test in extractor.get_testcases()), "")


def test_only_a_part_of_a_list_is_read(ytdlp: YtDlp, monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def read(_: str, *extra: str) -> dict[str, Any]:
        asked.append(extra)
        if "--fast" in extra:
            raise ValueError("No formats")
        return {}

    monkeypatch.setattr(ytdlp, "_read", read)
    ytdlp.read("list", "--fast", items="101:200")
    # The second attempt must not read an endless list either.
    limit = ("--playlist-items", "101:200")
    assert asked == [(*limit, "--fast"), limit]


def test_failed_update_keeps_the_old_version(ytdlp: YtDlp, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: str) -> None:
        raise ValueError("The new version does not start")

    monkeypatch.setattr(ytdlp, "_install", fail)
    with pytest.raises(ValueError):
        ytdlp.update()
    assert ytdlp.version == "2026.1.1"
    assert "does not start" in ytdlp.status()["error"]


def test_running_downloads_keep_their_version(ytdlp: YtDlp) -> None:
    ytdlp.update()
    used = ytdlp.acquire()
    for version in ("2026.3.3", "2026.4.4"):
        ytdlp.newest = version  # type: ignore[attr-defined]
        ytdlp.update()
    assert (ytdlp.root / used).is_dir()
    ytdlp.release(used)
    ytdlp.newest = "2026.5.5"  # type: ignore[attr-defined]
    ytdlp.update()
    assert sorted(path.name for path in ytdlp.root.iterdir()) == ["2026.4.4", "2026.5.5"]


def test_newer_image_replaces_older_update(db: Database, config: Config) -> None:
    (config.config_dir / "yt-dlp/2000.1.1").mkdir(parents=True)
    db.save_setting("ytdlp_active", "2000.1.1")
    tool = YtDlp(db, config.config_dir)
    assert tool.version == tool.bundled


def test_error_message(tmp_path: Path) -> None:
    output = "WARNING: x\nERROR: [a] Gone; please report this issue on ...\nmore"
    assert error_message(output) == "[a] Gone"


@pytest.mark.parametrize(
    "line",
    [
        "[generic] Got HTTP Error 403 caused by Cloudflare anti-bot challenge; "
        'try again with  --extractor-args "generic:impersonate"',
        "[youtube] x: Sign in to confirm you’re not a bot. Use --cookies-from-browser",
    ],
)
def test_blocked_as_a_bot(line: str) -> None:
    message = error_message(f"ERROR: {line}\n")
    assert message.startswith("The site blocks automatic access.") and "--" not in message
