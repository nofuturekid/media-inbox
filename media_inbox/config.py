"""Startup configuration: a small TOML file plus environment overrides.

Everything users change while the app runs lives in the database instead.
"""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WORK_MOUNT = Path("/work")


@dataclass(frozen=True)
class PackageSource:
    """A Git repository that provides site packages."""

    url: str
    ref: str = ""
    token: str = ""


@dataclass(frozen=True)
class Config:
    """Immutable startup configuration."""

    config_dir: Path
    download_dir: Path
    host: str = "127.0.0.1"
    port: int = 8787
    public_url: str = ""
    allowed_hosts: tuple[str, ...] = ()
    allow_private_urls: bool = False
    package_sources: tuple[PackageSource, ...] = field(default=())

    # Where unfinished downloads are kept; empty means inside the download folder.
    work_root: Path | None = None

    @property
    def work_dir(self) -> Path:
        """Unfinished downloads. Always an own folder, because leftovers in it are deleted."""
        return (self.work_root or self.download_dir) / ".media-inbox"


def find_config_dir(config_dir: str | Path | None = None) -> Path:
    """Return the folder with all settings and the database."""
    chosen = config_dir or os.environ.get("MEDIA_INBOX_CONFIG_DIR") or "~/.config/media-inbox"
    root = Path(chosen).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def load_config(config_dir: str | Path | None = None) -> Config:
    """Read ``config.toml`` from the config directory and apply the environment."""
    env = os.environ
    root = find_config_dir(config_dir)
    path = root / "config.toml"
    data: dict[str, Any] = tomllib.loads(path.read_text("utf-8")) if path.exists() else {}

    known = {
        "host", "port", "download_dir", "public_url",
        "allowed_hosts", "allow_private_urls", "package_sources", "work_dir",
    }  # fmt: skip
    if unknown := set(data) - known:
        raise ValueError(f"Unknown setting in {path}: {', '.join(sorted(unknown))}")

    def value(name: str, default: Any) -> Any:
        return env.get(f"MEDIA_INBOX_{name.upper()}") or data.get(name, default)

    # In the container it is enough to mount something at /work.
    work = value("work_dir", str(WORK_MOUNT) if WORK_MOUNT.is_mount() else "")

    return Config(
        config_dir=root,
        download_dir=Path(value("download_dir", "~/Downloads/media-inbox")).expanduser().resolve(),
        host=str(value("host", "127.0.0.1")),
        port=int(value("port", 8787)),
        public_url=str(value("public_url", "")).rstrip("/"),
        allowed_hosts=tuple(str(item).lower() for item in data.get("allowed_hosts", [])),
        allow_private_urls=bool(data.get("allow_private_urls", False)),
        package_sources=tuple(PackageSource(**item) for item in data.get("package_sources", [])),
        work_root=Path(work).expanduser().resolve() if work else None,
    )


def check_folders(config: Config) -> None:
    """Stop with a clear message if a folder cannot be written, the usual first-start problem."""
    for folder in (config.config_dir, config.download_dir, config.work_dir):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            writable = os.access(folder, os.W_OK | os.X_OK)
        except OSError:
            writable = False
        if not writable:
            raise SystemExit(
                f"{folder} is not writable for user {os.getuid()} and group {os.getgid()}."
            )
