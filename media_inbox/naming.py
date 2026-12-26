"""Clean, long file and folder names safe for DOS/Windows and Linux."""

import re
import unicodedata

MAX_NAME_LENGTH = 150
MAX_NAME_BYTES = 255
RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}
# Symbols, modifiers (skin tones) and everything invisible or unassigned.
UNWANTED = {"So", "Sk", "Cc", "Cf", "Cs", "Co", "Cn"}
PUNCTUATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201c": "'",
        "\u201d": "'",
        "\u201e": "'",
    }
)
APOSTROPHES = {"'", "`", "\u00b4"}


def _truncate_bytes(text, max_bytes):
    """Truncate text to at most max_bytes UTF-8 bytes without splitting characters."""
    if len(text.encode("utf-8")) <= max_bytes:
        return text
    chars = []
    used = 0
    for char in text:
        size = len(char.encode("utf-8"))
        if used + size > max_bytes:
            break
        chars.append(char)
        used += size
    return "".join(chars)


def _truncate_name(text, maxlen):
    """Truncate a name by character and UTF-8 byte limits, keeping an extension."""
    match = re.search(r"\.[A-Za-z0-9]{1,10}$", text)
    suffix = match.group(0) if match and match.start() > 0 else ""
    stem = text[: len(text) - len(suffix)] if suffix else text
    truncated = False
    if maxlen and len(text) > maxlen:
        truncated = True
        char_budget = maxlen - len(suffix)
        if char_budget <= 0:
            suffix = ""
            char_budget = maxlen
        stem = stem[:char_budget]
    if len(text.encode("utf-8")) > MAX_NAME_BYTES:
        truncated = True
        byte_budget = MAX_NAME_BYTES - len(suffix.encode("utf-8"))
        if byte_budget < 0:
            suffix = ""
            byte_budget = MAX_NAME_BYTES
        stem = _truncate_bytes(stem, byte_budget)
    if not truncated:
        return text
    stem = stem.rstrip(" .-_")
    if not stem:
        return suffix.lstrip(" .-_")
    return stem + suffix


def clean_name(text, maxlen=MAX_NAME_LENGTH):
    """Clean a file or folder name component to a long DOS-safe name."""
    if not isinstance(text, str):
        return ""
    cleaned = unicodedata.normalize("NFKC", text).translate(PUNCTUATION)
    chars = []
    for char in cleaned:
        # Variation selectors and the "keycap" frame belong to emoji.
        if "\ufe00" <= char <= "\ufe0f" or char == "\u20e3":
            continue
        if char in APOSTROPHES:
            continue
        category = unicodedata.category(char)
        if category in UNWANTED:
            chars.append(" ")
        elif char.isalnum() or char in " -_.":
            chars.append(char)
        else:
            chars.append(" ")
    result = "".join(chars)
    result = re.sub(r"\.{2,}", ".", result)
    result = re.sub(r"\s+", " ", result).strip(" .-_")
    result = _truncate_name(result, maxlen)
    if not result:
        return ""
    base, dot, rest = result.partition(".")
    if base.upper() in RESERVED_NAMES:
        result = base + "_" + dot + rest
    return result
