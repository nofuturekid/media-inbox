"""Rules for the names people sign in with. The name others see is a separate one."""

import re
import unicodedata
from collections.abc import Iterable

MAX_LENGTH = 254  # Long enough for any e-mail address.


def same(name: str) -> str:
    """Return a form that is equal for names that count as the same."""
    return unicodedata.normalize("NFKC", name).casefold()


def check(name: str) -> str:
    """Return a cleaned username, or raise ValueError."""
    name = unicodedata.normalize("NFC", name.strip())
    if not name or len(name) > MAX_LENGTH:
        raise ValueError("Please enter a username.")
    if any(char.isspace() or not char.isprintable() for char in name):
        raise ValueError("A username cannot contain spaces.")
    return name


def derive(names: Iterable[str], taken: Iterable[str]) -> str:
    """Return a free username: the first usable one, or one made from it."""
    used = {same(name) for name in taken}
    base = "user"
    for name in names:
        try:
            base = check(name)
            break
        except ValueError:
            plain = "".join(char if char.isprintable() else " " for char in name)
            if made := re.sub(r"\s+", ".", plain.strip())[:MAX_LENGTH].lower():
                base = made
                break
    candidate, number = base, 2
    while same(candidate) in used:
        candidate = f"{base[: MAX_LENGTH - 6]}{number}"
        number += 1
    return candidate
