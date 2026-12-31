"""Folders, presets and choices: how something is loaded and where it goes.

A preset defines how (format and quality), a folder defines where. Both exist for everyone or
for one user. Folders are nested: a main folder decides type, owner and switches, the ones
inside only add their name, path and tags. What a user took last is suggested again.
"""

import json
import sqlite3
import time
from collections.abc import Collection
from dataclasses import asdict, dataclass
from typing import Any

from . import net
from .db import Database
from .jobs import Target
from .loaders.options import check_options
from .sites import KINDS
from .users import User

MAX_DEPTH = 3  # Of the innermost folder; main folders have 0.
MAX_PATH_BYTES = 500
NO_FOLDER = "This folder does not exist any more."
NO_PRESET = "This preset does not exist any more."
ADMINS_ONLY = "Only administrators can change shared entries."


@dataclass(frozen=True)
class Folder:
    """A folder with everything it takes over from its main folder."""

    id: int
    user_id: int | None
    parent: int | None
    depth: int
    name: str
    # The own part, and the whole path below the download folder.
    path: str
    full_path: str
    kind: str
    # One of the three that always exist.
    fixed: bool
    tags: list[str]
    nfo: bool
    detailed_names: bool

    @property
    def shared(self) -> bool:
        """Whether everybody can choose it."""
        return self.user_id is None

    @property
    def target(self) -> Target:
        """Return what a download has to know about its folder."""
        return Target(self.full_path, self.id, self.nfo, self.detailed_names)

    def public(self) -> dict[str, Any]:
        """Describe the folder for the API."""
        result = {**asdict(self), "shared": self.shared}
        del result["user_id"]
        return result


@dataclass(frozen=True)
class Preset:
    """Format and quality."""

    id: int
    user_id: int | None
    kind: str
    name: str
    # The name follows the options, because nobody typed one.
    auto: bool
    options: dict[str, str]

    def offered(self) -> dict[str, Any]:
        """Describe the preset as a button."""
        return {"id": self.id, "name": self.name, "auto": self.auto, "options": self.options}

    def public(self) -> dict[str, Any]:
        """Describe the preset for the settings."""
        return {**self.offered(), "kind": self.kind, "shared": self.user_id is None}


@dataclass(frozen=True)
class Plan:
    """How and where to load something, with the preset and folder that decided it."""

    host: str
    options: dict[str, str]
    preset: Preset
    folder: Folder


def preset_name(kind: str, options: dict[str, str]) -> str:
    """Name a preset after its options, such as "720p (MKV)" or "MP3 (192 kbit)"."""
    if kind == "video":
        height = options["height"]
        name = "Best" if height == "best" else f"{height}p"
        return name if options["container"] == "mp4" else f"{name} ({options['container'].upper()})"
    name = options["format"]
    if name in ("best", "original"):
        return {"best": "As delivered", "original": "Original"}[name]
    name = "Opus" if name == "opus" else name.upper()
    if bitrate := options.get("bitrate"):
        name += " (variable)" if bitrate == "best" else f" ({bitrate} kbit)"
    return name


class Selection:
    """What one user can choose from, and what is preselected for a link."""

    def __init__(
        self, folders: list[Folder], presets: list[Preset],
        choices: dict[tuple[str, str], sqlite3.Row],
    ):  # fmt: skip
        self.folders = folders
        self.presets = presets
        self.choices = choices

    def folder(self, folder_id: int | None) -> Folder | None:
        """Return a folder this user can see."""
        return next((folder for folder in self.folders if folder.id == folder_id), None)

    def preset(self, preset_id: int | None) -> Preset | None:
        """Return a preset this user can see."""
        return next((preset for preset in self.presets if preset.id == preset_id), None)

    def main_folder(self, kind: str) -> Folder:
        """Return the shared main folder of a type that always exists."""
        return next(folder for folder in self.folders if folder.fixed and folder.kind == kind)

    def big_preset(self, host: str, kind: str) -> Preset:
        """Return the preset used last for this site, else for this type, else the first one."""
        for key in ((host, kind), ("", kind)):
            row = self.choices.get(key)
            if row and (preset := self.preset(row["preset_id"])):
                return preset
        return next(preset for preset in self.presets if preset.kind == kind)

    def last_folder(self, host: str, kind: str) -> Folder | None:
        """Return the folder used last for this site and type."""
        row = self.choices.get((host, kind))
        return self.folder(row["folder_id"]) if row else None

    def usual_folder(self, kind: str) -> tuple[Folder, str]:
        """Return the folder used last for a type, else the shared main one, and the reason."""
        if last := self.last_folder("", kind):
            return last, "recent"
        return self.main_folder(kind), ""

    def suggest(self, host: str, kind: str, tags: Collection[str]) -> tuple[Preset, Folder, str]:
        """Return what is preselected, and why this folder."""
        preset = self.big_preset(host, kind)
        found = {tag.strip().lower() for tag in tags}
        fitting = [f for f in self.folders if f.kind == kind and found & set(f.tags)]
        if len(fitting) == 1:
            return preset, fitting[0], "tag"
        if last := self.last_folder(host, kind):
            return preset, last, "last"
        return preset, *self.usual_folder(kind)

    def offer(self, kind: str, preset: Preset, folder: Folder, reason: str) -> dict[str, Any]:
        """Describe one type with its buttons and what is preselected."""
        return {
            "kind": kind,
            "presets": [entry.offered() for entry in self.presets if entry.kind == kind],
            "preset": preset.id,
            "folder": folder.id,
            "reason": reason,
        }

    def offers(self, host: str, kinds: Collection[str], tags: Collection[str]) -> dict[str, Any]:
        """Return everything both steps need for one link."""
        return {
            "offers": [self.offer(kind, *self.suggest(host, kind, tags)) for kind in kinds],
            "folders": self.public_folders(kinds),
        }

    def public_folders(self, kinds: Collection[str] = KINDS) -> list[dict[str, Any]]:
        """Describe the folders of some types."""
        return [folder.public() for folder in self.folders if folder.kind in kinds]

    def last_kind(self, host: str, kinds: Collection[str]) -> str | None:
        """Return the type used last for a site."""
        rows = [row for (name, kind), row in self.choices.items() if name == host and kind in kinds]
        return max(rows, key=lambda row: row["changed_at"])["kind"] if rows else None

    def always(self, host: str) -> tuple[Preset, Folder] | None:
        """Return the answers to both steps, if the user does not want to be asked.

        They only count as long as preset and folder can still be chosen.
        """
        for kind in KINDS:
            row = self.choices.get((host, kind))
            if row and row["always"]:
                preset, folder = self.preset(row["preset_id"]), self.folder(row["folder_id"])
                if preset and folder:
                    return preset, folder
        return None


class Library:
    """Stores folders, presets and choices."""

    def __init__(self, db: Database):
        self.db = db

    def selection(self, user: User) -> Selection:
        """Return what a user can choose from at this moment."""
        with self.db.lock:
            choices = self.db.all("SELECT * FROM choices WHERE user_id = ?", user.id)
            return Selection(
                self.folders(user), self.presets(user),
                {(row["host"], row["kind"]): row for row in choices},
            )  # fmt: skip

    # Folders

    def folders(self, user: User) -> list[Folder]:
        """Return the folders a user can see: own ones first, every one below its parent."""
        folders = [folder for folder in self._all_folders() if folder.user_id in (None, user.id)]
        return sorted(folders, key=lambda folder: folder.shared)

    def _all_folders(self) -> list[Folder]:
        inside: dict[int | None, list[sqlite3.Row]] = {}
        for row in self.db.all("SELECT * FROM folders ORDER BY NOT fixed, id"):
            inside.setdefault(row["parent_id"], []).append(row)
        result: list[Folder] = []

        def add(row: sqlite3.Row, above: Folder | None) -> None:
            folder = Folder(
                row["id"], above.user_id if above else row["user_id"],
                row["parent_id"], above.depth + 1 if above else 0, row["name"], row["path"],
                f"{above.full_path}/{row['path']}" if above else row["path"],
                above.kind if above else row["kind"], bool(row["fixed"]), json.loads(row["tags"]),
                above.nfo if above else bool(row["nfo"]),
                above.detailed_names if above else bool(row["detailed_names"]),
            )  # fmt: skip
            result.append(folder)
            for child in sorted(inside.get(folder.id, []), key=_by_name):
                add(child, folder)

        mains = inside.get(None, [])
        for row in [row for row in mains if row["fixed"]]:
            add(row, None)
        for row in sorted((row for row in mains if not row["fixed"]), key=_by_name):
            add(row, None)
        return result

    def folder(self, user: User, folder_id: int, change: bool = False) -> Folder:
        """Return a folder the user can see, or with ``change`` one the user can change."""
        for folder in self.folders(user):
            if folder.id == folder_id:
                if change and folder.shared:
                    _only_admins(user)
                return folder
        raise LookupError(NO_FOLDER)

    def add_folder(
        self, user: User, name: str, parent: int | None = None, kind: str | None = None,
        shared: bool = False, nfo: bool = False, detailed_names: bool = False, path: str = "",
        tags: Collection[str] = (),
    ) -> Folder:  # fmt: skip
        """Create a folder. Inside another one, that one decides type, owner and switches."""
        name = _name(name)
        with self.db.transaction():
            owner: int | None = None
            if parent is not None:
                kind = self.folder(user, parent, change=True).kind
            elif kind not in KINDS:
                raise ValueError("Please choose a type.")
            elif shared:
                _only_admins(user)
            else:
                owner = user.id
            main = parent is None
            folder_id = self.db.insert(
                "INSERT INTO folders (parent_id, user_id, name, path, kind, tags, nfo, "
                "detailed_names) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                parent, owner, name, "", kind if main else None, _tags(tags),
                main and nfo and kind != "audio", main and detailed_names and kind == "video",
            )  # fmt: skip
            self._set_path(folder_id, path)
            return self._checked(user, folder_id)

    def change_folder(
        self, user: User, folder_id: int, name: str, path: str, tags: Collection[str],
        nfo: bool | None = None, detailed_names: bool | None = None,
    ) -> Folder:  # fmt: skip
        """Change a folder. Files that are there already stay where they are."""
        name = _name(name)
        with self.db.transaction():
            folder = self.folder(user, folder_id, change=True)
            if folder.parent is not None:
                nfo = detailed_names = False
            nfo = folder.nfo if nfo is None else nfo
            detailed_names = folder.detailed_names if detailed_names is None else detailed_names
            self.db.run(
                "UPDATE folders SET name = ?, tags = ?, nfo = ?, detailed_names = ? WHERE id = ?",
                name, _tags(tags), nfo and folder.kind != "audio",
                detailed_names and folder.kind == "video", folder_id,
            )  # fmt: skip
            self._set_path(folder_id, path)
            return self._checked(user, folder_id)

    def share_folder(self, user: User, folder_id: int, shared: bool) -> Folder:
        """Move a main folder between the shared ones and the own ones of an administrator."""
        _only_admins(user)
        with self.db.transaction():
            folder = self.folder(user, folder_id)
            if folder.parent is not None:
                raise ValueError("Only a main folder can be shared.")
            if folder.fixed and not shared:
                raise ValueError("This folder is always shared.")
            owner = None if shared else user.id
            self.db.run("UPDATE folders SET user_id = ? WHERE id = ?", owner, folder_id)
            return self._checked(user, folder_id)

    def copy_folder(self, user: User, folder_id: int) -> Folder:
        """Copy a shared main folder with everything inside to the own ones."""
        with self.db.transaction():
            source = self.folder(user, folder_id)
            if not source.shared or source.parent is not None:
                raise ValueError("Only a shared main folder can be copied.")
            copies: dict[int | None, int | None] = {source.parent: None}
            for folder in _with_inside(self.folders(user), source):
                main = folder is source
                copies[folder.id] = self.db.insert(
                    "INSERT INTO folders (parent_id, user_id, name, path, kind, tags, nfo, "
                    "detailed_names) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    copies[folder.parent], user.id if main else None, folder.name, folder.path,
                    folder.kind if main else None, json.dumps(folder.tags), main and folder.nfo,
                    main and folder.detailed_names,
                )  # fmt: skip
            copied = copies[source.id]
            assert copied is not None
            return self._checked(user, copied)

    def delete_folder(self, user: User, folder_id: int) -> None:
        """Remove a folder and everything inside from the app, never from the disk."""
        with self.db.transaction():
            if self.folder(user, folder_id, change=True).fixed:
                raise ValueError("This folder is always there and cannot be deleted.")
            self.db.run("DELETE FROM folders WHERE id = ?", folder_id)

    def _set_path(self, folder_id: int, path: str) -> None:
        """Store a path somebody typed, or make a free one from the name."""
        if not (path := net.clean_folder(path)):
            folders = self._all_folders()
            folder = next(entry for entry in folders if entry.id == folder_id)
            own = _with_inside(folders, folder)
            taken = {
                entry.full_path.casefold()
                for entry in folders
                if entry.user_id == folder.user_id and entry not in own
            }
            above = next(
                (
                    entry.full_path
                    for entry in folders
                    if entry.id == folder.parent
                    or (folder.parent is None and entry.fixed and entry.kind == folder.kind)
                ),
                "",
            )
            base = "" if folder.fixed else f"{above}/"
            stem = net.safe_name(folder.name, "folder")
            part, number = stem, 2
            while f"{base}{part}".casefold() in taken:
                part, number = f"{stem}_{number}", number + 1
            path = part if folder.parent is not None else f"{base}{part}"
        self.db.run("UPDATE folders SET path = ? WHERE id = ?", path, folder_id)

    def _checked(self, user: User, folder_id: int) -> Folder:
        """Return a folder after a change. An error undoes the whole change."""
        folders = self._all_folders()
        folder = next(entry for entry in folders if entry.id == folder_id)
        others = [entry for entry in folders if entry.user_id == folder.user_id]
        changed = _with_inside(others, folder)
        if max(entry.depth for entry in changed) > MAX_DEPTH:
            raise ValueError("Folders can be nested four levels deep.")
        if any(
            entry.name.casefold() == folder.name.casefold()
            for entry in others
            if entry is not folder and (entry.parent, entry.kind) == (folder.parent, folder.kind)
        ):
            raise ValueError("There already is a folder with this name.")
        paths = [entry.full_path.casefold() for entry in others]
        if any(paths.count(entry.full_path.casefold()) > 1 for entry in changed):
            raise ValueError("Another folder already uses this folder on disk.")
        if any(len(entry.full_path.encode()) > MAX_PATH_BYTES for entry in changed):
            raise ValueError("The path of the folder is too long.")
        return folder

    # Presets

    def presets(self, user: User) -> list[Preset]:
        """Return the presets a user can choose from, shared ones first."""
        result = []
        for row in self.db.all(
            "SELECT * FROM presets WHERE user_id IS NULL OR user_id = ? "
            "ORDER BY user_id IS NOT NULL, id",
            user.id,
        ):
            kind, options = row["kind"], json.loads(row["options"])
            name = row["name"] or preset_name(kind, options)
            result.append(Preset(row["id"], row["user_id"], kind, name, not row["name"], options))
        return result

    def _own_preset(self, user: User, preset_id: int) -> Preset:
        """Return a preset the user can change."""
        for preset in self.presets(user):
            if preset.id == preset_id:
                if preset.user_id is None:
                    _only_admins(user)
                return preset
        raise LookupError(NO_PRESET)

    def add_preset(
        self, user: User, name: str, kind: str, options: dict[str, str], shared: bool
    ) -> int:
        """Create a preset. Without a name, it is called after its options."""
        if shared:
            _only_admins(user)
        return self.db.insert(
            "INSERT INTO presets (user_id, name, kind, options) VALUES (?, ?, ?, ?)",
            None if shared else user.id, name.strip()[:80], kind,
            json.dumps(check_options(kind, options)),
        )  # fmt: skip

    def change_preset(self, user: User, preset_id: int, name: str, options: dict[str, str]) -> None:
        """Change name and options of a preset."""
        kind = self._own_preset(user, preset_id).kind
        self.db.run(
            "UPDATE presets SET name = ?, options = ? WHERE id = ?",
            name.strip()[:80], json.dumps(check_options(kind, options)), preset_id,
        )  # fmt: skip

    def delete_preset(self, user: User, preset_id: int) -> None:
        """Delete a preset. Queued downloads are not affected."""
        with self.db.transaction():
            preset = self._own_preset(user, preset_id)
            if preset.user_id is None and not self.db.one(
                "SELECT 1 FROM presets WHERE user_id IS NULL AND kind = ? AND id != ?",
                preset.kind, preset_id,
            ):  # fmt: skip
                raise ValueError("Each type needs at least one shared preset.")
            self.db.run("DELETE FROM presets WHERE id = ?", preset_id)

    # Choices

    def plan(
        self, user: User, host: str, kind: str, preset_id: int | None = None,
        folder_id: int | None = None, options: dict[str, str] | None = None,
    ) -> Plan:  # fmt: skip
        """Combine preset and folder; what is left out is what the user took last."""
        selection = self.selection(user)
        preset, folder = selection.big_preset(host, kind), selection.last_folder(host, kind)
        if preset_id is not None:
            if (chosen := selection.preset(preset_id)) is None:
                raise LookupError(NO_PRESET)
            preset = chosen
        if folder_id is not None and (folder := selection.folder(folder_id)) is None:
            raise LookupError(NO_FOLDER)
        folder = folder or selection.usual_folder(kind)[0]
        if preset.kind != kind:
            raise ValueError("This preset is made for another type.")
        if folder.kind != kind:
            raise ValueError("This folder is made for another type.")
        return Plan(host, check_options(kind, options or preset.options), preset, folder)

    def remember(self, user: User, plan: Plan, always: bool | None = None) -> None:
        """Remember what was used for a site.

        ``always`` True stops asking, False asks again. None leaves an answer that always
        applies as it is, so one exception does not change it.
        """
        host, kind = plan.host, plan.preset.kind
        with self.db.transaction():
            current = self.selection(user).always(host)
            self._store_choice(user, "", kind, plan.preset.id, plan.folder.id, False)
            if always is not None:
                self.db.run(
                    "UPDATE choices SET always = 0 WHERE user_id = ? AND host = ?", user.id, host
                )
            elif current and current[0].kind == kind:
                return
            self._store_choice(user, host, kind, plan.preset.id, plan.folder.id, bool(always))

    def _store_choice(
        self, user: User, host: str, kind: str, preset_id: int, folder_id: int, always: bool
    ) -> None:
        self.db.run(
            # Preset and folder may have been deleted a moment ago.
            "INSERT INTO choices VALUES (?, ?, ?, (SELECT id FROM presets WHERE id = ?), "
            "(SELECT id FROM folders WHERE id = ?), ?, ?) ON CONFLICT DO UPDATE SET "
            "preset_id = excluded.preset_id, folder_id = excluded.folder_id, "
            "always = excluded.always, changed_at = excluded.changed_at",
            user.id, host, kind, preset_id, folder_id, always, time.time(),
        )  # fmt: skip

    def always(self, user: User) -> list[dict[str, Any]]:
        """Return every site the user is not asked about."""
        selection = self.selection(user)
        return [
            {
                "host": host, "kind": answer[0].kind, "preset": answer[0].offered(),
                "folder": answer[1].public(),
            }
            for host in sorted({host for host, _ in selection.choices})
            if (answer := selection.always(host))
        ]  # fmt: skip

    def ask_again(self, user: User, host: str) -> None:
        """Undo "always"."""
        self.db.run("UPDATE choices SET always = 0 WHERE user_id = ? AND host = ?", user.id, host)


def _only_admins(user: User) -> None:
    if not user.is_admin:
        raise PermissionError(ADMINS_ONLY)


def _by_name(row: sqlite3.Row) -> str:
    return str(row["name"]).casefold()


def _with_inside(folders: list[Folder], folder: Folder) -> list[Folder]:
    """Return a folder and everything inside; parents come before their children."""
    found = {folder.id}
    result = [folder]
    for entry in folders:
        if entry.parent in found:
            found.add(entry.id)
            result.append(entry)
    return result


def _tags(tags: Collection[str]) -> str:
    return json.dumps(sorted({tag.strip().lower() for tag in tags if tag.strip()}))


def _name(name: str) -> str:
    name = name.strip()[:80]
    if not name:
        raise ValueError("Please enter a name.")
    return name
