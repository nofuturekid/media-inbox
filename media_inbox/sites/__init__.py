"""Site module registry and dispatch helpers."""

import re

from . import sxypix, xnxx, yt_dlp

SITE_MODULES = (sxypix, xnxx, yt_dlp)
_SITE_MATCHERS = [
    (
        module,
        [re.compile(pattern, re.IGNORECASE) for pattern in module.SPEC.get("url_patterns", [])],
    )
    for module in SITE_MODULES
]


def match(url):
    """Return the first site module matching the URL, or None."""
    text = (url or "").strip()
    for module, patterns in _SITE_MATCHERS:
        if any(pattern.search(text) for pattern in patterns):
            return module
    return None


def list_sites():
    """Return public site metadata for the web UI and browser extension."""
    return [
        {
            "id": module.SPEC["id"],
            "label": module.SPEC.get("label") or module.SPEC["id"],
            "preset_group": module.SPEC.get("preset_group", "ytdlp"),
            "patterns": list(module.SPEC.get("url_patterns", [])),
            "single_patterns": list(module.SPEC.get("single_patterns", [])),
        }
        for module in SITE_MODULES
    ]


def validate_add_url(url):
    """Validate a URL with its matching site module before queueing it."""
    module = match(url)
    if module is None:
        raise ValueError("Unsupported URL.")
    validator = getattr(module, "validate_add_url", None)
    if validator:
        validator(url)


def preset_group_for_url(url):
    """Return the preset group for a URL according to its site module."""
    module = match(url)
    if module is None:
        return "ytdlp"
    return module.SPEC.get("preset_group", "ytdlp")


def resolve_url(url, detect_lists=True, page=1, page_size=10):
    """Resolve a URL using the matching site module."""
    module = match(url)
    if module is None:
        raise ValueError("Unsupported URL.")
    return module.resolve_url(url, detect_lists=detect_lists, page=page, page_size=page_size)


def list_page(url, page=None, page_size=None, default_page_size=10):
    """Return one picker page using the matching site module."""
    module = match(url)
    if module is None or not hasattr(module, "list_page"):
        raise ValueError("Unsupported URL.")
    return module.list_page(
        url, page=page, page_size=page_size, default_page_size=default_page_size
    )


def list_all(url):
    """Return all picker entries using the matching site module."""
    module = match(url)
    if module is None or not hasattr(module, "list_all"):
        raise ValueError("Unsupported URL.")
    return module.list_all(url)
