"""SQLite storage with ordered schema migrations."""

import json
import os
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import net, usernames


def _separate_usernames(connection: sqlite3.Connection) -> None:
    """Split the name of a user into one for signing in and one that is shown."""
    connection.execute("ALTER TABLE users RENAME COLUMN name TO username")
    connection.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
    rows = connection.execute("SELECT id, username FROM users ORDER BY id").fetchall()
    names = {row["id"]: row["username"] for row in rows}
    for user_id, name in list(names.items()):
        others = [other for key, other in names.items() if key != user_id]
        names[user_id] = usernames.derive([name], others)
        if names[user_id] != name:
            connection.execute(
                "UPDATE users SET username = ?, display_name = ? WHERE id = ?",
                (names[user_id], name, user_id),
            )


_FOLDERS = """
    -- Main folders decide owner, type and switches. The ones inside take them over.
    -- A main folder without a user is shared.
    CREATE TABLE folders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        path TEXT NOT NULL,
        kind TEXT CHECK (kind IN ('video', 'audio', 'images')),
        tags TEXT NOT NULL DEFAULT '[]',
        nfo INTEGER NOT NULL DEFAULT 0,
        detailed_names INTEGER NOT NULL DEFAULT 0,
        fixed INTEGER NOT NULL DEFAULT 0,
        CHECK ((parent_id IS NULL) = (kind IS NOT NULL)),
        CHECK (
            parent_id IS NULL
            OR (user_id IS NULL AND NOT nfo AND NOT detailed_names AND NOT fixed)
        )
    );
    CREATE INDEX folders_parent ON folders(parent_id);
    INSERT INTO folders (name, path, kind, fixed) VALUES
        ('Videos', 'videos', 'video', 1), ('Music', 'music', 'audio', 1),
        ('Pictures', 'pictures', 'images', 1);
    DROP TABLE choices;
    DROP TABLE default_presets;
    DROP TABLE site_settings;
    ALTER TABLE jobs DROP COLUMN category_id;
    ALTER TABLE jobs DROP COLUMN subfolder;
    DROP TABLE categories;
    ALTER TABLE users DROP COLUMN folder;
    ALTER TABLE jobs ADD COLUMN folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL;
    ALTER TABLE jobs ADD COLUMN nfo INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE jobs ADD COLUMN detailed_names INTEGER NOT NULL DEFAULT 0;
    DROP TABLE presets;
    -- Without a name, a preset is called after its options.
    CREATE TABLE presets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL CHECK (kind IN ('video', 'audio', 'images')),
        options TEXT NOT NULL
    );
    INSERT INTO presets (kind, options) VALUES
        ('video', '{"height": "1080", "container": "mp4"}'),
        ('video', '{"height": "720", "container": "mp4"}'),
        ('video', '{"height": "best", "container": "mkv"}'),
        ('audio', '{"format": "mp3", "bitrate": "192"}'),
        ('audio', '{"format": "mp3", "bitrate": "128"}'),
        ('audio', '{"format": "best"}'),
        ('images', '{"format": "original"}');
    -- What a user took last for a host and type, and whether to stop asking. The empty host
    -- stands for the last preset of this type anywhere.
    CREATE TABLE choices (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        host TEXT NOT NULL,
        kind TEXT NOT NULL,
        preset_id INTEGER REFERENCES presets(id) ON DELETE SET NULL,
        folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
        always INTEGER NOT NULL DEFAULT 0,
        changed_at REAL NOT NULL,
        PRIMARY KEY (user_id, host, kind)
    );
    ALTER TABLE inbox ADD COLUMN tags TEXT NOT NULL DEFAULT '[]';
    DELETE FROM settings WHERE key IN
        ('folder_video', 'folder_audio', 'folder_images', 'presets_created')
"""


def _start_with_folders(connection: sqlite3.Connection) -> None:
    """Replace categories, site folders and presets of version 2 by the first folders."""
    _forget_included_sites(connection)
    # Not executescript: it would end the transaction.
    for statement in _FOLDERS.split(";"):
        connection.execute(statement)


def _forget_included_sites(connection: sqlite3.Connection) -> None:
    """Treat links of the sites that were part of the app like all other links.

    Their ids have no package in front. What was loaded stays known, now by host and id.
    """
    included = "site_id != 'generic' AND site_id NOT LIKE '%/%'"
    hosts: dict[str, Counter[str]] = {}
    for row in connection.execute(
        f"SELECT site_id, url FROM memory WHERE {included} "
        f"UNION ALL SELECT site_id, url FROM jobs WHERE {included}"
    ):
        if host := net.host(row["url"]):
            hosts.setdefault(row["site_id"], Counter())[host] += 1
    for table in ("memory", "jobs"):
        connection.execute(
            f"UPDATE OR REPLACE {table} SET media_id = substr(media_id, 5) "
            "WHERE site_id = 'generic' AND media_id LIKE 'www.%:%'"
        )
    for row in connection.execute(f"SELECT * FROM memory WHERE {included}").fetchall():
        keys = [row["media_id"]]
        if row["media_id"] != row["url"]:
            # One item has several addresses, often on another host than the link that was shared.
            usual = [host for host, _ in hosts.get(row["site_id"], Counter()).most_common(3)]
            own = net.host(row["url"])
            keys = [f"{host}:{row['media_id']}" for host in {own, *usual} if host] or keys
        connection.executemany(
            "INSERT OR IGNORE INTO memory VALUES ('generic', ?, ?, ?, ?, ?)",
            [(key, row["kind"], row["url"], row["user_id"], row["created_at"]) for key in keys],
        )
    connection.execute(f"DELETE FROM memory WHERE {included}")
    for row in connection.execute(
        f"SELECT id, url, media_id FROM jobs WHERE {included} AND media_id NOT IN ('', url)"
    ).fetchall():
        if host := net.host(row["url"]):
            connection.execute(
                "UPDATE jobs SET media_id = ? WHERE id = ?",
                (f"{host}:{row['media_id']}", row["id"]),
            )
    connection.execute(f"UPDATE jobs SET site_id = 'generic' WHERE {included}")
    for site_id, found in hosts.items():
        # The statistics keep one line for each of them, now under its usual host.
        connection.execute(
            "INSERT INTO stats SELECT day, user_id, ?, kind, downloads, failed, bytes, seconds "
            "FROM stats WHERE site_id = ? ON CONFLICT DO UPDATE SET "
            "downloads = downloads + excluded.downloads, failed = failed + excluded.failed, "
            "bytes = bytes + excluded.bytes, seconds = seconds + excluded.seconds",
            (found.most_common(1)[0][0], site_id),
        )
        connection.execute("DELETE FROM stats WHERE site_id = ?", (site_id,))
    # Some of them offered video only; every other link offers its sound as well.
    connection.execute(
        """UPDATE inbox SET kinds = '["video", "audio"]' """
        f"""WHERE kinds = '["video"]' AND {included}"""
    )
    connection.execute(f"UPDATE inbox SET site_id = 'generic' WHERE {included}")


# Append new steps; never edit a step that has been released.
MIGRATIONS: list[str | Callable[[sqlite3.Connection], None]] = [
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        is_admin INTEGER NOT NULL DEFAULT 0,
        disabled INTEGER NOT NULL DEFAULT 0,
        password_hash TEXT,
        language TEXT NOT NULL DEFAULT 'auto',
        theme TEXT NOT NULL DEFAULT 'auto',
        folder TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL
    );

    -- External sign-ins are linked to a user by issuer and subject, never by name or e-mail.
    CREATE TABLE identities (
        issuer TEXT NOT NULL,
        subject TEXT NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        PRIMARY KEY (issuer, subject)
    );

    CREATE TABLE devices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('browser', 'key', 'token')),
        scope TEXT NOT NULL CHECK (scope IN ('full', 'add')),
        key_hash TEXT NOT NULL UNIQUE,
        locked INTEGER NOT NULL DEFAULT 0,
        fresh_until REAL NOT NULL DEFAULT 0,
        created_at REAL NOT NULL,
        last_used_at REAL
    );

    CREATE TABLE pairings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code_hash TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires_at REAL NOT NULL,
        device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL,
        used INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        work_id TEXT NOT NULL UNIQUE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        url TEXT NOT NULL,
        site_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('video', 'audio', 'images')),
        options TEXT NOT NULL DEFAULT '{}',
        folder TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL,
        position REAL NOT NULL,
        progress REAL NOT NULL DEFAULT 0,
        media_id TEXT NOT NULL DEFAULT '',
        -- Planned moves from the work folder to the target, so a crash can be completed.
        moves TEXT NOT NULL DEFAULT '[]',
        size INTEGER NOT NULL DEFAULT 0,
        seconds REAL NOT NULL DEFAULT 0,
        error TEXT NOT NULL DEFAULT '',
        log TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        finished_at REAL
    );
    CREATE INDEX jobs_status ON jobs(status, position);

    -- Remembers what was downloaded, independent of the visible history.
    CREATE TABLE memory (
        site_id TEXT NOT NULL,
        media_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        url TEXT NOT NULL,
        user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
        created_at REAL NOT NULL,
        PRIMARY KEY (site_id, media_id, kind)
    );
    CREATE INDEX memory_url ON memory(url, kind);

    -- Installed site packages. Local folders have an empty url.
    CREATE TABLE packages (
        id TEXT PRIMARY KEY,
        url TEXT NOT NULL DEFAULT '',
        ref TEXT NOT NULL DEFAULT '',
        token TEXT NOT NULL DEFAULT '',
        active TEXT NOT NULL DEFAULT '',
        previous TEXT NOT NULL DEFAULT '',
        latest TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE stats (
        day TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        site_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        downloads INTEGER NOT NULL DEFAULT 0,
        failed INTEGER NOT NULL DEFAULT 0,
        bytes INTEGER NOT NULL DEFAULT 0,
        seconds REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (day, user_id, site_id, kind)
    );
    """,
    """
    -- Downloads that were added together, for example from a playlist.
    CREATE TABLE groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        url TEXT NOT NULL,
        created_at REAL NOT NULL
    );
    ALTER TABLE jobs ADD COLUMN group_id INTEGER REFERENCES groups(id) ON DELETE SET NULL;
    CREATE INDEX jobs_group ON jobs(group_id);
    """,
    """
    -- Presets and categories without a user belong to everyone.
    CREATE TABLE presets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        options TEXT NOT NULL
    );
    CREATE TABLE default_presets (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        preset_id INTEGER NOT NULL REFERENCES presets(id) ON DELETE CASCADE,
        PRIMARY KEY (user_id, kind)
    );
    CREATE TABLE categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        folder TEXT NOT NULL,
        sites TEXT NOT NULL,
        tags TEXT NOT NULL
    );
    CREATE TABLE site_settings (
        site_id TEXT PRIMARY KEY,
        folder TEXT,
        enabled INTEGER NOT NULL
    );
    -- What a user chose last for a site, and whether to stop asking.
    CREATE TABLE choices (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        site_key TEXT NOT NULL,
        kind TEXT NOT NULL,
        category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
        always INTEGER NOT NULL,
        changed_at REAL NOT NULL,
        PRIMARY KEY (user_id, site_key)
    );
    CREATE TABLE inbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        url TEXT NOT NULL,
        title TEXT NOT NULL,
        site_id TEXT NOT NULL,
        kinds TEXT NOT NULL,
        overview INTEGER NOT NULL DEFAULT 0,
        read INTEGER NOT NULL DEFAULT 0,
        error TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL
    );
    ALTER TABLE jobs ADD COLUMN category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL;
    ALTER TABLE jobs ADD COLUMN subfolder TEXT NOT NULL DEFAULT '';
    """,
    """
    -- Set when the user wants a download although it exists already.
    ALTER TABLE jobs ADD COLUMN again INTEGER NOT NULL DEFAULT 0;
    CREATE INDEX jobs_url ON jobs(url);
    """,
    """
    ALTER TABLE jobs ADD COLUMN details TEXT NOT NULL DEFAULT '{}';
    -- Whether to write .nfo files; empty means what the package says.
    ALTER TABLE site_settings ADD COLUMN nfo INTEGER;
    """,
    """
    -- The wanted file name of a video, without a number for a name that was taken.
    ALTER TABLE jobs ADD COLUMN file_name TEXT NOT NULL DEFAULT '';
    -- Performers and resolution in file names; empty means what the package says.
    ALTER TABLE site_settings ADD COLUMN detailed_names INTEGER;
    """,
    """
    ALTER TABLE inbox ADD COLUMN thumbnail TEXT NOT NULL DEFAULT '';
    """,
    _separate_usernames,
    """
    -- Why the last look for updates failed; empty after a successful one.
    ALTER TABLE packages ADD COLUMN check_error TEXT NOT NULL DEFAULT '';
    """,
    """
    -- Added to the target folder of downloads with this preset.
    ALTER TABLE presets ADD COLUMN subfolder TEXT NOT NULL DEFAULT '';
    """,
    """
    -- The preset has a button of its own when a link is asked about.
    ALTER TABLE presets ADD COLUMN quick INTEGER NOT NULL DEFAULT 0;
    """,
    """
    -- Whether the device is a phone or tablet; it is recognized whenever the app starts on it.
    ALTER TABLE devices ADD COLUMN phone INTEGER NOT NULL DEFAULT 0;
    """,
    _start_with_folders,
]

DEFAULT_SETTINGS: dict[str, Any] = {
    "login": "off",
    "parallel": 3,
    # A conversion keeps one core busy; the other half is for everything else.
    "conversions": max(1, (os.cpu_count() or 1) // 2),
    "history_days": 0,
    "visibility": "all",
    "ytdlp_auto_update": "weekly",
    "ytdlp_channel": "stable",
}


class Database:
    """One shared connection guarded by a lock; the load of this app is tiny."""

    def __init__(self, path: Path):
        self.lock = threading.RLock()
        if not path.exists():
            # The file holds password hashes and package tokens.
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self._connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._depth = 0
        self._migrate()

    def _migrate(self) -> None:
        version = self._connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("The database was written by a newer version of Media Inbox.")
        for number, step in enumerate(MIGRATIONS[version:], version + 1):
            if isinstance(step, str):
                self._connection.executescript(
                    f"BEGIN; {step}; PRAGMA user_version = {number}; COMMIT;"
                )
                continue
            with self.transaction():
                step(self._connection)
                self._connection.execute(f"PRAGMA user_version = {number}")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run statements atomically. Nested use joins the outer transaction."""
        with self.lock:
            if self._depth == 0:
                self._connection.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self._connection.execute("ROLLBACK")
                raise
            self._depth -= 1
            if self._depth == 0:
                self._connection.execute("COMMIT")

    def run(self, sql: str, *args: Any) -> sqlite3.Cursor:
        """Execute one statement."""
        with self.lock:
            return self._connection.execute(sql, args)

    def insert(self, sql: str, *args: Any) -> int:
        """Execute an INSERT and return the new row id."""
        return int(self.run(sql, *args).lastrowid or 0)

    def all(self, sql: str, *args: Any) -> list[sqlite3.Row]:
        """Return all rows."""
        with self.lock:
            return self._connection.execute(sql, args).fetchall()

    def one(self, sql: str, *args: Any) -> sqlite3.Row | None:
        """Return the first row or None."""
        with self.lock:
            row: sqlite3.Row | None = self._connection.execute(sql, args).fetchone()
            return row

    def setting(self, key: str) -> Any:
        """Return a stored setting or its default."""
        row = self.one("SELECT value FROM settings WHERE key = ?", key)
        return json.loads(row["value"]) if row else DEFAULT_SETTINGS.get(key)

    def save_setting(self, key: str, value: Any) -> None:
        """Store a setting."""
        self.run(
            "INSERT INTO settings VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            key,
            json.dumps(value),
        )

    def close(self) -> None:
        """Close the connection."""
        with self.lock:
            self._connection.close()
