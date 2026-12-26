"""HTTP server and static frontend."""

import argparse
import contextlib
import json
import re
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import __version__, sites
from .auth import AuthManager
from .config import CONFIG_FILE, CONFIG_VERSION, load_config
from .inbox import Inbox

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_REQUEST_BODY = 1024 * 1024
SECURITY_HEADERS = (
    (
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https: http:; "
        "connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
    ),
    ("X-Frame-Options", "DENY"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
)
_TEMPLATE_PLACEHOLDER = re.compile(
    r"__(?:PRESETS_JSON|DEFAULT_PRESETS_JSON|SITES_JSON|PAGE_SIZE_JSON|"
    r"JOBS_PAGE_SIZE_JSON|APP_VERSION|AUTH_JSON)__"
)
STATIC_GET_ROUTES = {
    "/app.css": ("text/css; charset=utf-8", "app.css"),
    "/app.js": ("application/javascript; charset=utf-8", "app.js"),
    "/favicon.ico": ("image/png", "icon.png"),
    "/favicon.png": ("image/png", "icon.png"),
    "/manifest.webmanifest": ("application/manifest+json; charset=utf-8", "manifest.webmanifest"),
    "/sw.js": ("application/javascript; charset=utf-8", "sw.js"),
    "/icon-192.png": ("image/png", "icon-192.png"),
    "/icon-512.png": ("image/png", "icon-512.png"),
}


def _json_for_script(value):
    """Serialize JSON so it cannot terminate or confuse an inline script tag."""
    text = json.dumps(value)
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _inject_template(template, replacements):
    """Substitute template placeholders in one pass without rescanning values."""
    return _TEMPLATE_PLACEHOLDER.sub(
        lambda match: replacements.get(match.group(0), match.group(0)), template
    )


def _origin_from_url(value):
    """Return a normalized (scheme, host, port) tuple for an HTTP URL."""
    try:
        parsed = urlparse(str(value or ""))
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None
    if scheme not in ("http", "https") or not host:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


def _origin_from_host(scheme, host_header):
    """Return a normalized origin tuple built from a Host header."""
    try:
        parsed = urlparse("//" + str(host_header or ""))
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None
    if not host:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


class Handler(BaseHTTPRequestHandler):
    """Serve the Media Inbox web UI and JSON API."""

    inbox = None
    auth = None
    cookie_header = ""
    session = None
    _extra_headers = ()

    def log_message(self, fmt, *args):  # pylint: disable=arguments-differ
        """Silence default HTTP access logging."""

    def _send_extra_headers(self):
        """Send security and per-request response headers."""
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        for name, value in getattr(self, "_extra_headers", []):
            self.send_header(name, value)

    def _send(self, code, content_type, body):
        """Send an HTTP response with headers and body."""
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._send_extra_headers()
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location):
        """Send a temporary redirect response."""
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self._send_extra_headers()
        self.end_headers()

    def _start_auth(self):
        """Prepare auth manager, session and response headers for a request."""
        self._extra_headers = []
        self.auth = AuthManager(self.inbox.config)
        self.cookie_header = self.headers.get("Cookie", "") or ""
        self.session = self.auth.verify_session(self.cookie_header) if self.auth.enabled else None

    def _refresh_session_header(self):
        if self.session:
            self._extra_headers.append(("Set-Cookie", self.auth.session_cookie(self.session)))

    def _authorize_api(self):
        """Return True when the API request is authorized, else send 401."""
        if not self.auth.enabled:
            return True
        if self.auth.api_authorized(self.headers, self.cookie_header):
            self._refresh_session_header()
            return True
        self._extra_headers.append(("WWW-Authenticate", 'Bearer realm="Media Inbox"'))
        self._send(401, "application/json", json.dumps({"error": "Authentication required."}))
        return False

    def _allowed_origins(self):
        """Return acceptable same-origin tuples for CSRF validation."""
        if self.auth.enabled:
            public = _origin_from_url(self.auth.oidc["public_url"])
            return {public} if public else set()
        host = self.headers.get("Host") or ""
        forwarded = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        schemes = (forwarded,) if forwarded in ("http", "https") else ("http", "https")
        origins = {_origin_from_host(scheme, host) for scheme in schemes}
        origins.discard(None)
        return origins

    def _csrf_allowed(self, bearer):
        """Validate Origin/Sec-Fetch-Site for cookie-authenticated POST requests."""
        if bearer:
            return True
        origin_header = self.headers.get("Origin")
        fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if origin_header is not None and _origin_from_url(origin_header) not in (
            self._allowed_origins()
        ):
            return False
        if fetch_site and fetch_site not in ("same-origin", "none"):
            return False
        if origin_header is None and not fetch_site:
            return not self.auth.enabled
        return True

    def _read_json_object(self):
        """Read and validate the JSON object request body, or send an error."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self._send(400, "application/json", json.dumps({"error": "Invalid Content-Length."}))
            return None
        if length < 0:
            self._send(400, "application/json", json.dumps({"error": "Invalid Content-Length."}))
            return None
        if length > MAX_REQUEST_BODY:
            self.close_connection = True
            self._send(413, "application/json", json.dumps({"error": "Request body is too large."}))
            return None
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, UnicodeDecodeError) as error:
            self._send(400, "application/json", json.dumps({"error": f"Invalid JSON: {error}"}))
            return None
        if not isinstance(body, dict):
            self._send(
                400,
                "application/json",
                json.dumps({"error": "Request body must be a JSON object."}),
            )
            return None
        return body

    def _handle_logout_post(self):
        """Clear session cookies and redirect to the provider end-session URL."""
        target = "/"
        if self.auth.enabled:
            token = str((self.session or {}).get("id_token") or "")
            target = self.auth.logout_url(token)
        self._extra_headers.append(("Set-Cookie", self.auth.clear_session_cookie()))
        self._extra_headers.append(("Set-Cookie", self.auth.clear_flow_cookie()))
        self._redirect(target)

    def _handle_auth_get(self, path, parsed):
        """Serve health check and OIDC auth routes."""
        if path == "/health":
            self._send(200, "text/plain; charset=utf-8", "ok\n")
        elif path == "/auth/login":
            if not self.auth.enabled:
                self._redirect("/")
                return
            next_path = parse_qs(parsed.query).get("next", ["/"])[0]
            try:
                target, flow_cookie = self.auth.login_redirect(next_path)
            except ValueError as error:
                self._send(400, "text/plain; charset=utf-8", f"Login failed: {error}\n")
                return
            self._extra_headers.append(("Set-Cookie", flow_cookie))
            self._redirect(target)
        elif path == "/auth/callback":
            if not self.auth.enabled:
                self._redirect("/")
                return
            try:
                session, next_path = self.auth.handle_callback(
                    self.cookie_header, parse_qs(parsed.query)
                )
            except ValueError as error:
                self._extra_headers.append(("Set-Cookie", self.auth.clear_flow_cookie()))
                self._send(400, "text/plain; charset=utf-8", f"Login failed: {error}\n")
                return
            self._extra_headers.append(("Set-Cookie", self.auth.session_cookie(session)))
            self._extra_headers.append(("Set-Cookie", self.auth.clear_flow_cookie()))
            self._redirect(next_path)
        elif path == "/auth/logout":
            self._extra_headers.append(("Allow", "POST"))
            self._send(405, "text/plain; charset=utf-8", "Method not allowed\n")

    def _handle_share_get(self, parsed):
        """Handle the PWA share target."""
        if self.auth.enabled and not self.session:
            self._redirect(self.auth.login_location(self.path))
            return
        self._refresh_session_header()
        query = parse_qs(parsed.query)
        shared_url = ""
        for key in ("url", "text", "title"):
            for value in query.get(key, []):
                match = re.search(r"https?://[^\s<>\"']+", value)
                if match:
                    shared_url = match.group(0).rstrip(".,);]")
                    break
            if shared_url:
                break
        if shared_url:
            self._redirect("/?url=" + quote(shared_url, safe=""))
        else:
            self._redirect("/?share_error=no-url")

    def _send_index(self):
        if self.auth.enabled and not self.session:
            self._redirect(self.auth.login_location(self.path))
            return
        self._refresh_session_header()
        presets = self.inbox.config.get("presets") or {}
        preset_list = [
            {
                "id": name,
                "label": item.get("label") or name,
                "kind": item.get("kind") or "video",
            }
            for name, item in presets.items()
        ]
        default_presets = dict(self.inbox.config.get("default_presets") or {})
        template = STATIC_DIR.joinpath("index.html").read_text(encoding="utf-8")
        replacements = {
            "__PRESETS_JSON__": _json_for_script(preset_list),
            "__DEFAULT_PRESETS_JSON__": _json_for_script(default_presets),
            "__SITES_JSON__": _json_for_script(sites.list_sites()),
            "__PAGE_SIZE_JSON__": str(int(self.inbox.config.get("page_size", 10))),
            "__JOBS_PAGE_SIZE_JSON__": str(int(self.inbox.config.get("jobs_page_size", 10))),
            "__APP_VERSION__": str(__version__),
            "__AUTH_JSON__": _json_for_script(
                {
                    "enabled": bool(self.auth.enabled),
                    "username": str((self.session or {}).get("username") or ""),
                    "name": str((self.session or {}).get("name") or ""),
                }
            ),
        }
        self._send(200, "text/html; charset=utf-8", _inject_template(template, replacements))

    def _handle_api_get(self, path, parsed):
        """Serve authenticated JSON API GET routes."""
        if not self._authorize_api():
            return
        if path == "/api/settings":
            self._send(200, "application/json", json.dumps(self.inbox.settings_snapshot()))
        elif path == "/api/sites":
            self._send(200, "application/json", json.dumps(sites.list_sites()))
        elif path == "/api/version":
            self._send(
                200,
                "application/json",
                json.dumps(
                    {
                        "version": __version__,
                        "config_version": int(
                            self.inbox.config.get("config_version", CONFIG_VERSION)
                        ),
                    }
                ),
            )
        elif path == "/api/jobs":
            query = parse_qs(parsed.query)

            def param(name, default):
                """Read a query parameter with a fallback default."""
                values = query.get(name)
                return values[0] if values else default

            self._send(
                200,
                "application/json",
                json.dumps(
                    self.inbox.snapshot(
                        active_page=param("active_page", 1),
                        history_page=param("history_page", 1),
                        page_size=param("page_size", 10),
                        q=param("q", ""),
                    )
                ),
            )
        else:
            self._send(404, "text/plain", "Not found")

    def do_GET(self):  # pylint: disable=invalid-name
        """Handle GET requests for pages and JSON endpoints."""
        parsed = urlparse(self.path)
        path = parsed.path
        self._start_auth()
        if path == "/health" or path.startswith("/auth/"):
            self._handle_auth_get(path, parsed)
            return
        if path == "/share":
            self._handle_share_get(parsed)
            return
        if path == "/":
            self._send_index()
            return
        static = STATIC_GET_ROUTES.get(path)
        if static:
            content_type, filename = static
            self._send(200, content_type, STATIC_DIR.joinpath(filename).read_bytes())
            return
        if path.startswith("/api/"):
            self._handle_api_get(path, parsed)
            return
        self._send(404, "text/plain", "Not found")

    def do_POST(self):  # pylint: disable=invalid-name,too-many-branches,too-many-statements
        """Handle POST requests for API actions."""
        route = urlparse(self.path).path
        if route not in (
            "/auth/logout",
            "/api/add",
            "/api/list",
            "/api/list-all",
            "/api/add-all",
            "/api/resolve",
            "/api/settings",
            "/api/history/clear",
            "/api/output",
            "/api/browse",
            "/api/mkdir",
            "/api/job/pause",
            "/api/job/resume",
            "/api/job/cancel",
            "/api/job/move-up",
            "/api/job/move-down",
            "/api/jobs/pause-all",
            "/api/jobs/resume-all",
            "/api/jobs/cancel-all",
            "/api/jobs/pause",
            "/api/jobs/resume",
            "/api/jobs/cancel",
            "/api/history/retry",
            "/api/history/delete",
        ):
            self._send(404, "text/plain", "Not found")
            return
        self._start_auth()
        bearer = self.auth.bearer_authorized(self.headers)
        if route == "/auth/logout":
            if not self._csrf_allowed(bearer):
                self._send(
                    403, "application/json", json.dumps({"error": "Cross-origin request rejected."})
                )
                return
            self._handle_logout_post()
            return
        if not self._authorize_api():
            return
        if not self._csrf_allowed(bearer):
            self._send(
                403, "application/json", json.dumps({"error": "Cross-origin request rejected."})
            )
            return
        body = self._read_json_object()
        if body is None:
            return
        try:
            if route == "/api/history/retry":
                result = self.inbox.retry_job(body.get("id", ""))
            elif route == "/api/history/delete":
                result = self.inbox.delete_history(
                    body.get("id", ""), bool(body.get("delete_files"))
                )
            elif route == "/api/job/move-up":
                result = self.inbox.move_job(body.get("id", ""), -1)
            elif route == "/api/job/move-down":
                result = self.inbox.move_job(body.get("id", ""), 1)
            elif route == "/api/settings":
                result = self.inbox.save_settings(body)
            elif route == "/api/resolve":
                page = body.get("page")
                page_size = body.get("page_size")
                result = self.inbox.resolve_url(
                    body.get("url", ""),
                    page=int(page) if page is not None else None,
                    page_size=int(page_size) if page_size is not None else None,
                )
            elif route == "/api/job/pause":
                result = self.inbox.pause_job(body.get("id", ""))
            elif route == "/api/job/resume":
                result = self.inbox.resume_job(body.get("id", ""))
            elif route == "/api/job/cancel":
                result = self.inbox.cancel_job(body.get("id", ""))
            elif route == "/api/jobs/pause":
                result = self.inbox.apply_jobs(body.get("ids"), self.inbox.pause_job)
            elif route == "/api/jobs/resume":
                result = self.inbox.apply_jobs(body.get("ids"), self.inbox.resume_job)
            elif route == "/api/jobs/cancel":
                result = self.inbox.apply_jobs(body.get("ids"), self.inbox.cancel_job)
            elif route == "/api/jobs/pause-all":
                result = self.inbox.pause_all()
            elif route == "/api/jobs/resume-all":
                result = self.inbox.resume_all()
            elif route == "/api/jobs/cancel-all":
                result = self.inbox.cancel_all()
            elif route == "/api/browse":
                result = self.inbox.browse_dirs(body.get("path"), base=body.get("base"))
            elif route == "/api/mkdir":
                result = self.inbox.make_dir(
                    body.get("path"), body.get("name", ""), base=body.get("base")
                )
            elif route == "/api/output":
                value = body.get("output_path", body.get("output_dir", ""))
                output_dir = self.inbox.set_output_dir(value, base=body.get("output_base"))
                result = {
                    "output_dir": output_dir,
                    "output_base": self.inbox.config.get("output_base", ""),
                    "output_path": self.inbox.config.get("output_path", ""),
                }
            elif route == "/api/list":
                page = body.get("page")
                page_size = body.get("page_size")
                page_arg = int(page) if page is not None else None
                size_arg = int(page_size) if page_size is not None else None
                target = body.get("url", "")
                result = self.inbox.list_page(target, page_arg, size_arg)
            elif route == "/api/list-all":
                target = (body.get("url") or "").strip()
                result = self.inbox.list_all(target)
            elif route == "/api/add-all":
                result = self.inbox.add_sxypix_all(
                    body.get("url", ""), body.get("subfolder", ""), body.get("preset")
                )
            elif route == "/api/history/clear":
                result = self.inbox.clear_history()
            else:
                result = self.inbox.add(
                    body.get("url", ""), body.get("subfolder", ""), body.get("preset")
                )
            self._send(200, "application/json", json.dumps(result))
        except (ValueError, RuntimeError, TypeError) as error:
            self._send(400, "application/json", json.dumps({"error": str(error)}))


def main():
    """Parse arguments, start the inbox and serve HTTP requests."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", default=str(CONFIG_FILE), help="Config file (default: %(default)s)"
    )
    parser.add_argument("--port", type=int, help="Port to listen on (overrides config)")
    parser.add_argument(
        "--host", default="127.0.0.1", help="Address to listen on (default: %(default)s)"
    )
    parser.add_argument("--version", action="version", version=f"Media Inbox {__version__}")
    args = parser.parse_args()
    config = load_config(args.config)
    port = args.port or int(config.get("port", 8787))
    config_dir = Path(args.config).expanduser().with_name("history.json").parent
    history_file = config_dir / "history.json"
    queue_file = config_dir / "queue.json"
    inbox = Inbox(config, history_file=history_file, config_path=args.config, queue_file=queue_file)
    Handler.inbox = inbox
    server = ThreadingHTTPServer((args.host, port), Handler)
    print(
        f"Media Inbox {__version__} listening on http://{args.host}:{port}/ "
        f"(output: {inbox.output_dir})",
        flush=True,
    )

    def _handle_stop(_signum, _frame):
        """Exit cleanly on SIGTERM so Docker stops the container quickly."""
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_stop)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
