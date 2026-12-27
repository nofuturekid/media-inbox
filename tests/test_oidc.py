"""Sign-in with an external provider, against a small provider made for these tests."""

import base64
import hashlib
import json
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import Database
from media_inbox.oidc import safe_target

from .test_app import PASSWORD, other


class Provider(ThreadingHTTPServer):
    """Hands out codes for whoever is set as ``person`` and checks what the app sends."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), ProviderHandler)
        self.issuer = f"http://127.0.0.1:{self.server_port}/app/"
        self.person: dict[str, Any] = {
            "sub": "s-1", "name": "Sam Example", "preferred_username": "sam", "groups": ["family"],
        }  # fmt: skip
        self.changes: dict[str, Any] = {}
        self.codes: dict[str, dict[str, str]] = {}
        self.working = True

    def sign_in(self, url: str) -> str:
        """Do what the browser and the person would do; return the address of the way back."""
        query = dict(parse_qsl(urlsplit(url).query))
        assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
        code = f"code-{len(self.codes)}"
        self.codes[code] = query
        back = urlsplit(query["redirect_uri"])
        return f"{back.path}?code={code}&state={query['state']}"


class ProviderHandler(BaseHTTPRequestHandler):
    server: Provider

    def do_GET(self) -> None:
        issuer = self.server.issuer
        if not self.server.working or not self.path.endswith("openid-configuration"):
            return self.answer(500, {})
        self.answer(
            200,
            {
                "issuer": issuer,
                "authorization_endpoint": issuer + "authorize",
                "token_endpoint": issuer + "token",
                "token_endpoint_auth_methods_supported": ["client_secret_basic"],
            },
        )

    def do_POST(self) -> None:
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        query = self.server.codes.pop(form["code"][0], None)
        login = base64.b64encode(b"inbox:secret").decode()
        digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if (
            query is None
            or self.headers["Authorization"] != f"Basic {login}"
            or query["code_challenge"] != challenge
            or form["redirect_uri"][0] != query["redirect_uri"]
        ):
            return self.answer(400, {"error": "invalid_grant"})
        claims = {
            "iss": self.server.issuer, "aud": "inbox", "exp": time.time() + 60,
            "nonce": query["nonce"], "auth_time": int(time.time()),
            **self.server.person, **self.server.changes,
        }  # fmt: skip
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
        self.answer(200, {"access_token": "x", "id_token": f"e30.{body}.sig"})

    def answer(self, status: int, data: dict[str, Any]) -> None:
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, *_: Any) -> None:
        pass


@pytest.fixture
def provider() -> Iterator[Provider]:
    server = Provider()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.fixture
def admin(config: Config, db: Database, provider: Provider) -> Iterator[TestClient]:
    with TestClient(create_app(config), follow_redirects=False) as client:
        client.put("/api/login", json={"mode": "password", "password": PASSWORD})
        body = {"issuer": provider.issuer, "client_id": "inbox", "client_secret": "secret"}
        answer = client.put("/api/oidc", json={**body, "groups": ["family"]})
        assert answer.status_code == 200, answer.text
        yield client


def browser(client: TestClient) -> TestClient:
    result = other(client)
    result.follow_redirects = False
    return result


def sign_in(client: TestClient, provider: Provider, target: str = "/") -> str:
    """Sign in completely and return where the browser ends up."""
    start = client.get("/api/oidc/start", params={"target": target})
    return client.get(provider.sign_in(start.headers["Location"])).headers["Location"]


def test_new_member_of_an_allowed_group(admin: TestClient, provider: Provider) -> None:
    sam = browser(admin)
    assert sam.get("/api/login").json()["oidc"] == "Authentik"
    assert sign_in(sam, provider, "/share?text=https://a.example/x%20y&title=T") == (
        "/share?text=https://a.example/x%20y&title=T"
    )
    me = sam.get("/api/me").json()
    assert (me["user"]["username"], me["user"]["name"]) == ("sam", "Sam Example")
    assert me["linked"]
    assert not me["user"]["is_admin"] and not me["user"]["has_password"]
    # The same person again, with another name: still the same user.
    provider.person |= {"name": "Samuel", "preferred_username": "other", "groups": []}
    again = browser(admin)
    sign_in(again, provider)
    assert again.get("/api/me").json()["user"]["id"] == me["user"]["id"]


def test_names_are_never_used_to_find_a_user(admin: TestClient, provider: Provider) -> None:
    admin.post("/api/users", json={"username": "Sam", "password": PASSWORD})
    for subject, wanted, expected in (
        ("s-2", "SAM", "SAM2"), ("s-3", "admin", "admin2"), ("s-4", "", "sam.example"),
        ("s-5", "Sam  Example ", "sam.example2"), ("s-6", "sam@mail.example", "sam@mail.example"),
    ):  # fmt: skip
        provider.person |= {"sub": subject, "preferred_username": wanted}
        visitor = browser(admin)
        assert sign_in(visitor, provider) == "/"
        user = visitor.get("/api/me").json()["user"]
        assert user["username"] == expected and not user["is_admin"]
        assert user["name"] == "Sam Example"


def test_strangers_are_refused(admin: TestClient, provider: Provider) -> None:
    provider.person["groups"] = ["others"]
    stranger = browser(admin)
    assert sign_in(stranger, provider, "/history") == "/history?signin=unknown"
    assert stranger.get("/api/me").status_code == 401
    assert len(admin.get("/api/users").json()) == 1


def test_linking_an_existing_account(admin: TestClient, provider: Provider, db: Database) -> None:
    provider.person["groups"] = []
    db.run("UPDATE devices SET fresh_until = 0")
    assert admin.post("/api/oidc/link", json={}).headers["X-Confirm"] == "password"
    admin.post("/api/confirm", json={"password": PASSWORD})
    url = admin.post("/api/oidc/link", json={"target": "/settings/general"}).json()["url"]
    back = provider.sign_in(url)
    # Another signed-in browser cannot complete it.
    assert browser(admin).get(back).headers["Location"] == "/?signin=expired"
    url = admin.post("/api/oidc/link", json={"target": "/settings/general"}).json()["url"]
    answer = admin.get(provider.sign_in(url))
    assert answer.headers["Location"] == "/settings/general?signin=linked"
    phone = browser(admin)
    sign_in(phone, provider)
    assert phone.get("/api/me").json()["user"]["is_admin"]
    # An identity belongs to one user only.
    admin.post("/api/users", json={"username": "Kim", "password": PASSWORD})
    kim = browser(admin)
    kim.post("/api/login", json={"username": "Kim", "password": PASSWORD})
    url = kim.post("/api/oidc/link", json={}).json()["url"]
    assert kim.get(provider.sign_in(url)).headers["Location"] == "/?signin=taken"
    admin.delete("/api/oidc/link")
    assert not admin.get("/api/me").json()["linked"]


def test_confirming_without_a_password(admin: TestClient, provider: Provider, db: Database) -> None:
    sam = browser(admin)
    provider.changes["auth_time"] = int(time.time()) - 3600
    sign_in(sam, provider)
    # An old session at the provider signs in, but does not allow sensitive changes.
    token = {"name": "script"}
    assert sam.post("/api/devices/tokens", json=token).status_code == 403
    for code, changes in (
        ("unconfirmed", {}),
        ("unconfirmed", {"auth_time": None}),
        ("unconfirmed", {"auth_time": int(time.time()), "sub": "s-9"}),
        ("confirmed", {"auth_time": int(time.time())}),
    ):
        provider.changes |= {"sub": "s-1", **changes}
        url = sam.post("/api/oidc/confirm", json={"target": "/settings/devices"}).json()["url"]
        assert "prompt=login" in url and "max_age=0" in url
        location = sam.get(provider.sign_in(url)).headers["Location"]
        assert location == f"/settings/devices?signin={code}"
        expected = 200 if code == "confirmed" else 403
        assert sam.post("/api/devices/tokens", json=token).status_code == expected
    assert sam.delete("/api/oidc/link").status_code == 400  # They could not sign in any more.
    assert admin.post("/api/oidc/confirm", json={}).status_code == 400


def test_answers_are_checked(admin: TestClient, provider: Provider) -> None:
    for changes in (
        {"iss": "https://evil.example/"}, {"aud": "other"}, {"aud": ["inbox", "other"]},
        {"exp": time.time() - 600}, {"nonce": "other"}, {"sub": ""}, {"sub": None},
    ):  # fmt: skip
        provider.changes = changes
        visitor = browser(admin)
        assert sign_in(visitor, provider) == "/?signin=provider", changes
        assert visitor.get("/api/me").status_code == 401


def test_each_answer_counts_once_and_for_one_browser(admin: TestClient, provider: Provider) -> None:
    visitor = browser(admin)
    back = provider.sign_in(visitor.get("/api/oidc/start").headers["Location"])
    assert browser(admin).get(back).headers["Location"] == "/?signin=expired"
    assert visitor.get(back).headers["Location"] == "/?signin=expired"
    back = provider.sign_in(visitor.get("/api/oidc/start").headers["Location"])
    state = back.split("&state=")[1]
    canceled = visitor.get(f"/api/oidc/callback?error=access_denied&state={state}")
    assert canceled.headers["Location"] == "/?signin=canceled"
    assert visitor.get("/api/me").status_code == 401


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/", "//evil.example/", "/\\evil.example", "\\\\evil.example", "evil",
        "/api/oidc/start", "javascript:alert(1)", "/a\nb", "/a\tb", "", "/" + "a" * 5000,
        " //evil.example",
    ],
)  # fmt: skip
def test_only_internal_targets(target: str) -> None:
    assert safe_target(target) == "/"


def test_internal_targets() -> None:
    for target in ("/", "/settings/general", "/share?url=https://a.example/%5C&text=//b#c"):
        assert safe_target(target) == target


def test_disabled_users_stay_out(admin: TestClient, provider: Provider) -> None:
    sam = browser(admin)
    sign_in(sam, provider)
    user = sam.get("/api/me").json()["user"]["id"]
    admin.patch(f"/api/users/{user}", json={"disabled": True})
    assert sign_in(sam, provider) == "/?signin=disabled"
    assert sam.get("/api/me").status_code == 401


def test_configuration(admin: TestClient, provider: Provider, db: Database) -> None:
    shown = admin.get("/api/oidc").json()
    assert shown.pop("has_secret") and "secret" not in str(shown)
    assert shown["redirect_uri"] == "http://testserver/api/oidc/callback"
    body = {"issuer": provider.issuer, "client_id": "inbox"}
    assert admin.put("/api/oidc", json=body).status_code == 200
    assert json.loads(db.one("SELECT value FROM settings WHERE key = 'oidc'")["value"])[
        "client_secret"
    ] == "secret"  # fmt: skip
    for issuer in ("http://auth.example/", "nonsense", provider.issuer + "other/"):
        assert admin.put("/api/oidc", json={**body, "issuer": issuer}).status_code == 400
    sam = browser(admin)
    sam.post("/api/login", json={"username": "admin", "password": PASSWORD})
    db.run("UPDATE devices SET fresh_until = 0")
    assert sam.put("/api/oidc", json=body).status_code == 403
    assert admin.delete("/api/oidc").status_code == 403


def test_broken_provider_does_not_lock_anybody_out(
    admin: TestClient, provider: Provider, config: Config
) -> None:
    provider.working = False
    visitor = browser(admin)
    start = visitor.get("/api/oidc/start?target=/history")
    assert start.headers["Location"] == "/history?signin=provider"
    login = {"username": "admin", "password": PASSWORD}
    assert visitor.post("/api/login", json=login).status_code == 200
    # The command works on a running server and with any configuration.
    command = [sys.executable, "-m", "media_inbox", "--config-dir", str(config.config_dir)]
    subprocess.run([*command, "login-off"], check=True, timeout=30)
    assert browser(admin).get("/api/me").json()["login"] == "off"


def test_command_helps_even_with_an_unusable_config_file(admin: TestClient, config: Config) -> None:
    (config.config_dir / "config.toml").write_text("this is not = = toml")
    command = [sys.executable, "-m", "media_inbox", "--config-dir", str(config.config_dir)]
    subprocess.run([*command, "login-off"], check=True, timeout=30)
    assert browser(admin).get("/api/me").json()["login"] == "off"
