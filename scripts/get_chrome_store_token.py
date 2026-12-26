#!/usr/bin/env python3
"""Create a Chrome Web Store OAuth refresh token using a local loopback flow.

Requires an OAuth client of type "Desktop app" with the Chrome Web Store API
enabled. Pass the client ID and secret through CHROME_CLIENT_ID and
CHROME_CLIENT_SECRET (or --client-id/--client-secret).
"""

import argparse
import contextlib
import getpass
import html
import json
import os
import secrets
import sys
import tempfile
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/chromewebstore"


def build_auth_url(client_id, redirect_uri, state):
    """Build the Google OAuth consent URL."""
    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return AUTH_URL + "?" + params


def exchange_code(client_id, client_secret, code, redirect_uri):
    """Exchange an authorization code for OAuth tokens."""
    body = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except OSError as error:
        raise RuntimeError(f"Token exchange failed: {error}") from error
    if not data.get("refresh_token"):
        raise RuntimeError("Google returned no refresh_token; try with prompt=consent again.")
    return data["refresh_token"]


def write_token_file(path, token):
    """Atomically write a token to a file with mode 0600."""
    target = Path(path)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(token + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except (OSError, ValueError):
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def main():
    """Run the local OAuth flow and print the refresh token."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-id", default=os.environ.get("CHROME_CLIENT_ID", ""))
    parser.add_argument("--client-secret", default=os.environ.get("CHROME_CLIENT_SECRET", ""))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output", type=Path, help="Write the refresh token to this file (0600)")
    args = parser.parse_args()
    client_id = args.client_id.strip()
    client_secret = args.client_secret.strip() or getpass.getpass("Client secret: ")
    if not client_id or not client_secret:
        raise RuntimeError("client ID and client secret are required.")
    redirect_uri = f"http://localhost:{args.port}/oauth2callback"
    state = secrets.token_urlsafe(20)
    auth_url = build_auth_url(client_id, redirect_uri, state)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        """Handle the loopback OAuth callback."""

        def log_message(self, fmt, *args):  # pylint: disable=arguments-differ
            """Silence access logging."""

        def do_GET(self):  # pylint: disable=invalid-name
            """Receive the authorization code and finish the flow."""
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/oauth2callback":
                self.send_error(404)
                return
            query = urllib.parse.parse_qs(parsed.query)
            error = (query.get("error") or [""])[0]
            code = (query.get("code") or [""])[0]
            if error or not code or (query.get("state") or [""])[0] != state:
                result["error"] = error or "invalid callback"
                body = b"<h1>Authorization failed. You can close this window.</h1>"
            else:
                try:
                    result["refresh_token"] = exchange_code(
                        client_id, client_secret, code, redirect_uri
                    )
                    body = b"<h1>Authorization complete. You can close this window.</h1>"
                except RuntimeError as exc:
                    result["error"] = str(exc)
                    body = f"<h1>{html.escape(str(exc))}</h1>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            threading_stop[0] = True

    threading_stop = [False]
    print("Open this URL in a browser and approve access:", flush=True)
    print(auth_url, flush=True)
    server = HTTPServer(("127.0.0.1", args.port), Handler)
    server.timeout = 1
    while not threading_stop[0]:
        server.handle_request()
    server.server_close()
    if result.get("error"):
        print(f"OAuth failed: {result['error']}", file=sys.stderr)
        return 1
    if args.output:
        write_token_file(args.output, result["refresh_token"])
        print(f"Refresh token written to {args.output}")
    else:
        print(result["refresh_token"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
