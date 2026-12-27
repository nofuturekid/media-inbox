"""Loaders fetch files into a work folder. They know nothing about queue, users or folders."""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..sites import Item


class Stopped(Exception):
    """The download was asked to stop; partial files are kept."""


@dataclass
class Task:
    """Everything a loader needs."""

    url: str
    kind: str
    options: dict[str, Any]
    work: Path
    item: Item | None
    stop: threading.Event
    # Called with any of: title, media_id, progress (0-1), speed, eta, bytes
    report: Callable[..., None]
    log: Callable[[str], None]
    allow_private: bool = False

    def check_stop(self) -> None:
        """Raise Stopped if the user or a shutdown asked for it."""
        if self.stop.is_set():
            raise Stopped
