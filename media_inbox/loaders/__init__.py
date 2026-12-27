"""Loaders fetch files into a work folder. They know nothing about queue, users or folders."""

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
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
    # Called with any of: title, media_id, details, progress (0-1), speed, eta, step,
    # step_progress (0-1, None if unknown)
    report: Callable[..., None]
    log: Callable[[str], None]
    allow_private: bool = False
    # Waits for a place among the conversions and keeps it as long as the context is open.
    conversion: Callable[[], AbstractContextManager[None]] = nullcontext

    def converting(self) -> None:
        """Say that the download is complete and the file is being converted."""
        self.report(progress=1, speed=0, eta=None, step="converting", step_progress=None)

    def check_stop(self) -> None:
        """Raise Stopped if the user or a shutdown asked for it."""
        if self.stop.is_set():
            raise Stopped
