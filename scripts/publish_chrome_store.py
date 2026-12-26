#!/usr/bin/env python3
"""Upload a packaged extension to the Chrome Web Store and submit it for review."""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = (
    "https://chromewebstore.googleapis.com/upload/v2/publishers/"
    "{publisher_id}/items/{item_id}:upload"
)
ITEMS_URL = "https://chromewebstore.googleapis.com/v2/publishers/" "{publisher_id}/items/{item_id}"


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


def wait_for_upload(publisher_id, item_id, token):
    """Poll fetchStatus until an asynchronous upload finishes."""
    url = ITEMS_URL.format(publisher_id=publisher_id, item_id=item_id) + ":fetchStatus"
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        status, result = request_json(url, headers={"Authorization": f"Bearer {token}"})
        state = result.get("lastAsyncUploadState")
        if status == 200 and state == "SUCCEEDED":
            return
        if status != 200 or state == "FAILED":
            detail = result.get("error") or result
            raise RuntimeError(f"Package upload failed while polling (HTTP {status}): {detail}")
        time.sleep(2)
    raise RuntimeError("Package upload did not finish within 120 seconds")


def upload_package(publisher_id, item_id, package, token):
    """Upload a ZIP package to an existing Chrome Web Store item."""
    url = UPLOAD_URL.format(publisher_id=publisher_id, item_id=item_id)
    status, result = request_json(
        url,
        data=Path(package).read_bytes(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/zip",
        },
        method="POST",
    )
    upload_state = result.get("uploadState")
    if status != 200 or upload_state not in ("SUCCEEDED", "IN_PROGRESS"):
        detail = result.get("error") or result
        raise RuntimeError(
            f"Package upload failed (HTTP {status}): uploadState={upload_state} detail={detail}"
        )
    if upload_state == "IN_PROGRESS":
        wait_for_upload(publisher_id, item_id, token)
    crx_version = result.get("crxVersion") or ""
    suffix = f" (CRX version {crx_version})" if crx_version else ""
    print(f"Uploaded {package} to item {item_id}{suffix}")


def publish_item(publisher_id, item_id, token):
    """Submit the uploaded package for review and publishing."""
    url = ITEMS_URL.format(publisher_id=publisher_id, item_id=item_id) + ":publish"
    status, result = request_json(
        url,
        data=json.dumps({"publishType": "DEFAULT_PUBLISH"}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    if status != 200:
        detail = result.get("error") or result
        raise RuntimeError(f"Publish failed (HTTP {status}): {detail}")
    state = result.get("state") or "UNKNOWN"
    warnings = (result.get("warningInfo") or {}).get("warnings") or []
    warning_note = f" ({len(warnings)} warning(s))" if warnings else ""
    print(f"Submitted for review: state={state}{warning_note}")


def main():
    """Entry point for the Chrome Web Store publishing helper."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publisher-id", required=True, help="Chrome Web Store publisher ID")
    parser.add_argument("--item-id", required=True, help="Chrome Web Store item ID")
    parser.add_argument("--package", required=True, help="Store ZIP with manifest.json at root")
    args = parser.parse_args()
    client_id = os.environ.get("CHROME_CLIENT_ID", "").strip()
    client_secret = os.environ.get("CHROME_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("CHROME_REFRESH_TOKEN", "").strip()
    publisher_id = args.publisher_id.strip()
    item_id = args.item_id.strip()
    missing = [
        name
        for name, value in (
            ("CHROME_CLIENT_ID", client_id),
            ("CHROME_CLIENT_SECRET", client_secret),
            ("CHROME_REFRESH_TOKEN", refresh_token),
            ("--publisher-id", publisher_id),
            ("--item-id", item_id),
        )
        if not value
    ]
    if missing:
        raise RuntimeError("Missing values: " + ", ".join(missing))
    if not Path(args.package).is_file():
        raise RuntimeError(f"Package not found: {args.package}")
    try:
        token = access_token(client_id, client_secret, refresh_token)
        upload_package(publisher_id, item_id, args.package, token)
        publish_item(publisher_id, item_id, token)
    except RuntimeError as error:
        print(f"Chrome Web Store publish failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
