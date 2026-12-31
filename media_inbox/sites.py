"""Sites: which kinds a link offers and how to read it.

Every link works through yt-dlp, and the app itself knows no single site. A site only describes
what differs from that. Sites come in packages; docs/site-packages.md describes the format.
"""

import html
import importlib.util
import json
import re
import threading
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from itertools import islice
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from . import net

# Raise this only when existing packages would break.
API_VERSION = 1
KINDS = ("video", "audio", "images")
# Entries of a list that are read at a time. Some lists have thousands, others never end.
PAGE_ENTRIES = 100
# After this time a link is shown without title and picture, until it is read completely.
PREVIEW_SECONDS = 5
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
_TAG_START = re.compile(r"<(?:meta|link)\s", re.IGNORECASE)
_TAG = re.compile(r"""<\w+\s(?:[^>"']|"[^"]*"|'[^']*')*+>""")
_ATTRIBUTE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")


@dataclass
class Entry:
    """One entry of a playlist or overview page."""

    url: str
    title: str = ""
    id: str = ""
    thumbnail: str = ""


@dataclass
class Item:
    """What a site knows about a link. Only the fields that apply are filled."""

    title: str = ""
    id: str = ""
    kinds: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    date: str = ""  # YYYY-MM-DD
    description: str = ""
    studio: str = ""
    performers: list[str] = field(default_factory=list)
    thumbnail: str = ""
    entries: list[Entry] = field(default_factory=list)
    # Large overviews return one page of entries at a time.
    pages: int = 1
    # The number of pages is unknown: "pages" is only one more than the page that was read.
    open_end: bool = False
    # The address of the one item a link names besides its list.
    single_url: str = ""
    # The usual address of the page, if the link is only a short form of it.
    address: str = ""
    images: list[str] = field(default_factory=list)
    # A direct address for yt-dlp, if it cannot read the page itself.
    media_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def details(self) -> dict[str, Any]:
        """Return what is worth keeping about a download."""
        names = (
            "id", "address", "tags", "date", "description", "studio", "performers", "thumbnail",
        )  # fmt: skip
        return {name: value for name in names if (value := getattr(self, name))}

    def to_dict(self) -> dict[str, Any]:
        """Return plain data for the API."""
        return asdict(self)


@dataclass(frozen=True)
class Context:
    """Everything a site module gets from the app."""

    allow_private: bool
    # Reads a link with yt-dlp and returns its JSON.
    ytdlp: Callable[..., dict[str, Any]]
    # The requested page of an overview, starting at 1.
    page: int = 1
    # The [settings] of site.toml.
    settings: dict[str, Any] = field(default_factory=dict)

    def fetch(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        data: dict[str, str] | list[tuple[str, str]] | None = None,
    ) -> str:
        """Download a page as text. With data, it is sent as a form."""
        return net.fetch_text(url, headers, self.allow_private, data)


@dataclass(frozen=True)
class Site:
    """One site of a package."""

    id: str
    name: str
    urls: tuple[str, ...]
    kinds: tuple[str, ...]
    package: str = ""
    module: ModuleType | None = None
    settings: dict[str, Any] = field(default_factory=dict, compare=False)
    # Target folder instead of the one for the kind.
    folder: str = ""
    # Write an .nfo file next to each download.
    nfo: bool = False
    # Name videos "Performer_-_Title_[1080p]" instead of "Title".
    detailed_names: bool = False
    # Patterns whose matches are removed from titles, such as the name of the site.
    title_remove: tuple[re.Pattern[str], ...] = ()
    # Addresses that are surely one item offering all kinds, so nobody has to wait to choose.
    single: tuple[re.Pattern[str], ...] = ()
    # Where the site tells title and picture of a link quickly (https://oembed.com).
    oembed: str = ""
    # Arguments for yt-dlp that make reading faster. Not used for downloads.
    read_args: tuple[str, ...] = ()

    def match(self, url: str) -> int:
        """Return how specific this site matches a URL; 0 means not at all."""
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        best = 0
        for pattern in self.urls:
            domain, slash, path = pattern.partition("/")
            if host != domain and not host.endswith("." + domain):
                continue
            if slash and not parts.path.startswith("/" + path):
                continue
            best = max(best, len(pattern))
        return best

    def is_single(self, url: str) -> bool:
        """Tell from the address alone that a link is one item and not a list."""
        parts = urlsplit(url)
        address = f"{parts.hostname or ''}{parts.path}" + (f"?{parts.query}" if parts.query else "")
        return any(pattern.search(address) for pattern in self.single)

    def canonical(self, url: str) -> str:
        """Return the one address for a page that can be reached under several."""
        if self.module is not None and hasattr(self.module, "canonical"):
            return str(self.module.canonical(url))
        return url

    def clean_title(self, title: str) -> str:
        """Apply the patterns of the package. A title never becomes empty."""
        cleaned = title
        for pattern in self.title_remove:
            cleaned = pattern.sub("", cleaned)
        return cleaned.strip() or title

    def preview(self, context: Context, url: str) -> tuple[str, str]:
        """Return title and picture quickly. What the site does not tell in time is empty."""
        found = [("", "")]

        def look() -> None:
            try:
                if self.oembed:
                    query = urlencode({"format": "json", "url": url})
                    found.append(_ask_oembed(context, f"{self.oembed}?{query}"))
                else:
                    found.append(_read_page(context, url))
            except Exception:  # pylint: disable=broad-exception-caught
                pass  # Reading the link completely explains what is wrong.

        # A slow site may send a little every few seconds, so only the whole can be limited.
        worker = threading.Thread(target=look, name="preview", daemon=True)
        worker.start()
        worker.join(PREVIEW_SECONDS)
        title, picture = found[-1]
        return title and self.clean_title(title), picture

    def inspect(self, context: Context, url: str) -> Item:
        """Read a link. Raises an exception with a readable message on failure."""
        if self.module is not None and hasattr(self.module, "inspect"):
            item = self.module.inspect(replace(context, settings=self.settings), url)
            if not isinstance(item, Item):
                raise TypeError(f"The module of {self.name} did not return an Item.")
        else:
            item = read_with_ytdlp(context, url, self.read_args, self.is_single(url))
        item.title = self.clean_title(item.title)
        for entry in item.entries:
            entry.title = self.clean_title(entry.title)
        offered = item.kinds or list(self.kinds)
        item.kinds = [kind for kind in self.kinds if kind in offered] or list(self.kinds)
        return item


GENERIC = Site("generic", "", (), ("video", "audio"))


def _ask_oembed(context: Context, address: str) -> tuple[str, str]:
    """Return title and picture from an oEmbed address (https://oembed.com)."""
    data = parse_json(context.fetch(address))
    return str(data.get("title") or ""), _picture(address, str(data.get("thumbnail_url") or ""))


def _read_page(context: Context, url: str) -> tuple[str, str]:
    """Return title and picture a page names for previews, by OpenGraph or oEmbed."""
    page = context.fetch(url)
    named: dict[str, str] = {}
    oembed = ""
    # Limits for the number and length of tags, so no page can keep the server busy.
    for start in islice(_TAG_START.finditer(page), 500):
        tag = _TAG.match(page, start.start(), start.start() + 5000)
        if tag is None:
            continue
        values = {
            match[1].lower(): html.unescape(match[2] or match[3] or match[4] or "").strip()
            for match in _ATTRIBUTE.finditer(tag[0])
        }
        name = values.get("property") or values.get("name") or ""
        if values.get("content"):
            named.setdefault(name.lower(), values["content"])
        if values.get("type", "").lower() == "application/json+oembed":
            oembed = oembed or values.get("href", "")
    title, picture = named.get("og:title", ""), _picture(url, named.get("og:image", ""))
    if oembed and not (title and picture):
        try:
            more = _ask_oembed(context, urljoin(url, oembed))
        except (OSError, ValueError):
            more = "", ""
        title, picture = title or more[0], picture or more[1]
    return title, picture


def _picture(page: str, address: str) -> str:
    """Complete the address of a picture. Browsers load it, so it must be an ordinary one."""
    address = urljoin(page, address) if address else ""
    return address if address.startswith(("http://", "https://")) else ""


def item_from_ytdlp(data: dict[str, Any]) -> Item:
    """Take over the general fields of yt-dlp metadata."""
    address = str(data.get("webpage_url") or "")
    date = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", str(data.get("upload_date") or ""))
    return Item(
        title=str(data.get("title") or ""),
        id=str(data.get("id") or ""),
        tags=[str(tag) for tag in data.get("tags") or []],
        date="-".join(date.groups()) if date else "",
        description=str(data.get("description") or ""),
        studio=str(data.get("channel") or data.get("uploader") or ""),
        performers=[str(name) for name in data.get("cast") or []],
        thumbnail=str(data.get("thumbnail") or ""),
        address=address if address.startswith(("http://", "https://")) else "",
    )


def read_with_ytdlp(
    context: Context, url: str, read_args: tuple[str, ...] = (), single: bool = False
) -> Item:
    """Turn yt-dlp metadata into an Item. With single, a list in the address is ignored.

    Of a list, only the entries of ``context.page`` are read.
    """
    first = (context.page - 1) * PAGE_ENTRIES + 1
    items = f"{first}:{first + PAGE_ENTRIES - 1}"
    data = context.ytdlp(url, *read_args, single=single, items=items)
    item = item_from_ytdlp(data)
    if data.get("_type") in ("playlist", "multi_video"):
        read = data.get("entries") or []
        item.entries = [
            Entry(
                str(entry.get("webpage_url") or entry.get("url")),
                str(entry.get("title") or ""),
                str(entry.get("id") or ""),
                str((entry.get("thumbnails") or [{}])[0].get("url") or ""),
            )
            for entry in read
            if entry and (entry.get("webpage_url") or entry.get("url"))
        ]
        if count := data.get("playlist_count"):
            item.pages = max(1, -(-int(count) // PAGE_ENTRIES))
        else:
            item.open_end = len(read) >= PAGE_ENTRIES
            item.pages = context.page + item.open_end
        item.single_url = _named_entry(url, item)
        return item
    formats = data.get("formats") or []
    if formats and all(entry.get("vcodec") == "none" for entry in formats):
        item.kinds = ["audio"]
    return item


def _named_entry(url: str, item: Item) -> str:
    """Return the address of the entry that a link to a list names as well."""
    parts = urlsplit(url)
    named = {value for _, value in parse_qsl(parts.query)}
    if named:
        # Short links have the entry in the path and only the list behind it.
        named.add(parts.path.rstrip("/").rpartition("/")[2])
    named -= {"", item.id}
    return next((entry.url for entry in item.entries if entry.id in named), "")


@dataclass(frozen=True)
class Package:
    """A loaded package folder."""

    id: str
    name: str
    version: str
    sites: tuple[Site, ...]


def load_package(folder: Path) -> Package:
    """Load a package folder. Raises ValueError with a readable message."""
    try:
        data = tomllib.loads((folder / "package.toml").read_text("utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"package.toml cannot be read: {error}") from error
    package_id = str(data.get("id", ""))
    if not _ID.fullmatch(package_id):
        raise ValueError("The package needs an id of lowercase letters, digits and hyphens.")
    if data.get("api") != API_VERSION:
        raise ValueError(
            f"The package is made for interface {data.get('api')}, this app provides {API_VERSION}."
        )
    sites = [
        _load_site(path.parent, package_id) for path in sorted(folder.glob("sites/*/site.toml"))
    ]
    return Package(
        package_id, str(data.get("name", package_id)), str(data.get("version", "")), tuple(sites)
    )


def _load_site(folder: Path, package_id: str) -> Site:
    name = folder.name
    try:
        data = tomllib.loads((folder / "site.toml").read_text("utf-8"))
        urls = tuple(str(url).lower() if "/" not in url else str(url) for url in data["urls"])
        kinds = tuple(data["kinds"])
        settings = dict(data.get("settings", {}))
        title_remove = tuple(re.compile(pattern) for pattern in data.get("title_remove", []))
        single = tuple(re.compile(pattern) for pattern in data.get("single", []))
        read_args = tuple(str(argument) for argument in data.get("read_args", []))
    except (OSError, ValueError, KeyError, TypeError, re.error) as error:
        raise ValueError(f"{name}/site.toml is not valid: {error}") from error
    if not _ID.fullmatch(name):
        raise ValueError(f"{name}: use lowercase letters, digits and hyphens.")
    if not urls or not kinds or not set(kinds) <= set(KINDS):
        raise ValueError(f"{name}/site.toml needs urls and kinds ({', '.join(KINDS)}).")
    module = None
    if (path := folder / "module.py").exists():
        spec = importlib.util.spec_from_file_location(
            f"media_inbox_site_{package_id}_{name}".replace("-", "_"), path
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as error:  # pylint: disable=broad-exception-caught
            raise ValueError(f"{name}/module.py failed: {error}") from error
    return Site(
        f"{package_id}/{name}", str(data.get("name", name)), urls, kinds, package_id, module,
        settings, title_remove=title_remove, single=single, oembed=str(data.get("oembed", "")),
        read_args=read_args,
    )  # fmt: skip


class SiteRegistry:
    """Finds the site for a link."""

    def __init__(self, ask_ytdlp: Callable[[str], bool | None] = lambda _: None) -> None:
        # Tells from an address alone whether it is one item, see YtDlp.is_single.
        self._ask_ytdlp = ask_ytdlp
        self._sites: tuple[Site, ...] = ()

    def set_packages(self, packages: list[Package]) -> None:
        """Replace all packages at once."""
        self._sites = tuple(site for package in packages for site in package.sites)

    def all(self) -> list[Site]:
        """Return every known site."""
        return list(self._sites)

    def get(self, site_id: str) -> Site:
        """Return a site by its id, or the generic one if its package is gone."""
        return next((site for site in self.all() if site.id == site_id), GENERIC)

    def name(self, site_id: str, url: str = "") -> str:
        """Return a readable name: the one of the package, else the host of the link."""
        unknown = "" if site_id == GENERIC.id else site_id
        return self.get(site_id).name or net.host(url) or unknown

    def is_single(self, url: str) -> bool | None:
        """Tell from the address alone whether a link is one item. None means unknown."""
        site = self.find(url)
        if site.is_single(url):
            return True
        # A module may find a list where yt-dlp knows only one item.
        return None if site.module is not None else self._ask_ytdlp(url)

    def check(self, url: str, allow_private: bool) -> str:
        """Validate a link and return its canonical address."""
        url = net.check_url(url, allow_private)
        return self.find(url).canonical(url)

    def find(self, url: str) -> Site:
        """Return the most specific site for a URL, or the generic one."""
        best = max(self._sites, key=lambda site: site.match(url), default=GENERIC)
        return best if best.match(url) else GENERIC


def parse_json(text: str) -> dict[str, Any]:
    """Parse yt-dlp output and insist on an object."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("yt-dlp returned unexpected data.")
    return data
