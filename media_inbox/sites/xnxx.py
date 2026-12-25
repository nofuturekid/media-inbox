"""XNXX profile / studio listing support."""

import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode, urlparse

from ..config import UA

XNXX_PROFILE_RE = re.compile(
    r"^/porn-maker/([^/]+)(?:/(shemale|gay))?/?$",
    re.IGNORECASE,
)


def _xnxx_profile_target(url):
    """Return parsed URL, profile slug and category for an XNXX profile URL."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https"):
        return None
    if host != "xnxx.com" and not host.endswith(".xnxx.com"):
        return None
    match = XNXX_PROFILE_RE.match(parsed.path)
    if not match:
        return None
    return parsed, match.group(1), (match.group(2) or "straight").lower()


def _fetch_xnxx_profile_json(parsed, slug, category, remote_page):
    """Fetch one 50-video page of an XNXX profile listing."""
    origin = f"{parsed.scheme}://{parsed.netloc}"
    endpoint = f"{origin}/porn-maker/{quote(slug, safe='')}/videos/best/{category}/{remote_page}"
    body = urlencode(
        [
            ("main_cats[]", "straight"),
            ("main_cats[]", "shemale"),
            ("main_cats[]", "gay"),
        ]
    ).encode()
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "User-Agent": UA,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{origin}/porn-maker/{quote(slug, safe='')}",
            "Origin": origin,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8", "replace")
    except OSError as error:
        raise ValueError(f"Cannot fetch profile videos: {error}") from error
    try:
        data = json.loads(raw)
    except ValueError as error:
        raise ValueError("Invalid XNXX profile response.") from error
    if not isinstance(data, dict):
        raise ValueError("Invalid XNXX profile response.")
    return data


def _xnxx_profile_entries(parsed, videos):
    """Convert XNXX profile video records into picker entries."""
    origin = f"{parsed.scheme}://{parsed.netloc}"
    entries = []
    for item in videos or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("eid") or "")
        raw_path = str(item.get("u") or "")
        slug = raw_path.rstrip("/").rsplit("/", 1)[-1] if raw_path else ""
        if not eid or not slug:
            continue
        entries.append(
            {
                "id": eid,
                "title": str(item.get("tf") or item.get("t") or slug),
                "url": f"{origin}/video-{eid}/{slug}",
                "thumb": str(item.get("i") or item.get("ip") or item.get("st1") or ""),
            }
        )
    return entries


def _profile_title(data, slug, category):
    """Return a readable profile listing title."""
    videos = data.get("videos") or []
    first = videos[0] if videos and isinstance(videos[0], dict) else {}
    name = str(first.get("pn") or "").strip() or slug.replace("_", " ")
    if category != "straight":
        return f"{name} ({category})"
    return name


def _xnxx_page_args(page, page_size):
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        size = int(page_size)
    except (TypeError, ValueError):
        size = 10
    if size <= 0:
        size = 50
    return page, size


def _collect_xnxx_entries(target, offset, size, remote_per):
    parsed, slug, category = target
    entries = []
    remaining = size
    current_remote = offset // remote_per
    start = offset % remote_per
    while remaining > 0:
        data = _fetch_xnxx_profile_json(parsed, slug, category, current_remote)
        videos = data.get("videos") or []
        chunk = videos[start : start + remaining]
        entries.extend(_xnxx_profile_entries(parsed, chunk))
        got = len(chunk)
        remaining -= got
        if got == 0 or len(videos) < remote_per:
            break
        current_remote += 1
        start = 0
    return entries


def list_xnxx_profile(url, page=1, page_size=10):
    """Return one UI page of videos from an XNXX profile listing."""
    target = _xnxx_profile_target(url)
    if target is None:
        raise ValueError("Not an XNXX profile URL.")
    parsed, slug, category = target
    page, size = _xnxx_page_args(page, page_size)
    offset = (page - 1) * size
    data = _fetch_xnxx_profile_json(parsed, slug, category, offset // 50)
    total = int(data.get("nb_videos") or 0)
    remote_per = int(data.get("nb_per_page") or 50) or 50
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    offset = (page - 1) * size
    entries = _collect_xnxx_entries((parsed, slug, category), offset, size, remote_per)
    return {
        "kind": "list",
        "url": url.strip(),
        "title": _profile_title(data, slug, category),
        "page": page,
        "pages": pages,
        "page_size": size,
        "total": total,
        "item_label": "videos",
        "entries": entries,
    }


def _fetch_xnxx_all_pages(parsed, slug, category, remote_pages, first):
    if remote_pages <= 1:
        return [first]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(_fetch_xnxx_profile_json, parsed, slug, category, index): index
            for index in range(1, remote_pages)
        }
        results = [None] * remote_pages
        results[0] = first
        for future, index in futures.items():
            results[index] = future.result()
    return results


def list_xnxx_profile_all(url):
    """Return every video of an XNXX profile listing."""
    target = _xnxx_profile_target(url)
    if target is None:
        raise ValueError("Not an XNXX profile URL.")
    parsed, slug, category = target
    first = _fetch_xnxx_profile_json(parsed, slug, category, 0)
    total = int(first.get("nb_videos") or 0)
    remote_per = int(first.get("nb_per_page") or 50) or 50
    remote_pages = max(1, (total + remote_per - 1) // remote_per)
    results = _fetch_xnxx_all_pages(parsed, slug, category, remote_pages, first)
    entries = []
    for data in results:
        entries.extend(_xnxx_profile_entries(parsed, data.get("videos") or []))
    return {
        "kind": "list",
        "url": url.strip(),
        "title": _profile_title(first, slug, category),
        "page": 1,
        "pages": 1,
        "page_size": len(entries),
        "total": len(entries),
        "item_label": "videos",
        "entries": entries,
    }


SPEC = {
    "id": "xnxx",
    "label": "XNXX profiles",
    "preset_group": "ytdlp",
    "job_kind": "yt-dlp",
    "url_patterns": [
        r"^https?://(?:www\.)?xnxx\.com/porn-maker/[^/]+(?:/(?:shemale|gay))?/?(?:\?.*)?$"
    ],
}


def resolve_url(url, detect_lists=True, page=1, page_size=10):
    """Resolve an XNXX profile URL as a paginated video list."""
    if not detect_lists:
        return {"kind": "single"}
    return list_xnxx_profile(url, page=page, page_size=page_size)


def list_page(url, page=1, page_size=10, default_page_size=10):
    """Return one UI page of an XNXX profile."""
    return list_xnxx_profile(
        url,
        page=page or 1,
        page_size=page_size if page_size is not None else default_page_size,
    )


def list_all(url):
    """Return all videos from an XNXX profile."""
    return list_xnxx_profile_all(url)
