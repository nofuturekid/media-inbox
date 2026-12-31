import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import Database
from media_inbox.library import preset_name
from media_inbox.loaders import Task
from media_inbox.nfo import write_nfo

from .conftest import wait_for
from .test_app import EXTENSION, PASSWORD, other

URL = "https://videos.example/"
VIDEOS, MUSIC, PICTURES = 1, 2, 3  # The folders that always exist.
P1080, P720, MKV, MP3, MP3_SMALL = 1, 2, 3, 4, 5  # The first presets.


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
        # Fields of older packages that decide nothing any more.
        ("photos", '["images"]', 'folder = "special"\nnfo = true\n'),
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


def folder(client: TestClient, name: str, **values: Any) -> int:
    answer = client.post("/api/folders", json={"name": name, **values})
    assert answer.status_code == 201, answer.text
    return int(answer.json()["id"])


def share(client: TestClient, url: str, **values: Any) -> dict[str, Any]:
    answer = client.post("/api/share", json={"url": url, **values})
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


def offer(answer: dict[str, Any], kind: str) -> tuple[int, int, str]:
    """What is preselected for a type: preset, folder and the reason."""
    found = next(entry for entry in answer["offers"] if entry["kind"] == kind)
    return found["preset"], found["folder"], found["reason"]


# Where something goes


def test_files_go_where_the_folder_says(client: TestClient, config: Config) -> None:
    assert load(client)["files"] == ["videos/Title.mp4"]
    assert load(client, kind="audio")["folder"] == "music"
    # A package has no say in that.
    photos = {"url": "https://photos.example/1", "kind": "images"}
    assert load(client, **photos)["files"] == ["pictures/Title/001.jpg", "pictures/Title/002.jpg"]
    nature = folder(client, "Nature", parent=folder(client, "Films", kind="video", path="Filme"))
    job = load(client, folder=nature)
    assert (job["folder"], job["folder_id"]) == ("Filme/Nature", nature)
    assert (config.download_dir / job["files"][0]).is_file()
    wrong = {"url": URL, "kind": "audio", "folder": nature}
    assert client.post("/api/jobs", json=wrong).status_code == 400
    assert client.post("/api/jobs", json={**wrong, "folder": 99}).status_code == 404


def test_what_is_in_the_queue_does_not_change_with_its_folder(client: TestClient) -> None:
    queue = client.app.state.services.queue  # type: ignore[attr-defined]
    films = folder(client, "Films", kind="video", nfo=True)
    queue._closing = True
    body = {"url": URL, "kind": "video", "folder": films}
    job = client.post("/api/jobs", json=body).json()["id"]
    queue.wake()
    wait_for(lambda: not queue._scheduler.is_alive())
    client.put(f"/api/folders/{films}", json={"name": "x", "path": "x", "nfo": False})
    client.delete(f"/api/folders/{films}")
    assert queue.get(job)["folder_id"] is None
    queue._closing = False
    queue.start()
    files = finished(client, job)["files"]
    assert files == ["videos/Films/Title.mp4", "videos/Films/Title.nfo"]


def test_changing_the_folder_moves_files(client: TestClient, config: Config) -> None:
    root = config.download_dir
    second = folder(client, "Second", parent=VIDEOS)
    video = load(client)
    album = load(client, url="https://photos.example/1", kind="images")
    (root / "videos/Second").mkdir(parents=True)
    (root / "videos/Second/Title.mp4").write_text("mine")

    def move(jobs: list[int], target: int) -> int:
        body = {"jobs": jobs, "folder": target}
        return client.patch("/api/jobs/folder", json=body).status_code

    # One that does not fit stops all of them before anything has moved.
    assert move([video["id"], album["id"]], second) == 400
    assert move([video["id"], 99], second) == 404
    assert (root / "videos/Title.mp4").is_file()
    assert move([video["id"]], second) == 200
    trips = folder(client, "Trips", parent=PICTURES)
    assert move([album["id"]], trips) == 200
    files = {j["id"]: j["files"] for j in client.get("/api/jobs?view=history").json()}
    assert files[video["id"]] == ["videos/Second/Title_(2).mp4"]
    assert files[album["id"]] == ["pictures/Trips/Title/001.jpg", "pictures/Trips/Title/002.jpg"]
    assert all((root / name).is_file() for names in files.values() for name in names)
    assert (root / "videos/Second/Title.mp4").read_text() == "mine"
    assert not (root / "pictures/Title").exists()
    # A new path of the folder moves nothing, until the folder is chosen once more.
    client.put(f"/api/folders/{second}", json={"name": "Second", "path": "Other"})
    assert (root / "videos/Second/Title_(2).mp4").is_file()
    move([video["id"]], second)
    assert (root / "videos/Other/Title.mp4").is_file()


def test_nothing_moves_while_one_of_them_is_being_finished(
    client: TestClient, config: Config, db: Database
) -> None:
    """Otherwise a refused request would have moved a part of the files."""
    first, second = load(client), load(client)
    car = folder(client, "Car", parent=VIDEOS)
    db.run("UPDATE jobs SET status = 'finishing' WHERE id = ?", second["id"])
    body = {"jobs": [first["id"], second["id"]], "folder": car}
    assert client.patch("/api/jobs/folder", json=body).status_code == 400
    assert (config.download_dir / first["files"][0]).is_file()


def test_a_folder_may_be_deleted_while_it_is_used(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The download goes where it was meant to, as if the folder had been deleted later."""
    queue = client.app.state.services.queue  # type: ignore[attr-defined]

    def deleting(patch: pytest.MonkeyPatch, name: str, owner: Any, folder_id: int) -> None:
        original = getattr(owner, name)

        def wrapped(*args: Any) -> Any:
            result = original(*args)
            client.delete(f"/api/folders/{folder_id}")
            return result

        patch.setattr(owner, name, wrapped)

    films = folder(client, "Films", parent=VIDEOS)
    with monkeypatch.context() as patch:
        deleting(patch, "check", queue.registry, films)
        job = load(client, folder=films, always=True)
    assert (job["folder_id"], job["files"]) == (None, ["videos/Films/Title.mp4"])
    # There is no folder left to use without asking.
    assert share(client, "https://clips.example/2")["action"] == "ask"

    car = folder(client, "Car", parent=VIDEOS)
    deleting(monkeypatch, "_relocate", queue, car)
    body = {"jobs": [job["id"]], "folder": car}
    assert client.patch("/api/jobs/folder", json=body).status_code == 200
    job = queue.get(job["id"])
    assert (job["folder"], job["folder_id"]) == ("videos/Car", None)
    assert job["files"] == ["videos/Car/Title.mp4"]


def test_nobody_loses_a_download_in_a_private_folder(client: TestClient) -> None:
    """The person a download belongs to must be able to see its new folder."""
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "sam", "password": PASSWORD})
    sam = other(client)
    sam.post("/api/login", json={"username": "sam", "password": PASSWORD})
    private = folder(client, "Private", kind="video")
    job = finished(client, sam.post("/api/jobs", json={"url": URL, "kind": "video"}).json()["id"])
    body = {"jobs": [job["id"]], "folder": private}
    assert client.patch("/api/jobs/folder", json=body).status_code == 404
    shared = folder(client, "Family", kind="video", shared=True)
    assert client.patch("/api/jobs/folder", json={**body, "folder": shared}).status_code == 200
    # What a user has made is not offered to anybody else, also not as a preset.
    preset = {"name": "", "kind": "video", "options": {"height": "480"}}
    own = client.post("/api/presets", json=preset).json()["id"]
    wanted = {"url": URL + "2", "kind": "video", "preset": own}
    assert sam.post("/api/jobs", json=wanted).status_code == 404
    assert own not in [p["id"] for p in sam.get("/api/presets").json()["presets"]]


def test_history_of_a_folder(client: TestClient, db: Database) -> None:
    inside = folder(client, "Films", parent=VIDEOS)
    folder(client, "Films 2", kind="video", path="videos-2")
    old, new = load(client), load(client, folder=inside)
    # Downloads of version 2 only have their path.
    db.run("UPDATE jobs SET folder_id = NULL WHERE id = ?", old["id"])
    db.run("UPDATE jobs SET folder = 'videos-2' WHERE id = ?", load(client)["id"])

    def found(number: int) -> set[int]:
        answer = client.get(f"/api/jobs?view=history&folder={number}")
        return {job["id"] for job in answer.json()}

    assert found(VIDEOS) == {old["id"], new["id"]}
    assert found(inside) == {new["id"]}
    assert client.get("/api/jobs?folder=99").status_code == 404


# Presets


def test_first_presets(client: TestClient) -> None:
    answer = client.get("/api/presets").json()
    assert "height" in answer["options"]["video"]
    assert [(p["kind"], p["name"]) for p in answer["presets"]] == [
        ("video", "1080p"), ("video", "720p"), ("video", "Best (MKV)"),
        ("audio", "MP3 (192 kbit)"), ("audio", "MP3 (128 kbit)"), ("audio", "As delivered"),
        ("images", "Original"),
    ]  # fmt: skip
    assert all(p["shared"] and p["auto"] for p in answer["presets"])


@pytest.mark.parametrize(
    ("kind", "options", "name"),
    [
        ("video", {"height": "720", "container": "mkv"}, "720p (MKV)"),
        ("video", {"height": "best", "container": "mp4"}, "Best"),
        ("audio", {"format": "mp3", "bitrate": "best"}, "MP3 (variable)"),
        ("audio", {"format": "ogg", "bitrate": "best"}, "OGG (variable)"),
        ("audio", {"format": "opus", "bitrate": "128"}, "Opus (128 kbit)"),
        ("audio", {"format": "flac"}, "FLAC"),
        ("images", {"format": "jpg"}, "JPG"),
    ],
)
def test_names_of_presets(kind: str, options: dict[str, str], name: str) -> None:
    assert preset_name(kind, options) == name


def test_name_follows_the_options_until_somebody_types_one(client: TestClient) -> None:
    def named(preset_id: int) -> tuple[str, bool]:
        presets = client.get("/api/presets").json()["presets"]
        return next((p["name"], p["auto"]) for p in presets if p["id"] == preset_id)

    body = {"kind": "video", "options": {"height": "480"}}
    small = client.post("/api/presets", json=body).json()["id"]
    assert named(small) == ("480p", True)
    client.put(f"/api/presets/{small}", json={"options": {"height": "720", "container": "mkv"}})
    assert named(small) == ("720p (MKV)", True)
    client.put(f"/api/presets/{small}", json={"name": " Tablet ", "options": {"height": "480"}})
    assert named(small) == ("Tablet", False)
    assert load(client, preset=small)["options"] == {"height": "480", "container": "mp4"}
    bad = {"options": {"exec": "id"}}
    assert client.put(f"/api/presets/{small}", json=bad).status_code == 400
    assert client.post("/api/presets", json={**body, **bad}).status_code == 400
    wrong = {"url": URL, "kind": "audio", "preset": small}
    assert client.post("/api/jobs", json=wrong).status_code == 400


def test_every_type_keeps_a_shared_preset(client: TestClient) -> None:
    """Without one, the first step would have no button for this type."""
    client.post("/api/presets", json={"kind": "images", "options": {}})
    original = next(
        p["id"] for p in client.get("/api/presets").json()["presets"] if p["kind"] == "images"
    )
    assert client.delete(f"/api/presets/{original}").status_code == 400
    shared = {"kind": "images", "options": {"format": "jpg"}, "shared": True}
    client.post("/api/presets", json=shared)
    assert client.delete(f"/api/presets/{original}").status_code == 200


def test_shared_presets_are_changed_by_administrators(client: TestClient) -> None:
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "sam", "password": PASSWORD})
    sam = other(client)
    sam.post("/api/login", json={"username": "sam", "password": PASSWORD})
    body = {"kind": "video", "options": {}}
    assert sam.post("/api/presets", json={**body, "shared": True}).status_code == 403
    assert sam.put(f"/api/presets/{P1080}", json={"options": {}}).status_code == 403
    assert sam.delete(f"/api/presets/{P1080}").status_code == 403
    assert sam.post("/api/presets", json=body).status_code == 201
    # Own ones come after the shared ones, so the first button is the same for everybody.
    assert [p["shared"] for p in sam.get("/api/presets").json()["presets"]] == [True] * 7 + [False]


# What is preselected


def test_big_button_is_the_preset_used_last(client: TestClient) -> None:
    answer = share(client, "https://clips.example/1")
    assert answer["action"] == "ask" and answer["kinds"] == ["video", "audio"]
    assert offer(answer, "video") == (P1080, VIDEOS, "")
    assert [p["name"] for p in answer["offers"][1]["presets"]] == [
        "MP3 (192 kbit)", "MP3 (128 kbit)", "As delivered",
    ]  # fmt: skip
    load(client, preset=P720)
    # Elsewhere it is the last one of this type, here the last one of this site.
    assert offer(share(client, "https://a.clips.example/1"), "video")[0] == P720
    load(client, url="https://blog.example/1", preset=MKV)
    assert offer(share(client, "https://clips.example/2"), "video")[0] == P720
    assert offer(share(client, "https://clips.example/2"), "audio")[0] == MP3
    # One that is gone does not count.
    client.delete(f"/api/presets/{P720}")
    assert offer(share(client, "https://clips.example/2"), "video")[0] == MKV
    # The same rules apply to a download that names no preset.
    assert load(client)["options"]["container"] == "mkv"


def test_folder_that_fits_or_was_used_last(client: TestClient) -> None:
    link = "https://clips.example/1"
    trips = folder(client, "Trips", kind="video")
    load(client, folder=trips)
    assert offer(share(client, link), "video") == (P1080, trips, "last")
    assert offer(share(client, link), "audio")[1:] == (MUSIC, "")
    # Another site has no folder of its own yet, so the last one for videos is the best guess.
    other_site = "https://blog.example.clips.example/1"
    assert offer(share(client, other_site), "video")[1:] == (trips, "recent")
    # The page has the tag "Nature".
    wild = folder(client, "Wild", parent=VIDEOS, tags=["nature"])
    assert offer(share(client, link), "video")[1:] == (wild, "tag")
    # Two that fit say nothing.
    second = folder(client, "Garden", parent=VIDEOS, tags=["NATURE", "x"])
    assert offer(share(client, link), "video")[1:] == (trips, "last")
    client.delete(f"/api/folders/{second}")
    client.delete(f"/api/folders/{wild}")
    client.delete(f"/api/folders/{trips}")
    assert offer(share(client, link), "video")[1:] == (VIDEOS, "")


def test_folder_used_last_for_the_type(client: TestClient) -> None:
    trips = folder(client, "Trips", kind="video")
    load(client, folder=VIDEOS)
    load(client, url="https://blog.example/1", folder=trips)
    # What this site used before counts more, and other types are not affected.
    assert offer(share(client, "https://clips.example/2"), "video")[1:] == (VIDEOS, "last")
    new = share(client, "https://new.clips.example/1")
    assert offer(new, "video")[1:] == (trips, "recent") and offer(new, "audio")[1:] == (MUSIC, "")
    # A download that names no folder goes where it would be suggested.
    assert load(client, url="https://new.clips.example/1")["folder_id"] == trips
    client.delete(f"/api/folders/{trips}")
    assert offer(share(client, "https://new.clips.example/2"), "video")[1:] == (VIDEOS, "")


def test_everybody_has_own_choices(client: TestClient) -> None:
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "sam", "password": PASSWORD})
    sam = other(client)
    sam.post("/api/login", json={"username": "sam", "password": PASSWORD})
    private = folder(client, "Private", kind="video")
    load(client, preset=P720, folder=private, always=True)
    answer = share(sam, "https://clips.example/2")
    assert answer["action"] == "ask" and offer(answer, "video") == (P1080, VIDEOS, "")
    assert private not in [f["id"] for f in answer["folders"]]
    assert sam.get("/api/always").json() == []


def test_repeating_a_download_is_no_choice(client: TestClient) -> None:
    load(client, preset=P720)
    options = {"height": "480", "container": "mkv"}
    assert load(client, options=options, folder=VIDEOS)["options"] == options
    assert offer(share(client, "https://clips.example/2"), "video") == (P720, VIDEOS, "last")


def test_answer_has_all_folders_of_the_offered_types(client: TestClient) -> None:
    folder(client, "Own", kind="audio")
    answer = share(client, "https://clips.example/1")
    assert [f["name"] for f in answer["folders"]] == ["Own", "Videos", "Music"]
    assert "secret" not in str(answer)


# Always


def test_always_keeps_both_answers(client: TestClient) -> None:
    sets = folder(client, "Sets", kind="audio")
    # Tags do not matter any more: "always" is always the same.
    wild = folder(client, "Wild", parent=MUSIC, tags=["nature"])
    load(client, kind="audio", preset=MP3_SMALL, folder=sets, always=True)
    # Loaded before in this type: ask in spite of "always".
    known = share(client, "https://clips.example/1")
    assert (known["action"], known["always"], known["known"]) == ("ask", True, ["audio"])
    started = share(client, "https://clips.example/2")
    assert started["action"] == "started" and started["always"]
    job = finished(client, started["job"]["id"])
    assert job["options"]["bitrate"] == "128" and job["folder"] == "music/Sets"
    (entry,) = client.get("/api/always").json()
    assert (entry["host"], entry["kind"]) == ("clips.example", "audio")
    assert (entry["preset"]["name"], entry["folder"]["id"]) == ("MP3 (128 kbit)", sets)
    client.delete("/api/always/clips.example")
    asked = share(client, "https://clips.example/3")
    assert asked["action"] == "ask" and offer(asked, "audio") == (MP3_SMALL, wild, "tag")


def test_one_exception_does_not_change_always(client: TestClient) -> None:
    load(client, preset=P720, always=True)
    load(client, preset=MKV)
    load(client, kind="audio")
    assert finished(client, share(client, "https://clips.example/2")["job"]["id"])["options"] == {
        "height": "720", "container": "mp4",
    }  # fmt: skip
    # There is one answer for a site, so another type takes its place.
    load(client, kind="audio", always=True)
    assert [entry["kind"] for entry in client.get("/api/always").json()] == ["audio"]
    load(client, always=False)
    assert client.get("/api/always").json() == []


@pytest.mark.parametrize("gone", ["folders", "presets"])
def test_always_ends_with_its_folder_or_preset(client: TestClient, gone: str) -> None:
    """Nobody would expect the files at some other place, or in another format."""
    body = {"kind": "video", "options": {"height": "480"}}
    chosen = {
        "folders": folder(client, "Films", kind="video"),
        "presets": client.post("/api/presets", json=body).json()["id"],
    }
    load(client, folder=chosen["folders"], preset=chosen["presets"], always=True)
    client.delete(f"/api/{gone}/{chosen[gone]}")
    assert client.get("/api/always").json() == []
    asked = share(client, "https://clips.example/2")
    assert asked["action"] == "ask" and not asked["always"]
    # The next answer counts like any other.
    load(client, preset=P720, folder=VIDEOS)
    assert offer(share(client, "https://clips.example/2"), "video") == (P720, VIDEOS, "last")


def test_always_needs_the_type(client: TestClient, db: Database) -> None:
    load(client, url="https://photos.example/1", kind="images", always=True)
    db.run("UPDATE choices SET kind = 'video', preset_id = 1, folder_id = 1 WHERE host != ''")
    assert share(client, "https://photos.example/2")["action"] == "ask"


# Links


def test_a_link_is_always_asked_about(client: TestClient) -> None:
    """Also with one type, one preset and one folder: a new folder is made in step two."""
    answer = share(client, "https://photos.example/1")
    assert answer["action"] == "ask" and answer["kinds"] == ["images"]
    assert share(client, "https://photos.example/list")["action"] == "choose"
    broken = client.post("/api/share", json={"url": "https://photos.example/broken"})
    assert broken.status_code == 502


def test_single_items_are_not_read_before_asking(client: TestClient) -> None:
    # Reading this address fails, so an answer proves that nobody tried.
    link = {"url": "https://clips.example/one/broken", "title": "Shared"}
    for path, extra in (("share", {}), ("inspect", {"quick": True})):
        answer = client.post(f"/api/{path}", json={**link, **extra}).json()
        assert answer["reading"] and answer["kinds"] == ["video", "audio"]
        assert len(answer["offers"]) == 2
    assert client.post("/api/inspect", json=link).status_code == 502
    unknown = {"url": "https://clips.example/broken", "quick": True}
    assert client.post("/api/inspect", json=unknown).status_code == 502

    loaded = {"url": "https://clips.example/one/3"}
    load(client, **loaded, kind="audio", always=True)
    again = client.post("/api/share", json=loaded).json()
    assert again["action"] == "ask" and again["known"] == ["audio"]
    started = share(client, "https://clips.example/one/1", thumbnail="https://a.example/t")
    assert started["action"] == "started" and started["job"]["title"] == ""
    assert started["job"]["thumbnail"] == "https://a.example/t"
    assert finished(client, started["job"]["id"])["title"] == "Title"


def test_ytdlp_tells_what_needs_no_reading_without_a_package(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise everybody waits for seconds before every ordinary link."""
    tool = client.app.state.services.ytdlp  # type: ignore[attr-defined]
    monkeypatch.setattr(tool, "_ask_judge", lambda url: url.endswith("/video"))
    # Reading fails, so an answer proves that nobody tried.
    monkeypatch.setattr(tool, "_read", lambda *_, **__: json.loads(""))
    answer = share(client, f"{URL}video")
    assert answer["reading"] and answer["kinds"] == ["video", "audio"]
    assert client.post("/api/share", json={"url": f"{URL}channel"}).status_code == 502


def test_links_without_a_package_go_by_their_host(client: TestClient) -> None:
    load(client, url="https://www.blog.example/1", kind="audio", always=True)
    assert [entry["host"] for entry in client.get("/api/always").json()] == ["blog.example"]
    assert client.get("/api/jobs?view=history").json()[0]["site_name"] == "blog.example"
    load(client)
    stats = {s["site_id"]: s["site_name"] for s in client.get("/api/stats").json()}
    assert stats == {"blog.example": "blog.example", "demo/clips": "clips"}


def test_answer_for_the_extension_before_version_3(client: TestClient) -> None:
    """It is updated by the store, so it meets this server for some time."""
    films = folder(client, "Films", kind="audio")
    load(client, kind="audio", preset=MP3_SMALL, folder=films)
    answer = client.post(
        "/api/share", json={"url": "https://clips.example/2"}, headers=EXTENSION
    ).json()
    assert answer["suggested_kind"] == "audio" and answer["name"] == "clips"
    assert (answer["categories"], answer["quick_presets"]) == ([], [])
    # Without this key, "More ..." opens the share page, which has both steps.
    assert "presets" not in answer
    old = {"kind": "audio", "preset": None, "category": None, "subfolder": None, "always": True}
    body = {"url": "https://clips.example/2", "title": "", "thumbnail": "", "again": False, **old}
    answer = client.post("/api/jobs", json=body, headers=EXTENSION)
    assert answer.status_code == 201, answer.text
    job = answer.json()
    assert job["folder_id"] == films and job["options"]["bitrate"] == "128"
    assert client.get("/api/always").json()[0]["folder"]["id"] == films


def test_addresses_of_the_same_page(client: TestClient) -> None:
    load(client, url="https://clips.example/07")
    body = {"url": "https://clips.example/7", "kind": "video"}
    assert client.post("/api/jobs", json=body).status_code == 409
    assert share(client, "https://clips.example/07")["known"] == ["video"]


def test_nfo_files_only_where_wanted(client: TestClient, config: Config) -> None:
    root = config.download_dir
    assert load(client)["files"] == ["videos/Title.mp4"]
    with_nfo = {"path": "videos", "nfo": True}
    client.put(f"/api/folders/{VIDEOS}", json={"name": "Videos", **with_nfo})
    job = load(client)
    assert job["files"] == ["videos/Title_(2).mp4", "videos/Title_(2).nfo"]
    movie = ET.parse(root / job["files"][1]).getroot()
    assert movie.tag == "movie" and movie.findtext("title") == "Title"
    assert movie.findtext("tag") == "Nature"
    assert movie.findtext("url") == "https://clips.example/1"
    # Both files keep the same name when they move.
    (root / "videos/Best").mkdir()
    (root / "videos/Best/Title.nfo").write_text("mine")
    best = folder(client, "Best", parent=VIDEOS)
    client.patch("/api/jobs/folder", json={"jobs": [job["id"]], "folder": best})
    files = client.get("/api/jobs?view=history").json()[0]["files"]
    assert files == ["videos/Best/Title_(2).mp4", "videos/Best/Title_(2).nfo"]
    assert (root / "videos/Best/Title.nfo").read_text() == "mine"
    trips = folder(client, "Trips", kind="images", nfo=True)
    album = load(client, url="https://photos.example/1", kind="images", folder=trips)
    assert album["files"][-1] == "pictures/Trips/Title/gallery.nfo"
    client.delete(f"/api/jobs/{album['id']}?files=true")
    assert not (root / "pictures/Trips/Title").exists()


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
    assert answer["only_for"]["audio"]["bitrate"][0] == "format"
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
    # Loading an old download again keeps what it was; the preset adds nothing.
    again = load(client, kind="audio", preset=car, options={"format": "mp3"})
    assert again["options"]["bitrate"] == "best"
