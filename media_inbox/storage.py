"""Base folders, destination paths and folder-browser helpers."""

import contextlib
from pathlib import Path

from .config import normalize_subfolder, optional_string, resolve_contained_path
from .naming import clean_name


class StorageMixin:
    """Manage base folders, output destinations and folder browsing."""

    config: dict
    lock: object
    output_dir: Path

    def _bases(self):
        return self.config.get("bases") or {}

    def _base_path(self, base_id):
        item = self._bases().get(base_id)
        if not isinstance(item, dict):
            raise ValueError(f"Unknown base folder: {base_id}")
        raw = str(item.get("path") or "").strip()
        if not raw:
            raise ValueError(f"Base folder {base_id} has no path.")
        return Path(raw).expanduser().resolve()

    def _default_base_id(self):
        bases = self._bases()
        output_base = str(self.config.get("output_base") or "")
        if output_base in bases:
            return output_base
        if bases:
            return next(iter(bases))
        raise ValueError("No base folder configured.")

    @staticmethod
    def _is_within(path, root):
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    @staticmethod
    def _relative_to(path, root):
        try:
            relative = path.resolve().relative_to(root.resolve())
        except ValueError:
            return None
        return "" if str(relative) == "." else relative.as_posix()

    def _global_output_dir(self):
        base_id = self._default_base_id()
        root = self._base_path(base_id)
        output_path = normalize_subfolder(self.config.get("output_path", ""))
        return resolve_contained_path(
            root,
            output_path,
            "Output directory must be inside the selected base folder.",
        )

    def _preset_base_dir(self, preset_cfg):
        base_id = str(preset_cfg.get("base") or "").strip()
        preset_path = normalize_subfolder(preset_cfg.get("path", ""))
        if base_id:
            root = self._base_path(base_id)
            return resolve_contained_path(
                root,
                preset_path,
                "Preset path must stay inside its base folder.",
            )
        if preset_path:
            root = self._base_path(self._default_base_id())
            return resolve_contained_path(
                root,
                preset_path,
                "Preset path must stay inside its base folder.",
            )
        return self._global_output_dir()

    def _base_choices(self):
        choices = []
        for base_id, item in self._bases().items():
            path = str(item.get("path") or "")
            with contextlib.suppress(OSError):
                path = str(Path(path).expanduser().resolve()) if path else ""
            choices.append(
                {
                    "id": base_id,
                    "label": str(item.get("label") or base_id),
                    "path": path,
                }
            )
        return choices

    def _output_display(self):
        return normalize_subfolder(self.config.get("output_path", "")) or "."

    def _resolve_base_id(self, base, value=None):
        optional_string(base, "Base folder")
        optional_string(value, "Folder path")
        bases = self._bases()
        if not bases:
            raise ValueError("No base folder configured.")
        if base:
            if base not in bases:
                raise ValueError(f"Unknown base folder: {base}")
            return base
        if value:
            candidate = Path(str(value)).expanduser()
            if candidate.is_absolute():
                for base_id in bases:
                    if self._is_within(candidate, self._base_path(base_id)):
                        return base_id
        return self._default_base_id()

    def make_dir(self, parent, name, base=None):
        """Create a new directory inside a base folder."""
        optional_string(name, "Folder name")
        base_id = self._resolve_base_id(base, parent)
        root = self._base_path(base_id)
        if not root.is_dir():
            raise ValueError(f"Base folder does not exist: {root}")
        raw = (parent or "").strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = root / path
            try:
                path = path.resolve()
            except OSError:
                path = path.absolute()
        else:
            path = root
        if not path.is_dir():
            raise ValueError(f"Not a directory: {path}")
        if not self._is_within(path, root):
            raise ValueError("Folder is outside the selected base folder.")
        name = (name or "").strip()
        if not name:
            raise ValueError("Folder name must not be empty.")
        if "/" in name or "\\" in name or "\x00" in name or name in (".", ".."):
            raise ValueError("Invalid folder name.")
        name = clean_name(name)
        if not name:
            raise ValueError("Invalid folder name.")
        target = path / name
        try:
            target.mkdir()
        except FileExistsError as error:
            raise ValueError(f"Folder already exists: {target}") from error
        except OSError as error:
            raise ValueError(f"Cannot create folder: {error}") from error
        return {
            "path": str(target.resolve()),
            "relative": self._relative_to(target, root) or "",
            "base": base_id,
        }

    def browse_dirs(self, value=None, base=None):
        """List subdirectories inside a base folder."""
        base_id = self._resolve_base_id(base, value)
        root = self._base_path(base_id)
        if not root.is_dir():
            raise ValueError(f"Base folder does not exist: {root}")
        raw = (value or "").strip()
        if raw:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = root / path
            try:
                path = path.resolve()
            except OSError:
                path = path.absolute()
            if not self._is_within(path, root):
                path = root
        else:
            path = root
        if not path.is_dir():
            raise ValueError(f"Not a directory: {path}")
        try:
            entries = list(path.iterdir())
        except OSError as error:
            raise ValueError(f"Cannot read directory: {error}") from error
        dirs = []
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_dir():
                    dirs.append(
                        {
                            "name": entry.name,
                            "path": str(entry),
                            "relative": self._relative_to(entry, root) or "",
                        }
                    )
            except OSError:
                continue
        dirs.sort(key=lambda item: item["name"].lower())
        relative = self._relative_to(path, root) or ""
        parent = None if path.resolve() == root.resolve() else str(path.parent)
        return {
            "base": base_id,
            "bases": self._base_choices(),
            "root": str(root),
            "path": str(path),
            "relative": relative,
            "parent": parent,
            "dirs": dirs,
        }

    def gallery_target(self, preset_cfg, subfolder=""):
        """Return the image format and target directory for a gallery job."""
        image_format = str(
            preset_cfg.get("image_format") or self.config.get("sxypix_format") or "webp"
        ).lower()
        if image_format not in ("webp", "jpg", "png"):
            image_format = "webp"
        base_dir = self._preset_base_dir(preset_cfg) if preset_cfg else self.output_dir
        preset_sub = normalize_subfolder(preset_cfg.get("subfolder", "")) if preset_cfg else ""
        subfolder = normalize_subfolder(subfolder)
        parts = [part for part in (preset_sub, subfolder) if part]
        target = base_dir.joinpath(*parts) if parts else base_dir
        base_id = ""
        if preset_cfg:
            base_id = str(preset_cfg.get("base") or "").strip()
        root = self._base_path(base_id or self._default_base_id())
        target_dir = resolve_contained_path(
            root,
            target,
            "Gallery destination must stay inside its base folder.",
        )
        return image_format, target_dir

    # pylint: disable-next=too-many-branches,too-many-statements
    def set_output_dir(self, value=None, base=None):
        """Change and persist the global output destination (base + relative path)."""
        optional_string(value, "Output path")
        optional_string(base, "Base folder")
        bases = self._bases()
        raw = (value or "").strip()
        base_id = None
        if base:
            if base not in bases:
                raise ValueError(f"Unknown base folder: {base}")
            base_id = base
        if base_id:
            root = self._base_path(base_id)
            if not root.is_dir():
                raise ValueError(f"Base folder does not exist: {root}")
            candidate = Path(raw).expanduser() if raw else None
            if candidate is None:
                target = root
                relative = ""
            elif candidate.is_absolute():
                try:
                    target = candidate.resolve()
                except OSError:
                    target = candidate.absolute()
                if not self._is_within(target, root):
                    raise ValueError("Output directory must be inside the selected base folder.")
                relative = self._relative_to(target, root) or ""
            else:
                relative = normalize_subfolder(raw)
                target = resolve_contained_path(
                    root,
                    relative,
                    "Output directory must be inside the selected base folder.",
                )
        elif raw and Path(raw).expanduser().is_absolute():
            candidate = Path(raw).expanduser()
            try:
                target = candidate.resolve()
            except OSError:
                target = candidate.absolute()
            base_id = None
            for candidate_id in bases:
                if self._is_within(target, self._base_path(candidate_id)):
                    base_id = candidate_id
                    break
            if base_id is None:
                raise ValueError("Output directory must be inside a configured base folder.")
            relative = self._relative_to(target, self._base_path(base_id)) or ""
        else:
            base_id = self._default_base_id()
            root = self._base_path(base_id)
            if not root.is_dir():
                raise ValueError(f"Base folder does not exist: {root}")
            relative = normalize_subfolder(raw)
            target = resolve_contained_path(
                root,
                relative,
                "Output directory must be inside the selected base folder.",
            )
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ValueError(f"Cannot create directory: {error}") from error
        if not target.is_dir():
            raise ValueError(f"Not a directory: {target}")
        with self.lock:
            self.output_dir = target
            self.config["output_base"] = base_id
            self.config["output_path"] = relative
            self._save_config_locked()
        return str(target)
