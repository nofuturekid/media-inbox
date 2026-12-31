import json
import sqlite3
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from media_inbox import net
from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import MIGRATIONS, Database
from media_inbox.library import Library
from media_inbox.loaders import Task
from media_inbox.nfo import write_nfo
from media_inbox.sites import Context, SiteRegistry
from media_inbox.users import Users

from .conftest import wait_for
from .test_app import PASSWORD, other

URL = "https://videos.example/"


class FakeLoader:
    def load(self, task: Task) -> list[Path]:
        task.report(title="Title")
        names = ["001.jpg", "002.jpg"] if task.kind == "images" else ["media.mp4"]
        for name in names:
            (task.work / name).write_text(json.dumps(task.options))
        return [task.work / name for name in names]


@pytest.fixture
def client(config: Config, db: Database) -> Iterator[TestClient]:
    package = config.config_dir / "packages/demo"
    for name, kinds, extra in (
        ("photos", '["images"]', 'folder = "special"\n'),
        ("clips", '["video", "audio"]', "single = ['^clips\\.example/one/']\n"),
    ):
        site = package / "sites" / name
        site.mkdir(parents=True)
        (site / "site.toml").write_text(
            f'name = "{name}"\nurls = ["{name}.example"]\nkinds = {kinds}\n{extra}'
        )
        (site / "module.py").write_text(
            "from media_inbox.sites import Entry, Item\n"
            "def canonical(url):\n"
            "    return url.replace('/0', '/')\n"
            "def inspect(context, url):\n"
            "    if 'broken' in url: raise ValueError('Gone')\n"
            "    if 'list' in url: return Item(title='List', entries=[Entry(url + '/1')])\n"
            "    return Item(title='From page', tags=['Nature'], headers={'a': 'secret'})\n"
        )
    (package / "package.toml").write_text('id = "demo"\napi = 1\n')
    with TestClient(create_app(config)) as test_client:
        queue = test_client.app.state.services.queue  # type: ignore[attr-defined]
        queue.loaders = dict.fromkeys(("video", "audio", "images"), FakeLoader())
        yield test_client


def load(client: TestClient, **body: Any) -> dict[str, Any]:
    """Add a download and wait until it is finished."""
    body = {"url": "https://clips.example/1", "kind": "video", "again": True, **body}
    answer = client.post("/api/jobs", json=body)
    assert answer.status_code == 201, answer.text
    return finished(client, answer.json()["id"])


def finished(client: TestClient, job_id: int) -> dict[str, Any]:
    queue = client.app.state.services.queue  # type: ignore[attr-defined]
    wait_for(lambda: queue.get(job_id)["status"] == "done" and not queue._runs)
    result: dict[str, Any] = queue.get(job_id)
    return result


def category(client: TestClient, name: str, **values: Any) -> int:
    return int(client.post("/api/categories", json={"name": name, **values}).json()["id"])


def test_folders_by_kind_site_and_category(client: TestClient, config: Config) -> None:
    assert load(client)["files"] == ["videos/Title.mp4"]
    assert load(client, kind="audio")["folder"] == "music"
    # A package can bring its own folder, and an administrator can change it.
    photos = {"url": "https://photos.example/1", "kind": "images"}
    assert load(client, **photos)["files"][0] == "special/Title/001.jpg"
    client.patch("/api/sites/demo/photos", json={"folder": "other"})
    assert load(client, **photos)["folder"] == "other"
    client.patch("/api/sites/demo/photos", json={"folder": ""})
    assert load(client, **photos)["folder"] == "pictures"
    client.patch("/api/settings", json={"folder_video": "Filme"})
    client.patch("/api/me", json={"folder": "sam"})
    nature = category(client, "Nature")
    job = load(client, category=nature, subfolder="2026")
    assert job["folder"] == "sam/Filme/Nature/2026"
    assert (config.download_dir / job["files"][0]).is_file()
    assert client.patch("/api/settings", json={"folder_video": "../x"}).status_code == 400


def test_changing_the_category_moves_files(client: TestClient, config: Config) -> None:
    root = config.download_dir
    first, second = category(client, "First"), category(client, "Second")
    video = load(client, category=first)
    album = load(client, url="https://photos.example/1", kind="images", category=first)
    (root / "videos/Second").mkdir(parents=True)
    (root / "videos/Second/Title.mp4").write_text("mine")
    body = {"jobs": [video["id"], album["id"]], "category": second}
    assert client.patch("/api/jobs/category", json=body).status_code == 200
    files = {j["id"]: j["files"] for j in client.get("/api/jobs?view=history").json()}
    assert files[video["id"]] == ["videos/Second/Title_(2).mp4"]
    assert files[album["id"]] == ["special/Second/Title/001.jpg", "special/Second/Title/002.jpg"]
    assert all((root / name).is_file() for names in files.values() for name in names)
    assert (root / "videos/Second/Title.mp4").read_text() == "mine"
    assert not (root / "special/First/Title").exists()
    client.patch("/api/jobs/category", json={"jobs": [album["id"]], "category": None})
    assert (root / "special/Title/002.jpg").is_file()


def test_presets(client: TestClient, config: Config) -> None:
    answer = client.get("/api/presets").json()
    assert "height" in answer["options"]["video"]
    assert [p["name"] for p in answer["presets"] if p["default"]] == [
        "Audio MP3", "Images", "Video 1080p",
    ]  # fmt: skip
    body = {"name": "Small", "kind": "video", "options": {"height": "480"}}
    small = client.post("/api/presets", json=body).json()["id"]
    assert load(client)["options"]["height"] == "1080"
    assert load(client, preset=small)["options"]["height"] == "480"
    client.post(f"/api/presets/{small}/default")
    assert load(client)["options"] == {"height": "480", "container": "mp4"}
    assert load(client, options={"container": "mkv"})["options"]["container"] == "mkv"
    client.delete(f"/api/presets/{small}")
    assert load(client)["options"]["height"] == "1080"
    wrong = {"url": URL, "kind": "audio", "preset": answer["presets"][-1]["id"]}
    assert client.post("/api/jobs", json=wrong).status_code == 400
    bad = {**body, "options": {"exec": "id"}}
    assert client.post("/api/presets", json=bad).status_code == 400


def test_share_asks_once_and_then_always(client: TestClient) -> None:
    link = {"url": "https://clips.example/1"}
    nature = category(client, "Wild", sites=["demo/clips"], tags=["nature"])
    category(client, "Photos only", sites=["demo/photos"])
    answer = client.post("/api/share", json=link).json()
    assert answer["action"] == "ask" and answer["kinds"] == ["video", "audio"]
    assert [c["name"] for c in answer["categories"]] == ["Wild"]
    assert answer["suggested_category"] == nature
    assert "secret" not in str(answer)
    load(client, **link, kind="audio", always=True)
    # Loaded before in this kind: ask in spite of "always".
    assert client.post("/api/share", json=link).json()["known"] == ["audio"]
    started = client.post("/api/share", json={"url": "https://clips.example/2"}).json()
    assert started["action"] == "started" and started["always"]
    assert finished(client, started["job"]["id"])["folder"] == "music/Wild"
    assert client.get("/api/sites").json()["always"][0]["key"] == "demo/clips"
    client.delete("/api/sites/always/demo/clips")
    third = client.post("/api/share", json={"url": "https://clips.example/3"}).json()
    assert third["action"] == "ask" and third["suggested_kind"] == "audio"


def test_single_items_are_not_read_before_asking(client: TestClient) -> None:
    # Reading this address fails, so an answer proves that nobody tried.
    link = {"url": "https://clips.example/one/broken", "title": "Shared"}
    for path, extra in (("share", {}), ("inspect", {"quick": True})):
        answer = client.post(f"/api/{path}", json={**link, **extra}).json()
        assert answer["reading"] and answer["kinds"] == ["video", "audio"]
    assert client.post("/api/inspect", json=link).status_code == 502
    unknown = {"url": "https://clips.example/broken", "quick": True}
    assert client.post("/api/inspect", json=unknown).status_code == 502

    loaded = {"url": "https://clips.example/one/3"}
    load(client, **loaded, kind="audio", always=True)
    again = client.post("/api/share", json=loaded).json()
    assert again["action"] == "ask" and again["known"] == ["audio"]
    good = {"url": "https://clips.example/one/1"}
    started = client.post("/api/share", json=good).json()
    assert started["action"] == "started" and started["job"]["title"] == ""
    assert finished(client, started["job"]["id"])["title"] == "Title"
    # A category that depends on tags is worth the wait: nobody is asked who could correct it.
    category(client, "Wild", sites=["demo/clips"], tags=["nature"])
    started = client.post("/api/share", json={"url": "https://clips.example/one/2"}).json()
    assert finished(client, started["job"]["id"])["folder"] == "music/Wild"


def test_addresses_of_single_items() -> None:
    registry = SiteRegistry()
    for address, single in {
        "https://www.youtube.com/watch?v=abcdefghijk": True,
        "https://m.youtube.com/watch?v=abcdefghijk&t=5": True,
        "https://youtu.be/abcdefghijk?si=x": True,
        "https://www.youtube.com/shorts/abcdefghijk": True,
        "https://music.youtube.com/watch?v=abcdefghijk&si=x": True,
        "https://vimeo.com/12345": True,
        "https://soundcloud.com/forss/flickermood?si=x": True,
        "https://www.mixcloud.com/spartacus/party-time/": True,
        # A mix has no end, so only its video counts.
        "https://www.youtube.com/watch?v=abcdefghijk&list=RDabcdefghijk&start_radio=1": True,
        "https://www.youtube.com/watch?list=RDMM&v=abcdefghijk": True,
        "https://youtu.be/abcdefghijk?list=RDabcdefghijk": True,
        "https://music.youtube.com/watch?v=abcdefghijk&list=RDAMVMabcdefghijk": True,
        "https://www.youtube.com/watch?list=RDabcdefghijk": False,
        "https://www.youtube.com/playlist?list=RDabcdefghijk": False,
        "https://music.youtube.com/watch?v=abcdefghijk&list=RDCLAK5uy_x": False,
        # Lists have to be read, because their entries are chosen.
        "https://www.youtube.com/watch?v=abcdefghijk&list=PL1": False,
        "https://youtu.be/abcdefghijk?list=PL1": False,
        "https://www.youtube.com/playlist?list=PL1": False,
        "https://www.youtube.com/@channel": False,
        "https://music.youtube.com/playlist?list=PL1": False,
        "https://vimeo.com/channels/12345": False,
        "https://soundcloud.com/forss": False,
        "https://soundcloud.com/forss/sets/soulhack": False,
        "https://soundcloud.com/forss/likes": False,
        "https://soundcloud.com/discover/sets/new": False,
        "https://www.mixcloud.com/spartacus/": False,
        "https://www.mixcloud.com/spartacus/playlists/best/": False,
        "https://elsewhere.example/watch?v=abcdefghijk": False,
    }.items():
        assert registry.find(address).is_single(address) is single, address


@pytest.mark.parametrize("name", ["www.youtube.com", "music.youtube.com"])
def test_youtube_is_read_and_previewed_quickly(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"https://{name}/watch?v=abcdefghijk&t=5"
    site, asked = SiteRegistry().find(url), []

    def ytdlp(_: str, *extra: str, single: bool) -> dict[str, Any]:
        asked.append((extra, single))
        return {"title": "Song"}

    context = Context(False, ytdlp)
    faster = ("--extractor-args", "youtube:player_skip=js")
    assert site.inspect(context, url).title == "Song"
    site.inspect(context, f"{url}&list=RDabcdefghijk&start_radio=1")
    site.inspect(context, f"{url}&list=PL1")
    assert asked == [(faster, True), (faster, True), (faster, False)]

    answer = '{"title": "Song", "thumbnail_url": "https://i.example/1.jpg"}'

    def fetch(address: str, *_: Any) -> str:
        assert address == (
            "https://www.youtube.com/oembed?format=json"
            f"&url=https%3A%2F%2F{name}%2Fwatch%3Fv%3Dabcdefghijk%26t%3D5"
        )
        return answer

    monkeypatch.setattr(net, "fetch_text", fetch)
    assert site.preview(context, url) == ("Song", "https://i.example/1.jpg")
    # Private videos have no preview; the full reading explains why.
    answer = "Unauthorized"
    assert site.preview(context, url) == ("", "")
    assert SiteRegistry().find("https://a.example/").preview(context, url) == ("", "")


def test_share_with_one_kind_list_and_disabled_site(client: TestClient) -> None:
    def share(path: str) -> Any:
        return client.post("/api/share", json={"url": f"https://photos.example/{path}"}).json()

    assert share("1")["action"] == "started"
    link = {"url": "https://photos.example/7", "thumbnail": "https://a.example/t"}
    assert client.post("/api/share", json=link).json()["job"]["thumbnail"] == link["thumbnail"]
    assert share("list")["action"] == "choose"
    assert (
        client.post("/api/share", json={"url": "https://photos.example/broken"}).status_code == 502
    )
    client.patch("/api/sites/demo/photos", json={"enabled": False})
    assert share("2")["action"] == "inbox"
    assert client.get("/api/inbox").json()[0]["url"] == "https://photos.example/2"


def test_share_with_one_kind_asks_for_the_category(client: TestClient) -> None:
    def share(path: str) -> Any:
        return client.post("/api/share", json={"url": f"https://photos.example/{path}"}).json()

    # A category of another site is no choice here, so the only kind starts at once.
    category(client, "Elsewhere", sites=["demo/clips"])
    assert share("1")["action"] == "started"
    # Otherwise the file would end up in the wrong folder without anybody being asked.
    wanted = category(client, "Trips", sites=["demo/photos"])
    asked = share("2")
    assert asked["action"] == "ask"
    assert [entry["id"] for entry in asked["categories"]] == [wanted]
    # "Always" is an explicit wish not to be asked.
    load(client, url="https://photos.example/3", kind="images", always=True)
    assert share("4")["action"] == "started"


def test_unknown_sites_are_remembered_by_host(client: TestClient) -> None:
    load(client, url="https://www.blog.example/1", kind="audio", always=True)
    assert client.get("/api/sites").json()["always"] == [
        {"key": "host:blog.example", "kind": "audio", "name": "blog.example"}
    ]


def test_inbox(client: TestClient) -> None:
    first = client.post("/api/inbox", json={"url": "https://clips.example/1"}).json()["id"]
    client.post("/api/inbox", json={"url": "https://clips.example/broken", "title": "Mine"})
    entries = wait_for(
        lambda: (
            (found := client.get("/api/inbox").json()) and all(e["read"] for e in found) and found
        )
    )
    assert [(e["title"], e["error"]) for e in entries] == [("Mine", "Gone"), ("From page", "")]
    client.post("/api/inbox", json={"url": "https://clips.example/1"})
    entries = client.get("/api/inbox").json()
    assert len(entries) == 2 and entries[0]["id"] != first
    queue = client.app.state.services.queue  # type: ignore[attr-defined]
    client.patch("/api/settings", json={"parallel": 1})
    waiting = {
        "url": "https://clips.example/9",
        "kind": "video",
        "thumbnail": "https://a.example/t",
    }
    assert client.post("/api/jobs", json=waiting).json()["thumbnail"] == "https://a.example/t"
    wait_for(lambda: not queue._runs)
    load(client, inbox=entries[0]["id"])
    assert len(client.get("/api/inbox").json()) == 1


def test_personal_and_shared_entries(client: TestClient) -> None:
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "Sam", "password": PASSWORD})
    sam = other(client)
    sam.post("/api/login", json={"username": "Sam", "password": PASSWORD})
    everyone = category(client, "Everyone", shared=True)
    private = category(client, "Private")
    assert [c["name"] for c in sam.get("/api/categories").json()] == ["Everyone"]
    changed = {"name": "x"}
    assert sam.put(f"/api/categories/{everyone}", json=changed).status_code == 403
    assert sam.delete(f"/api/categories/{private}").status_code == 404
    assert sam.post("/api/categories", json={"name": "x", "shared": True}).status_code == 403
    job = {"url": URL, "kind": "video", "category": private}
    assert sam.post("/api/jobs", json=job).status_code == 404
    client.post("/api/inbox", json={"url": URL})
    assert sam.get("/api/inbox").json() == []
    # The owner can share a private entry later.
    client.put(f"/api/categories/{private}", json={"name": "Private", "shared": True})
    assert len(sam.get("/api/categories").json()) == 2


def test_addresses_of_the_same_page(client: TestClient) -> None:
    load(client, url="https://clips.example/07")
    body = {"url": "https://clips.example/7", "kind": "video"}
    assert client.post("/api/jobs", json=body).status_code == 409
    answer = client.post("/api/share", json={"url": "https://clips.example/07"}).json()
    assert answer["known"] == ["video"]


def test_nfo_files_only_where_wanted(client: TestClient, config: Config) -> None:
    root = config.download_dir
    assert load(client)["files"] == ["videos/Title.mp4"]
    client.patch("/api/sites/demo/clips", json={"nfo": True})
    client.patch("/api/sites/demo/photos", json={"nfo": True})
    job = load(client)
    assert job["files"] == ["videos/Title_(2).mp4", "videos/Title_(2).nfo"]
    movie = ET.parse(root / job["files"][1]).getroot()
    assert movie.tag == "movie" and movie.findtext("title") == "Title"
    assert movie.findtext("tag") == "Nature"
    assert movie.findtext("url") == "https://clips.example/1"
    # Both files keep the same name when they move.
    (root / "videos/Best").mkdir()
    (root / "videos/Best/Title.nfo").write_text("mine")
    best = category(client, "Best")
    client.patch("/api/jobs/category", json={"jobs": [job["id"]], "category": best})
    files = client.get("/api/jobs?view=history").json()[0]["files"]
    assert files == ["videos/Best/Title_(2).mp4", "videos/Best/Title_(2).nfo"]
    assert (root / "videos/Best/Title.nfo").read_text() == "mine"
    album = load(client, url="https://photos.example/1", kind="images")
    assert album["files"][-1] == "special/Title/gallery.nfo"
    client.delete(f"/api/jobs/{album['id']}?files=true")
    assert not (root / "special/Title").exists()
    # Other settings of the site are not affected.
    settings = {s["id"]: s for s in client.get("/api/sites").json()["sites"]}
    assert settings["demo/photos"]["folder"] == "special" and settings["demo/photos"]["enabled"]


def test_nfo_content(tmp_path: Path) -> None:
    details = {
        "date": "2026-01-02", "description": "a < b \x00", "studio": "S",
        "performers": ["A", "B"], "tags": ["x"], "id": "7",
    }  # fmt: skip
    root = ET.parse(write_nfo(tmp_path / "a.nfo", "T", "https://a.example/?a=1&b=2", details))
    assert root.findtext("premiered") == "2026-01-02"
    assert root.findtext("plot") == "a < b"
    assert [name.text for name in root.findall("actor/name")] == ["A", "B"]
    assert root.findtext("url") == "https://a.example/?a=1&b=2"


def test_bitrate_only_where_it_makes_sense(client: TestClient) -> None:
    answer = client.get("/api/presets").json()
    assert answer["options"]["audio"]["bitrate"][0] == "best"
    assert answer["only_for"]["audio"]["bitrate"] == ["format", ["mp3", "m4a", "opus"]]
    good = {"name": "Car", "kind": "audio", "options": {"format": "mp3", "bitrate": "320"}}
    car = client.post("/api/presets", json=good).json()["id"]
    for options in (
        {"format": "flac", "bitrate": "320"}, {"format": "best", "bitrate": "128"},
        {"format": "flac", "bitrate": "best"}, {"format": "mp3", "bitrate": "999"},
        {"format": "mp3", "bitrate": "320k -f x"},
    ):  # fmt: skip
        assert client.post("/api/presets", json={**good, "options": options}).status_code == 400
        job = {"url": "https://clips.example/x", "kind": "audio", "options": options}
        assert client.post("/api/jobs", json=job).status_code == 400
    video = {"url": "https://clips.example/x", "kind": "video", "options": {"bitrate": "320"}}
    assert client.post("/api/jobs", json=video).status_code == 400
    assert load(client, kind="audio", preset=car)["options"] == good["options"]
    assert load(client, kind="audio")["options"] == {"format": "mp3", "bitrate": "best"}
    # The bitrate of a preset does not follow into another format.
    flac = load(client, kind="audio", preset=car, options={"format": "flac"})
    assert flac["options"] == {"format": "flac"}
    # Loading an old download again keeps what it was.
    client.post(f"/api/presets/{car}/default")
    again = load(client, kind="audio", options={"format": "mp3"}, subfolder="")
    assert again["options"]["bitrate"] == "best"


def test_preset_with_a_button_of_its_own(client: TestClient) -> None:
    def quick() -> list[str]:
        return [p["name"] for p in client.get("/api/presets").json()["presets"] if p["quick"]]

    body = {"name": "Car", "kind": "audio", "options": {}, "quick": True}
    car = client.post("/api/presets", json=body).json()["id"]
    assert quick() == ["Car"]
    # The browser extension may not ask for the presets, so the answer to a link has them.
    asked = client.post("/api/share", json={"url": "https://clips.example/1"}).json()
    assert {"id": car, "name": "Car", "kind": "audio", "default": False, "quick": True,
            "subfolder": ""} in asked["presets"]  # fmt: skip
    assert {preset["kind"] for preset in asked["presets"]} == set(asked["kinds"])
    assert asked["quick_presets"] == [{"id": car, "name": "Car", "kind": "audio"}]
    client.put(f"/api/presets/{car}", json={**body, "quick": False})
    assert quick() == []


def test_subfolder_of_a_preset(client: TestClient) -> None:
    body = {"name": "Car", "kind": "audio", "options": {}, "subfolder": " Car / 2026 "}
    car = client.post("/api/presets", json=body).json()["id"]
    listed = {p["id"]: p["subfolder"] for p in client.get("/api/presets").json()["presets"]}
    assert listed.pop(car) == "Car/2026" and set(listed.values()) == {""}
    assert load(client, kind="audio")["folder"] == "music"
    assert load(client, kind="audio", preset=car)["folder"] == "music/Car/2026"
    rock = category(client, "Rock")
    job = load(client, kind="audio", preset=car, category=rock)
    assert job["folder"] == "music/Rock/Car/2026"
    # It stays when the category changes later.
    client.patch("/api/jobs/category", json={"jobs": [job["id"]], "category": None})
    queue = client.app.state.services.queue  # type: ignore[attr-defined]
    assert queue.get(job["id"])["files"][0].startswith("music/Car/2026/Title")
    # An own folder replaces it, and an empty one means none.
    assert load(client, kind="audio", preset=car, subfolder="Mine")["folder"] == "music/Mine"
    assert load(client, kind="audio", preset=car, subfolder="")["folder"] == "music"
    # It applies as well when nobody is asked.
    client.post(f"/api/presets/{car}/default")
    client.patch("/api/me", json={"folder": "sam"})
    load(client, url="https://clips.example/7", kind="audio", always=True)
    started = client.post("/api/share", json={"url": "https://clips.example/8"}).json()
    assert started["job"]["folder"] == "sam/music/Car/2026"
    for bad in ("../x", "/etc", "a/../../b", "C:\\x", ".hidden"):
        answer = client.post("/api/presets", json={**body, "subfolder": bad})
        assert answer.status_code == 400, bad
        assert client.put(f"/api/presets/{car}", json={**body, "subfolder": bad}).status_code == 400
    client.put(f"/api/presets/{car}", json={**body, "subfolder": ""})
    assert load(client, kind="audio", preset=car)["folder"] == "sam/music"


def test_presets_from_before_bitrate_and_subfolder(config: Config, tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    before = next(
        i for i, step in enumerate(MIGRATIONS) if isinstance(step, str) and "subfolder TEXT" in step
        and "TABLE presets" in step and "CREATE" not in step
    )  # fmt: skip
    for step in MIGRATIONS[:before]:
        if isinstance(step, str):
            connection.executescript(step)
        else:
            step(connection)
    connection.execute("INSERT INTO settings VALUES ('presets_created', 'true')")
    connection.execute("INSERT INTO users (username, is_admin, created_at) VALUES ('a', 1, 1)")
    connection.execute(
        "INSERT INTO presets (name, kind, options) VALUES ('Old', 'audio', ?)",
        ('{"format": "mp3"}',),
    )
    connection.execute(f"PRAGMA user_version = {before}")
    connection.commit()
    connection.close()
    database = Database(path)
    registry = SiteRegistry()
    library, user = Library(database, registry), Users(database).main()
    plan = library.plan(user, registry.find("https://a.example/"), "audio")
    assert plan.options == {"format": "mp3", "bitrate": "best"} and plan.folder == "music"
    assert library.presets(user)[0]["options"] == {"format": "mp3"}
    database.close()
