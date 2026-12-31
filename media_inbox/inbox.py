"""Personal inbox: links that wait for a decision."""

import json
import threading
import time
from collections.abc import Sequence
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
        """Return the links of a user, newest first.

        ``ready`` ones can be decided on together: they are no list and nothing is unclear.
        """
        rows = self.db.all("SELECT * FROM inbox WHERE user_id = ? ORDER BY id DESC", user_id)
        return [
            {
                "id": row["id"], "url": row["url"], "title": row["title"],
                "site_name": self.registry.name(row["site_id"], row["url"]),
                "kinds": json.loads(row["kinds"]), "tags": json.loads(row["tags"]),
                "overview": bool(row["overview"]), "read": bool(row["read"]),
                "ready": not row["overview"] and not row["error"]
                and bool(row["read"] or self.registry.is_single(row["url"])),
                "error": row["error"],
                "thumbnail": row["thumbnail"], "created_at": row["created_at"],
            }
            for row in rows
        ]  # fmt: skip

    def add(self, user_id: int, url: str, title: str = "") -> int:
        """Keep a link. Adding it again moves it to the top."""
        return self.add_all(user_id, [url], title)[0]

    # "list" is a method of this class, so the type needs another way to say it.
    def add_all(self, user_id: int, urls: Sequence[str], title: str = "") -> Sequence[int]:
        """Keep several links and return their ids in the same order."""
        ids = []
        with self.db.transaction():
            for url in urls:
                site = self.registry.find(url)
                self.db.run("DELETE FROM inbox WHERE user_id = ? AND url = ?", user_id, url)
                ids.append(
                    self.db.insert(
                        "INSERT INTO inbox (user_id, url, title, site_id, kinds, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        user_id, url, title.strip()[:500], site.id, json.dumps(site.kinds),
                        time.time(),
                    )
                )  # fmt: skip
        for inbox_id in ids:
            self._pool.submit(self._read, inbox_id)
        self._changed(user_id)
        return ids

    def remove(self, user_id: int, inbox_id: int) -> None:
        """Remove a link."""
        self.db.run("DELETE FROM inbox WHERE id = ? AND user_id = ?", inbox_id, user_id)
        self._changed(user_id)

    def _read(self, inbox_id: int) -> None:
        row = self.db.one("SELECT * FROM inbox WHERE id = ?", inbox_id)
        if row is None or self._closed.is_set():
            return
        title, kinds, overview, error = row["title"], row["kinds"], False, ""
        thumbnail, tags = "", "[]"
        try:
            item = self.registry.find(row["url"]).inspect(self.context, row["url"])
            title, kinds = item.title or title, json.dumps(item.kinds)
            overview, tags = bool(item.entries), json.dumps(item.tags)
            thumbnail = item.thumbnail or (item.entries[0].thumbnail if item.entries else "")
        except Exception as problem:  # pylint: disable=broad-exception-caught
            # Site modules may fail in any way. The link stays usable without a title.
            error = str(problem)[:500]
        if self._closed.is_set():
            return
        self.db.run(
            "UPDATE inbox SET title = ?, kinds = ?, overview = ?, error = ?, thumbnail = ?, "
            "tags = ?, read = 1 WHERE id = ?",
            title, kinds, overview, error, thumbnail, tags, inbox_id,
        )  # fmt: skip
        self._changed(row["user_id"])

    def _changed(self, user_id: int) -> None:
        self.events.publish({"type": "inbox", "user_id": user_id, "private": True})
