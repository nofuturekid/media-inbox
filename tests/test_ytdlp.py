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
