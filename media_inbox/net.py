"""URL validation, small HTTP client and safe file names."""

import ipaddress
import re
import socket
import urllib.request
from typing import Any
from urllib.parse import urlsplit

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Safari/537.36"
)
MAX_PAGE_BYTES = 8 * 1024 * 1024


def check_url(url: str, allow_private: bool = False) -> str:
    """Return a cleaned http(s) URL, or raise ValueError.

    Hosts must resolve to public addresses only, so a shared link cannot reach other
    services in the home network. This is a check up front: it cannot fully rule out
    a host that changes its address afterwards.
    """
    url = url.strip()
    if any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise ValueError("This is not a valid link.")
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError as error:
        raise ValueError("This is not a valid link.") from error
    if parts.scheme not in ("http", "https") or not host:
        raise ValueError("This is not a valid link.")
    if allow_private:
        return url
    try:
        found = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise ValueError(f"The host {host} cannot be found.") from error
    for entry in found:
        address = ipaddress.ip_address(str(entry[4][0]).split("%", 1)[0])
        mapped = getattr(address, "ipv4_mapped", None)
        if not (mapped or address).is_global or (mapped or address).is_multicast:
            raise ValueError("Links into the local network are not allowed.")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private: bool):
        self.allow_private = allow_private

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        check_url(newurl, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url: str, headers: dict[str, str] | None = None, allow_private: bool = False) -> Any:
    """Open a URL; every redirect target is validated as well."""
    check_url(url, allow_private)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    opener = urllib.request.build_opener(_CheckedRedirects(allow_private))
    return opener.open(request, timeout=30)


def fetch_text(url: str, headers: dict[str, str] | None = None, allow_private: bool = False) -> str:
    """Download a page as text, limited in size."""
    with open_url(url, headers, allow_private) as response:
        data: bytes = response.read(MAX_PAGE_BYTES)
        return data.decode(response.headers.get_content_charset() or "utf-8", "replace")


def safe_name(name: str, fallback: str = "download") -> str:
    """Make a file name that works on Linux, Windows and SMB shares."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name.encode()[:180].decode("utf-8", "ignore").strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = "_" + name
    return name or fallback


def clean_folder(value: str) -> str:
    """Normalize a relative folder; it can never leave the download directory."""
    value = value.replace("\\", "/").strip()
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("The folder must be relative to the download folder.")
    parts = [part.strip() for part in value.split("/") if part.strip() not in ("", ".")]
    if any(part == ".." or part.startswith(".") for part in parts):
        raise ValueError("The folder must stay inside the download folder.")
    return "/".join(safe_name(part) for part in parts)
