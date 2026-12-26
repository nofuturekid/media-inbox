"""Sxypix gallery overview support (uses the bundled sxypix-dl)."""

import importlib.util
from importlib.machinery import SourceFileLoader
from urllib.parse import urlparse

from ..config import SXYPIX_ANY_RE, SXYPIX_DL, SXYPIX_GALLERY_RE


def _load_sxypix():
    """Load the sxypix downloader module."""
    if not SXYPIX_DL.is_file():
        raise RuntimeError(f"sxypix-dl not found at {SXYPIX_DL}")
    loader = SourceFileLoader("sxypix_dl", str(SXYPIX_DL))
    spec = importlib.util.spec_from_loader("sxypix_dl", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def check_url(url):
    """Validate that a URL belongs to sxypix."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not SXYPIX_ANY_RE.match(url):
        raise ValueError("Not a sxypix URL.")
    return url


def _unpack_listing(result):
    """Unpack a fetch_listing result, including its page size when provided."""
    values = list(result)
    if len(values) >= 6:
        entries, site_page, pages, total, title, gpp = values[:6]
    else:
        entries, site_page, pages, total, title = values[:5]
        gpp = 36
    return entries, site_page, pages, total, title, max(1, int(gpp))


# pylint: disable-next=too-many-locals
def list_sxypix(url, page=None, page_size=None, default_page_size=10):
    """Return one page of a sxypix overview with thumbnails."""
    url = check_url(url)
    module = _load_sxypix()
    raw_size = page_size if page_size is not None else default_page_size
    try:
        raw_size = int(raw_size)
    except (TypeError, ValueError):
        raw_size = 10
    try:
        first_entries, site_page, _site_pages, total, title, site_gpp = _unpack_listing(
            module.fetch_listing(url, with_thumbs=True)
        )
    except Exception as error:
        raise ValueError(str(error)) from error
    page_size = max(1, total) if raw_size <= 0 else max(1, min(raw_size, 500))
    ui_pages = max(1, (total + page_size - 1) // page_size)
    if page is None:
        site_page = max(1, site_page)
        offset = (site_page - 1) * site_gpp
        ui_page = offset // page_size + 1
    else:
        try:
            ui_page = int(page)
        except (TypeError, ValueError):
            ui_page = 1
    ui_page = max(1, min(ui_page, ui_pages))
    start = (ui_page - 1) * page_size
    end = min(start + page_size, total)
    first_site = start // site_gpp + 1
    last_site = max(first_site, (end - 1) // site_gpp + 1)
    entries = []
    for site in range(first_site, last_site + 1):
        if site == site_page:
            page_entries = first_entries
        else:
            try:
                page_entries = module.fetch_listing(url, site, with_thumbs=True)[0]
            except Exception as error:
                raise ValueError(f"Page {site}: {error}") from error
        entries.extend(page_entries)
    base = (first_site - 1) * site_gpp
    entries = entries[max(0, start - base) : max(0, end - base)]
    return {
        "url": url,
        "title": title,
        "item_label": "galleries",
        "page": ui_page,
        "pages": ui_pages,
        "page_size": 0 if raw_size <= 0 else page_size,
        "total": total,
        "entries": [
            {
                "id": entry["id"],
                "title": entry["title"],
                "thumb": entry.get("thumb", ""),
                "url": f"https://sxypix.com/w/{entry['id']}",
            }
            for entry in entries
        ],
    }


def list_sxypix_all(url):
    """Return every gallery entry from a sxypix overview."""
    url = check_url(url)
    module = _load_sxypix()
    try:
        entries, _page, pages, total, title, _gpp = _unpack_listing(
            module.fetch_listing(url, 1, with_thumbs=True)
        )
    except Exception as error:
        raise ValueError(str(error)) from error
    by_id = {}
    for item in entries:
        by_id[item["id"]] = item
    for number in range(2, pages + 1):
        try:
            entries, _, _, _, _, _gpp = _unpack_listing(
                module.fetch_listing(url, number, with_thumbs=True)
            )
        except Exception as error:
            raise ValueError(f"Page {number}: {error}") from error
        for item in entries:
            by_id[item["id"]] = item
    return {
        "url": url,
        "title": title,
        "item_label": "galleries",
        "pages": pages,
        "total": total,
        "entries": [
            {
                "id": gid,
                "title": item["title"],
                "thumb": item.get("thumb", ""),
                "url": f"https://sxypix.com/w/{gid}",
            }
            for gid, item in by_id.items()
        ],
    }


SPEC = {
    "id": "sxypix",
    "label": "sxypix",
    "preset_group": "gallery",
    "job_kind": "sxypix",
    "url_patterns": [r"^https?://(?:www\.)?sxypix\.com/"],
    "single_patterns": [r"^https?://(?:www\.)?sxypix\.com/w/[0-9a-f]{32}"],
}


def validate_add_url(url):
    """Reject overview URLs that must be resolved through the picker first."""
    if not SXYPIX_GALLERY_RE.match(url.strip()):
        raise ValueError("This is a sxypix overview page; select galleries in the web UI.")


def resolve_url(url, detect_lists=True, page=1, page_size=10):
    """Resolve a sxypix URL as single gallery or overview list."""
    url = check_url(url)
    if not detect_lists or SXYPIX_GALLERY_RE.match(url):
        return {"kind": "single"}
    result = list_sxypix(url, page=page, page_size=page_size, default_page_size=10)
    return {"kind": "list", **result}


def list_page(url, page=None, page_size=None, default_page_size=10):
    """Return one UI page of a sxypix overview."""
    return list_sxypix(url, page=page, page_size=page_size, default_page_size=default_page_size)


def list_all(url):
    """Return every gallery of a sxypix overview."""
    return list_sxypix_all(url)
