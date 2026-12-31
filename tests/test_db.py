"""The step from version 2 to 3: what has to stay, and what starts new."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import MIGRATIONS, Database
from media_inbox.users import Users, _digest, hash_password

from .test_app import PASSWORD, bearer

# "tube" and "channel" stand for sites that were part of version 2; their ids have no package.
TUBE = "https://www.tube.example/watch?v="
SHORT = "https://tu.example/"
RELEASED = 12  # Steps of version 2.3.2.


def job(number: int, url: str, site: str, status: str, **values: Any) -> dict[str, Any]:
    finished = 5.0 if status in ("done", "failed", "canceled") else None
    return {
        "id": number, "work_id": f"w{number}", "user_id": 1, "url": url, "site_id": site,
        "kind": "video", "folder": "Filme/Rock", "title": f"Title {number}", "status": status,
        "position": number, "created_at": 1.0, "finished_at": finished, "category_id": 1, **values,
    }  # fmt: skip


JOBS = [
    job(1, f"{TUBE}one", "tube", "done", media_id="one", group_id=1, size=4, options='{"a": 1}',
        moves='[["media.mp4", "Filme/Rock/One.mp4"]]', details='{"thumbnail": "https://i.example"}'),
    job(2, "https://clips.example/2", "demo/clips", "done", media_id="2", user_id=2),
    job(3, f"{TUBE}broken", "tube", "failed", error="Access denied", log="lines"),
    job(4, f"{TUBE}not", "tube", "canceled"),
    job(5, f"{SHORT}paused", "tube", "paused", media_id="paused", kind="audio", user_id=2,
        folder="sam/music/Mine/Car", subfolder="Car", category_id=2),
    job(6, f"{TUBE}waiting", "tube", "queued"),
    job(7, "https://www.blog.example/7", "generic", "running", media_id="www.blog.example:7"),
    job(8, f"{TUBE}finishing", "tube", "finishing", media_id="finishing",
        moves='[["media.mp4", "Filme/Rock/Finishing.mp4"]]'),
]  # fmt: skip
MEMORY = [
    ("tube", "one", "video", f"{TUBE}one"),
    ("tube", "two", "audio", f"{SHORT}two"),
    ("tube", "three", "audio", f"{SHORT}three"),
    # Without an id of the site, the address itself was kept.
    ("tube", f"{TUBE}four", "video", f"{TUBE}four"),
    ("generic", "www.blog.example:7", "audio", "https://www.blog.example/7"),
    ("demo/clips", "2", "video", "https://clips.example/2"),
]
STATS = [
    ("2026-01-01", 1, "tube", "audio", 1, 0, 5, 1.0),
    ("2026-01-01", 1, "channel", "video", 3, 1, 50, 9.0),
    ("2026-01-01", 1, "generic", "audio", 2, 0, 7, 1.0),
    ("2026-01-01", 2, "demo/clips", "video", 1, 0, 2, 1.0),
]
INBOX = [
    (1, "https://channel.example/later", "channel", '["video"]', 1, ""),
    (1, f"{TUBE}list", "tube", '["video", "audio"]', 1, ""),
    (2, "https://blog.example/gone", "generic", '["video", "audio"]', 1, "Gone"),
    (2, "https://clips.example/later", "demo/clips", '["video"]', 0, ""),
]


def insert(connection: sqlite3.Connection, table: str, **values: Any) -> None:
    marks = ", ".join("?" * len(values))
    connection.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", tuple(values.values())
    )


def fill(connection: sqlite3.Connection) -> None:
    """Everything a used installation of version 2 has."""
    for user_id, name, admin in ((1, "admin", 1), (2, "sam", 0)):
        insert(
            connection, "users", id=user_id, username=name, display_name=name.title(),
            is_admin=admin, password_hash=hash_password(PASSWORD), theme="dark", folder=name,
            created_at=1.0,
        )  # fmt: skip
    insert(connection, "identities", issuer="https://id.example", subject="s-2", user_id=2)
    insert(
        connection, "devices", id=1, user_id=2, name="Extension", kind="key", scope="add",
        key_hash=_digest("mi_extension"), created_at=1.0,
    )  # fmt: skip
    insert(connection, "packages", id="extra", url="https://git.example/extra", active="abc")
    settings = {
        "login": "password", "parallel": 4, "history_days": 0, "ytdlp_auto_update": "off",
        "folder_video": "Filme", "presets_created": True,
    }  # fmt: skip
    for key, value in settings.items():
        insert(connection, "settings", key=key, value=json.dumps(value))
    for owner, name in ((None, "Rock"), (2, "Mine")):
        insert(
            connection, "categories", user_id=owner, name=name, folder=name, sites='["tube"]',
            tags='["nature"]',
        )  # fmt: skip
    for owner, name in ((None, "Video 1080p"), (2, "Car")):
        insert(
            connection, "presets", user_id=owner, name=name, kind="audio", options="{}",
            subfolder="Car", quick=1,
        )  # fmt: skip
    insert(connection, "default_presets", user_id=2, kind="audio", preset_id=2)
    insert(connection, "site_settings", site_id="tube", folder="tv", enabled=0, nfo=1)
    insert(
        connection, "choices", user_id=2, site_key="tube", kind="audio", category_id=2, always=1,
        changed_at=1.0,
    )  # fmt: skip
    insert(connection, "groups", id=1, user_id=1, title="A list", url=f"{TUBE}l", created_at=1.0)
    for row in JOBS:
        insert(connection, "jobs", **row)
    connection.executemany("INSERT INTO memory VALUES (?, ?, ?, ?, 1, 5.0)", MEMORY)
    connection.executemany("INSERT INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?)", STATS)
    connection.executemany(
        "INSERT INTO inbox (user_id, url, title, site_id, kinds, read, error, created_at) "
        "VALUES (?, ?, 'Shared', ?, ?, ?, ?, 2.0)",
        INBOX,
    )


@pytest.fixture
def old(config: Config) -> Path:
    """A database as version 2.3.2 leaves it."""
    path = config.config_dir / "media-inbox.db"
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    for step in MIGRATIONS[:RELEASED]:
        if isinstance(step, str):
            connection.executescript(step)
        else:
            step(connection)
    connection.execute("PRAGMA foreign_keys = ON")
    fill(connection)
    connection.execute(f"PRAGMA user_version = {RELEASED}")
    connection.commit()
    connection.close()
    return path


def rows(db: Database, sql: str) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in db.all(sql)]


def test_what_people_have_stays(old: Path) -> None:
    before = sqlite3.connect(old)
    same = {
        "users": "id, username, display_name, is_admin, disabled, password_hash, language, theme",
        "identities": "*", "devices": "*", "packages": "*", "groups": "*",
        "jobs": "id, work_id, user_id, url, kind, options, folder, title, status, position, "
        "progress, moves, size, error, log, created_at, finished_at, group_id, again, details",
        "inbox": "id, user_id, url, title, overview, read, error, thumbnail, created_at",
    }  # fmt: skip
    expected = {
        table: before.execute(f"SELECT {columns} FROM {table}").fetchall()
        for table, columns in same.items()
    }
    before.close()
    db = Database(old)
    for table, columns in same.items():
        assert expected[table] and rows(db, f"SELECT {columns} FROM {table}") == expected[table]
    assert (db.setting("parallel"), db.setting("history_days")) == (4, 0)
    assert rows(db, "PRAGMA foreign_key_check") == []
    assert rows(db, "PRAGMA integrity_check") == [("ok",)]
    db.close()


def test_folders_and_presets_start_new(old: Path) -> None:
    db = Database(old)
    assert rows(db, "SELECT name, path, kind, fixed, user_id FROM folders") == [
        ("Videos", "videos", "video", 1, None), ("Music", "music", "audio", 1, None),
        ("Pictures", "pictures", "images", 1, None),
    ]  # fmt: skip
    assert rows(db, "SELECT count(*), max(name), max(user_id) FROM presets") == [(7, "", None)]
    assert rows(db, "SELECT * FROM choices") == []
    tables = {name for (name,) in rows(db, "SELECT name FROM sqlite_master")}
    assert not tables & {"categories", "default_presets", "site_settings"}
    assert (
        rows(db, "SELECT key FROM settings WHERE key LIKE 'folder_%' OR key LIKE 'preset%'") == []
    )
    db.close()


def test_a_failing_update_changes_nothing(old: Path) -> None:
    """The old version has to work again with the database if the new one cannot be used."""
    connection = sqlite3.connect(old)
    connection.execute("CREATE TABLE folders (x)")
    connection.commit()
    before = list(connection.iterdump())
    connection.close()
    with pytest.raises(sqlite3.OperationalError):
        Database(old)
    connection = sqlite3.connect(old)
    assert list(connection.iterdump()) == before
    assert connection.execute("PRAGMA user_version").fetchone()[0] == RELEASED
    connection.close()


def test_links_of_included_sites_stay_known(old: Path) -> None:
    db = Database(old)
    memory = rows(db, "SELECT media_id, kind, url FROM memory WHERE site_id = 'generic'")
    known = {(key, kind): url for key, kind, url in memory}
    # The usual address of a video is on another host than the short one that was shared.
    for host in ("tu.example", "tube.example"):
        assert known[f"{host}:two", "audio"] == f"{SHORT}two"
        assert known[f"{host}:one", "video"] == f"{TUBE}one"
    assert known[f"{TUBE}four", "video"] == f"{TUBE}four"
    assert known["blog.example:7", "audio"]
    assert rows(db, "SELECT media_id FROM memory WHERE site_id != 'generic'") == [("2",)]
    assert rows(db, "SELECT DISTINCT site_id FROM jobs ORDER BY 1") == [
        ("demo/clips",),
        ("generic",),
    ]
    assert rows(db, "SELECT id, media_id FROM jobs WHERE media_id != '' ORDER BY id") == [
        (1, "tube.example:one"), (2, "2"), (5, "tu.example:paused"), (7, "blog.example:7"),
        (8, "tube.example:finishing"),
    ]  # fmt: skip
    # Unread and read ones alike offer what every link offers.
    assert rows(db, "SELECT site_id, kinds FROM inbox ORDER BY id") == [
        ("generic", '["video", "audio"]'), ("generic", '["video", "audio"]'),
        ("generic", '["video", "audio"]'), ("demo/clips", '["video"]'),
    ]  # fmt: skip
    db.close()


def test_statistics_keep_every_site_apart(old: Path) -> None:
    connection = sqlite3.connect(old)
    # The usual host already has a line of its own: both are added up.
    host = "tube.example"
    connection.execute(f"INSERT INTO stats VALUES ('2026-01-01', 1, '{host}', 'audio', 1, 1, 5, 2)")
    connection.commit()
    connection.close()
    db = Database(old)
    assert rows(db, "SELECT site_id, downloads, failed, bytes, seconds FROM stats ORDER BY 1") == [
        # Nothing tells its host any more.
        ("channel", 3, 1, 50, 9.0),
        ("demo/clips", 1, 0, 2, 1.0), ("generic", 2, 0, 7, 1.0), (host, 2, 1, 10, 3.0),
    ]  # fmt: skip
    db.close()


def test_the_app_works_with_the_old_data(old: Path, config: Config) -> None:
    root = config.download_dir
    (root / "Filme/Rock").mkdir(parents=True)
    (root / "Filme/Rock/One.mp4").write_text("data")
    (config.work_dir / "w8").mkdir(parents=True)
    (config.work_dir / "w8/media.mp4").write_text("new")
    # Nothing is loaded in this test.
    connection = sqlite3.connect(old)
    connection.execute("UPDATE jobs SET status = 'paused' WHERE status IN ('queued', 'running')")
    connection.commit()
    connection.close()
    with TestClient(create_app(config)) as client:
        link = {"url": f"{TUBE}one"}
        headers = bearer("mi_extension")
        assert client.post("/api/match", json=link, headers=headers).status_code == 200
        login = {"username": "admin", "password": PASSWORD}
        assert client.post("/api/login", json=login).status_code == 200
        waiting = {job["id"]: job for job in client.get("/api/jobs").json()}
        # What was decided before the update goes where it was meant to go.
        assert waiting[5]["folder"] == "sam/music/Mine/Car" and waiting[5]["folder_id"] is None
        history = {job["id"]: job for job in client.get("/api/jobs?view=history").json()}
        assert history[8]["files"] == ["Filme/Rock/Finishing.mp4"]
        assert (root / "Filme/Rock/Finishing.mp4").read_text() == "new"
        assert history[1]["site_name"] == "tube.example"
        assert client.post("/api/jobs", json={**link, "kind": "video"}).status_code == 409
        # Files of old downloads only move when somebody asks for it.
        assert (root / "Filme/Rock/One.mp4").is_file()
        assert client.patch("/api/jobs/folder", json={"jobs": [1], "folder": 1}).status_code == 200
        assert (root / "videos/One.mp4").read_text() == "data"
        assert not (root / "Filme/Rock/One.mp4").exists()


def test_new_database_is_the_same_as_an_updated_one(old: Path, tmp_path: Path) -> None:
    def shape(path: Path) -> tuple[Any, ...]:
        db = Database(path)
        Users(db)
        result = (
            rows(db, "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name"),
            rows(db, "SELECT * FROM folders"), rows(db, "SELECT * FROM presets"),
        )  # fmt: skip
        db.close()
        return result

    assert shape(old) == shape(tmp_path / "new.db")
