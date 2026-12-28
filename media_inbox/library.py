"""Presets, categories and per-site choices: how something is loaded and where it goes.

A preset defines how (format and quality), a category defines where (subfolder). Both exist
for everyone or for one user. The target of a download is built like this:

    <own folder of the user>/<folder of the site or kind>/<category>/<subfolder>

The subfolder comes from the preset, unless one is entered for the download itself.
"""

import json
import sqlite3
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from . import net
from .db import Database
from .loaders.options import check_options, merge_options
from .sites import KINDS, Site, SiteRegistry
from .users import User

FIRST_PRESETS = [
    ("Video 1080p", "video", {"height": "1080"}),
    ("Audio MP3", "audio", {"format": "mp3"}),
    ("Images", "images", {}),
]


@dataclass(frozen=True)
class Plan:
    """Everything the queue needs to know about how and where to load something."""

    options: dict[str, str]
    folder: str
    category_id: int | None
    subfolder: str


class Library:
    """Stores and applies presets, categories and choices."""

    def __init__(self, db: Database, registry: SiteRegistry):
        self.db = db
        self.registry = registry
        if not db.setting("presets_created"):
            with db.transaction():
                for name, kind, options in FIRST_PRESETS:
                    self._insert_preset(None, name, kind, check_options(kind, options))
                db.save_setting("presets_created", True)

    # Shared rules for presets and categories

    def _visible(self, table: str, user: User) -> list[sqlite3.Row]:
        return self.db.all(
            f"SELECT * FROM {table} WHERE user_id IS NULL OR user_id = ? "
            "ORDER BY user_id IS NOT NULL, name COLLATE NOCASE",
            user.id,
        )

    def _row(self, table: str, row_id: int, user: User, change: bool = False) -> sqlite3.Row:
        row = self.db.one(f"SELECT * FROM {table} WHERE id = ?", row_id)
        if row is None or row["user_id"] not in (None, user.id):
            raise LookupError("This entry does not exist.")
        if change and row["user_id"] is None and not user.is_admin:
            raise PermissionError("Only administrators can change entries for everyone.")
        return row

    @staticmethod
    def _owner(user: User, shared: bool) -> int | None:
        if shared and not user.is_admin:
            raise PermissionError("Only administrators can change entries for everyone.")
        return None if shared else user.id

    def delete(self, table: str, row_id: int, user: User) -> None:
        """Delete a preset or category. Files and queued downloads are not affected."""
        assert table in ("presets", "categories")
        self._row(table, row_id, user, change=True)
        self.db.run(f"DELETE FROM {table} WHERE id = ?", row_id)

    # Presets

    def presets(self, user: User) -> list[dict[str, Any]]:
        """Return the presets a user can choose from, with their defaults marked."""
        defaults = {
            row["id"]
            for kind in KINDS
            if (row := self._default_preset(user, kind, None)) is not None
        }
        return [
            {
                "id": row["id"], "name": row["name"], "kind": row["kind"],
                "options": json.loads(row["options"]), "shared": row["user_id"] is None,
                "default": row["id"] in defaults, "subfolder": row["subfolder"],
                "quick": bool(row["quick"]),
            }
            for row in self._visible("presets", user)
        ]  # fmt: skip

    def save_preset(
        self, user: User, name: str, kind: str, options: dict[str, str], shared: bool,
        subfolder: str = "", quick: bool = False, preset_id: int | None = None,
    ) -> int:  # fmt: skip
        """Create or change a preset and return its id."""
        if kind not in KINDS:
            raise ValueError("Please choose video, audio or images.")
        name, options = _name(name), check_options(kind, options)
        subfolder = net.clean_folder(subfolder)
        owner = self._owner(user, shared)
        if preset_id is None:
            return self._insert_preset(owner, name, kind, options, subfolder, quick)
        row = self._row("presets", preset_id, user, change=True)
        if row["kind"] != kind:
            raise ValueError("The kind of a preset cannot be changed.")
        self.db.run(
            "UPDATE presets SET user_id = ?, name = ?, options = ?, subfolder = ?, quick = ? "
            "WHERE id = ?",
            owner, name, json.dumps(options), subfolder, quick, preset_id,
        )  # fmt: skip
        return preset_id

    def _insert_preset(
        self, owner: int | None, name: str, kind: str, options: dict[str, str],
        subfolder: str = "", quick: bool = False,
    ) -> int:  # fmt: skip
        return self.db.insert(
            "INSERT INTO presets (user_id, name, kind, options, subfolder, quick) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            owner, name, kind, json.dumps(options), subfolder, quick,
        )  # fmt: skip

    def set_default(self, user: User, preset_id: int) -> None:
        """Use a preset whenever the user does not choose one."""
        kind = self._row("presets", preset_id, user)["kind"]
        self.db.run(
            "INSERT INTO default_presets VALUES (?, ?, ?) "
            "ON CONFLICT DO UPDATE SET preset_id = excluded.preset_id",
            user.id, kind, preset_id,
        )  # fmt: skip

    def _default_preset(self, user: User, kind: str, preset_id: int | None) -> sqlite3.Row | None:
        if preset_id is not None:
            row = self._row("presets", preset_id, user)
            if row["kind"] != kind:
                raise ValueError("This preset is made for another kind.")
            return row
        return self.db.one(
            "SELECT p.* FROM presets p LEFT JOIN default_presets d "
            "ON d.preset_id = p.id AND d.user_id = ?1 "
            "WHERE p.kind = ?2 AND (p.user_id IS NULL OR p.user_id = ?1) "
            "ORDER BY d.preset_id IS NULL, p.user_id IS NOT NULL, p.id LIMIT 1",
            user.id, kind,
        )  # fmt: skip

    # Categories

    def categories(self, user: User, site_id: str | None = None) -> list[dict[str, Any]]:
        """Return categories, optionally only those offered for a site."""
        result = []
        for row in self._visible("categories", user):
            sites = json.loads(row["sites"])
            if site_id is None or not sites or site_id in sites:
                result.append(
                    {
                        "id": row["id"], "name": row["name"], "folder": row["folder"],
                        "sites": sites, "tags": json.loads(row["tags"]),
                        "shared": row["user_id"] is None,
                    }
                )  # fmt: skip
        return result

    def save_category(
        self, user: User, name: str, folder: str, sites: list[str], tags: list[str],
        shared: bool, category_id: int | None = None,
    ) -> int:  # fmt: skip
        """Create or change a category. Without sites it is offered everywhere."""
        name = _name(name)
        values = (
            self._owner(user, shared), name, net.clean_folder(folder) or net.folder_name(name),
            json.dumps(sorted(set(sites))),
            json.dumps(sorted({tag.strip().lower() for tag in tags if tag.strip()})),
        )  # fmt: skip
        if category_id is None:
            return self.db.insert(
                "INSERT INTO categories (user_id, name, folder, sites, tags) "
                "VALUES (?, ?, ?, ?, ?)",
                *values,
            )
        self._row("categories", category_id, user, change=True)
        self.db.run(
            "UPDATE categories SET user_id = ?, name = ?, folder = ?, sites = ?, tags = ? "
            "WHERE id = ?",
            *values, category_id,
        )  # fmt: skip
        return category_id

    def suggest_category(self, user: User, site: Site, url: str, tags: list[str]) -> int | None:
        """Prefer a category that matches a tag of the page, then the one used last."""
        offered = self.categories(user, site.id)
        found = {tag.lower() for tag in tags}
        for category in offered:
            if found & set(category["tags"]):
                return int(category["id"])
        last = self.choice(user, site, url)["category_id"]
        return last if last in {category["id"] for category in offered} else None

    # Sites

    def site_settings(self, site: Site) -> dict[str, Any]:
        """Return the settings of a site for everyone; the package provides the defaults."""
        row = self.db.one("SELECT * FROM site_settings WHERE site_id = ?", site.id)
        return {
            "folder": row["folder"] if row and row["folder"] is not None else site.folder,
            "enabled": bool(row["enabled"]) if row else True,
            **{
                name: bool(row[name]) if row and row[name] is not None else default
                for name, default in (
                    ("nfo", site.nfo), ("detailed_names", site.detailed_names),
                )
            },
        }  # fmt: skip

    def change_site(
        self, site: Site, folder: str | None = None, enabled: bool | None = None,
        nfo: bool | None = None, detailed_names: bool | None = None,
    ) -> None:  # fmt: skip
        """Change settings of a site; None keeps a value.

        An empty folder means the folder of the kind.
        """
        if folder is not None:
            folder = net.clean_folder(folder)
        with self.db.transaction():
            self.db.run(
                "INSERT INTO site_settings (site_id, enabled) VALUES (?, 1) ON CONFLICT DO NOTHING",
                site.id,
            )
            for name, value in (
                ("folder", folder), ("enabled", enabled), ("nfo", nfo),
                ("detailed_names", detailed_names),
            ):  # fmt: skip
                if value is not None:
                    self.db.run(
                        f"UPDATE site_settings SET {name} = ? WHERE site_id = ?", value, site.id
                    )

    @staticmethod
    def _site_key(site: Site, url: str) -> str:
        """Unknown sites are remembered by their host."""
        if site.id != "generic":
            return site.id
        return "host:" + (urlsplit(url).hostname or "").removeprefix("www.")

    def choice(self, user: User, site: Site, url: str) -> dict[str, Any]:
        """Return what the user chose last for a site and whether it always applies."""
        row = self.db.one(
            "SELECT kind, category_id, always FROM choices WHERE user_id = ? AND site_key = ?",
            user.id, self._site_key(site, url),
        )  # fmt: skip
        return dict(row) if row else {"kind": None, "category_id": None, "always": 0}

    def remember(
        self, user: User, site: Site, url: str, kind: str, category_id: int | None,
        always: bool | None,
    ) -> None:  # fmt: skip
        """Remember a choice. ``always`` None keeps the current setting."""
        if always is None:
            always = bool(self.choice(user, site, url)["always"])
        self.db.run(
            "INSERT INTO choices VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
            "kind = excluded.kind, category_id = excluded.category_id, "
            "always = excluded.always, changed_at = excluded.changed_at",
            user.id, self._site_key(site, url), kind, category_id, always, time.time(),
        )  # fmt: skip

    def always(self, user: User) -> list[dict[str, Any]]:
        """Return every site the user does not want to be asked about."""
        names = {site.id: site.name for site in self.registry.all()}
        return [
            {
                "key": row["site_key"], "kind": row["kind"],
                "name": names.get(row["site_key"], row["site_key"].removeprefix("host:")),
            }
            for row in self.db.all(
                "SELECT * FROM choices WHERE user_id = ? AND always ORDER BY site_key", user.id
            )
        ]  # fmt: skip

    def ask_again(self, user: User, key: str) -> None:
        """Undo "always"."""
        self.db.run(
            "UPDATE choices SET always = 0 WHERE user_id = ? AND site_key = ?", user.id, key
        )

    # Applying everything

    def plan(
        self, user: User, site: Site, kind: str, preset_id: int | None = None,
        options: dict[str, str] | None = None, category_id: int | None = None,
        subfolder: str | None = None,
    ) -> Plan:  # fmt: skip
        """Combine preset, category and folders. Without a subfolder, the preset decides."""
        preset = self._default_preset(user, kind, preset_id)
        stored = json.loads(preset["options"]) if preset else {}
        combined = merge_options(kind, stored, options or {})
        if subfolder is None:
            subfolder = preset["subfolder"] if preset else ""
        subfolder = net.clean_folder(subfolder)
        return Plan(
            check_options(kind, combined), self.folder(user, site, kind, category_id, subfolder),
            category_id, subfolder,
        )  # fmt: skip

    def folder(
        self, user: User, site: Site, kind: str, category_id: int | None, subfolder: str
    ) -> str:
        """Return the target folder, relative to the download folder."""
        category = self._row("categories", category_id, user)["folder"] if category_id else ""
        base = self.site_settings(site)["folder"] or self.db.setting(f"folder_{kind}")
        return "/".join(part for part in (user.folder, base, category, subfolder) if part)


def _name(name: str) -> str:
    name = name.strip()[:80]
    if not name:
        raise ValueError("Please enter a name.")
    return name
