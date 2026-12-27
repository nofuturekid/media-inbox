import sqlite3
from pathlib import Path

import pytest

from media_inbox.db import MIGRATIONS, Database
from media_inbox.users import Users


def test_first_start_creates_an_administrator(db: Database) -> None:
    users = Users(db)
    assert users.main().is_admin
    Users(db)
    assert len(users.all()) == 1


def test_passwords(db: Database) -> None:
    users = Users(db)
    sam = users.create("Sam", "correct horse")
    assert users.check_password("sam", "correct horse") == sam
    assert users.check_password("sam", "wrong") is None
    assert users.check_password("nobody", "wrong") is None
    assert users.check_password("admin", "") is None
    with pytest.raises(ValueError):
        users.create("SAM", "another password")
    with pytest.raises(ValueError):
        users.create("Kim", "short")


def test_last_administrator_stays(db: Database) -> None:
    users = Users(db)
    main = users.main().id
    for change in ({"is_admin": False}, {"disabled": True}):
        with pytest.raises(ValueError):
            users.update(main, **change)
    assert users.main().id == main


def test_devices(db: Database) -> None:
    users = Users(db)
    sam = users.create("Sam", "correct horse")
    device, key = users.add_device(sam.id, "Phone")
    assert users.authenticate(key) is not None
    assert key not in str([tuple(row) for row in db.all("SELECT * FROM devices")])
    users.update_device(device.id, locked=True)
    assert users.authenticate(key) is None
    users.update_device(device.id, locked=False)
    users.update(sam.id, disabled=True)
    assert users.authenticate(key) is None
    users.update(sam.id, disabled=False)
    users.remove_device(device.id)
    assert users.authenticate(key) is None


def test_pairing_works_once_and_expires(db: Database) -> None:
    users = Users(db)
    main = users.main().id
    pairing, code, _ = users.start_pairing(main)
    assert users.paired_device(pairing, main) is None
    device, key = users.redeem_pairing(code, "Phone", "browser")
    assert users.authenticate(key) is not None
    assert users.paired_device(pairing, main) == users.device(device.id)
    with pytest.raises(ValueError):
        users.redeem_pairing(code, "Phone", "browser")
    _, late, _ = users.start_pairing(main)
    db.run("UPDATE pairings SET expires_at = 1 WHERE NOT used")
    with pytest.raises(ValueError):
        users.redeem_pairing(late, "Phone", "browser")


@pytest.mark.parametrize("bad", ["", "  ", "two words", "tab\tname", "zero\u200bwidth", "a" * 255])
def test_usernames(db: Database, bad: str) -> None:
    users = Users(db)
    with pytest.raises(ValueError):
        users.create(bad)
    sam = users.create(" sam@mail.example ", "correct horse", display_name="  Sam   Example ")
    assert (sam.username, sam.name) == ("sam@mail.example", "Sam Example")
    assert users.check_password("SAM@mail.example", "correct horse") == sam
    assert users.check_password("Sam Example", "correct horse") is None
    users.create("jörg", display_name="Sam Example")  # Display names may repeat.
    with pytest.raises(ValueError):
        users.create("JÖRG")
    assert users.update(sam.id, display_name="").name == "sam@mail.example"


def test_changing_the_username_keeps_everything_else(db: Database) -> None:
    users = Users(db)
    sam = users.create("sam", "correct horse")
    users.link(sam.id, "https://auth.example", "s-1")
    _, key = users.add_device(sam.id, "Phone")
    users.update(sam.id, username="Sam")  # Only the case changes.
    changed = users.update(sam.id, username="samuel")
    assert users.authenticate(key) is not None
    assert users.by_identity("https://auth.example", "s-1") == changed
    assert users.check_password("samuel", "correct horse") == changed
    assert users.by_username("sam") is None
    with pytest.raises(ValueError):
        users.update(sam.id, username="ADMIN")


def test_older_databases_get_usernames(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    before = next(i for i, step in enumerate(MIGRATIONS) if not isinstance(step, str))
    for step in MIGRATIONS[:before]:
        assert isinstance(step, str)
        connection.executescript(step)
    names = ["admin", "Sam Example", "sam.example", "sam example 2", " "]
    for name in names:
        connection.execute("INSERT INTO users (name, created_at) VALUES (?, 1)", (name,))
    connection.execute("INSERT INTO identities VALUES ('https://auth.example', 's-1', 2)")
    connection.execute(f"PRAGMA user_version = {before}")
    connection.commit()
    connection.close()

    for _ in range(2):  # Starting again changes nothing.
        db = Database(path)
        found = [(user.username, user.name) for user in Users(db).all()]
        assert found == [
            ("admin", "admin"), ("sam.example2", "Sam Example"), ("sam.example", "sam.example"),
            ("sam.example.2", "sam example 2"), ("user", " "),
        ]  # fmt: skip
        assert Users(db).by_identity("https://auth.example", "s-1") == Users(db).get(2)
        db.close()
