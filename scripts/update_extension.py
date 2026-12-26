#!/usr/bin/env python3
"""Download and unpack a Media Inbox browser extension release.

Examples:
  python3 scripts/update_extension.py chrome
  python3 scripts/update_extension.py firefox --tag v1.0.7
"""

import argparse
import io
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO = "nofuturekid/media-inbox"


def _remove_path(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _install_directory(source, target):
    """Replace target with source via a same-filesystem staging directory."""
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.new-", dir=target.parent))
    backup = None
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True)
        if target.exists() or target.is_symlink():
            suffix = staging.name.rsplit(".new-", 1)[-1]
            backup = target.parent / f".{target.name}.old-{suffix}"
            os.replace(target, backup)
        try:
            os.replace(staging, target)
        except OSError:
            if backup is not None:
                os.replace(backup, target)
            raise
        if backup is not None:
            _remove_path(backup)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def main():
    """Download and install the selected browser extension."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", choices=("chrome", "firefox"))
    parser.add_argument("--tag", help="Release tag, e.g. v1.0.7 (default: latest)")
    parser.add_argument(
        "--dest",
        type=Path,
        default=Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        / "media-inbox-extension",
        help="Install root (default: ~/.local/share/media-inbox-extension)",
    )
    args = parser.parse_args()
    filename = f"media-inbox-{args.browser}.zip"
    if args.tag:
        url = f"https://github.com/{REPO}/releases/download/{args.tag}/{filename}"
    else:
        url = f"https://github.com/{REPO}/releases/latest/download/{filename}"
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=60) as response:
        payload = response.read()
    with tempfile.TemporaryDirectory() as tmp:
        unpacked = Path(tmp) / "unpacked"
        unpacked.mkdir()
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            archive.extractall(unpacked)
        source = unpacked / args.browser
        if not source.is_dir():
            print(f"Error: archive has no {args.browser}/ directory.", file=sys.stderr)
            return 1
        target = args.dest / args.browser
        _install_directory(source, target)
    print(f"Installed in {target}")
    if args.browser == "chrome":
        print("Open chrome://extensions and click Reload (or Load unpacked for the first install).")
    else:
        print(
            "Open about:debugging#/runtime/this-firefox and reload the temporary add-on "
            "(or Load Temporary Add-on for the first install)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
