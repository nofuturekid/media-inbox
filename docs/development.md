# Development

## Tests and tools

```bash
python3 -m unittest discover -s tests
ruff check .
black media_inbox tests yt_dlp_plugins
flake8 media_inbox tests yt_dlp_plugins
mypy media_inbox yt_dlp_plugins
pylint media_inbox yt_dlp_plugins
```

The pylint score is kept at 10.00/10 without adding new disables or ignoring
files. The test suite covers sites, config migration, inbox/queue, web routes,
PWA and auth flows with mocked OIDC responses.

## Site modules

Listing modules live under `media_inbox/sites/`. Each module exposes a `SPEC`
dict and URL handlers, and is registered in `SITE_MODULES` in
`media_inbox/sites/__init__.py`:

- `SPEC["id"]`, `SPEC["label"]`
- `SPEC["preset_group"]` – `"gallery"` for gallery modules, `"ytdlp"` for
  video/list modules; used by the UI and extension to filter presets
- `SPEC["job_kind"]` – downloader kind for the module (`"yt-dlp"` for generic
  video downloads)
- `SPEC["url_patterns"]` – regex patterns matched against submitted URLs
- `SPEC["single_patterns"]` – optional patterns for direct single-item URLs

Handlers implement `resolve_url`, `list_page`, `list_all` and, where relevant,
`validate_add_url`. The registry dispatches `match`, `resolve_url`,
`list_page` and `list_all`, and exposes metadata via `GET /api/sites` for the
web UI and browser extension. `sites/video.py` is a compatibility alias for the
generic `yt_dlp` module.

Discovery/listing modules are separate from download adapters in
`media_inbox/downloaders/`: the yt-dlp runner (command building, progress,
audio/video conversion), the gallery downloader runner and `common.py`
(process handling, partial-file cleanup, Kodi NFO sidecars).

New sites can be added as a module under `media_inbox/sites/`, registered in
`SITE_MODULES`, and given a downloader mixin if needed; the web UI and queue
stay unchanged. New download behavior for existing job kinds belongs in
`downloaders/`.

## HTTP API overview

- `GET /health` – public healthcheck
- `GET /auth/login`, `/auth/callback`, `/auth/logout` – OIDC routes
- `GET /share` – PWA share target
- `GET /api/settings`, `/api/sites`, `/api/version`, `/api/jobs` – JSON reads
- `POST /api/add`, `/api/list`, `/api/list-all`, `/api/add-all`,
  `/api/resolve`, `/api/settings`, `/api/output`, `/api/browse`, `/api/mkdir`,
  job controls (`/api/job/*`, `/api/jobs/*`), history actions
  (`/api/history/*`)

When authentication is enabled, `/api/*` requires either the session cookie or
`Authorization: Bearer <api_token>`; see [Authentication](authentication.md).

## Versioning

- **Application version**: defined once in `media_inbox/__init__.py`
  (`__version__`, SemVer) and reused by `pyproject.toml`, the web UI, the
  `/api/version` endpoint and the CLI (`python3 -m media_inbox --version`).
  The browser extension manifests carry the same version.
- **Config schema version**: `config_version` in `config.json` (currently `1`).
  Older configs without it are migrated on load; configs written by a newer
  schema version are rejected instead of being silently modified.
- **Presets schema version**: `schema_version` in `presets.json` (currently
  `2`); version 1 files are migrated automatically, newer versions are rejected.
- When changing the config layout, increment `CONFIG_VERSION`, add a migration
  step, and write the new `config_version` back when saving settings.

## Extension consistency

The Chrome and Firefox popup files (`popup.html`, `popup.js`, `popup.css`) are
kept byte-identical (a test enforces this); update both copies together and
keep the manifest versions in sync with `__version__`.

## Container and releases

Images are published as `nofuturekid/media-inbox` on Docker Hub and
`ghcr.io/nofuturekid/media-inbox` on GHCR for `linux/amd64` and `linux/arm64`.

- `.github/workflows/ci.yml` runs tests, ruff, black, flake8, mypy, pylint and
  JavaScript syntax checks on pull requests and pushes to `main`.
- `.github/workflows/image.yml` publishes images only from release tags
  (`v*` on tag push; weekly schedule and manual dispatch rebuild the newest
  `v*` tag, never `main`). Every run checks that the tag matches
  `__version__` and both extension manifests, resolves the latest `yt-dlp`
  version from PyPI, and passes it as the `YT_DLP_VERSION` Docker build
  argument so the pip layer cache is invalidated when it changes. Release
  builds push `:<version>`, `:latest`, `:sha-<commit>` and
  `:<version>-ytdlp-<ytdlp-version>`; weekly/manual rebuilds push only
  `<version>-ytdlp-<version>` and `:latest`, leaving release tags immutable.
  OCI labels carry `org.opencontainers.image.version`,
  `org.opencontainers.image.revision` and
  `org.opencontainers.image.yt-dlp.version`.
- Docker Hub authentication uses the `DOCKERHUB_TOKEN` repository secret; GHCR
  uses the workflow token (`packages: write`).
- The Unraid template lives in
  [nofuturekid/unraid-templates](https://github.com/nofuturekid/unraid-templates)
  and points at Docker Hub `nofuturekid/media-inbox:latest`.

Local build:

```bash
docker build -t media-inbox:local .
```

The image runs as uid `99`/gid `100`, uses `/config/config.json`, listens on
`0.0.0.0:8787` and healthchecks `http://127.0.0.1:8787/health`.
