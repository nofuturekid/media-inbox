"""Live events for the web interface."""

import asyncio
import threading
from collections.abc import Callable
from typing import Any

Event = dict[str, Any]


class EventHub:
    """Hands events from worker threads to connected browsers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: dict[asyncio.Queue[Event], asyncio.AbstractEventLoop] = {}

    def subscribe(self) -> tuple[asyncio.Queue[Event], Callable[[], None]]:
        """Register the calling event loop. Returns its queue and an unsubscribe function."""
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=500)
        with self._lock:
            self._clients[queue] = asyncio.get_running_loop()

        def unsubscribe() -> None:
            with self._lock:
                self._clients.pop(queue, None)

        return queue, unsubscribe

    def publish(self, event: Event) -> None:
        """Send an event to every client. Safe to call from any thread."""

        def put(queue: asyncio.Queue[Event]) -> None:
            if queue.full():
                # Too many changes to follow one by one: tell the client to load the list again.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "queue"})
            queue.put_nowait(event)

        with self._lock:
            for queue, loop in self._clients.items():
                if not loop.is_closed():
                    loop.call_soon_threadsafe(put, queue)
