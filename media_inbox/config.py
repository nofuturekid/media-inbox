"""Startup configuration: a small TOML file plus environment overrides.

Everything users change while the app runs lives in the database instead.
"""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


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

    @property
    def work_dir(self) -> Path:
        """Unfinished downloads. Shares the target file system so moves are atomic."""
        return self.download_dir / ".media-inbox"


def load_config(config_dir: str | Path | None = None) -> Config:
    """Read ``config.toml`` from the config directory and apply the environment."""
    env = os.environ
    root = Path(
        config_dir or env.get("MEDIA_INBOX_CONFIG_DIR") or "~/.config/media-inbox"
    ).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    path = root / "config.toml"
    data: dict[str, Any] = tomllib.loads(path.read_text("utf-8")) if path.exists() else {}

    known = {
        "host", "port", "download_dir", "public_url",
        "allowed_hosts", "allow_private_urls", "package_sources",
    }  # fmt: skip
    if unknown := set(data) - known:
        raise ValueError(f"Unknown setting in {path}: {', '.join(sorted(unknown))}")

    def value(name: str, default: Any) -> Any:
        return env.get(f"MEDIA_INBOX_{name.upper()}") or data.get(name, default)

    return Config(
        config_dir=root.resolve(),
        download_dir=Path(value("download_dir", "~/Downloads/media-inbox")).expanduser().resolve(),
        host=str(value("host", "127.0.0.1")),
        port=int(value("port", 8787)),
        public_url=str(value("public_url", "")).rstrip("/"),
        allowed_hosts=tuple(str(item).lower() for item in data.get("allowed_hosts", [])),
        allow_private_urls=bool(data.get("allow_private_urls", False)),
        package_sources=tuple(PackageSource(**item) for item in data.get("package_sources", [])),
    )
