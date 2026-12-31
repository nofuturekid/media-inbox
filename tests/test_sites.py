import json
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from media_inbox import net, sites
from media_inbox.sites import GENERIC, Context, Package, Site, SiteRegistry, read_with_ytdlp

URL = "https://clips.example/1"
Pages = dict[str, str]


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> Pages:
    """Answers of the net by address; anything else does not exist."""
    known: Pages = {}

    def fetch(url: str, *_: Any) -> str:
        if url not in known:
            raise OSError("404")
        return known[url]

    monkeypatch.setattr(net, "fetch_text", fetch)
    return known


def preview(site: Site = GENERIC) -> tuple[str, str]:
    return site.preview(Context(False, lambda _: {}), URL)


# Title and picture


def test_any_page_tells_title_and_picture(pages: Pages) -> None:
    pages[URL] = """<head><meta charset=utf-8><link rel=icon href=/i.png>
        <META content='Cats &amp; "Dogs" > birds' property="og:title">
        <meta name="og:image" content="/big.jpg?a=1&amp;b=2" />
        <meta property="og:title" content="Advertisement">"""
    assert preview() == ('Cats & "Dogs" > birds', "https://clips.example/big.jpg?a=1&b=2")


def test_page_may_name_an_oembed_address(pages: Pages) -> None:
    link = '<link rel="alternate" type="application/json+oembed" href="/about?u=1&amp;f=json">'
    pages[URL] = link
    pages["https://clips.example/about?u=1&f=json"] = json.dumps(
        {"title": "Song", "thumbnail_url": "https://i.example/1.jpg"}
    )
    assert preview() == ("Song", "https://i.example/1.jpg")
    # What the page says itself is kept.
    pages[URL] = link + '<meta property="og:title" content="Page">'
    assert preview() == ("Page", "https://i.example/1.jpg")
    pages["https://clips.example/about?u=1&f=json"] = "Unauthorized"
    assert preview() == ("Page", "")


def test_package_may_name_an_oembed_address(pages: Pages) -> None:
    site = Site("a/b", "Clips", ("clips.example",), ("video",), oembed="https://o.example/e")
    pages["https://o.example/e?format=json&url=https%3A%2F%2Fclips.example%2F1"] = (
        '{"title": "Song", "thumbnail_url": "https://i.example/1.jpg"}'
    )
    assert preview(site) == ("Song", "https://i.example/1.jpg")


def test_pictures_have_an_ordinary_address(pages: Pages) -> None:
    pages[URL] = '<meta property="og:image" content="javascript:alert(1)">'
    assert preview() == ("", "")


@pytest.mark.parametrize("error", [OSError("gone"), LookupError("unknown encoding"), TypeError()])
def test_preview_never_fails(error: Exception, monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(*_: Any) -> str:
        raise error

    monkeypatch.setattr(net, "fetch_text", fetch)
    assert preview() == ("", "")


def test_slow_site_does_not_hold_up_the_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()

    def fetch(*_: Any) -> str:
        release.wait(5)
        return ""

    monkeypatch.setattr(net, "fetch_text", fetch)
    monkeypatch.setattr(sites, "PREVIEW_SECONDS", 0.05)
    started = time.monotonic()
    assert preview() == ("", "")
    assert time.monotonic() - started < 2
    release.set()


@pytest.mark.parametrize("part", ["<meta ", '<meta "', "<link a='<meta \"", "<meta a=b "])
def test_hostile_page_does_not_keep_the_server_busy(part: str, pages: Pages) -> None:
    pages[URL] = part * (net.MAX_PAGE_BYTES // len(part))
    started = time.monotonic()
    preview()
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("part", ["a" * 4900, "a " * 2450, "a" + " " * 4900, "a=" * 2450])
def test_long_tags_do_not_keep_the_server_busy(part: str, pages: Pages) -> None:
    """A search for a pattern stops every other request, so the time limit cannot help."""
    pages[URL] = f"<meta {part}>" * 500 + '<meta property="og:title" content="End">'
    started = time.monotonic()
    sites._read_page(Context(False, lambda _: {}), URL)
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("private", [False, True])
@pytest.mark.parametrize("way", ["redirect", "oembed"])
def test_page_cannot_send_the_app_into_the_local_network(
    way: str, private: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            inside = f"http://127.0.0.1:{self.server.server_port}/inside"  # type: ignore[attr-defined]
            moved = way == "redirect" and self.path == "/1"
            self.send_response(302 if moved else 200)
            if moved:
                self.send_header("Location", inside)
            self.end_headers()
            self.wfile.write(
                f'<link type="application/json+oembed" href="{inside}">'.encode()
                if self.path == "/1"
                else b'{"title": "Secret"}'
            )

        def log_message(self, *_: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    connect = socket.create_connection
    # The first address looks like a public one, but this server answers.
    monkeypatch.setattr(
        socket, "create_connection", lambda _, *rest: connect(server.server_address, *rest)
    )
    try:
        GENERIC.preview(Context(private, lambda _: {}), "http://clips.example/1")
    finally:
        server.shutdown()
        server.server_close()
    # Only who allows private addresses gets there.
    assert asked == (["/1", "/inside"] if private else ["/1"])


# Lists


def read(data: dict[str, Any], url: str = URL, page: int = 1) -> tuple[Any, list[str]]:
    asked = []

    def ytdlp(_: str, *, single: bool, items: str) -> dict[str, Any]:
        asked.append(items)
        return {"_type": "playlist", **data}

    return read_with_ytdlp(Context(False, ytdlp, page), url), asked


def entries(count: int) -> list[dict[str, str]]:
    return [{"id": f"id{n}", "url": f"https://clips.example/id{n}"} for n in range(count)]


def test_lists_are_read_page_by_page() -> None:
    item, asked = read({"entries": entries(100), "playlist_count": 201})
    assert (asked, item.pages, item.open_end) == (["1:100"], 3, False)
    _, asked = read({"entries": entries(100), "playlist_count": 201}, page=2)
    assert asked == ["101:200"]


def test_lists_without_a_known_end_offer_one_more_page() -> None:
    # Entries that are gone still count, or the list would seem to end here.
    item, _ = read({"entries": [*entries(99), None]}, page=4)
    assert (item.pages, item.open_end, len(item.entries)) == (5, True, 99)
    item, _ = read({"entries": entries(30)}, page=5)
    assert (item.pages, item.open_end) == (5, False)


@pytest.mark.parametrize(
    ("url", "single"),
    [
        ("https://clips.example/watch?v=id2&list=L", "https://clips.example/id2"),
        ("https://short.example/id2?list=L", "https://clips.example/id2"),
        ("https://clips.example/list?list=L", ""),
        ("https://clips.example/watch?v=id2x&list=L", ""),
        # Here the list itself has the id of one of its entries.
        ("https://clips.example/album?id=id1", ""),
    ],
)
def test_link_to_an_item_inside_a_list_offers_both(url: str, single: str) -> None:
    list_id = "id1" if "album" in url else "L"
    assert read({"id": list_id, "entries": entries(3)}, url)[0].single_url == single


def test_usual_address_of_a_short_link_is_kept() -> None:
    context = Context(False, lambda _, **__: {"webpage_url": "https://clips.example/watch?v=1"})
    item = read_with_ytdlp(context, "https://short.example/1")
    # The history finds an item again by it, whatever link was used.
    assert item.details()["address"] == "https://clips.example/watch?v=1"


# One item or a list


def test_who_decides_whether_a_link_is_one_item() -> None:
    asked = []

    def ytdlp(url: str) -> bool | None:
        asked.append(url)
        return "list" not in url

    pattern = (re.compile("/album/"),)
    plain = Site("a/plain", "", ("plain.example",), ("video",), single=pattern)
    module = Site("a/module", "", ("module.example",), ("images",), module=sites, single=pattern)
    registry = SiteRegistry(ytdlp)
    registry.set_packages([Package("a", "", "", (plain, module))])
    assert registry.is_single("https://plain.example/album/list") is True
    assert registry.is_single("https://module.example/album/1") is True
    # Only the module knows what it makes of its pages, so yt-dlp is not asked.
    assert registry.is_single("https://module.example/1") is None
    assert asked == []
    assert registry.is_single("https://plain.example/1") is True
    assert registry.is_single("https://plain.example/list") is False
    assert registry.is_single(URL) is True
    assert SiteRegistry().is_single(URL) is None
