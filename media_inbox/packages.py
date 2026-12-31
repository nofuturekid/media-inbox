"""Installs, updates and rolls back site packages from Git or a local folder."""

import base64
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import PackageSource
from .db import Database
from .sites import Package, SiteRegistry, load_package


class PackageManager:
    """Keeps every installed revision in its own folder, so switching back is instant."""

    def __init__(self, db: Database, registry: SiteRegistry, config_dir: Path):
        self.db = db
        self.registry = registry
        self.local = config_dir / "packages"
        self.store = config_dir / "packages-installed"
        self.local.mkdir(parents=True, exist_ok=True)
        self.store.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._state: list[dict[str, Any]] = []
        self.reload()

    # State

    def reload(self) -> None:
        """Load all enabled packages. A broken package is reported and left out."""
        with self._lock:
            state: list[dict[str, Any]] = []
            loaded: list[Package] = []
            seen: set[str] = set()
            for folder in sorted(self.local.glob("*/package.toml")):
                self._load(folder.parent, None, state, loaded, seen)
            for row in self.db.all("SELECT * FROM packages WHERE url != '' ORDER BY id"):
                self._load(self.store / row["id"] / row["active"], row, state, loaded, seen)
            self._state = state
            self.registry.set_packages(loaded)

    def _load(
        self, folder: Path, row: sqlite3.Row | None, state: list[dict[str, Any]],
        loaded: list[Package], seen: set[str],
    ) -> None:  # fmt: skip
        entry: dict[str, Any] = {
            "id": row["id"] if row else folder.name, "name": row["id"] if row else folder.name,
            "version": "", "sites": [], "hosts": [], "error": "", "local": row is None,
            "url": row["url"] if row else "", "enabled": bool(row["enabled"]) if row else True,
            "revision": row["active"][:10] if row else "",
            "check_error": row["check_error"] if row else "",
            "can_roll_back": bool(row and row["previous"]),
            "update_available": bool(row and row["latest"] and row["latest"] != row["active"]),
        }  # fmt: skip
        state.append(entry)
        if row is None:
            stored = self.db.one(
                "SELECT enabled FROM packages WHERE id = ? AND url = ''", folder.name
            )
            entry["enabled"] = stored is None or bool(stored["enabled"])
        if not entry["enabled"]:
            return
        try:
            package = load_package(folder)
            if package.id in seen:
                raise ValueError(f"The package {package.id} is installed twice.")
        except ValueError as error:
            entry["error"] = str(error)
            return
        seen.add(package.id)
        loaded.append(package)
        hosts = dict.fromkeys(url.partition("/")[0] for site in package.sites for url in site.urls)
        entry.update(
            name=package.name, version=package.version, sites=[s.name for s in package.sites],
            hosts=list(hosts),
        )  # fmt: skip

    def all(self) -> list[dict[str, Any]]:
        """Return the state of all packages, without tokens."""
        with self._lock:
            return [dict(entry) for entry in self._state]

    # Changes

    def install(self, source: PackageSource) -> str:
        """Install a package from Git and return its id."""
        with self._lock:
            with tempfile.TemporaryDirectory(dir=self.store, prefix=".new-") as temp:
                folder = Path(temp) / "package"
                revision = self._clone(source, folder)
                package = load_package(folder)
                old = self.db.one("SELECT url FROM packages WHERE id = ?", package.id)
                if old is not None and old["url"] not in ("", source.url):
                    raise ValueError(f"{package.id} is already installed from another source.")
                self._keep(folder, package.id, revision)
            self.db.run(
                "INSERT INTO packages (id, url, ref, token, active, latest) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET url = excluded.url, "
                "ref = excluded.ref, token = excluded.token, active = excluded.active, "
                "latest = excluded.latest, check_error = '', "
                "previous = CASE WHEN active != excluded.active THEN active ELSE previous END",
                package.id, source.url, source.ref, source.token, revision, revision,
            )  # fmt: skip
            self.reload()
            return package.id

    def install_configured(self, sources: tuple[PackageSource, ...]) -> list[str]:
        """Install sources from the configuration file once. Returns error messages."""
        errors = []
        for source in sources:
            row = self.db.one("SELECT * FROM packages WHERE url = ?", source.url)
            if row is not None and (row["ref"], row["token"]) == (source.ref, source.token):
                continue
            try:
                self.install(source)
            except ValueError as error:
                errors.append(f"{source.url}: {error}")
        return errors

    def check(self) -> None:
        """Look for new revisions. Updates are only applied on request.

        A failure is kept and shown, or an expired token would look like "no updates".
        """
        for row in self.db.all("SELECT * FROM packages WHERE url != ''"):
            source = PackageSource(row["url"], row["ref"], row["token"])
            latest, problem = row["latest"], ""
            try:
                found = self._git(source, "ls-remote", "--", row["url"], row["ref"] or "HEAD")
                if not found.strip():
                    raise ValueError("The branch or tag does not exist any more.")
                latest = found.split()[0]
            except ValueError as error:
                problem = str(error)
                print(f"Package {row['id']}: {problem}", flush=True)
            self.db.run(
                "UPDATE packages SET latest = ?, check_error = ? WHERE id = ?",
                latest, problem, row["id"],
            )  # fmt: skip
        self.reload()

    def update(self, package_id: str) -> None:
        """Install the newest revision."""
        row = self._row(package_id)
        self.install(PackageSource(row["url"], row["ref"], row["token"]))

    def roll_back(self, package_id: str) -> None:
        """Switch to the previous revision; doing it twice switches forward again."""
        row = self._row(package_id)
        if not row["previous"]:
            raise ValueError("There is no previous version.")
        self.db.run(
            "UPDATE packages SET active = previous, previous = active WHERE id = ?", package_id
        )
        self.reload()

    def set_enabled(self, package_id: str, enabled: bool) -> None:
        """Turn a package on or off."""
        if package_id not in {entry["id"] for entry in self.all()}:
            raise LookupError("Package not found.")
        self.db.run(
            "INSERT INTO packages (id, enabled) VALUES (?, ?) "
            "ON CONFLICT (id) DO UPDATE SET enabled = excluded.enabled",
            package_id, enabled,
        )  # fmt: skip
        self.reload()

    def remove(self, package_id: str) -> None:
        """Remove an installed package. Local folders are never deleted."""
        self._row(package_id)
        self.db.run("DELETE FROM packages WHERE id = ?", package_id)
        shutil.rmtree(self.store / package_id, ignore_errors=True)
        self.reload()

    # Helpers

    def _row(self, package_id: str) -> sqlite3.Row:
        row = self.db.one("SELECT * FROM packages WHERE id = ? AND url != ''", package_id)
        if row is None:
            raise LookupError("Package not found.")
        return row

    def _keep(self, folder: Path, package_id: str, revision: str) -> None:
        shutil.rmtree(folder / ".git", ignore_errors=True)
        target = self.store / package_id / revision
        if not target.exists():
            target.parent.mkdir(exist_ok=True)
            os.replace(folder, target)
        row = self.db.one("SELECT active FROM packages WHERE id = ?", package_id)
        keep = {revision, row["active"] if row else ""}
        for old in target.parent.iterdir():
            if old.name not in keep and len(keep - {""}) == 2:
                shutil.rmtree(old, ignore_errors=True)

    def _clone(self, source: PackageSource, folder: Path) -> str:
        branch = ["--branch", source.ref] if source.ref else []
        self._git(
            source, "clone", "--quiet", "--depth", "1", *branch, "--", source.url, str(folder)
        )
        return self._git(source, "-C", str(folder), "rev-parse", "HEAD").strip()

    @staticmethod
    def _git(source: PackageSource, *args: str) -> str:
        if source.ref.startswith("-"):
            raise ValueError("This branch or tag name is not valid.")
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https:file"}
        if source.token:
            # Passed through the environment, so the token never shows up in the process list.
            login = base64.b64encode(f"x-access-token:{source.token}".encode()).decode()
            env |= {
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": f"http.{source.url}.extraHeader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {login}",
                "GIT_CONFIG_KEY_1": "http.followRedirects",
                "GIT_CONFIG_VALUE_1": "false",
            }
        try:
            done = subprocess.run(
                ["git", *args], env=env, capture_output=True, text=True, timeout=120, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError("Git is missing or the source did not respond.") from error
        if done.returncode:
            reason = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
            raise ValueError(f"The source cannot be loaded: {reason}")
        return done.stdout


def check_source_url(url: str) -> str:
    """Validate a source that was entered in the web interface."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Please enter an https address without a user name.")
    if re.search(r"\s", url.strip()):
        raise ValueError("This address is not valid.")
    return url.strip()
