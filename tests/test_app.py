from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from media_inbox import app as app_module
from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import Database

PASSWORD = "correct horse"


@pytest.fixture
def client(config: Config, db: Database) -> Iterator[TestClient]:
    db.save_setting("ytdlp_auto_update", "off")
    with TestClient(create_app(config)) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client: TestClient) -> TestClient:
    answer = client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    assert answer.status_code == 200
    return client


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def other(client: TestClient) -> TestClient:
    """A second browser on the same server."""
    return TestClient(client.app)


def test_works_without_sign_in(client: TestClient) -> None:
    me = client.get("/api/me").json()
    assert me["user"]["is_admin"] and me["login"] == "off"
    assert client.get("/api/jobs").json() == []
    assert client.patch("/api/me", json={"language": "de"}).json()["language"] == "de"


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("192.168.1.4:8787", 200), ("[::1]:8787", 200), ("nas", 200), ("nas.local", 200),
        ("evil.example", 421), ("evil.example:8787", 421), ("", 421),
    ],
)  # fmt: skip
def test_host_names(client: TestClient, host: str, status: int) -> None:
    assert client.get("/api/me", headers={"Host": host}).status_code == status


def test_other_websites_cannot_change_anything(client: TestClient) -> None:
    for origin in ("https://evil.example", "null"):
        answer = client.patch("/api/settings", json={}, headers={"Origin": origin})
        assert answer.status_code == 403
    own = client.patch("/api/settings", json={}, headers={"Origin": "http://testserver"})
    assert own.status_code == 200


EXTENSION = {"Origin": "chrome-extension://" + "a" * 32}


def test_browser_extension_only_adds_links(client: TestClient) -> None:
    asked = client.options("/api/share", headers=EXTENSION)
    assert asked.headers["access-control-allow-origin"] == EXTENSION["Origin"]
    assert "authorization" in asked.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in asked.headers
    link = {"url": "https://example.com/x"}
    answer = client.post("/api/match", json=link, headers=EXTENSION)
    assert answer.status_code == 200 and "access-control-allow-origin" in answer.headers
    # Everything else stays closed, although this server has no sign-in.
    assert client.get("/api/jobs", headers=EXTENSION).status_code == 403
    assert client.patch("/api/settings", json={}, headers=EXTENSION).status_code == 403
    # Websites get no such answer.
    other_site = client.options("/api/share", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other_site.headers


def test_browser_extension_needs_its_own_key(signed_in: TestClient) -> None:
    link = {"url": "https://example.com/x"}
    assert signed_in.post("/api/match", json=link).status_code == 200
    # The cookie of the browser does not count for an extension.
    assert signed_in.post("/api/match", json=link, headers=EXTENSION).status_code == 401
    code = signed_in.post("/api/pairings").json()["code"]
    body = {"code": code, "name": "Chrome", "kind": "key", "scope": "add"}
    answer = other(signed_in).post("/api/pair", json=body, headers=EXTENSION).json()
    assert answer["device"]["scope"] == "add"
    headers = {**EXTENSION, **bearer(answer["key"])}
    assert signed_in.post("/api/match", json=link, headers=headers).status_code == 200
    assert signed_in.get("/api/jobs", headers=headers).status_code == 403
    signed_in.delete(f"/api/devices/{answer['device']['id']}")
    assert signed_in.post("/api/match", json=link, headers=headers).status_code == 401


def test_sensitive_changes_need_sign_in(client: TestClient) -> None:
    source = {"url": "https://git.example/x"}
    assert client.post("/api/packages", json=source).status_code == 403
    user = {"username": "Eve", "password": PASSWORD}
    assert client.post("/api/users", json=user).status_code == 403
    assert client.post("/api/devices/tokens", json={"name": "x"}).status_code == 403


def test_sign_in(signed_in: TestClient) -> None:
    browser = other(signed_in)
    assert browser.get("/api/jobs").status_code == 401
    wrong = {"username": "admin", "password": "wrong"}
    assert browser.post("/api/login", json=wrong).status_code == 401
    right = {"username": "admin", "password": PASSWORD}
    answer = browser.post("/api/login", json=right)
    assert "HttpOnly" in answer.headers["set-cookie"]
    assert browser.get("/api/jobs").status_code == 200
    browser.post("/api/logout")
    assert browser.get("/api/jobs").status_code == 401


def test_guessing_is_slowed_down(signed_in: TestClient) -> None:
    browser = other(signed_in)
    for _ in range(5):
        browser.post("/api/login", json={"username": "admin", "password": "wrong"})
    right = {"username": "admin", "password": PASSWORD}
    assert browser.post("/api/login", json=right).status_code == 429


def test_password_confirmation(signed_in: TestClient, db: Database) -> None:
    user = {"username": "Sam", "password": PASSWORD}
    db.run("UPDATE devices SET fresh_until = 0")
    answer = signed_in.post("/api/users", json=user)
    assert answer.status_code == 403 and answer.headers["X-Confirm"] == "password"
    assert signed_in.put("/api/login", json={"mode": "off"}).status_code == 403
    signed_in.post("/api/confirm", json={"password": PASSWORD})
    assert signed_in.post("/api/users", json=user).status_code == 201


def test_add_only_token(signed_in: TestClient) -> None:
    key = signed_in.post("/api/devices/tokens", json={"name": "Shortcut"}).json()["key"]
    script = other(signed_in)
    job = {"url": "http://127.0.0.1/x", "kind": "video"}
    # Allowed to try; the link itself is refused.
    assert script.post("/api/jobs", json=job, headers=bearer(key)).status_code == 400
    assert script.get("/api/jobs", headers=bearer(key)).status_code == 403
    assert script.get("/api/devices", headers=bearer(key)).status_code == 403


def test_pairing(signed_in: TestClient) -> None:
    pairing = signed_in.post("/api/pairings").json()
    assert pairing["url"].endswith("/pair#" + pairing["code"])
    phone = other(signed_in)
    answer = phone.post("/api/pair", json={"code": pairing["code"], "name": "Phone"})
    assert "key" not in answer.json()
    assert phone.get("/api/jobs").status_code == 200
    assert signed_in.get(f"/api/pairings/{pairing['id']}").json()["device"]["name"] == "Phone"
    device = answer.json()["device"]["id"]
    # The kind of device is recognized when the app starts on it.
    agent = "Mozilla/5.0 (Linux; Android 10; K) Chrome/150.0.0.0 Mobile Safari/537.36"
    phone.get("/api/me", headers={"User-Agent": agent})
    assert [d["phone"] for d in signed_in.get("/api/devices").json()] == [False, True]
    signed_in.patch(f"/api/devices/{device}", json={"locked": True})
    assert phone.get("/api/jobs").status_code == 401


def test_users_are_separate(signed_in: TestClient, db: Database) -> None:
    signed_in.post("/api/users", json={"username": "Sam", "password": PASSWORD})
    sam = other(signed_in)
    sam.post("/api/login", json={"username": "Sam", "password": PASSWORD})
    assert sam.patch("/api/settings", json={"parallel": 1}).status_code == 403
    own = signed_in.get("/api/devices").json()[0]["id"]
    assert sam.delete(f"/api/devices/{own}").status_code == 404
    db.run(
        "INSERT INTO jobs (work_id, user_id, url, site_id, kind, status, position, created_at) "
        "VALUES ('w', 1, 'u', 'generic', 'video', 'done', 1, 1)"
    )
    history = "/api/jobs?view=history"
    assert len(sam.get(history).json()) == 1
    signed_in.patch("/api/settings", json={"visibility": "own"})
    assert sam.get(history).json() == []
    assert sam.delete("/api/jobs/1").status_code == 404


def test_statistics_share_amounts_but_never_sites(signed_in: TestClient, db: Database) -> None:
    signed_in.post("/api/users", json={"username": "Sam", "password": PASSWORD})
    sam = other(signed_in)
    sam.post("/api/login", json={"username": "Sam", "password": PASSWORD})
    for user, site, size in [(1, "one.example", 10), (1, "two.example", 20), (2, "sam.example", 5)]:
        db.run(
            "INSERT INTO stats VALUES ('2027-01-01', ?, ?, 'video', 1, 0, ?, 1)", user, site, size
        )
    for visibility in ("own", "all"):
        signed_in.patch("/api/settings", json={"visibility": visibility})
        # Rows are added up, so not even the number of sites shows.
        seen = [(s["user_id"], s["site_name"], s["bytes"]) for s in sam.get("/api/stats").json()]
        assert sorted(seen) == [(1, "", 30), (2, "sam.example", 5)]
        assert "one.example" not in sam.get("/api/stats").text
        # An administrator gets no exception.
        assert "sam.example" not in signed_in.get("/api/stats").text
        assert "two.example" in signed_in.get("/api/stats").text


def test_known_link(client: TestClient, db: Database) -> None:
    url = "https://videos.example/a"
    db.run("INSERT INTO memory VALUES ('generic', '1', 'video', ?, 1, 5)", url)
    answer = client.post("/api/jobs", json={"url": url, "kind": "video"})
    assert answer.status_code == 409
    assert answer.json()["user"] == "admin"


def test_inspect_reads_the_requested_page(client: TestClient, config: Config) -> None:
    site = config.config_dir / "packages/demo/sites/list"
    site.mkdir(parents=True)
    (site.parent.parent / "package.toml").write_text('id = "demo"\napi = 1\n')
    (site / "site.toml").write_text('name = "L"\nurls = ["list.example"]\nkinds = ["video"]\n')
    (site / "module.py").write_text(
        "from media_inbox.sites import Entry, Item\n"
        "def inspect(context, url):\n"
        "    return Item(entries=[Entry(f'{url}/{context.page}')], pages=9)\n"
    )
    client.post("/api/packages/reload")
    body = {"url": "https://list.example", "page": 3}
    answer = client.post("/api/inspect", json=body).json()
    assert answer["pages"] == 9
    assert answer["entries"][0]["url"] == "https://list.example/3"


def test_inspect_reports_readable_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: Any, **__: Any) -> Any:
        raise ValueError("Unsupported URL")

    context = client.app.state.services.context  # type: ignore[attr-defined]
    monkeypatch.setattr(type(context), "ytdlp", fail, raising=False)
    object.__setattr__(context, "ytdlp", fail)
    answer = client.post("/api/inspect", json={"url": "https://videos.example/"})
    assert answer.status_code == 502
    assert "Unsupported URL" in answer.json()["detail"]


def test_groups_and_order(client: TestClient) -> None:
    client.app.state.services.queue._closing = True  # type: ignore[attr-defined]
    base = "https://videos.example/"
    entries = [{"url": f"{base}{number}"} for number in range(3)]
    body = {"url": base, "title": "List", "kind": "video", "entries": entries}
    group = client.post("/api/groups", json=body).json()["group"]
    single = client.post("/api/jobs", json={"url": base + "x", "kind": "video"}).json()
    order = {"jobs": [single["id"]], "before_group": group["id"]}
    assert client.put("/api/queue/order", json=order).status_code == 200
    jobs = client.get("/api/jobs").json()
    assert [job["group_id"] for job in jobs] == [None, *[group["id"]] * 3]
    assert len(client.get(f"/api/jobs?group={group['id']}").json()) == 3
    assert client.post(f"/api/groups/{group['id']}/cancel").json()["canceled"] == 3
    assert client.delete(f"/api/groups/{group['id']}").status_code == 200
    assert client.get("/api/groups").json() == []


def test_groups_respect_visibility(signed_in: TestClient) -> None:
    signed_in.app.state.services.queue._closing = True  # type: ignore[attr-defined]
    signed_in.post("/api/users", json={"username": "Sam", "password": PASSWORD})
    signed_in.patch("/api/settings", json={"visibility": "own"})
    base = "https://videos.example/"
    body = {"url": base, "kind": "video", "entries": [{"url": base + "1"}]}
    group = signed_in.post("/api/groups", json=body).json()["group"]["id"]
    sam = other(signed_in)
    sam.post("/api/login", json={"username": "Sam", "password": PASSWORD})
    assert sam.get("/api/groups").json() == []
    assert sam.post(f"/api/groups/{group}/pause").status_code == 404
    assert sam.put("/api/queue/order", json={"groups": [group]}).status_code == 404


def test_web_interface(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("page")
    (tmp_path / "assets/a.js").write_text("code")
    monkeypatch.setattr(app_module, "WEB", tmp_path)
    for path in ("/", "/settings/sites", "/share?url=x"):
        assert client.get(path).text == "page"
    assert "immutable" in client.get("/assets/a.js").headers["Cache-Control"]
    assert client.get("/%2e%2e/config/media-inbox.db").text == "page"
    assert client.get("/api/unknown").status_code == 404
    # Installed containers and the Unraid template use this address in the repository.
    assert (app_module.STATIC / "icon-512.png").is_file()
    assert client.get("/icon-512.png").headers["Content-Type"] == "image/png"


def test_filters_and_whole_queue(client: TestClient, db: Database) -> None:
    client.app.state.services.queue._closing = True  # type: ignore[attr-defined]
    for name, kind in (("a", "video"), ("b", "audio")):
        client.post("/api/jobs", json={"url": f"https://videos.example/{name}", "kind": kind})
    assert [job["kind"] for job in client.get("/api/jobs?kind=audio").json()] == ["audio"]
    client.post("/api/queue/pause")
    assert {job["status"] for job in client.get("/api/jobs").json()} == {"paused"}
    client.post("/api/queue/resume")
    assert {job["status"] for job in client.get("/api/jobs").json()} == {"queued"}
    db.run("UPDATE jobs SET status = 'done', finished_at = 1 WHERE kind = 'audio'")
    client.app.state.services.queue.clean_history(30)  # type: ignore[attr-defined]
    assert len(client.get("/api/jobs?view=history").json()) == 0
    assert client.get("/api/storage").json()["total"] > 0


def test_names_of_the_own_account(client: TestClient, db: Database) -> None:
    # Without sign-in, the username is chosen together with the password.
    assert client.put("/api/me/username", json={"username": "x"}).status_code == 403
    body = {"mode": "password", "username": "two words", "password": PASSWORD}
    assert client.put("/api/login", json=body).status_code == 400
    assert client.get("/api/login").json()["mode"] == "off"
    client.put("/api/login", json={**body, "username": "sam"})
    changed = client.patch("/api/me", json={"display_name": "Sam Example"}).json()
    assert (changed["username"], changed["name"]) == ("sam", "Sam Example")
    db.run("UPDATE devices SET fresh_until = 0")
    answer = client.put("/api/me/username", json={"username": "samuel"})
    assert answer.headers["X-Confirm"] == "password"
    client.post("/api/confirm", json={"password": PASSWORD})
    assert client.put("/api/me/username", json={"username": "samuel"}).status_code == 200
    assert client.get("/api/me").json()["user"]["username"] == "samuel"
    login = {"username": "Samuel", "password": PASSWORD}
    assert other(client).post("/api/login", json=login).status_code == 200


def test_address_for_signing_in(config: Config, db: Database) -> None:
    for address, expected in (("https://inbox.example", "https://inbox.example"), ("", None)):
        with TestClient(create_app(replace(config, public_url=address))) as client:
            assert client.get("/api/login").json()["address"] == expected


def test_one_failing_check_does_not_stop_the_other(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = client.app.state.services  # type: ignore[attr-defined]
    checked: list[str] = []

    def fail() -> None:
        services._stop.set()
        raise ValueError("offline")

    monkeypatch.setattr(services.ytdlp, "update_if_due", fail)
    monkeypatch.setattr(services.packages, "check", lambda: checked.append("packages"))
    services._maintain()
    assert "packages" in checked
