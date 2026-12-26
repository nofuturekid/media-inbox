import http.client
import json
import re
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from media_inbox import __version__
from media_inbox.auth import AuthManager
from media_inbox.config import CONFIG_VERSION, default_config
from media_inbox.inbox import Inbox
from media_inbox.web import MAX_REQUEST_BODY, Handler


def wait_until(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = default_config()
        self.config.update(
            {
                "bases": {"default": {"label": "Downloads", "path": str(self.root / "downloads")}},
                "output_base": "default",
                "output_path": "",
                "parallel_jobs": 1,
                "port": 0,
            }
        )
        self.config_path = self.root / "config.json"
        self.config_path.write_text(json.dumps(self.config, indent=2))
        real_getaddrinfo = socket.getaddrinfo
        public_records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

        def fake_getaddrinfo(host, port, *args, **kwargs):
            if host == "example.test":
                return public_records
            return real_getaddrinfo(host, port, *args, **kwargs)

        self.dns_patch = mock.patch.object(socket, "getaddrinfo", side_effect=fake_getaddrinfo)
        self.dns_patch.start()
        self.addCleanup(self.dns_patch.stop)

        def fake_runner(inbox, job_id, url, subfolder="", preset=""):
            inbox.update(job_id, status="error", message="test")

        self.runner_patch = mock.patch.object(Inbox, "run_ytdlp", fake_runner)
        self.runner_patch.start()
        self.addCleanup(self.runner_patch.stop)

        self.inbox = Inbox(
            self.config,
            history_file=self.root / "history.json",
            queue_file=self.root / "queue.json",
            config_path=self.config_path,
        )
        Handler.inbox = self.inbox
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path, headers=None):
        try:
            request = urllib.request.Request(self.base + path, headers=headers or {})
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            body = error.read()
            headers = error.headers
            code = error.code
            error.close()
            return code, headers, body

    def get_no_redirect(self, path, headers=None):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(NoRedirect())
        request = urllib.request.Request(self.base + path, headers=headers or {})
        try:
            with opener.open(request, timeout=5) as response:
                return response.status, response.headers
        except urllib.error.HTTPError as error:
            headers = error.headers
            code = error.code
            error.close()
            return code, headers

    def post(self, path, data, headers=None):
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        request = urllib.request.Request(
            self.base + path,
            json.dumps(data).encode(),
            request_headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            body = json.load(error)
            code = error.code
            error.close()
            return code, body

    def post_no_redirect(self, path, data=b"", headers=None):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(NoRedirect())
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers or {}, method="POST"
        )
        try:
            with opener.open(request, timeout=5) as response:
                return response.status, response.headers
        except urllib.error.HTTPError as error:
            headers = error.headers
            code = error.code
            error.close()
            return code, headers

    def test_app_script_element_ids_exist_in_index(self):
        _status, _headers, html_body = self.get("/")
        _status, _headers, script_body = self.get("/app.js")
        html = html_body.decode()
        script = script_body.decode()
        ids = set(re.findall(r'\$\("([^"]+)"\)', script))
        missing = sorted(element_id for element_id in ids if f'id="{element_id}"' not in html)
        self.assertEqual(missing, [])
        self.assertIn('id="help-popover"', html)

    def test_static_pages_and_404(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        text = body.decode()
        self.assertIn("window.__PRESETS__", text)
        self.assertIn("window.__SITES__", text)
        self.assertIn('id="settings-modal"', text)
        self.assertIn('id="confirm-modal"', text)
        self.assertIn('id="pick-preset"', text)
        self.assertIn('id="pick-subfolder"', text)
        self.assertIn('id="logout-open"', text)
        self.assertIn("window.__AUTH__", text)
        self.assertIn(f"v{__version__}", text)
        self.assertNotIn("__PRESETS_JSON__", text)
        self.assertNotIn("__APP_VERSION__", text)
        self.assertNotIn("__AUTH_JSON__", text)

        status, headers, body = self.get("/app.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers["Content-Type"])
        self.assertGreater(len(body), 1000)

        status, headers, body = self.get("/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertGreater(len(body), 1000)
        script = body.decode()
        self.assertIn(r"a.rel=\"noopener\"", script)
        self.assertIn("width=560,height=700", script)
        self.assertIn('params.get("subfolder")', script)
        self.assertIn("pick-subfolder", script)
        self.assertIn("updateAuthDependentState", script)
        self.assertIn("function authInitials", script)
        self.assertIn("window.__AUTH__ && window.__AUTH__.enabled", script)
        self.assertIn("Ask in picker", script)
        self.assertIn("function openSinglePicker", script)
        self.assertIn('class="settings-group auth-dependent"', text)

        status, _headers, body = self.get("/api/version")
        self.assertEqual(status, 200)
        version = json.loads(body)
        self.assertEqual(version["version"], __version__)
        self.assertEqual(version["config_version"], CONFIG_VERSION)

        status, _headers, body = self.get("/api/sites")
        self.assertEqual(status, 200)
        site_list = json.loads(body)
        self.assertEqual([item["id"] for item in site_list], ["sxypix", "xnxx", "yt_dlp"])
        self.assertEqual(site_list[0]["preset_group"], "gallery")

        self.assertIn('rel="manifest"', text)
        status, headers, body = self.get("/favicon.png")
        self.assertEqual(status, 200)
        self.assertIn("image/png", headers["Content-Type"])
        status, headers, body = self.get("/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn("manifest", headers["Content-Type"])
        manifest = json.loads(body)
        self.assertEqual(manifest["share_target"]["action"], "/share")
        self.assertEqual([icon["sizes"] for icon in manifest["icons"]], ["192x192", "512x512"])
        self.assertEqual(self.get("/icon-192.png")[0], 200)
        self.assertEqual(self.get("/icon-512.png")[0], 200)
        status, headers, _body = self.get("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])

        status, headers = self.get_no_redirect(
            "/share?title=Clip&text=Watch%20https%3A%2F%2Fexample.test%2Fwatch%3Fv%3D1"
        )
        self.assertEqual(status, 303)
        self.assertEqual(
            headers["Location"],
            "/?url=https%3A%2F%2Fexample.test%2Fwatch%3Fv%3D1",
        )
        status, headers = self.get_no_redirect("/share?text=no%20link")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/?share_error=no-url")

        status, _headers, _body = self.get("/does-not-exist")
        self.assertEqual(status, 404)

    def test_optional_auth_protects_routes_and_accepts_bearer(self):
        self.inbox.config["auth"] = {
            "enabled": True,
            "public_url": "https://media-inbox.example.test",
            "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
            "oidc_client_id": "client",
            "oidc_client_secret": "secret",
            "oidc_allowed_groups": [],
            "oidc_allowed_users": [],
            "session_days": 30,
            "session_secret": "test-session-secret",
            "api_token": "test-api-token",
        }
        status, _headers, _body = self.get("/api/sites")
        self.assertEqual(status, 401)
        status, _headers, body = self.get(
            "/api/sites", headers={"Authorization": "Bearer test-api-token"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)[0]["id"], "sxypix")
        status, _headers, body = self.get("/health")
        self.assertEqual(status, 200)
        self.assertEqual(body.strip(), b"ok")

        status, headers = self.get_no_redirect("/")
        self.assertEqual(status, 303)
        self.assertTrue(headers["Location"].startswith("/auth/login?next=%2F"))
        status, headers = self.get_no_redirect("/share?url=https%3A%2F%2Fexample.test%2Fv")
        self.assertEqual(status, 303)
        self.assertIn("next=%2Fshare%3Furl%3D", headers["Location"])

        manager = AuthManager(self.inbox.config)
        cookie = manager.session_cookie(
            {"sub": "u1", "username": "alice", "name": "Alice", "id_token": "id-token-value"}
        )
        cookie_header = cookie.split(";")[0]
        status, headers, body = self.get("/", headers={"Cookie": cookie_header})
        self.assertEqual(status, 200)
        self.assertIn("Set-Cookie", headers)
        self.assertIn(b"Media Inbox", body)
        self.assertIn(b'"enabled": true', body)
        self.assertIn(b'"username": "alice"', body)
        self.assertIn(b'"name": "Alice"', body)

        status, headers, body = self.get("/api/settings", headers={"Cookie": cookie_header})
        self.assertEqual(status, 200)
        settings = json.loads(body)
        self.assertTrue(settings["auth"]["enabled"])
        self.assertNotIn("session_secret", settings["auth"])
        self.assertTrue(settings["auth"]["oidc_client_secret_set"])

        status, headers = self.get_no_redirect("/auth/logout", headers={"Cookie": cookie_header})
        self.assertEqual(status, 405)
        self.assertNotIn("Max-Age=0", headers.get("Set-Cookie", ""))
        self.assertNotIn("Location", headers)
        status, headers = self.post_no_redirect(
            "/auth/logout",
            headers={"Cookie": cookie_header, "Origin": "https://evil.example.test"},
        )
        self.assertEqual(status, 403)
        self.assertNotIn("Max-Age=0", headers.get("Set-Cookie", ""))
        self.assertNotIn("Location", headers)

        with mock.patch.object(
            AuthManager,
            "discovery",
            return_value={"end_session_endpoint": "https://auth.example.test/end-session/"},
        ):
            status, headers = self.post_no_redirect(
                "/auth/logout",
                headers={
                    "Cookie": cookie_header,
                    "Origin": "https://media-inbox.example.test",
                },
            )
        self.assertEqual(status, 303)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertIn("https://auth.example.test/end-session/", headers["Location"])
        self.assertIn("id_token_hint=id-token-value", headers["Location"])
        self.assertIn("post_logout_redirect_uri=", headers["Location"])

    def _enable_auth_cookie(self):
        self.inbox.config["auth"] = {
            "enabled": True,
            "public_url": "https://media-inbox.example.test",
            "oidc_issuer": "https://auth.example.test/application/o/media-inbox/",
            "oidc_client_id": "client",
            "oidc_client_secret": "secret",
            "oidc_allowed_groups": [],
            "oidc_allowed_users": [],
            "session_days": 30,
            "session_secret": "test-session-secret",
            "api_token": "test-api-token",
        }
        manager = AuthManager(self.inbox.config)
        cookie = manager.session_cookie(
            {"sub": "u1", "username": "alice", "name": "Alice", "id_token": "id-token-value"}
        )
        return cookie.split(";")[0]

    def test_csrf_origin_protection_for_cookie_posts(self):
        cookie_header = self._enable_auth_cookie()
        status, result = self.post(
            "/api/settings",
            {"page_size": 25},
            headers={
                "Cookie": cookie_header,
                "Origin": "https://evil.example.test",
            },
        )
        self.assertEqual(status, 403)
        self.assertIn("Cross-origin", result["error"])
        self.assertEqual(self.inbox.config["page_size"], 10)

        status, result = self.post(
            "/api/settings",
            {"page_size": 25},
            headers={"Cookie": cookie_header, "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.inbox.config["page_size"], 10)

        status, result = self.post(
            "/api/settings",
            {"page_size": 25},
            headers={"Cookie": cookie_header},
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.inbox.config["page_size"], 10)

        status, result = self.post(
            "/api/settings",
            {"page_size": 25},
            headers={
                "Cookie": cookie_header,
                "Origin": "https://media-inbox.example.test",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["page_size"], 25)

        status, result = self.post(
            "/api/settings",
            {"page_size": 50},
            headers={
                "Cookie": cookie_header,
                "Sec-Fetch-Site": "same-origin",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["page_size"], 50)

        status, result = self.post(
            "/api/settings",
            {"page_size": 100},
            headers={"Authorization": "Bearer test-api-token"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["page_size"], 100)

        status, result = self.post(
            "/api/settings",
            {"page_size": 0},
            headers={
                "Origin": "https://evil.example.test",
            },
        )
        self.assertEqual(status, 401)
        self.assertEqual(self.inbox.config["page_size"], 100)

        self.inbox.config["auth"]["enabled"] = False
        status, _result = self.post(
            "/api/settings",
            {"page_size": 10},
            headers={"Origin": "https://evil.example.test"},
        )
        self.assertEqual(status, 403)
        status, result = self.post(
            "/api/settings",
            {"page_size": 10},
            headers={"Origin": f"{self.base}"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["page_size"], 10)
        status, headers = self.post_no_redirect("/auth/logout")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/")
        self.assertIn("Max-Age=0", headers["Set-Cookie"])

    def test_security_headers(self):
        for path in ("/", "/app.css", "/api/sites"):
            status, headers, _body = self.get(path)
            self.assertEqual(status, 200, path)
            csp = headers["Content-Security-Policy"]
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertIn("script-src 'self' 'unsafe-inline'", csp)
            img_directive = next(
                part.strip() for part in csp.split(";") if part.strip().startswith("img-src ")
            )
            img_tokens = img_directive.split()
            self.assertIn("https:", img_tokens)
            self.assertIn("http:", img_tokens)
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        status, headers = self.get_no_redirect("/share?text=no-link")
        self.assertEqual(status, 303)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_inline_json_escaping_and_single_pass_injection(self):
        label = "__APP_VERSION__ __SITES_JSON__ </script><script>alert(1)</script>"
        self.inbox.config["presets"] = {
            "p1": {"label": label, "kind": "video", "format": "best"},
        }
        self.inbox.config["default_presets"] = {"video": "p1"}
        status, _headers, body = self.get("/")
        self.assertEqual(status, 200)
        text = body.decode()
        self.assertNotIn("</script><script>alert(1)</script>", text)
        match = re.search(r"window\.__PRESETS__ = (.*);\n", text)
        self.assertIsNotNone(match)
        presets = json.loads(match.group(1))
        self.assertEqual(presets[0]["label"], label)
        default_match = re.search(r"window\.__DEFAULT_PRESETS__ = (.*);\n", text)
        self.assertIsNotNone(default_match)
        self.assertEqual(json.loads(default_match.group(1)), {"video": "p1"})

    def test_post_body_validation(self):
        status, result = self.post("/api/settings", [])
        self.assertEqual(status, 400)
        self.assertIn("JSON object", result["error"])

        request = urllib.request.Request(
            self.base + "/api/settings",
            b"{not-json",
            {"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

        port = self.server.server_address[1]
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.putrequest("POST", "/api/settings")
            connection.putheader("Content-Length", "-1")
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
        finally:
            connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.putrequest("POST", "/api/settings")
            connection.putheader("Content-Length", str(MAX_REQUEST_BODY + 1))
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 413)
            response.read()
        finally:
            connection.close()

    def test_site_validation_value_error_is_controlled_400(self):
        with mock.patch.object(
            self.inbox, "resolve_url", side_effect=ValueError("Unsupported site URL")
        ):
            status, result = self.post("/api/resolve", {"url": "https://evil.example.test/x"})
        self.assertEqual(status, 400)
        self.assertIn("Unsupported site URL", result["error"])

    def test_service_worker_does_not_cache_authenticated_shell(self):
        status, _headers, body = self.get("/sw.js")
        self.assertEqual(status, 200)
        script = body.decode()
        shell = re.search(r"const SHELL = \[(.*?)\];", script, re.S)
        self.assertIsNotNone(shell)
        self.assertNotIn('"/"', shell.group(1))
        self.assertIn('"/app.css"', shell.group(1))
        self.assertIn("/auth/logout", script)
        self.assertIn("/auth/login", script)
        self.assertIn("caches.delete", script)
        self.assertNotIn('caches.match("/")', script)

    def test_settings_partial_updates(self):
        status, _headers, body = self.get("/api/settings")
        self.assertEqual(status, 200)
        settings = json.loads(body)
        self.assertIn("video", self.inbox.config["presets"])
        self.assertEqual(settings["page_size"], 10)
        self.assertEqual(settings["version"], __version__)
        self.assertEqual(settings["config_version"], CONFIG_VERSION)

        status, result = self.post(
            "/api/settings",
            {
                "page_size": 25,
                "jobs_page_size": 0,
                "clean_names": False,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["page_size"], 25)
        self.assertEqual(result["jobs_page_size"], 0)
        self.assertFalse(result["clean_names"])
        self.assertEqual(set(result["presets"]), set(self.inbox.config["presets"]))

        status, result = self.post(
            "/api/settings",
            {
                "presets": {
                    "single": {"label": "Single", "format": "best"},
                }
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(list(result["presets"]), ["single"])
        self.assertEqual(result["default_presets"], {"video": "single"})
        self.assertEqual(result["page_size"], 25)

        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["page_size"], 25)
        self.assertNotIn("presets", saved)
        self.assertNotIn("default_preset", saved)
        presets_saved = json.loads((self.root / "presets.json").read_text())
        self.assertEqual(presets_saved["schema_version"], 2)
        self.assertEqual(list(presets_saved["presets"]), ["single"])
        self.assertEqual(presets_saved["default_presets"], {"video": "single"})

        status, error = self.post("/api/settings", {"presets": {"bad id": {"format": "best"}}})
        self.assertEqual(status, 400)
        self.assertIn("preset id", error["error"])

    def test_browse_mkdir_and_output_dir(self):
        downloads = self.root / "downloads"
        (downloads / "Visible").mkdir(parents=True)
        (downloads / ".hidden").mkdir()
        (downloads / "second").mkdir()

        status, result = self.post("/api/browse", {"base": "default", "path": ""})
        self.assertEqual(status, 200)
        self.assertEqual(result["base"], "default")
        self.assertEqual(result["path"], str(downloads.resolve()))
        self.assertEqual(result["relative"], "")
        self.assertEqual([item["name"] for item in result["dirs"]], ["second", "Visible"])
        status, result = self.post("/api/browse", {"base": "default", "path": "Visible"})
        self.assertEqual(status, 200)
        self.assertEqual(result["relative"], "Visible")
        self.assertEqual(result["parent"], str(downloads.resolve()))

        status, result = self.post(
            "/api/mkdir",
            {
                "base": "default",
                "path": str(downloads),
                "name": "NewFolder",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(Path(result["path"]).is_dir())
        status, error = self.post(
            "/api/mkdir",
            {
                "base": "default",
                "path": str(downloads),
                "name": "NewFolder",
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("already exists", error["error"])

        status, result = self.post(
            "/api/browse",
            {
                "base": "default",
                "path": "missing",
            },
        )
        self.assertEqual(status, 400)

        status, result = self.post(
            "/api/output",
            {
                "output_base": "default",
                "output_path": "new-output",
            },
        )
        self.assertEqual(status, 200)
        target = downloads / "new-output"
        self.assertTrue(target.is_dir())
        self.assertEqual(self.inbox.output_dir, target.resolve())
        self.assertEqual(result["output_dir"], str(target.resolve()))
        saved = json.loads(self.config_path.read_text())
        self.assertEqual(saved["output_base"], "default")
        self.assertEqual(saved["output_path"], "new-output")
        self.assertNotIn("output_dir", saved)

    def test_add_private_url_is_rejected(self):
        status, result = self.post(
            "/api/add",
            {"url": "http://127.0.0.1/video/1", "preset": "video"},
        )
        self.assertEqual(status, 400)
        self.assertIn("not allowed", result["error"])
        self.assertEqual(self.inbox.jobs, {})

    def test_add_job_and_jobs_endpoint(self):
        status, job = self.post(
            "/api/add",
            {
                "url": "https://example.test/watch?v=web",
                "preset": "video",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(job["preset"], "video")
        self.assertTrue(
            wait_until(lambda: any(item["id"] == job["id"] for item in self.inbox.history))
        )

        status, _headers, body = self.get("/api/jobs?q=web")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(len(data["history"]), 1)
        self.assertIn("active_pages", data)

        status, error = self.post("/api/job/pause", {"id": "missing"})
        self.assertEqual(status, 400)
        self.assertIn("error", error)

        status, _headers, _body = self.get("/api/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
