"""Users, passwords, connected devices and phone pairing.

A user is one account no matter how they sign in. Every browser, extension or script is a
device with its own key; only a hash of the key is stored.
"""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Literal

from . import usernames
from .db import Database

PAIRING_SECONDS = 300
FRESH_SECONDS = 600
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
# Hashing needs 32 MB each time; the limit keeps many sign-in attempts from filling the memory.
_HASHING = threading.BoundedSemaphore(2)


@dataclass(frozen=True)
class User:
    """A person using the app."""

    id: int
    # For signing in; nobody else needs to know it.
    username: str
    # Chosen freely; empty means the username.
    display_name: str
    # What everybody sees.
    name: str
    is_admin: bool
    disabled: bool
    has_password: bool
    language: str
    theme: str
    folder: str


@dataclass(frozen=True)
class Device:
    """A signed-in browser, a device key or an API token."""

    id: int
    user_id: int
    name: str
    kind: str
    scope: str
    locked: bool
    fresh_until: float
    created_at: float
    last_used_at: float | None
    phone: bool

    @property
    def fresh(self) -> bool:
        """Whether the password was entered on this device just now."""
        return self.fresh_until > time.time()


def _digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random salt."""
    if len(password) < 8:
        raise ValueError("The password needs at least 8 characters.")
    salt = secrets.token_bytes(16)
    with _HASHING:
        digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return base64.b64encode(salt + digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    """Check a password. Unknown users take as long as known ones."""
    raw = base64.b64decode(stored) if stored else bytes(80)
    with _HASHING:
        digest = hashlib.scrypt(password.encode(), salt=raw[:16], **_SCRYPT)
    return hmac.compare_digest(digest, raw[16:]) and stored is not None


def _display_name(name: str) -> str:
    name = " ".join(name.split())
    if len(name) > 60:
        raise ValueError("The display name is too long.")
    return name


def _user(row: sqlite3.Row) -> User:
    return User(
        row["id"], row["username"], row["display_name"], row["display_name"] or row["username"],
        bool(row["is_admin"]), bool(row["disabled"]),
        row["password_hash"] is not None, row["language"], row["theme"], row["folder"],
    )  # fmt: skip


def _device(row: sqlite3.Row) -> Device:
    return Device(
        row["id"], row["user_id"], row["name"], row["kind"], row["scope"], bool(row["locked"]),
        row["fresh_until"], row["created_at"], row["last_used_at"], bool(row["phone"]),
    )  # fmt: skip


class Users:
    """Account and device management."""

    def __init__(self, db: Database):
        self.db = db
        with db.transaction():
            if not db.one("SELECT 1 FROM users"):
                self.create("admin", is_admin=True)

    def main(self) -> User:
        """Return the account that is used while sign-in is turned off."""
        row = self.db.one("SELECT * FROM users WHERE is_admin AND NOT disabled ORDER BY id LIMIT 1")
        assert row is not None  # update() never removes the last administrator
        return _user(row)

    def get(self, user_id: int) -> User:
        """Return a user or raise LookupError."""
        row = self.db.one("SELECT * FROM users WHERE id = ?", user_id)
        if row is None:
            raise LookupError("User not found.")
        return _user(row)

    def all(self) -> list[User]:
        """Return all users."""
        return [_user(row) for row in self.db.all("SELECT * FROM users ORDER BY id")]

    def create(
        self, username: str, password: str | None = None, is_admin: bool = False,
        display_name: str = "",
    ) -> User:  # fmt: skip
        """Create a user."""
        with self.db.transaction():
            user_id = self.db.insert(
                "INSERT INTO users (username, display_name, is_admin, password_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                self._free_username(username), _display_name(display_name), is_admin,
                hash_password(password) if password else None, time.time(),
            )  # fmt: skip
        return self.get(user_id)

    def _free_username(self, username: str, user_id: int | None = None) -> str:
        """Check a username that a user wants to have."""
        username = usernames.check(username)
        for user in self.all():
            if user.id != user_id and usernames.same(user.username) == usernames.same(username):
                raise ValueError("This username is already taken.")
        return username

    def update(self, user_id: int, **changes: object) -> User:
        """Change fields of a user, keeping at least one active administrator."""
        allowed = {
            "username", "display_name", "is_admin", "disabled", "language", "theme", "folder",
        }  # fmt: skip
        assert set(changes) <= allowed
        with self.db.transaction():
            self.get(user_id)
            if "username" in changes:
                changes["username"] = self._free_username(str(changes["username"]), user_id)
            if "display_name" in changes:
                changes["display_name"] = _display_name(str(changes["display_name"]))
            for key, value in changes.items():
                self.db.run(f"UPDATE users SET {key} = ? WHERE id = ?", value, user_id)
            if not self.db.one("SELECT 1 FROM users WHERE is_admin AND NOT disabled"):
                raise ValueError("At least one administrator is required.")
        return self.get(user_id)

    def set_password(self, user_id: int, password: str) -> None:
        """Set a new password."""
        self.get(user_id)
        self.db.run(
            "UPDATE users SET password_hash = ? WHERE id = ?", hash_password(password), user_id
        )

    def by_username(self, username: str) -> User | None:
        """Return the user with this username, in upper or lower case."""
        wanted = usernames.same(username.strip())
        return next((user for user in self.all() if usernames.same(user.username) == wanted), None)

    def check_password(self, username: str, password: str) -> User | None:
        """Return the user if username and password match."""
        user = self.by_username(username)
        row = self.db.one("SELECT password_hash FROM users WHERE id = ?", user.id if user else 0)
        valid = verify_password(password, row["password_hash"] if row else None)
        return user if valid and user and not user.disabled else None

    # Identities at an external provider, recognized by issuer and subject only

    def by_identity(self, issuer: str, subject: str) -> User | None:
        """Return the user an identity is linked to."""
        row = self.db.one(
            "SELECT user_id FROM identities WHERE issuer = ? AND subject = ?", issuer, subject
        )
        return self.get(row["user_id"]) if row else None

    def link(self, user_id: int, issuer: str, subject: str) -> None:
        """Link an identity to a user. It can belong to one user only."""
        with self.db.transaction():
            owner = self.by_identity(issuer, subject)
            if owner is not None and owner.id != user_id:
                raise ValueError("This external account belongs to another user.")
            if owner is None:
                self.db.run("INSERT INTO identities VALUES (?, ?, ?)", issuer, subject, user_id)

    def unlink(self, user_id: int) -> None:
        """Remove all links of a user who can still sign in with a password."""
        if not self.get(user_id).has_password:
            raise ValueError("Please set a password first, or you could not sign in any more.")
        self.db.run("DELETE FROM identities WHERE user_id = ?", user_id)

    def is_linked(self, user_id: int, issuer: str) -> bool:
        """Whether a user can sign in at this provider."""
        row = self.db.one(
            "SELECT 1 FROM identities WHERE user_id = ? AND issuer = ?", user_id, issuer
        )
        return row is not None

    def follow_provider(self, user_id: int, is_admin: bool) -> Literal["same", "changed", "last"]:
        """Give or take administrator rights as the provider says.

        The last active administrator keeps them, or nobody could manage the app any more.
        """
        with self.db.transaction():
            if self.get(user_id).is_admin == is_admin:
                return "same"
            if not is_admin and not self.db.one(
                "SELECT 1 FROM users WHERE is_admin AND NOT disabled AND id != ?", user_id
            ):
                return "last"
            self.db.run("UPDATE users SET is_admin = ? WHERE id = ?", is_admin, user_id)
            return "changed"

    def create_linked(self, username: str, name: str, issuer: str, subject: str) -> User:
        """Create a user without a password for an identity.

        The names only describe the new user; they never lead to an existing one.
        """
        with self.db.transaction():
            taken = [user.username for user in self.all()]
            user = self.create(usernames.derive([username, name], taken), display_name=name[:60])
            self.link(user.id, issuer, subject)
        return user

    # Devices

    def add_device(
        self, user_id: int, name: str, kind: str = "browser", scope: str = "full",
        fresh: bool = False,
    ) -> tuple[Device, str]:  # fmt: skip
        """Register a device and return it with its key. The key is shown only once."""
        key = "mi_" + secrets.token_urlsafe(32)
        now = time.time()
        device_id = self.db.insert(
            "INSERT INTO devices (user_id, name, kind, scope, key_hash, fresh_until, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            user_id, name.strip()[:60] or "Device", kind, scope, _digest(key),
            now + FRESH_SECONDS if fresh else 0, now,
        )  # fmt: skip
        return self.device(device_id), key

    def device(self, device_id: int) -> Device:
        """Return a device or raise LookupError."""
        row = self.db.one("SELECT * FROM devices WHERE id = ?", device_id)
        if row is None:
            raise LookupError("Device not found.")
        return _device(row)

    def devices(self, user_id: int | None = None) -> list[Device]:
        """Return the devices of one user, or of everyone."""
        where, args = ("WHERE user_id = ?", [user_id]) if user_id else ("", [])
        return [
            _device(row) for row in self.db.all(f"SELECT * FROM devices {where} ORDER BY id", *args)
        ]

    def authenticate(self, key: str) -> tuple[User, Device] | None:
        """Return user and device for a key. Locked devices and disabled users fail."""
        row = self.db.one("SELECT * FROM devices WHERE key_hash = ?", _digest(key))
        if row is None or row["locked"]:
            return None
        user = self.get(row["user_id"])
        if user.disabled:
            return None
        now = time.time()
        if now - (row["last_used_at"] or 0) > 60:
            self.db.run("UPDATE devices SET last_used_at = ? WHERE id = ?", now, row["id"])
        return user, _device(row)

    def update_device(self, device_id: int, **changes: object) -> Device:
        """Rename, lock or limit a device."""
        assert set(changes) <= {"name", "locked", "scope", "fresh_until", "phone"}
        for key, value in changes.items():
            self.db.run(f"UPDATE devices SET {key} = ? WHERE id = ?", value, device_id)
        return self.device(device_id)

    def remove_device(self, device_id: int) -> None:
        """Sign a device out for good."""
        self.db.run("DELETE FROM devices WHERE id = ?", device_id)

    # Pairing: a signed-in browser shows a code, the new device redeems it once.

    def start_pairing(self, user_id: int) -> tuple[int, str, float]:
        """Return id, code and expiry of a new pairing for the user's own account."""
        code, expires = secrets.token_urlsafe(24), time.time() + PAIRING_SECONDS
        self.db.run("DELETE FROM pairings WHERE expires_at < ?", time.time() - 3600)
        pairing_id = self.db.insert(
            "INSERT INTO pairings (code_hash, user_id, expires_at) VALUES (?, ?, ?)",
            _digest(code), user_id, expires,
        )  # fmt: skip
        return pairing_id, code, expires

    def redeem_pairing(
        self, code: str, name: str, kind: str, scope: str = "full"
    ) -> tuple[Device, str]:
        """Exchange a code for a device key."""
        with self.db.transaction():
            row = self.db.one(
                "SELECT * FROM pairings WHERE code_hash = ? AND NOT used AND expires_at > ?",
                _digest(code), time.time(),
            )  # fmt: skip
            if row is None or self.get(row["user_id"]).disabled:
                raise ValueError("This code is no longer valid.")
            device, key = self.add_device(row["user_id"], name, kind, scope)
            self.db.run(
                "UPDATE pairings SET used = 1, device_id = ? WHERE id = ?", device.id, row["id"]
            )
        return device, key

    def paired_device(self, pairing_id: int, user_id: int) -> Device | None:
        """Return the device that used a pairing, if any."""
        row = self.db.one(
            "SELECT device_id FROM pairings WHERE id = ? AND user_id = ?", pairing_id, user_id
        )
        if row is None:
            raise LookupError("Pairing not found.")
        return self.device(row["device_id"]) if row["device_id"] else None
