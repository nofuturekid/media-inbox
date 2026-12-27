"""Shared fixtures."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from media_inbox import net
from media_inbox.config import Config
from media_inbox.db import Database


@pytest.fixture
def config(tmp_path: Path) -> Config:
    (tmp_path / "config").mkdir()
    (tmp_path / "downloads").mkdir()
    return Config(tmp_path / "config", tmp_path / "downloads")


@pytest.fixture
def db(config: Config) -> Any:
    database = Database(config.config_dir / "media-inbox.db")
    database.save_setting("ytdlp_auto_update", "off")
    yield database
    database.close()


@pytest.fixture(autouse=True)
def no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve every example host to a public address without asking a DNS server."""
    real = net.socket.getaddrinfo

    def resolve(host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        if host.endswith(".example"):
            return [(2, 1, 6, "", ("93.184.215.14", port))]
        return real(host, port, *args, **kwargs)

    monkeypatch.setattr(net.socket, "getaddrinfo", resolve)


def wait_for(check: Callable[[], Any], seconds: float = 10) -> Any:
    """Wait until a check returns something truthy."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.02)
    raise AssertionError("Timed out")
