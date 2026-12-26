"""Generic video and video-list support via yt-dlp extractors and HTML extraction."""

import html
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

from ..config import PLAYLIST_HINT_RE, UA, VIDEO_PATH_RE


def _is_public_address(address):
    """Return whether a resolved IP address is safe for outbound HTTP."""
    candidate = str(address).split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_public_url(url):
    """Validate an http(s) URL and resolve its host to public addresses only."""
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Please enter a valid http(s) URL.")
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Please enter a valid http(s) URL.")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Please enter a valid http(s) URL.") from error
    try:
        literal = ipaddress.ip_address(hostname.split("%", 1)[0])
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public_address(literal):
            raise ValueError("URL host is not allowed.")
        return str(url).strip()
    try:
        records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise ValueError(f"Cannot resolve host: {hostname}") from error
    addresses = [record[4][0] for record in records if record and record[4]]
    if not addresses or not all(_is_public_address(address) for address in addresses):
        raise ValueError("URL host is not allowed.")
    return str(url).strip()


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate redirect targets before following them."""

    def redirect_request(self, *args, **kwargs):
        """Reject redirects to non-public or non-http(s) URLs."""
        newurl = kwargs.get("newurl") or args[-1]
        validate_public_url(newurl)
        return super().redirect_request(*args, **kwargs)


def probe_ytdlp(url):  # pylint: disable=too-many-branches,too-many-return-statements
    """Ask yt-dlp whether a URL is a single video or playlist."""
    validate_public_url(url)
    yt_dlp = shutil.which("yt-dlp") or "/usr/bin/yt-dlp"
    if not shutil.which("yt-dlp") and not Path(yt_dlp).exists():
        return None
    cmd = [
        yt_dlp,
        "--ignore-config",
        "--no-warnings",
        "--flat-playlist",
        "--dump-single-json",
        "--",
        url,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return None
    if data.get("_type") == "playlist" and data.get("entries"):
        entries = []
        for item in data["entries"]:
            if not isinstance(item, dict):
                continue
            link = item.get("webpage_url") or item.get("url") or ""
            if not str(link).startswith("http"):
                ie_key = str(item.get("ie_key") or "")
                video_id = item.get("id")
                if "Youtube" in ie_key and video_id:
                    link = "https://www.youtube.com/watch?v=" + str(video_id)
                else:
                    link = ""
            if not link:
                continue
            thumb = ""
            thumbs = item.get("thumbnails") or []
            if isinstance(thumbs, list) and thumbs:
                thumb = str(thumbs[-1].get("url") or "")
            elif item.get("thumbnail"):
                thumb = str(item.get("thumbnail"))
            entries.append(
                {
                    "id": str(len(entries) + 1),
                    "title": str(item.get("title") or item.get("id") or link),
                    "url": str(link),
                    "thumb": thumb,
                }
            )
        if entries:
            return {
                "kind": "list",
                "title": data.get("title") or urlparse(url).hostname,
                "entries": entries,
            }
        return None
    return {"kind": "single"}


def fetch_page(url):
    """Fetch an HTML page with a browser-like user agent."""
    request = urllib.request.Request(
        validate_public_url(url),
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    with opener.open(request, timeout=30) as response:
        raw = response.read(2 * 1024 * 1024)
        charset = response.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, "replace")


def extract_video_links(page, url):  # pylint: disable=too-many-locals
    """Extract candidate video links and thumbnails from HTML."""
    base_host = (urlparse(url).hostname or "").lower()
    links = {}
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", page, re.DOTALL | re.IGNORECASE):
        attrs, inner = match.group(1), match.group(2)
        href_match = re.search(r'href\s*=\s*["\']([^"\']+)["\']', attrs, re.IGNORECASE)
        if not href_match:
            continue
        href = html.unescape(href_match.group(1)).strip()
        if not href or href.startswith("#") or href.lower().startswith(("javascript:", "mailto:")):
            continue
        link = urljoin(url, href).split("#")[0]
        parsed = urlparse(link)
        if parsed.scheme not in ("http", "https"):
            continue
        if (parsed.hostname or "").lower() != base_host:
            continue
        if link.rstrip("/") == url.rstrip("/"):
            continue
        path_query = parsed.path + ("?" + parsed.query if parsed.query else "")
        if not VIDEO_PATH_RE.search(path_query):
            continue
        title_match = re.search(r'title\s*=\s*["\']([^"\']*)["\']', attrs, re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", inner)
        text = html.unescape(re.sub(r"\s+", " ", text)).strip()
        title = (html.unescape(title_match.group(1)).strip() if title_match else "") or text
        if not title:
            continue
        if link not in links:
            thumb = ""
            img = re.search(r"<img\b[^>]*>", inner, re.IGNORECASE)
            if img:
                tm = re.search(
                    r"data-src\s*=\s*[\"']([^\"']+)", img.group(0), re.IGNORECASE
                ) or re.search(r"src\s*=\s*[\"']([^\"']+)", img.group(0), re.IGNORECASE)
                if tm:
                    thumb = urljoin(url, html.unescape(tm.group(1)))
                    if thumb.endswith("lightbox-blank.gif"):
                        thumb = ""
            links[link] = (title, thumb)
    return [
        {"id": str(index + 1), "title": title, "url": link, "thumb": thumb}
        for index, (link, (title, thumb)) in enumerate(links.items())
    ]


def video_list(url):
    """Resolve a URL to either a single video or a list of videos."""
    url = validate_public_url(url.strip())
    parsed = urlparse(url)
    path_query = parsed.path + ("?" + parsed.query if parsed.query else "")
    video_like = bool(VIDEO_PATH_RE.search(path_query))
    playlist_like = bool(PLAYLIST_HINT_RE.search(path_query))
    if video_like and not playlist_like:
        return {"kind": "single"}
    probe = probe_ytdlp(url)
    if probe:
        return probe
    if video_like:
        return {"kind": "single"}
    try:
        page = fetch_page(url)
    except OSError as error:
        raise ValueError(f"Cannot fetch page: {error}") from error
    if re.search(r"<meta[^>]+(?:og:video|twitter:player)", page, re.IGNORECASE) or re.search(
        r"<video\b", page, re.IGNORECASE
    ):
        return {"kind": "single"}
    entries = extract_video_links(page, url)
    if not entries:
        raise ValueError("No video links found on this page.")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", page, re.DOTALL | re.IGNORECASE)
    title = (
        html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip()
        if title_match
        else (parsed.hostname or url)
    )
    return {"kind": "list", "title": title, "entries": entries}


def resolve_url(url, detect_lists=True, page=1, page_size=10):
    """Classify a video URL as single video or video list."""
    if not detect_lists:
        return {"kind": "single"}
    result = video_list(url)
    if result["kind"] == "single":
        return {"kind": "single"}
    entries = result["entries"]
    total = len(entries)
    try:
        requested_size = int(page_size)
    except (TypeError, ValueError):
        requested_size = 10
    size = max(total, 1) if requested_size <= 0 else max(1, requested_size)
    pages = max(1, (total + size - 1) // size)
    try:
        page_no = max(1, int(page or 1))
    except (TypeError, ValueError):
        page_no = 1
    page_no = min(page_no, pages)
    start = (page_no - 1) * size
    return {
        "kind": "list",
        "url": url.strip(),
        "title": result.get("title") or urlparse(url).hostname,
        "page": page_no,
        "pages": pages,
        "page_size": 0 if requested_size <= 0 else size,
        "total": total,
        "item_label": "videos",
        "entries": entries[start : start + size],
    }


def list_video_all(url):
    """Return all entries from a video overview page."""
    return resolve_url(url, page=1, page_size=0)


SPEC = {
    "id": "yt_dlp",
    "label": "yt-dlp",
    "preset_group": "ytdlp",
    "job_kind": "yt-dlp",
    "url_patterns": [r"^https?://"],
}


def list_page(url, page=1, page_size=10, default_page_size=10):
    """Return one picker page for the generic yt-dlp fallback."""
    return resolve_url(
        url,
        detect_lists=True,
        page=page or 1,
        page_size=page_size if page_size is not None else default_page_size,
    )


def list_all(url):
    """Return all picker entries for the generic yt-dlp fallback."""
    return list_video_all(url)


def validate_add_url(url):
    """Reject non-public destinations before queueing a generic download."""
    validate_public_url(url)
