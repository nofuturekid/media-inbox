"""The inbox, and several links that are decided on together."""

from typing import Any

from fastapi.testclient import TestClient

from .conftest import wait_for
from .test_app import PASSWORD, bearer, other
from .test_library import MUSIC, P720, P1080, VIDEOS, client, folder, load

__all__ = ["client"]  # The fixture with the package "demo".


def paste(client: TestClient, *urls: str) -> dict[str, Any]:
    """Add links and wait until they are read."""
    answer = client.post("/api/inbox/many", json={"urls": urls})
    assert answer.status_code == 201, answer.text
    wait_for(lambda: all(entry["read"] for entry in client.get("/api/inbox").json()))
    result: dict[str, Any] = answer.json()
    return result


def together(client: TestClient, ids: list[int]) -> dict[str, Any]:
    result: dict[str, Any] = client.post("/api/inbox/offers", json={"ids": ids}).json()
    return result


def test_inbox(client: TestClient) -> None:
    first = client.post("/api/inbox", json={"url": "https://clips.example/1"}).json()["id"]
    client.post("/api/inbox", json={"url": "https://clips.example/broken", "title": "Mine"})
    entries = wait_for(
        lambda: (
            (found := client.get("/api/inbox").json()) and all(e["read"] for e in found) and found
        )
    )
    assert [(e["title"], e["error"]) for e in entries] == [("Mine", "Gone"), ("From page", "")]
    assert [e["ready"] for e in entries] == [False, True]
    client.post("/api/inbox", json={"url": "https://clips.example/1"})
    entries = client.get("/api/inbox").json()
    assert len(entries) == 2 and entries[0]["id"] != first
    load(client, inbox=entries[0]["id"])
    assert len(client.get("/api/inbox").json()) == 1


def test_loaded_links_are_marked(client: TestClient) -> None:
    load(client, url="https://clips.example/1", kind="audio")
    paste(client, "https://clips.example/1", "https://blog.example/broken")
    new, old = client.get("/api/inbox").json()
    assert (old["known"], new["known"]) == (["audio"], [])
    assert (old["site_name"], new["site_name"]) == ("clips", "blog.example")


def test_one_bad_link_does_not_stop_the_others(client: TestClient) -> None:
    answer = paste(
        client, "https://clips.example/2", "nonsense", "http://127.0.0.1/x", "http://[x",
        "https://clips.example/1", "https://a.example/" + "a" * 5000,
        # The same page under another address, and the same address again.
        "https://clips.example/02", "https://clips.example/1",
    )  # fmt: skip
    assert [entry["url"][:18] for entry in answer["rejected"]] == [
        "nonsense", "http://127.0.0.1/x", "http://[x", "https://a.example/",
    ]  # fmt: skip
    assert all(entry["reason"] for entry in answer["rejected"])
    urls = {entry["id"]: entry["url"] for entry in client.get("/api/inbox").json()}
    # In the order of the list, so the choice is shown the way it was pasted.
    assert [urls[number] for number in answer["ids"]] == [
        "https://clips.example/2", "https://clips.example/1",
    ]  # fmt: skip


def test_what_several_links_have_in_common(client: TestClient) -> None:
    trips = folder(client, "Trips", kind="video")
    load(client, url="https://clips.example/1", preset=P720, folder=trips)
    ids = paste(
        client, "https://clips.example/1", "https://clips.example/2", "https://photos.example/1",
        "https://clips.example/list", "https://clips.example/broken",
    )["ids"]  # fmt: skip
    answer = together(client, [*reversed(ids), 999])
    offers = {offer["kind"]: offer for offer in answer["offers"]}
    assert list(offers) == ["video", "audio", "images"]
    assert offers["video"]["ids"] == ids[:2] and offers["video"]["known"] == ids[:1]
    assert offers["audio"]["known"] == [] and offers["images"]["ids"] == ids[2:3]
    # Both links would get the same, so it is suggested with its reason.
    video = offers["video"]
    assert (video["preset"], video["folder"], video["reason"]) == (P720, trips, "last")
    assert answer["hosts"] == ["clips.example", "photos.example"]
    # A list has a choice of its own, and one that failed has to be looked at.
    assert set(answer["left"]) == {*ids[3:], 999}
    assert {f["kind"] for f in answer["folders"]} == {"video", "audio", "images"}


def test_links_that_do_not_agree_get_the_general_suggestion(client: TestClient) -> None:
    trips = folder(client, "Trips", kind="video")
    load(client, url="https://clips.example/1", preset=P720, folder=trips)
    load(client, url="https://two.clips.example/1", preset=P1080, folder=VIDEOS)
    ids = paste(client, "https://clips.example/2", "https://two.clips.example/2")["ids"]
    video, audio = together(client, ids)["offers"]
    # The sites disagree, so what was used last for videos decides.
    assert (video["preset"], video["folder"], video["reason"]) == (P1080, VIDEOS, "recent")
    assert (audio["folder"], audio["reason"]) == (MUSIC, "")
    # The tags of a page are kept with its link.
    wild = folder(client, "Wild", kind="video", tags=["nature"])
    video = together(client, ids)["offers"][0]
    assert (video["preset"], video["folder"], video["reason"]) == (P1080, wild, "tag")


def test_links_that_are_surely_one_item_need_no_reading(client: TestClient) -> None:
    services = client.app.state.services  # type: ignore[attr-defined]
    services.inbox._pool.submit = lambda *_: None
    body = {"urls": ["https://clips.example/one/1", "https://clips.example/1"]}
    ids = client.post("/api/inbox/many", json=body).json()["ids"]
    answer = together(client, ids)
    assert answer["offers"][0]["ids"] == ids[:1] and answer["left"] == ids[1:]


def test_inbox_is_private(client: TestClient) -> None:
    client.put("/api/login", json={"mode": "password", "password": PASSWORD})
    client.post("/api/users", json={"username": "sam", "password": PASSWORD})
    sam = other(client)
    sam.post("/api/login", json={"username": "sam", "password": PASSWORD})
    ids = paste(client, "https://clips.example/1")["ids"]
    assert sam.get("/api/inbox").json() == []
    assert together(sam, ids) == {"offers": [], "folders": [], "hosts": [], "left": ids}
    # A device that may only add can paste, but not look.
    key = client.post("/api/devices/tokens", json={"name": "Script"}).json()["key"]
    script = {"headers": bearer(key)}
    links = {"urls": ["https://clips.example/2"]}
    assert other(client).post("/api/inbox/many", json=links, **script).status_code == 201
    assert other(client).post("/api/inbox/offers", json={"ids": ids}, **script).status_code == 403
