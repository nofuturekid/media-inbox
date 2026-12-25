"""Clean, long file and folder names safe for DOS/Windows and Linux."""

import re
import unicodedata

MAX_NAME_LENGTH = 150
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
    if maxlen and len(result) > maxlen:
        result = result[:maxlen].rstrip(" .-_")
    if not result:
        return ""
    base, dot, rest = result.partition(".")
    if base.upper() in RESERVED_NAMES:
        result = base + "_" + dot + rest
    return result
