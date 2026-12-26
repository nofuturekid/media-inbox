# Agent guide – media-inbox

Instructions for AI coding agents working on this repository. Read this before
changing code. All files, comments, documentation, UI text and commit messages
are written in **English**; chat replies follow the user's language.

## What this project is

Local web inbox for saving media from supported sites via pluggable site
modules:

- gallery jobs through a bundled site downloader CLI
- videos/audio from supported sites via `yt-dlp`
- listing modules for profiles, studios, playlists and other overview pages

It runs as a desktop process or in a Docker container on Unraid (uid `99`, gid
`100`, port `8787`). Public repository:
<https://github.com/nofuturekid/media-inbox>. Architecture choices:

- Backend: Python 3.10+, standard library `ThreadingHTTPServer`, no third-party
  web framework; runtime tools are `yt-dlp`, `ffmpeg`, Pillow.
- Frontend: vanilla HTML/CSS/JS in `media_inbox/static/`, no build step and no
  bundler; `index.html` is a template rendered by `web.py`.
- Tests: standard library `unittest` (`python3 -m unittest discover -s tests`).
- Repository is hosted on GitHub (`nofuturekid/media-inbox`, `main` branch) with
  GitHub Actions CI and container image publishing; never commit secrets or
  local config/output files (`.gitignore` excludes `config/` and `downloads/`).

## Architecture and data flow

1. `python3 -m media_inbox` (`__main__.py` → `web.py:main`) parses `--config`,
   `--host`, `--port`, `--version`, then calls `config.load_config()`.
2. `load_config()` reads `config.json` and `presets.json` from the same
   directory (default `~/.config/media-inbox/`, overridable with
   `MEDIA_INBOX_CONFIG`). It migrates old schemas, validates/normalizes the
   optional auth block, and generates `session_secret`/`api_token` when auth is
   enabled and they are empty. Incomplete auth config with `enabled: true`
   raises `ValueError` (fail loud).
3. `Inbox` (`inbox.py`) combines mixins:
   - `SettingsMixin` (`settings.py`): `settings_snapshot()`, `save_settings()`,
     preset default resolution, config persistence.
   - `StorageMixin` (`storage.py`): named base folders, sandboxed destinations,
     gallery targets, folder browser, `set_output_dir()`.
   - `DownloadHelpersMixin` (`downloaders/common.py`): process spawning,
     partial cleanup, Kodi NFO sidecars.
   - `YtDlpDownloaderMixin` (`downloaders/yt_dlp.py`) and the gallery
     downloader mixin (`downloaders/`): job runners.
   `Inbox.__init__` starts `parallel_jobs` worker threads consuming `queue.Queue`;
   `set_parallel_jobs()` scales the pool at runtime (default `5`, range `1`–`8`).
   `queue.json` and `history.json` live next to the config; on reload
   `running` jobs become `queued`, paused jobs stay paused.
4. URL submission (`Inbox.add`): `sites.match()` picks the first site module
   whose `url_patterns` regex matches. Site modules resolve single items or
   paginated list pages; overview/list pages return picker data via
   `/api/resolve`, `/api/list`, `/api/list-all`, `/api/add-all`. Download jobs
   dispatch by `job_kind` (site-specific gallery kind or `yt-dlp`) to the
   downloader mixins.
5. `sites/__init__.py` owns `SITE_MODULES`, dispatch
   helpers and `list_sites()`, which is exposed as `GET /api/sites` and injected
   into the HTML for the frontend.
6. `web.Handler` (per request):
   - `_start_auth()` creates `AuthManager(config)`, parses cookies, verifies the
     signed session cookie if auth is enabled.
   - `GET /`, `/share`, `/auth/*`, `/health`, static shell files and `/api/*`
     are routed explicitly (`STATIC_GET_ROUTES` for public assets).
   - `_authorize_api()` allows session cookie **or** `Authorization: Bearer
     <api_token>` on `/api/*`; otherwise sends `401`
     (`WWW-Authenticate: Bearer`).
   - `POST` routes are a whitelist of `/api/...` actions; unknown paths 404.
7. Frontend: `index.html` sets `window.__PRESETS__`, `__DEFAULT_PRESETS__`,
   `__SITES__`, `__PAGE_SIZE__`, `__JOBS_PAGE_SIZE__` before loading `/app.js`.
   `app.js` renders presets, settings, picker, queue/history, bookmarklets,
   folder picker and help popover. The picker has its own preset/subfolder
   controls (`pick-preset`, `pick-subfolder`), prefilled from the main form or
   from `?url=...&preset=...&subfolder=...` query parameters and used for
   **Download selected**. PWA assets: `/manifest.webmanifest`, `/sw.js`, icons;
   service worker caches app shell only (same-origin, never API/auth).

## Important files

- `media_inbox/config.py` – defaults, `CONFIG_VERSION = 1`,
  `PRESETS_SCHEMA_VERSION = 2`, migrations, `normalize_auth()`, CleanNames NFO
  helper, `load_config()`.
- `media_inbox/settings.py` – `settings_snapshot()` (masks secrets),
  `save_settings()` (validates and writes config + presets), auth secret
  preservation/rotation.
- `media_inbox/auth.py` – `AuthManager`: OIDC discovery + Auth Code flow with
  PKCE/state/nonce, HMAC-signed session and flow cookies, sliding session
  renewal (max 400 days), API bearer token check, `sanitize_next()`,
  `login_location()`.
- `media_inbox/web.py` – HTTP handler, route dispatch, auth middleware, PWA
  share target, static shell injection.
- `media_inbox/inbox.py` – queue/history state machine, paging/search snapshot,
  add/resolve/list dispatch, pause/resume/cancel/retry/delete, worker loop.
- `media_inbox/sites/` – listing modules and the bundled downloader CLI, plus
  a compatibility alias for the generic video module. Each module has `SPEC`
  with `id`,
  `label`, `preset_group` (`gallery` or `ytdlp`), `job_kind`, `url_patterns`,
  optional `single_patterns`, and handlers `resolve_url`, `list_page`,
  `list_all` (and `validate_add_url` where needed).
- `media_inbox/downloaders/` – `yt_dlp.py` (command/format/audio conversion),
  a gallery CLI runner, `common.py` (subprocess, cleanup, NFO).
- `media_inbox/static/` – `index.html`, `app.css`, `app.js`, `sw.js`,
  `manifest.webmanifest`, icons.
- `browser_extension/chrome/` and `browser_extension/firefox/` – unpacked
  extension popup; `popup.*` files must stay byte-identical across both copies
  (enforced by tests). Popup fetches `/api/sites` with local cache fallback,
  filters presets by `preset_group`, sends optional Bearer token, has only
  Server URL + API token config fields, and passes `preset` and `subfolder` in
  picker URLs.
- `yt_dlp_plugins/postprocessor/clean_names.py` – CleanNames yt-dlp
  postprocessor.
- `tests/` – `test_media_inbox.py` (config/presets/extension), `test_inbox.py`
  (queue/settings), `test_web.py` (routes/auth/PWA), `test_sites.py` (site
  modules), `test_auth.py` (OIDC/session/token).
- `docs/` – user documentation (configuration, authentication, extension, PWA,
  development). Keep them in sync with behavior changes.

## Invariants and conventions

- Everything written to disk is English (code, comments, filenames, docs, UI).
- Keep **pylint at 10.00/10** without adding new disables or config ignores;
  also keep `ruff`, `black`, `flake8` and `mypy` clean.
- Pylint/ruff exceptions already present in code are intentional; do not
  broaden them casually.
- Global default preset selection is **Ask in picker** (empty preset value):
  without an explicit `preset`, every URL (including a single video/gallery)
  opens the picker first; explicit presets from bookmarklets/extension/query
  still download single items directly. `default_presets` (★) only preselect a
  preset inside the picker. The picker has a single-item mode reusing the same
  preset/subfolder controls; the extension has an `Ask in picker` option
  (default) and opens `/?url=...` without `preset`.
- Every `$("some-id")` referenced in `app.js` must exist in `index.html`.
  `test_app_script_element_ids_exist_in_index` enforces this; add new elements to
  `index.html` instead of creating them only dynamically unless you update the
  test pattern.
- Authentication is optional and **off by default**: absent or `enabled: false`
  must preserve the open behavior. `enabled: true` requires `public_url`,
  `oidc_issuer`, `oidc_client_id`, `oidc_client_secret` and must fail loud if
  missing. Never return `session_secret` or `oidc_client_secret` in API
  snapshots/logs; `api_token` is intentionally readable/copyable in Settings.
- Public routes stay public: `/health`, `/auth/*`, static app shell assets.
  `/` and `/share` must redirect to `/auth/login?next=...` preserving the target
  when unauthenticated; `/share` must survive login and keep the shared URL.
  Only local absolute-path `next` values are allowed.
- Session cookie: HMAC-SHA256 signed, `HttpOnly`, `SameSite=Lax`, `Secure` when
  `public_url` is HTTPS, sliding 400-day max (browser limit). API token has no
  expiry and is only rotated manually. OIDC discovery is lazy (never require
  network at import/startup unless login is attempted).
- Logout: `/auth/logout` clears the session/flow cookies and redirects to the
  provider's `end_session_endpoint` using the stored ID token hint and
  `post_logout_redirect_uri=<public_url>/`; the Authentik provider needs a
  logout-type redirect URI for `<public_url>/` and an invalidation flow with a
  User Logout stage. The header shows a `Logout` button styled like the other
  header buttons with a colored initials bubble from the Authentik full name
  (`window.__AUTH__.name`) only when auth is enabled.
- Service worker must not cache API responses or cross-origin auth responses.
- Presets are typed in `presets.json` schema v2 (`video`, `audio`, `gallery`)
  with `default_presets` per kind. Gallery presets control gallery image format
  and destination; the legacy gallery format field is fallback only.
- Destinations are always relative to a base folder and must stay inside that
  base (no path escape, no absolute paths).
- Config/presets schema versions: never silently modify a newer file; on layout
  changes bump the version, add migration, write the new version back.
- Extension must load site patterns from `/api/sites` (cache fallback) rather
  than hardcoding site regexes, and keep Chrome/Firefox popup files identical.
- Settings UI lives in a modal with a sidebar (`General`, `Storage`,
  `Authentication`); all sections save together via `/api/settings`. General
  contains grouped `Paging`, `Downloads` and `Behavior` blocks (page sizes,
  `parallel_jobs`, CleanNames/list detection), the parallel downloads control
  uses the shared `setting-card` style; `parallel_jobs` must stay between 1 and 8.
  Authentication fields (`.auth-dependent` groups and `authDependentControls`)
  are disabled while `set-auth-enabled` is unchecked and toggle live.
  Presets have their own modal with sidebar and per-kind default star.
- Do not add speculative features or abstractions; prefer small stdlib-only
  code matching the existing style.

## Common tasks

### Add or change a site module

1. Add/extend a module in `media_inbox/sites/` with `SPEC` and handlers.
2. Register it in `SITE_MODULES` in `sites/__init__.py` (order matters: first
   regex match wins; generic `yt_dlp` is last).
3. Add tests in `tests/test_sites.py` (URL matching, listing pagination,
   preset group metadata via `/api/sites`).
4. If download behavior is new, add a downloader mixin under
   `media_inbox/downloaders/` and wire it into `Inbox` and `_worker` dispatch.

### Add a setting

1. Add default in `config.py:default_config()` (and migration if needed).
2. Normalize/validate in the appropriate section of `settings.py:save_settings()`
   and expose it in `settings_snapshot()` (mask secrets).
3. Add UI controls in `static/index.html` (existing Settings sidebar panel),
   render/apply in `app.js` (`applySettingsToUI`, `collectGeneralSettings`),
   and wire buttons/handlers if needed.
4. Add tests in `tests/test_inbox.py` / `tests/test_web.py` and update docs.

### Change frontend

1. Edit `media_inbox/static/index.html`, `app.js`, `app.css` directly.
2. Run `node --check media_inbox/static/app.js`.
3. Ensure no new `$("id")` without matching `id="..."` markup.
4. Run the test suite (includes id consistency and extension sync tests).
5. Browser/service worker caching may show stale assets; use a hard reload.
   No asset hashing/build pipeline exists.

### Run and verify locally

```bash
python3 -m unittest discover -s tests
ruff check .
black --check media_inbox tests yt_dlp_plugins
flake8 media_inbox tests yt_dlp_plugins
mypy media_inbox yt_dlp_plugins
pylint media_inbox yt_dlp_plugins
node --check browser_extension/chrome/popup.js
node --check browser_extension/firefox/popup.js
docker build -q -t media-inbox:test .
```

Tests can occasionally be timing-sensitive due queue/worker threads; rerun
before treating an isolated failure as real.

### CI, releases and container images

- `.github/workflows/ci.yml`: tests + ruff/black/flake8/mypy/pylint + `node
  --check` on PRs and pushes to `main`.
- `.github/workflows/image.yml`: multi-arch (`linux/amd64`, `linux/arm64`)
  images pushed to Docker Hub `nofuturekid/media-inbox` and GHCR
  `ghcr.io/nofuturekid/media-inbox` only from release tags (`v*` pushes;
  weekly schedule and manual dispatch rebuild the newest `v*` tag, never
  `main`). Each run verifies the tag against `__version__` and both extension
  manifests, resolves the latest yt-dlp from PyPI and passes it as the
  `YT_DLP_VERSION` Docker build argument (default `latest` for local builds)
  so dependency layers refresh. Release builds push `:<version>`, `:latest`,
  `:sha-<commit>` and `:<version>-ytdlp-<ytdlp-version>`; weekly/manual
  rebuilds push `<version>-ytdlp-<version>` and `:latest` only. OCI labels
  carry app version, git revision and yt-dlp version. Docker Hub auth uses the
  repository secret `DOCKERHUB_TOKEN`; GHCR uses `github.token`
  (`packages: write`).
- `.github/workflows/extension.yml`: on GitHub releases builds
  `media-inbox-chrome.zip` / `media-inbox-firefox.zip` and attaches them to the
  release (also uploads a workflow artifact on manual dispatch).
- `.github/workflows/chrome-store.yml` publishes releases automatically via
  `scripts/publish_chrome_store.py` (Chrome Web Store API v2, publisher
  `24aa8fbc-e62b-457a-ad7d-84759f4201a6`, item
  `obieaaagnpapccafhnjbifdlenpgcdpk`, secrets `CHROME_CLIENT_ID`,
  `CHROME_CLIENT_SECRET`, `CHROME_REFRESH_TOKEN`); `scripts/get_chrome_store_token.py`
  creates the refresh token via a Desktop OAuth client. If a review is pending,
  cancel it in the dashboard before uploading the next version.
- Chrome Web Store (unlisted) listing live since 2026-12-26:
  <https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk>.
- `scripts/update_extension.py <chrome|firefox>` downloads the latest (or
  `--tag`) release zip and replaces
  `~/.local/share/media-inbox-extension/<browser>`; development/unpacked
  fallback for Firefox and local development.
- Unraid template repo: `nofuturekid/unraid-templates`,
  `templates/media-inbox.xml` pointing to Docker Hub `:latest`.
- Releases: bump `__version__` (and extension manifests) before tagging `vX.Y.Z`.
- When changing the app, run the full verification commands locally; do not
  push failing checks to `main`.

### Local live instance in this environment

- The app may be running from source on `http://127.0.0.1:8787/` via the
  transient user unit `media-inbox-test`; live config is
  `~/.config/media-inbox/config.json` and `presets.json`.
- Restart after backend changes:
  `systemctl --user stop media-inbox-test; systemd-run --user --unit=media-inbox-test --working-directory=/home/thomas/Projects/media-inbox /usr/bin/python3 -m media_inbox`
- Static-only changes are picked up on reload; the container image must be
  rebuilt for Docker deployments (`docker build -q -t media-inbox:test .`).
- Do not enable auth on the live instance without valid Authentik provider
  details; editing live `config.json` directly is the recovery path if OIDC is
  misconfigured (`auth.enabled: false`, then restart).
- `/health` stays public and returns `ok`; use it for readiness checks.

## Security and safety notes

- Never print or log secrets from `config.json`, cookies, tokens or OIDC
  responses. Auth snapshots expose only `*_set` booleans plus the explicitly
  copyable `api_token`.
- `public_url` must exactly match the external URL used in the browser (OIDC
  redirect URI is `<public_url>/auth/callback`; HTTPS enables `Secure`
  cookies). Traefik is the TLS reverse proxy; no ForwardAuth middleware is
  needed when app auth is enabled.
- Keep `/health` free of auth so container healthchecks and PWA probes work.
- Existing user files/config are untrusted input: validate paths, URLs, CSV
  fields and JSON types with the same helpers already used in the codebase.
