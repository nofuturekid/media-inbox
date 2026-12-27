"""Writes .nfo files in Kodi's movie format, which most media managers can read."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def write_nfo(path: Path, title: str, url: str, details: dict[str, Any]) -> Path:
    """Write the known details of a download; empty ones are left out."""
    root = ET.Element("movie")

    def add(name: str, value: object, parent: ET.Element = root) -> None:
        if text := _INVALID.sub("", str(value or "")).strip():
            ET.SubElement(parent, name).text = text

    add("title", title)
    add("plot", details.get("description"))
    add("premiered", details.get("date"))
    add("studio", details.get("studio"))
    for name in details.get("performers") or []:
        add("name", name, ET.SubElement(root, "actor"))
    for tag in details.get("tags") or []:
        add("tag", tag)
    add("url", url)
    add("uniqueid", details.get("id"))
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return path
