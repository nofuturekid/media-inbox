"""Configuration, defaults and shared helpers."""

import html
import json
import os
import re
import secrets
from pathlib import Path

from .naming import clean_name

CONFIG_FILE = Path(
    os.environ.get("MEDIA_INBOX_CONFIG", "~/.config/media-inbox/config.json")
).expanduser()
CONFIG_VERSION = 1
PRESETS_SCHEMA_VERSION = 2
PRESETS_FILE_NAME = "presets.json"
PRESET_KINDS = ("video", "audio", "gallery")
DEFAULT_GALLERY_PRESET_ID = "8f3a6c21"
ALLOWED_PAGE_SIZES = {0, 10, 25, 50, 100}
MAX_PARALLEL_JOBS = 8
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def find_sxypix_dl():
    """Return the path to the bundled sxypix downloader."""
    candidates = [
        os.environ.get("SXYPIX_DL"),
        Path(__file__).resolve().parent / "sites" / "sxypix_dl.py",
        Path.home() / ".local" / "bin" / "sxypix-dl",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return Path(__file__).resolve().parent / "sites" / "sxypix_dl.py"


SXYPIX_DL = find_sxypix_dl()


def default_presets():
    """Return the built-in video, audio and gallery presets."""
    return {
        "video": {
            "label": "Video (1080p)",
            "kind": "video",
            "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
            "merge_output_format": "mp4",
            "base": "",
            "path": "",
            "subfolder": "",
            "args": [],
        },
        "audio": {
            "label": "Audio (Auto)",
            "kind": "audio",
            "format": "bestaudio/best",
            "audio_format": "mp3",
            "audio_quality": "192",
            "base": "",
            "path": "",
            "subfolder": "Auto",
            "args": [],
        },
        "gallery": {
            "label": "Gallery (WebP)",
            "kind": "gallery",
            "image_format": "webp",
            "base": "",
            "path": "",
            "subfolder": "",
        },
    }


def default_preset_defaults():
    """Return the built-in default preset id per preset kind."""
    return {"video": "video", "audio": "audio", "gallery": "gallery"}


def default_config():
    """Return the default Media Inbox configuration."""
    if Path("/downloads").is_dir():
        base_path = "/downloads"
        output_path = ""
    else:
        base_path = str(Path.home() / "Downloads")
        output_path = "media-inbox"
    return {
        "config_version": CONFIG_VERSION,
        "bases": {"default": {"label": "Downloads", "path": base_path}},
        "output_base": "default",
        "output_path": output_path,
        "sxypix_format": "webp",
        "yt_dlp_format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
        "yt_dlp_args": [],
        "default_presets": default_preset_defaults(),
        "presets": default_presets(),
        "clean_names": True,
        "detect_lists": True,
        "auth": {
            "enabled": False,
            "public_url": "",
            "oidc_issuer": "",
            "oidc_client_id": "",
            "oidc_client_secret": "",
            "oidc_allowed_groups": [],
            "oidc_allowed_users": [],
            "session_days": 400,
            "session_secret": "",
            "api_token": "",
        },
        "port": 8787,
        "page_size": 10,
        "jobs_page_size": 10,
        "parallel_jobs": 5,
    }


SXYPIX_GALLERY_RE = re.compile(r"^https?://(?:www\.)?sxypix\.com/w/[0-9a-f]{32}", re.IGNORECASE)
SXYPIX_ANY_RE = re.compile(r"^https?://(?:www\.)?sxypix\.com/", re.IGNORECASE)
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".flv", ".wmv", ".ts"}
AUDIO_EXTS = {".mp3", ".m4a", ".opus", ".ogg", ".flac", ".wav", ".aac"}
VIDEO_PATH_RE = re.compile(
    r"(?i)(?:/(?:video(?:[-_/.]|(?=\d)|$)|videos?(?:/|$)|watch(?:[-_/.]|$|\?)|"
    r"view(?:[-_/.]|$|\?)|clip(?:[-_/.]|$)|shorts?(?:/|$)|reels?(?:/|$)|"
    r"embed(?:/|$)|v(?:/|$)|p(?:/|$)))|[?&](?:v|viewkey|vid|video)="
)
PLAYLIST_HINT_RE = re.compile(
    r"(?i)(?:[?&](?:list|playlist|album|show)=|"
    r"/(?:playlist|playlists|channel|channels|user|users|c|sets?|album|albums|"
    r"series|show)/|/@[^/]+)"
)


# pylint: disable-next=too-many-arguments
def write_kodi_nfo(path, *, title, plot="", date="", studio="", tags=None, website="", uniqueid=""):
    """Write a Kodi-compatible movie NFO sidecar file."""
    lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<movie>"]

    def add(tag, value):
        """Add a tag, job or entry."""
        text = str(value or "").strip()
        if text:
            lines.append(f"  <{tag}>{html.escape(text)}</{tag}>")

    add("title", title)
    add("originaltitle", title)
    add("sorttitle", title)
    add("plot", plot)
    add("premiered", date)
    add("releasedate", date)
    add("studio", studio)
    if website:
        add("website", website)
        add("trailer", website)
    for tag in tags or []:
        add("tag", tag)
        add("genre", tag)
    if uniqueid:
        lines.append(
            f'  <uniqueid type="media-inbox" default="true">{html.escape(str(uniqueid))}</uniqueid>'
        )
    lines.append("</movie>")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def optional_string(value, label="Value"):
    """Return an optional text value, rejecting non-string types."""
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{label} must be a string.")
    return value


def normalize_subfolder(value):
    """Validate, clean and normalize an optional relative subfolder."""
    optional_string(value, "Subfolder")
    raw = (value or "").strip().replace("\\", "/")
    if not raw:
        return ""
    if "\x00" in raw:
        raise ValueError("Invalid subfolder name.")
    parts = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError("Invalid subfolder name.")
        cleaned = clean_name(part)
        if not cleaned:
            raise ValueError(f"Invalid folder name: {part!r}")
        parts.append(cleaned)
    return "/".join(parts)


def _config_subfolder(value):
    """Normalize a persisted subfolder, ignoring non-string values cleanly."""
    if not isinstance(value, str):
        return ""
    return normalize_subfolder(value)


def normalize_preset_args(value):
    """Return yt-dlp extra arguments as a list of strings."""
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list):
        return [str(arg) for arg in value]
    return []


def resolve_contained_path(root, relative, message):
    """Resolve a relative path under root and reject escapes via symlinks."""
    base = Path(root).expanduser().resolve()
    candidate = base / relative if relative else base
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError):
        resolved = candidate.absolute()
    try:
        resolved.relative_to(base)
    except ValueError as error:
        raise ValueError(message) from error
    return resolved


def _clean_bases(raw_bases):
    if not isinstance(raw_bases, dict):
        raise ValueError("Base folders must be a JSON object.")
    bases = {}
    for raw_id, item in raw_bases.items():
        if not isinstance(item, dict):
            raise ValueError(f"Base folder {raw_id!r} must be a JSON object.")
        name = str(raw_id).strip()
        raw_path_value = item.get("path")
        if not isinstance(raw_path_value, str) or not raw_path_value.strip():
            raise ValueError(f"Base folder {name or raw_id!r} needs a string path.")
        raw_path = raw_path_value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError(f"Invalid base folder id: {raw_id!r}.")
        path = Path(raw_path).expanduser()
        try:
            path = path.resolve()
        except OSError:
            path = path.absolute()
        bases[name] = {
            "label": str(item.get("label") or name).strip() or name,
            "path": str(path),
        }
    return bases


def _find_base_for_path(bases, path):
    resolved = Path(path).expanduser().resolve()
    for base_id, item in bases.items():
        root = Path(item["path"]).expanduser().resolve()
        try:
            relative = resolved.relative_to(root)
            return base_id, "" if str(relative) == "." else str(relative)
        except ValueError:
            continue
    return None, None


def _make_base(bases, path, label=None):
    resolved = Path(path).expanduser().resolve()
    base_id = "default"
    number = 2
    while base_id in bases:
        base_id = f"base{number}"
        number += 1
    bases[base_id] = {
        "label": str(label or resolved.name or base_id),
        "path": str(resolved),
    }
    return base_id


# pylint: disable-next=too-many-locals,too-many-statements
def _migrate_legacy_config(file_cfg, cfg):
    bases = {}
    default_output = (
        Path("/downloads")
        if Path("/downloads").is_dir()
        else Path.home() / "Downloads" / "media-inbox"
    )
    old_output = Path(str(file_cfg.get("output_dir") or default_output)).expanduser()
    old_browse = str(file_cfg.get("browse_root") or "").strip()
    if old_browse:
        browse_root = Path(old_browse).expanduser().resolve()
        _make_base(bases, browse_root, browse_root.name)
        base_id_out, rel_out = _find_base_for_path(bases, old_output)
        if base_id_out is None:
            parent = old_output.parent if old_output.parent != old_output else old_output
            base_id_out = _make_base(bases, parent, parent.name)
            _, rel_out = _find_base_for_path(bases, old_output)
        cfg["output_base"] = base_id_out
        cfg["output_path"] = rel_out or ""
    else:
        parent = old_output.parent
        root = parent if parent != old_output else old_output
        _make_base(bases, root, root.name)
        base_id, rel = _find_base_for_path(bases, old_output)
        cfg["output_base"] = base_id
        cfg["output_path"] = rel or ""

    raw_presets = file_cfg.get("presets") if isinstance(file_cfg.get("presets"), dict) else None
    if not raw_presets:
        presets = default_presets()
        if file_cfg.get("yt_dlp_format"):
            presets["video"]["format"] = file_cfg["yt_dlp_format"]
        if file_cfg.get("yt_dlp_args") is not None:
            presets["video"]["args"] = normalize_preset_args(file_cfg.get("yt_dlp_args"))
    else:
        presets = raw_presets
    migrated_presets = {}
    for name, preset in presets.items():
        if not isinstance(preset, dict):
            continue
        item = dict(preset)
        item.setdefault("label", str(name))
        item.setdefault("args", [])
        legacy_output = str(item.pop("output_dir", "") or "").strip()
        if legacy_output:
            base_id, rel = _find_base_for_path(bases, legacy_output)
            if base_id is None:
                base_id = _make_base(bases, legacy_output, Path(legacy_output).name)
                rel = ""
            item["base"] = base_id
            item["path"] = rel or ""
        else:
            item.setdefault("base", "")
            item.setdefault("path", "")
        migrated_presets[str(name)] = item
    cfg["presets"] = migrated_presets
    cfg["bases"] = bases


def _preset_kind(item):
    kind = str(item.get("kind") or "").strip().lower()
    if kind in PRESET_KINDS:
        return kind
    return "audio" if item.get("audio_format") else "video"


def _clean_gallery_preset(name, item, base_id, preset_path, legacy_gallery_format):
    raw_format = (
        str(item.get("image_format") or item.get("format") or legacy_gallery_format or "webp")
        .strip()
        .lower()
    )
    image_format = raw_format if raw_format in ("webp", "jpg", "png") else "webp"
    gallery = {
        "label": str(item.get("label") or name),
        "kind": "gallery",
        "image_format": image_format,
        "base": base_id,
        "path": preset_path,
    }
    subfolder = _config_subfolder(item.get("subfolder", ""))
    if subfolder:
        gallery["subfolder"] = subfolder
    return gallery


def _ensure_gallery_preset(presets, legacy_gallery_format):
    if any(item.get("kind") == "gallery" for item in presets.values()):
        return
    gallery_id = DEFAULT_GALLERY_PRESET_ID
    counter = 2
    while gallery_id in presets:
        gallery_id = f"{DEFAULT_GALLERY_PRESET_ID}{counter}"
        counter += 1
    image_format = (
        legacy_gallery_format if legacy_gallery_format in ("webp", "jpg", "png") else "webp"
    )
    label = "Gallery (WebP)" if image_format == "webp" else f"Gallery ({image_format.upper()})"
    presets[gallery_id] = {
        "label": label,
        "kind": "gallery",
        "image_format": image_format,
        "base": "",
        "path": "",
    }


def _clean_presets(raw_presets, bases, legacy_gallery_format="webp", ensure_gallery=False):
    """Return validated presets with kinds, bases and paths normalized."""
    clean = {}
    if isinstance(raw_presets, dict):
        for name, preset in raw_presets.items():
            if not isinstance(preset, dict):
                continue
            item = dict(preset)
            item.setdefault("label", str(name))
            kind = _preset_kind(item)
            raw_base = item.get("base")
            base_id = raw_base.strip() if isinstance(raw_base, str) else ""
            if base_id and base_id not in bases:
                raise ValueError(f"Preset {name} uses an unknown base folder: {base_id}")
            preset_path = _config_subfolder(item.get("path", ""))
            if kind == "gallery":
                clean[str(name)] = _clean_gallery_preset(
                    name, item, base_id, preset_path, legacy_gallery_format
                )
                continue
            item["kind"] = kind
            item["base"] = base_id
            item["path"] = preset_path
            subfolder = _config_subfolder(item.get("subfolder", ""))
            if subfolder:
                item["subfolder"] = subfolder
            else:
                item.pop("subfolder", None)
            item.pop("image_format", None)
            item["args"] = normalize_preset_args(item.get("args"))
            clean[str(name)] = item
    if not clean:
        clean = default_presets()
    if ensure_gallery:
        _ensure_gallery_preset(clean, legacy_gallery_format)
    return clean


def normalize_default_presets(presets, raw_defaults, legacy_default=""):
    """Return a validated default preset id per available preset kind."""
    ids_by_kind = {}
    for preset_id, preset in presets.items():
        kind = preset.get("kind") or "video"
        ids_by_kind.setdefault(kind, []).append(preset_id)
    defaults_map = raw_defaults if isinstance(raw_defaults, dict) else {}
    legacy_kind = None
    if legacy_default and legacy_default in presets:
        legacy_kind = presets[legacy_default].get("kind")
    defaults = {}
    for kind in PRESET_KINDS:
        ids = ids_by_kind.get(kind, [])
        if not ids:
            continue
        candidate = str(defaults_map.get(kind) or "").strip()
        if not candidate and legacy_default and legacy_kind == kind:
            candidate = legacy_default
        if candidate not in ids:
            candidate = ids[0]
        defaults[kind] = candidate
    return defaults


def write_presets_file(path, presets, defaults):
    """Persist presets and default preset ids to presets.json."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "schema_version": PRESETS_SCHEMA_VERSION,
        "default_presets": defaults,
        "presets": presets,
    }
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _load_presets_file(path, bases, legacy_gallery_format="webp"):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Presets file must be a JSON object.")
    try:
        version = int(raw.get("schema_version", 0) or 0)
    except (TypeError, ValueError):
        version = 0
    if version > PRESETS_SCHEMA_VERSION:
        raise ValueError(
            "Presets were written by a newer Media Inbox version "
            f"(schema_version {version} > supported {PRESETS_SCHEMA_VERSION})."
        )
    raw_presets = raw.get("presets") if isinstance(raw.get("presets"), dict) else {}
    presets = _clean_presets(
        raw_presets,
        bases,
        legacy_gallery_format=legacy_gallery_format,
        ensure_gallery=version < PRESETS_SCHEMA_VERSION,
    )
    raw_defaults = raw.get("default_presets")
    defaults = normalize_default_presets(
        presets, raw_defaults, str(raw.get("default_preset") or "")
    )
    migrated = (
        version < PRESETS_SCHEMA_VERSION
        or not isinstance(raw_defaults, dict)
        or "default_preset" in raw
    )
    return presets, defaults, migrated


def _load_config_presets(presets_path, cfg, bases):
    legacy_default = str(cfg.get("default_preset") or "")
    legacy_gallery_format = cfg.get("sxypix_format") or "webp"
    if presets_path.exists():
        presets, defaults, migrated = _load_presets_file(
            presets_path, bases, legacy_gallery_format=legacy_gallery_format
        )
        if migrated:
            write_presets_file(presets_path, presets, defaults)
        return presets, defaults
    raw_presets = cfg.get("presets") if isinstance(cfg.get("presets"), dict) else {}
    presets = _clean_presets(
        raw_presets,
        bases,
        legacy_gallery_format=legacy_gallery_format,
        ensure_gallery=True,
    )
    defaults = normalize_default_presets(presets, {}, legacy_default)
    write_presets_file(presets_path, presets, defaults)
    return presets, defaults


def _string_list(value):
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def normalize_auth(cfg):
    """Validate/normalize optional auth config; return True if secrets were generated."""
    raw = cfg.get("auth") if isinstance(cfg.get("auth"), dict) else {}
    try:
        session_days = int(raw.get("session_days") or 400)
    except (TypeError, ValueError):
        session_days = 400
    auth = {
        "enabled": bool(raw.get("enabled")),
        "public_url": str(raw.get("public_url") or "").strip().rstrip("/"),
        "oidc_issuer": str(raw.get("oidc_issuer") or "").strip(),
        "oidc_client_id": str(raw.get("oidc_client_id") or "").strip(),
        "oidc_client_secret": str(raw.get("oidc_client_secret") or "").strip(),
        "oidc_allowed_groups": _string_list(raw.get("oidc_allowed_groups")),
        "oidc_allowed_users": _string_list(raw.get("oidc_allowed_users")),
        "session_days": max(1, min(session_days, 400)),
        "session_secret": str(raw.get("session_secret") or "").strip(),
        "api_token": str(raw.get("api_token") or "").strip(),
    }
    generated = False
    if auth["enabled"]:
        required = {
            "public_url": "public_url",
            "oidc_issuer": "oidc_issuer",
            "oidc_client_id": "oidc_client_id",
            "oidc_client_secret": "oidc_client_secret",
        }
        missing = [label for key, label in required.items() if not auth[key]]
        if missing:
            raise ValueError(
                "Authentication is enabled but missing config fields: " + ", ".join(missing)
            )
        if not auth["public_url"].lower().startswith(("http://", "https://")):
            raise ValueError("auth.public_url must start with http:// or https://.")
        if not auth["session_secret"]:
            auth["session_secret"] = secrets.token_urlsafe(48)
            generated = True
        if not auth["api_token"]:
            auth["api_token"] = secrets.token_urlsafe(32)
            generated = True
    cfg["auth"] = auth
    return generated


def _config_document(file_cfg, cfg):
    """Build the config.json document without presets."""
    data = dict(file_cfg)
    for key in ("output_dir", "browse_root", "presets", "default_preset", "default_presets"):
        data.pop(key, None)
    for key, value in cfg.items():
        if key in ("presets", "default_preset", "default_presets", "output_dir", "browse_root"):
            continue
        data[key] = value
    return data


def _write_config_document(path, file_cfg, cfg):
    path = Path(path).expanduser()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(_config_document(file_cfg, cfg), indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# pylint: disable-next=too-many-branches,too-many-statements
def load_config(path):
    """Load runtime configuration and presets from disk, applying migrations."""
    path = Path(path).expanduser()
    presets_path = path.with_name(PRESETS_FILE_NAME)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        initial = default_config()
        _write_config_document(path, {}, initial)
    file_cfg = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(file_cfg, dict):
        raise ValueError("Config must be a JSON object.")
    try:
        file_version = int(file_cfg.get("config_version", 0) or 0)
    except (TypeError, ValueError):
        file_version = 0
    if file_version > CONFIG_VERSION:
        raise ValueError(
            "Config was written by a newer Media Inbox version "
            f"(config_version {file_version} > supported {CONFIG_VERSION})."
        )
    cfg = default_config()
    cfg.update(file_cfg)
    if cfg.get("sxypix_format") not in ("webp", "jpg", "png"):
        cfg["sxypix_format"] = "webp"
    had_bases = isinstance(file_cfg.get("bases"), dict) and bool(file_cfg.get("bases"))
    if file_version < 1 and not had_bases:
        _migrate_legacy_config(file_cfg, cfg)
    bases = _clean_bases(cfg.get("bases"))
    if not bases:
        if "bases" in file_cfg:
            raise ValueError("At least one valid base folder is required.")
        bases = default_config()["bases"]
        cfg["output_base"] = "default"
        cfg["output_path"] = ""
    cfg["bases"] = bases
    output_base = str(cfg.get("output_base") or "").strip()
    if output_base not in bases:
        if file_version < 1 and not had_bases:
            raise ValueError(f"Unknown default base folder: {output_base}")
        if (isinstance(file_cfg.get("bases"), dict) and file_cfg.get("bases")) or (
            "output_base" in file_cfg
        ):
            raise ValueError(f"Unknown default base folder: {output_base}")
        output_base = next(iter(bases))
    cfg["output_base"] = output_base
    cfg["output_path"] = _config_subfolder(cfg.get("output_path", ""))
    cfg["clean_names"] = bool(cfg.get("clean_names", True))
    cfg["detect_lists"] = bool(cfg.get("detect_lists", True))
    for key in ("page_size", "jobs_page_size"):
        try:
            value = int(cfg.get(key, 10))
        except (TypeError, ValueError):
            value = 10
        cfg[key] = value if value in ALLOWED_PAGE_SIZES else 10
    try:
        workers = int(cfg.get("parallel_jobs", 5))
    except (TypeError, ValueError):
        workers = 5
    cfg["parallel_jobs"] = max(1, min(workers, MAX_PARALLEL_JOBS))
    cfg["config_version"] = CONFIG_VERSION

    auth_generated = normalize_auth(cfg)
    presets, defaults = _load_config_presets(presets_path, cfg, bases)
    cfg["presets"] = presets
    cfg["default_presets"] = defaults
    if (
        auth_generated
        or "auth" not in file_cfg
        or file_version < CONFIG_VERSION
        or any(
            key in file_cfg
            for key in ("presets", "default_preset", "default_presets", "output_dir", "browse_root")
        )
    ):
        _write_config_document(path, file_cfg, cfg)
    cfg.pop("output_dir", None)
    cfg.pop("browse_root", None)
    cfg.pop("default_preset", None)
    return cfg
