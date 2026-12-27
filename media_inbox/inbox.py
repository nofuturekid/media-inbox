"""Personal inbox: links that wait for a decision."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .db import Database
from .events import EventHub
from .sites import Context, SiteRegistry


class Inbox:
    """Keeps links and reads their titles in the background."""

    def __init__(self, db: Database, registry: SiteRegistry, context: Context, events: EventHub):
        self.db = db
        self.registry = registry
        self.context = context
        self.events = events
        self._pool = ThreadPoolExecutor(2, "inbox")
        self._closed = threading.Event()

    def start(self) -> None:
        """Continue with links that were not read before a restart."""
        for row in self.db.all("SELECT id FROM inbox WHERE NOT read"):
            self._pool.submit(self._read, row["id"])

    def close(self) -> None:
        """Stop reading. Unread links are read after the next start."""
        self._closed.set()
        self._pool.shutdown(wait=True, cancel_futures=True)

    def list(self, user_id: int) -> list[dict[str, Any]]:
        """Return the links of a user, newest first."""
        rows = self.db.all("SELECT * FROM inbox WHERE user_id = ? ORDER BY id DESC", user_id)
        return [
            {
                "id": row["id"], "url": row["url"], "title": row["title"],
                "site": row["site_id"], "kinds": json.loads(row["kinds"]),
                "overview": bool(row["overview"]), "read": bool(row["read"]),
                "error": row["error"],
                "thumbnail": row["thumbnail"], "created_at": row["created_at"],
            }
            for row in rows
        ]  # fmt: skip

    def add(self, user_id: int, url: str, title: str = "") -> int:
        """Keep a link. Adding it again moves it to the top."""
        site = self.registry.find(url)
        with self.db.transaction():
            self.db.run("DELETE FROM inbox WHERE user_id = ? AND url = ?", user_id, url)
            inbox_id = self.db.insert(
                "INSERT INTO inbox (user_id, url, title, site_id, kinds, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                user_id, url, title.strip()[:500], site.id, json.dumps(site.kinds), time.time(),
            )  # fmt: skip
        self._pool.submit(self._read, inbox_id)
        self._changed(user_id)
        return inbox_id

    def remove(self, user_id: int, inbox_id: int) -> None:
        """Remove a link."""
        self.db.run("DELETE FROM inbox WHERE id = ? AND user_id = ?", inbox_id, user_id)
        self._changed(user_id)

    def _read(self, inbox_id: int) -> None:
        row = self.db.one("SELECT * FROM inbox WHERE id = ?", inbox_id)
        if row is None or self._closed.is_set():
            return
        title, kinds, overview, error = row["title"], row["kinds"], False, ""
        thumbnail = ""
        try:
            item = self.registry.find(row["url"]).inspect(self.context, row["url"])
            title, kinds = item.title or title, json.dumps(item.kinds)
            overview = bool(item.entries)
            thumbnail = item.thumbnail or (item.entries[0].thumbnail if item.entries else "")
        except Exception as problem:  # pylint: disable=broad-exception-caught
            # Site modules may fail in any way. The link stays usable without a title.
            error = str(problem)[:500]
        if self._closed.is_set():
            return
        self.db.run(
            "UPDATE inbox SET title = ?, kinds = ?, overview = ?, error = ?, thumbnail = ?, "
            "read = 1 WHERE id = ?",
            title, kinds, overview, error, thumbnail, inbox_id,
        )  # fmt: skip
        self._changed(row["user_id"])

    def _changed(self, user_id: int) -> None:
        self.events.publish({"type": "inbox", "user_id": user_id, "private": True})
