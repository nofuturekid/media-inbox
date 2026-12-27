import pytest

from media_inbox.db import Database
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
