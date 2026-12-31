"""Folders: what they take over, who may change them, and that no two get into each other's way."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from media_inbox.app import create_app
from media_inbox.config import Config
from media_inbox.db import Database

from .test_app import PASSWORD, other

VIDEOS, MUSIC, PICTURES = 1, 2, 3


@pytest.fixture
def client(config: Config, db: Database) -> Iterator[TestClient]:
    with TestClient(create_app(config)) as test_client:
        yield test_client


@pytest.fixture
def sam(client: TestClient) -> TestClient:
    """Somebody without administrator rights; the first client is the administrator."""
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "sam", "password": PASSWORD})
    browser = other(client)
    browser.post("/api/login", json={"username": "sam", "password": PASSWORD})
    return browser


def create(client: TestClient, name: str, **values: Any) -> dict[str, Any]:
    if "parent" not in values:
        values = {"kind": "video", **values}
    answer = client.post("/api/folders", json={"name": name, **values})
    assert answer.status_code == 201, answer.text
    result: dict[str, Any] = answer.json()
    return result


def refused(client: TestClient, method: str, address: str, status: int, **body: Any) -> str:
    answer = client.request(method, f"/api/folders{address}", json=body or None)
    assert answer.status_code == status, answer.text
    return str(answer.json()["detail"])


def names(client: TestClient) -> list[str]:
    return [f["full_path"] for f in client.get("/api/folders").json()]


def test_three_folders_from_the_start(client: TestClient) -> None:
    folders = client.get("/api/folders").json()
    assert [(f["name"], f["full_path"], f["kind"]) for f in folders] == [
        ("Videos", "videos", "video"), ("Music", "music", "audio"),
        ("Pictures", "pictures", "images"),
    ]  # fmt: skip
    assert all(f["fixed"] and f["shared"] and not f["nfo"] for f in folders)
    # They can be changed, but something always has to be there to choose.
    body = {"name": "Films", "path": "media/films", "tags": [], "nfo": True}
    changed = client.put(f"/api/folders/{VIDEOS}", json=body).json()
    assert (changed["name"], changed["full_path"], changed["nfo"]) == ("Films", "media/films", True)
    assert "always there" in refused(client, "DELETE", f"/{VIDEOS}", 400)
    assert "always shared" in refused(client, "PUT", f"/{VIDEOS}/shared", 400, shared=False)
    # New main folders follow the place somebody gave the first one.
    assert create(client, "New")["full_path"] == "media/films/New"


def test_a_folder_inside_takes_over_what_the_main_folder_says(client: TestClient) -> None:
    main = create(client, "Television", path="videos/TV", nfo=True, detailed_names=True)
    # What it says about itself does not count.
    inside = create(client, "Late shows", parent=main["id"], kind="audio", shared=True, nfo=False)
    assert inside["full_path"] == "videos/TV/Late_shows" and inside["depth"] == 1
    assert (inside["kind"], inside["shared"]) == ("video", False)
    assert inside["nfo"] and inside["detailed_names"]
    # Later changes reach it as well.
    body = {"name": "Television", "path": "tv", "tags": [], "nfo": False}
    client.put(f"/api/folders/{main['id']}", json=body)
    inside = next(f for f in client.get("/api/folders").json() if f["id"] == inside["id"])
    assert inside["full_path"] == "tv/Late_shows"
    assert not inside["nfo"] and inside["detailed_names"]


def test_switches_only_where_they_do_something(client: TestClient) -> None:
    switches = {"nfo": True, "detailed_names": True}
    music = create(client, "Sets", kind="audio", **switches)
    assert not music["nfo"] and not music["detailed_names"]
    images = create(client, "Trips", kind="images", **switches)
    assert images["nfo"] and not images["detailed_names"]


def test_path_from_the_name(client: TestClient) -> None:
    films = create(client, "Ärger & Films: (Live)")
    assert films["name"] == "Ärger & Films: (Live)"
    assert films["path"] == films["full_path"] == "videos/Aerger_Films_Live"
    # Other names can lead to the same path; nobody has to solve that by hand.
    assert create(client, "Ärger Films Live")["path"] == "videos/Aerger_Films_Live_2"
    assert create(client, "???")["path"] == "videos/folder"
    # A path somebody typed stays as it is, and leaving it empty later makes one again.
    typed = create(client, "Rock", kind="audio", path=" my music/Rock & Pop ")
    assert typed["full_path"] == "my music/Rock & Pop"
    body = {"name": "Rock", "path": "", "tags": []}
    assert client.put(f"/api/folders/{typed['id']}", json=body).json()["path"] == "music/Rock"


def test_folders_stay_below_the_download_folder(client: TestClient) -> None:
    for path in ("../x", "/etc", "a/../../b", "C:\\x", ".media-inbox", "a/.media-inbox"):
        refused(client, "POST", "", 400, name="x", kind="video", path=path)
        refused(client, "PUT", f"/{VIDEOS}", 400, name="Videos", path=path, tags=[])
    assert names(client) == ["videos", "music", "pictures"]


def test_no_two_folders_for_the_same_place(client: TestClient) -> None:
    films = create(client, "Films", path="videos/Films", shared=True)
    # The same place, reached through the main folder and in other letters.
    assert "on disk" in refused(client, "POST", "", 400, name="f", parent=VIDEOS, path="films")
    assert "on disk" in refused(client, "POST", "", 400, name="f", kind="audio", path="MUSIC",
                                shared=True)  # fmt: skip
    # Also what lies inside must not land on another folder.
    create(client, "Old", parent=films["id"])
    create(client, "x", shared=True, path="tv/Old")
    body = {"name": "Films", "path": "tv", "tags": []}
    assert "on disk" in refused(client, "PUT", f"/{films['id']}", 400, **body)
    assert "videos/Films/Old" in names(client)
    # Own folders are another list, so a place can be in both.
    own = create(client, "Films", path="videos/Films")
    assert "with this name" in refused(client, "PUT", f"/{own['id']}/shared", 400, shared=True)
    assert "with this name" in refused(client, "POST", "", 400, name="FILMS", kind="video")
    # Another type or another place may use the name.
    create(client, "Films", kind="audio")
    create(client, "Films", parent=own["id"])


def test_limits(client: TestClient) -> None:
    parent = VIDEOS
    for name in ("1", "2", "3"):
        parent = create(client, name, parent=parent)["id"]
    assert "four levels" in refused(client, "POST", "", 400, name="4", parent=parent)
    long = "/".join(["a" * 100] * 5)
    assert "too long" in refused(client, "POST", "", 400, name="x", kind="video", path=long)
    # The path of a main folder counts for everything inside.
    body = {"name": "Videos", "path": long[:-5], "tags": []}
    assert "too long" in refused(client, "PUT", f"/{VIDEOS}", 400, **body)
    assert "choose a type" in refused(client, "POST", "", 400, name="x")
    assert "enter a name" in refused(client, "POST", "", 400, name=" ", kind="video")


def test_order_is_a_tree(client: TestClient) -> None:
    zoo = create(client, "Zoo", shared=True, path="zoo")
    create(client, "b", parent=zoo["id"])
    create(client, "A", parent=zoo["id"])
    create(client, "alpha", shared=True, path="alpha")
    create(client, "own", path="own")
    assert names(client) == [
        "own", "videos", "music", "pictures", "alpha", "zoo", "zoo/A", "zoo/b"
    ]  # fmt: skip


def test_own_folders_are_private_and_shared_ones_protected(
    client: TestClient, sam: TestClient
) -> None:
    private = create(client, "Private")["id"]
    shared = create(client, "Family", shared=True)["id"]
    assert "videos/Private" not in names(sam) and "videos/Family" in names(sam)
    change = {"name": "x", "path": "x", "tags": []}
    # Nobody learns that the folder exists.
    refused(sam, "PUT", f"/{private}", 404, **change)
    refused(sam, "POST", "", 404, name="x", parent=private)
    refused(sam, "POST", f"/{private}/copy", 404)
    refused(sam, "DELETE", f"/{private}", 404)
    link = {"url": "https://a.example/1", "kind": "video", "folder": private}
    assert sam.post("/api/jobs", json=link).status_code == 404
    refused(client, "PUT", f"/{create(sam, 'Mine')['id']}/shared", 404, shared=True)
    # Shared ones can be used by everybody, but only administrators change what others see.
    refused(sam, "PUT", f"/{shared}", 403, **change)
    refused(sam, "POST", "", 403, name="x", parent=shared)
    refused(sam, "POST", "", 403, name="x", kind="video", shared=True)
    refused(sam, "PUT", f"/{shared}/shared", 403, shared=False)
    refused(sam, "DELETE", f"/{shared}", 403)
    own = create(sam, "Own")["id"]
    create(sam, "Inside", parent=own)
    assert sam.delete(f"/api/folders/{own}").status_code == 200


def test_moving_between_mine_and_shared(client: TestClient, sam: TestClient) -> None:
    films = create(client, "Films")
    inside = create(client, "Old", parent=films["id"])["id"]
    assert "main folder" in refused(client, "PUT", f"/{inside}/shared", 400, shared=True)
    assert client.put(f"/api/folders/{films['id']}/shared", json={"shared": True}).json()["shared"]
    assert "videos/Films/Old" in names(sam)
    client.put(f"/api/folders/{films['id']}/shared", json={"shared": False})
    assert "videos/Films" not in names(sam) and "videos/Films/Old" in names(client)


def test_copy_of_a_shared_folder(client: TestClient, sam: TestClient) -> None:
    client.put(f"/api/folders/{VIDEOS}", json={"name": "Videos", "path": "videos", "tags": ["tv"],
                                               "nfo": True})  # fmt: skip
    films = create(client, "Films", parent=VIDEOS)["id"]
    create(client, "Old", parent=films)
    copy = sam.post(f"/api/folders/{VIDEOS}/copy")
    assert copy.status_code == 201
    copied = copy.json()
    assert (copied["shared"], copied["fixed"], copied["nfo"]) == (False, False, True)
    assert copied["tags"] == ["tv"]
    own = [f["full_path"] for f in sam.get("/api/folders").json() if not f["shared"]]
    assert own == ["videos", "videos/Films", "videos/Films/Old"]
    # The copy belongs to Sam and does not change with the original.
    assert sam.delete(f"/api/folders/{copied['id']}").status_code == 200
    assert "videos/Films/Old" in names(sam)
    assert "main folder" in refused(sam, "POST", f"/{films}/copy", 400)
    mine = create(sam, "Mine")["id"]
    assert "main folder" in refused(sam, "POST", f"/{mine}/copy", 400)


def test_tags_are_compared_in_lower_case(client: TestClient) -> None:
    folder = create(client, "Live", tags=[" Concert", "concert", "", "Live"])
    assert folder["tags"] == ["concert", "live"]


def test_devices_that_only_add_cannot_make_folders(client: TestClient, sam: TestClient) -> None:
    key = client.post("/api/devices/tokens", json={"name": "Script"}).json()["key"]
    headers = {"Authorization": f"Bearer {key}"}
    script = other(client)
    body = {"name": "x", "kind": "video"}
    assert script.post("/api/folders", json=body, headers=headers).status_code == 403
    assert script.get("/api/folders", headers=headers).status_code == 403
