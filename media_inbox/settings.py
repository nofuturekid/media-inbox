"""Settings snapshot, validation and persistence helpers."""

import json
import os
import re
import secrets
from pathlib import Path

from . import __version__
from .config import (
    ALLOWED_PAGE_SIZES,
    CONFIG_VERSION,
    MAX_PARALLEL_JOBS,
    PRESET_KINDS,
    PRESETS_FILE_NAME,
    normalize_auth,
    normalize_default_presets,
    normalize_preset_args,
    normalize_subfolder,
    resolve_contained_path,
    write_presets_file,
)


class SettingsMixin:
    """Read and save user-editable configuration settings."""

    config: dict
    config_path: Path | None
    output_dir: Path
    lock: object

    def resolve_preset_id(self, job_kind, preset):
        """Return a compatible preset id for the job kind, falling back to its default."""
        presets = self.config.get("presets") or {}
        defaults = self.config.get("default_presets") or {}
        compatible = ("gallery",) if job_kind == "sxypix" else ("video", "audio")
        if preset and preset in presets and presets[preset].get("kind") in compatible:
            return preset
        for kind in compatible:
            candidate = str(defaults.get(kind) or "")
            if candidate in presets and presets[candidate].get("kind") in compatible:
                return candidate
        return next((pid for pid, item in presets.items() if item.get("kind") in compatible), "")

    def settings_snapshot(self):
        """Return the user-editable settings."""
        return {
            "version": __version__,
            "config_version": int(self.config.get("config_version", CONFIG_VERSION)),
            "bases": {key: dict(value) for key, value in self._bases().items()},
            "output_base": str(self.config.get("output_base") or ""),
            "output_path": str(self.config.get("output_path") or ""),
            "output_dir": str(self.output_dir),
            "output_display": self._output_display(),
            "presets": self.config.get("presets", {}),
            "default_presets": dict(self.config.get("default_presets") or {}),
            "clean_names": bool(self.config.get("clean_names", True)),
            "detect_lists": bool(self.config.get("detect_lists", True)),
            "page_size": int(self.config.get("page_size", 10)),
            "jobs_page_size": int(self.config.get("jobs_page_size", 10)),
            "parallel_jobs": int(self.config.get("parallel_jobs", 5)),
            "auth": self._auth_snapshot(),
        }

    def _auth_snapshot(self):
        auth = self.config.get("auth") if isinstance(self.config.get("auth"), dict) else {}
        return {
            "enabled": bool(auth.get("enabled")),
            "public_url": str(auth.get("public_url") or ""),
            "oidc_issuer": str(auth.get("oidc_issuer") or ""),
            "oidc_client_id": str(auth.get("oidc_client_id") or ""),
            "oidc_client_secret_set": bool(auth.get("oidc_client_secret")),
            "oidc_allowed_groups": list(auth.get("oidc_allowed_groups") or []),
            "oidc_allowed_users": list(auth.get("oidc_allowed_users") or []),
            "session_days": int(auth.get("session_days") or 400),
            "api_token": str(auth.get("api_token") or ""),
            "session_secret_set": bool(auth.get("session_secret")),
        }

    def _save_config_locked(self):
        """Persist settings into the config file while holding the lock."""
        if not self.config_path:
            return
        try:
            try:
                data = json.loads(self.config_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except (OSError, ValueError):
                data = {}
            for legacy in (
                "output_dir",
                "browse_root",
                "presets",
                "default_preset",
                "default_presets",
            ):
                data.pop(legacy, None)
            for key in (
                "config_version",
                "bases",
                "output_base",
                "output_path",
                "clean_names",
                "detect_lists",
                "auth",
                "page_size",
                "jobs_page_size",
                "parallel_jobs",
            ):
                data[key] = self.config.get(key)
            tmp = self.config_path.with_name(self.config_path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.config_path)
        except OSError as error:
            raise ValueError(f"Cannot save config: {error}") from error
        try:
            write_presets_file(
                self.config_path.with_name(PRESETS_FILE_NAME),
                self.config.get("presets", {}),
                self.config.get("default_presets", {}),
            )
        except OSError as error:
            raise ValueError(f"Cannot save presets: {error}") from error

    # pylint: disable-next=too-many-branches,too-many-locals,too-many-statements
    def save_settings(self, payload):
        """Validate and save presets, base folders and global settings."""
        bases = {key: dict(value) for key, value in self._bases().items()}
        if "bases" in payload:
            raw_bases = payload.get("bases")
            if not isinstance(raw_bases, dict) or not raw_bases:
                raise ValueError("At least one base folder is required.")
            bases = {}
            for raw_id, item in raw_bases.items():
                if not isinstance(item, dict):
                    continue
                name = str(raw_id).strip()
                if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                    raise ValueError(f"Invalid base id: {name!r}")
                raw_path_value = item.get("path")
                if not isinstance(raw_path_value, str) or not raw_path_value.strip():
                    raise ValueError(f"Base folder {name} needs a path.")
                raw_path = raw_path_value.strip()
                path = Path(raw_path).expanduser()
                if not path.is_dir():
                    raise ValueError(f"Base folder {name} must point to an existing directory.")
                path = path.resolve()
                bases[name] = {
                    "label": str(item.get("label") or name).strip() or name,
                    "path": str(path),
                }
            if not bases:
                raise ValueError("At least one valid base folder is required.")
        if not bases:
            raise ValueError("At least one base folder is required.")

        if "presets" in payload:
            raw_presets = payload.get("presets")
            if not isinstance(raw_presets, dict) or not raw_presets:
                raise ValueError("At least one preset is required.")
            clean = {}
            for raw_id, preset in raw_presets.items():
                if not isinstance(preset, dict):
                    continue
                name = str(raw_id).strip()
                if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                    raise ValueError(f"Invalid preset id: {name!r}")
                kind = str(preset.get("kind") or "").strip().lower()
                if not kind:
                    kind = "audio" if preset.get("audio_format") else "video"
                if kind not in PRESET_KINDS:
                    raise ValueError(f"Preset {name} has an invalid kind: {kind}")
                item = {
                    "label": str(preset.get("label") or name).strip() or name,
                    "kind": kind,
                }
                preset_base = str(preset.get("base") or "").strip()
                if preset_base and preset_base not in bases:
                    raise ValueError(f"Preset {name} uses an unknown base folder: {preset_base}")
                preset_path = normalize_subfolder(preset.get("path", ""))
                subfolder = normalize_subfolder(preset.get("subfolder", ""))
                if kind == "gallery":
                    image_format = str(preset.get("image_format") or "webp").strip().lower()
                    if image_format not in ("webp", "jpg", "png"):
                        raise ValueError(f"Preset {name} has an invalid image format.")
                    item["image_format"] = image_format
                    if preset_base:
                        item["base"] = preset_base
                    if preset_path:
                        item["path"] = preset_path
                    if subfolder:
                        item["subfolder"] = subfolder
                    clean[name] = item
                    continue
                fmt = str(preset.get("format") or "").strip()
                if not fmt:
                    raise ValueError(f"Preset {name} needs a format.")
                item["format"] = fmt
                item["args"] = normalize_preset_args(preset.get("args"))
                merge = str(preset.get("merge_output_format") or "").strip()
                audio_format = str(preset.get("audio_format") or "").strip().lower()
                audio_quality = str(preset.get("audio_quality") or "").strip()
                if merge:
                    item["merge_output_format"] = merge
                if audio_format:
                    item["audio_format"] = audio_format
                if audio_quality:
                    item["audio_quality"] = audio_quality
                if preset_base:
                    item["base"] = preset_base
                if preset_path:
                    item["path"] = preset_path
                if subfolder:
                    item["subfolder"] = subfolder
                clean[name] = item
            if not clean:
                raise ValueError("At least one valid preset is required.")
            presets = clean
        else:
            presets = self.config.get("presets", {})
        for name, item in presets.items():
            preset_base = str(item.get("base") or "").strip()
            if preset_base and preset_base not in bases:
                raise ValueError(f"Preset {name} uses an unknown base folder: {preset_base}")

        payload_defaults = payload.get("default_presets")
        raw_defaults = (
            payload_defaults
            if isinstance(payload_defaults, dict)
            else self.config.get("default_presets", {})
        )
        default_presets = normalize_default_presets(presets, raw_defaults)
        output_base = str(payload.get("output_base", self.config.get("output_base", ""))).strip()
        if output_base not in bases:
            if "output_base" in payload or "bases" in payload:
                raise ValueError("Unknown default base folder.")
            output_base = next(iter(bases))
        raw_output_path = payload.get("output_path", self.config.get("output_path", ""))
        output_path = normalize_subfolder(raw_output_path)
        base_root = Path(bases[output_base]["path"]).resolve()
        new_output = resolve_contained_path(
            base_root,
            output_path,
            "Output directory must be inside its base folder.",
        )
        for name, item in presets.items():
            preset_base = str(item.get("base") or "").strip()
            preset_path = str(item.get("path") or "").strip()
            preset_sub = str(item.get("subfolder") or "").strip()
            root = Path(bases[preset_base or output_base]["path"]).resolve()
            parts = []
            if not preset_base and not preset_path and output_path:
                parts.append(output_path)
            parts.extend(part for part in (preset_path, preset_sub) if part)
            resolve_contained_path(
                root,
                "/".join(parts),
                f"Preset {name} path must stay inside its base folder.",
            )
        try:
            new_output.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ValueError(f"Cannot create directory: {error}") from error

        auth_cfg = self.config.get("auth") if isinstance(self.config.get("auth"), dict) else {}
        if "auth" in payload:
            raw_auth = payload.get("auth") if isinstance(payload.get("auth"), dict) else {}
            existing_auth = dict(auth_cfg)
            new_secret = str(raw_auth.get("oidc_client_secret") or "").strip()
            session_secret = str(existing_auth.get("session_secret") or "")
            if raw_auth.get("rotate_session_secret") or not session_secret:
                session_secret = secrets.token_urlsafe(48)
            try:
                session_days = int(
                    raw_auth.get("session_days", existing_auth.get("session_days", 400))
                )
            except (TypeError, ValueError):
                session_days = 400
            api_token = str(
                raw_auth.get("api_token", existing_auth.get("api_token", "")) or ""
            ).strip()
            new_auth = {
                "enabled": bool(raw_auth.get("enabled", existing_auth.get("enabled", False))),
                "public_url": str(raw_auth.get("public_url", existing_auth.get("public_url", "")))
                .strip()
                .rstrip("/"),
                "oidc_issuer": str(
                    raw_auth.get("oidc_issuer", existing_auth.get("oidc_issuer", ""))
                ).strip(),
                "oidc_client_id": str(
                    raw_auth.get("oidc_client_id", existing_auth.get("oidc_client_id", ""))
                ).strip(),
                "oidc_client_secret": new_secret
                or str(existing_auth.get("oidc_client_secret") or ""),
                "oidc_allowed_groups": raw_auth.get(
                    "oidc_allowed_groups", existing_auth.get("oidc_allowed_groups", [])
                ),
                "oidc_allowed_users": raw_auth.get(
                    "oidc_allowed_users", existing_auth.get("oidc_allowed_users", [])
                ),
                "session_days": session_days,
                "session_secret": session_secret,
                "api_token": api_token,
            }
            temp_cfg = {"auth": new_auth}
            normalize_auth(temp_cfg)
            auth_cfg = temp_cfg["auth"]

        parallel_jobs = int(self.config.get("parallel_jobs", 5))
        if "parallel_jobs" in payload:
            try:
                parallel_jobs = int(payload["parallel_jobs"])
            except (TypeError, ValueError):
                raise ValueError("Parallel downloads must be a whole number.") from None
            if not 1 <= parallel_jobs <= MAX_PARALLEL_JOBS:
                raise ValueError(f"Parallel downloads must be between 1 and {MAX_PARALLEL_JOBS}.")

        page_sizes = {}
        for key in ("page_size", "jobs_page_size"):
            if key not in payload:
                continue
            try:
                value = int(payload[key])
            except (TypeError, ValueError):
                value = 10
            page_sizes[key] = value if value in ALLOWED_PAGE_SIZES else 10

        with self.lock:
            self.config["bases"] = bases
            self.config["output_base"] = output_base
            self.config["output_path"] = output_path
            self.output_dir = new_output
            self.config["presets"] = presets
            self.config["default_presets"] = default_presets
            self.config["auth"] = auth_cfg
            self.config.pop("default_preset", None)
            if "clean_names" in payload:
                self.config["clean_names"] = bool(payload["clean_names"])
            if "detect_lists" in payload:
                self.config["detect_lists"] = bool(payload["detect_lists"])
            for key, value in page_sizes.items():
                self.config[key] = value
            self.config["parallel_jobs"] = parallel_jobs
            self._save_config_locked()
        setter = getattr(self, "set_parallel_jobs", None)
        if callable(setter):
            setter(parallel_jobs)
        return self.settings_snapshot()
