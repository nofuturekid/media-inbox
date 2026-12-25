#!/usr/bin/env python3
"""Upload a packaged extension to the Chrome Web Store and submit it for review."""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/chromewebstore/v1.1/items"
ITEMS_URL = "https://www.googleapis.com/chromewebstore/v1.1/items"


def request_json(url, data=None, headers=None, method=None):
    """Perform an HTTP request and return (status, parsed JSON or error dict)."""
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read().decode("utf-8")
            status = response.status
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        status = error.code
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        parsed = {"error": raw[:500]}
    return status, parsed


def access_token(client_id, client_secret, refresh_token):
    """Exchange the OAuth refresh token for a short-lived access token."""
    body = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    status, result = request_json(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if status != 200 or not result.get("access_token"):
        detail = result.get("error_description") or result.get("error") or "unknown error"
        raise RuntimeError(f"OAuth token refresh failed (HTTP {status}): {detail}")
    return result["access_token"]


def upload_package(item_id, package, token):
    """Upload a ZIP package to an existing Chrome Web Store item."""
    status, result = request_json(
        f"{UPLOAD_URL}/{item_id}?uploadType=media",
        data=Path(package).read_bytes(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/zip",
        },
    )
    if status != 200 or result.get("uploadState") != "SUCCESS":
        detail = result.get("itemError") or result.get("error") or result
        raise RuntimeError(
            f"Package upload failed (HTTP {status}): uploadState={result.get('uploadState')} "
            f"detail={detail}"
        )
    print(f"Uploaded {package} to item {item_id}")


def publish_item(item_id, token):
    """Submit the uploaded package for review and publishing."""
    status, result = request_json(
        f"{ITEMS_URL}/{item_id}/publish",
        data=json.dumps({"target": "default"}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    statuses = result.get("status") or []
    if status != 200 or not statuses or statuses[0] != "OK":
        detail = result.get("statusDetail") or result.get("error") or result
        raise RuntimeError(f"Publish failed (HTTP {status}): status={statuses} detail={detail}")
    print("Submitted for review:", ", ".join(statuses))


def main():
    """Entry point for the Chrome Web Store publishing helper."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item-id", required=True, help="Chrome Web Store item ID")
    parser.add_argument("--package", required=True, help="Store ZIP with manifest.json at root")
    args = parser.parse_args()
    client_id = os.environ.get("CHROME_CLIENT_ID", "").strip()
    client_secret = os.environ.get("CHROME_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("CHROME_REFRESH_TOKEN", "").strip()
    missing = [
        name
        for name, value in (
            ("CHROME_CLIENT_ID", client_id),
            ("CHROME_CLIENT_SECRET", client_secret),
            ("CHROME_REFRESH_TOKEN", refresh_token),
        )
        if not value
    ]
    if missing:
        raise RuntimeError("Missing secrets: " + ", ".join(missing))
    if not Path(args.package).is_file():
        raise RuntimeError(f"Package not found: {args.package}")
    try:
        token = access_token(client_id, client_secret, refresh_token)
        upload_package(args.item_id, args.package, token)
        publish_item(args.item_id, token)
    except RuntimeError as error:
        print(f"Chrome Web Store publish failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
