"""URL validation, small HTTP client and safe file names."""

import ipaddress
import re
import socket
import unicodedata
import urllib.request
from typing import Any
from urllib.parse import urlencode, urlsplit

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


def host(url: str) -> str:
    """Return the host of a link without "www.", to show it and to remember choices for it."""
    try:
        name = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return name.rstrip(".").removeprefix("www.")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private: bool):
        self.allow_private = allow_private

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        check_url(newurl, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(
    url: str,
    headers: dict[str, str] | None = None,
    allow_private: bool = False,
    data: dict[str, str] | list[tuple[str, str]] | None = None,
) -> Any:
    """Open a URL, as a form post if there is data. Redirect targets are validated as well."""
    check_url(url, allow_private)
    body = None if data is None else urlencode(data).encode()
    request = urllib.request.Request(
        url, data=body, headers={"User-Agent": USER_AGENT, **(headers or {})}
    )
    opener = urllib.request.build_opener(_CheckedRedirects(allow_private))
    return opener.open(request, timeout=30)


def fetch_text(
    url: str,
    headers: dict[str, str] | None = None,
    allow_private: bool = False,
    data: dict[str, str] | list[tuple[str, str]] | None = None,
) -> str:
    """Download a page as text, limited in size."""
    with open_url(url, headers, allow_private, data) as response:
        content: bytes = response.read(MAX_PAGE_BYTES)
        return content.decode(response.headers.get_content_charset() or "utf-8", "replace")


# Typographic characters that have a plain counterpart.
_PLAIN = str.maketrans({char: "-" for char in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"})
_APOSTROPHES = re.compile("['`\u00b4\u2018\u2019\u201b]")


# Letters that are not simply a letter from A to Z with an accent.
_LETTERS = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "æ": "ae", "œ": "oe", "þ": "th", "ð": "d",
    "ı": "i", "ŋ": "n", "ə": "e",
    "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ẞ": "Ss", "Æ": "Ae", "Œ": "Oe", "Þ": "Th", "Ð": "D",
    "Ŋ": "N", "Ə": "E",
})  # fmt: skip


def _spell_out(match: re.Match[str]) -> str:
    """Write a word without umlauts; one in capitals stays in capitals."""
    word = match[0]
    plain = word.translate(_LETTERS)
    # ß often stands for its own capital.
    return plain.upper() if len(word) > 1 and word.replace("ß", "").isupper() else plain


def _plain_char(char: str) -> str:
    """Return a character without its accent, or a space if names cannot contain it."""
    if char.isascii():
        return char if char.isalnum() or char in " -_." else " "
    match = re.match(r"LATIN (SMALL|CAPITAL) LETTER ([A-Z]) WITH ", unicodedata.name(char, ""))
    if match is None:
        return " "
    return match[2] if match[1] == "CAPITAL" else match[2].lower()


def clean_name(name: str) -> str:
    """Reduce a title to the letters A to Z, digits, spaces, dots, hyphens and underscores.

    Such names work everywhere: on Windows, SMB shares, car radios and in scripts.
    """
    name = _APOSTROPHES.sub("", name.translate(_PLAIN))
    name = "".join(
        char
        for char in unicodedata.normalize("NFKC", name)
        # Marks that are not part of a letter by now belong to emoji or other scripts.
        if unicodedata.category(char)[0] != "M"
    )
    name = "".join(map(_plain_char, re.sub(r"\w+", _spell_out, name)))
    name = re.sub(r"\.{2,}", ".", re.sub(r"\s+", " ", name))
    # What stood between two hyphens may be gone.
    name = re.sub(r" -(?: -)+(?= |$)", " -", name)
    # A removed character may leave a lonely space in front of a dot.
    return re.sub(r" +\.(?= |$)", "", name).strip(" .-_")


def underscored(name: str) -> str:
    """Join the words of a file name with underscores."""
    return re.sub(r"[ _]+", "_", name)


def avoid_reserved(name: str) -> str:
    """Windows cannot use names such as CON or COM1."""
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        return "_" + name
    return name


def safe_name(name: str, fallback: str = "download") -> str:
    """Make a readable file name of limited length."""
    name = clean_name(name).encode()[:180].decode("utf-8", "ignore").strip(" .")
    return avoid_reserved(underscored(name)) or fallback


def folder_name(name: str) -> str:
    """Keep a folder as the user wrote it, except for characters that are not allowed."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return avoid_reserved(name.encode()[:180].decode("utf-8", "ignore").strip(" .")) or "folder"


def clean_folder(value: str) -> str:
    """Normalize a relative folder; it can never leave the download directory."""
    value = value.replace("\\", "/").strip()
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("The folder must be relative to the download folder.")
    parts = [part.strip() for part in value.split("/") if part.strip() not in ("", ".")]
    if any(part == ".." or part.startswith(".") for part in parts):
        raise ValueError("The folder must stay inside the download folder.")
    return "/".join(folder_name(part) for part in parts)
