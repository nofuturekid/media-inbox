# media-inbox

Local web inbox for browser bookmarklets, the browser extension and PWA sharing.
Send a page URL and it downloads:

- **galleries** from supported sites via pluggable site modules (images +
  metadata sidecar)
- **videos and audio** from supported sites via pluggable site modules (files +
  metadata sidecar)
- **overview/list pages** such as profiles, playlists, channels or similar
  listings in a selectable, paginated picker

Everything lands in a configurable output directory, so it can run directly on a
desktop or in a container on Unraid. Source:
<https://github.com/nofuturekid/media-inbox>. Additional features:

- paginated picker for overview/list pages
- persistent queue and history with pause/resume/cancel
- typed presets (`video`, `audio`, `gallery`) with per-kind defaults
- optional OIDC authentication (Authentik) and a non-expiring API token
- browser extension (Chrome from the unlisted [Chrome Web Store](https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk),
  Firefox unpacked), bookmarklets and installable PWA with Android share target
- optional CleanNames postprocessor for DOS/Windows-safe file names

## Quick start

### Run in a container / on Unraid

Prebuilt multi-arch images (linux/amd64, linux/arm64):

- Docker Hub: `nofuturekid/media-inbox:latest`
- GHCR: `ghcr.io/nofuturekid/media-inbox:latest`
- Tags: `latest`, `main`, release versions (`1.0.0`) and `sha-<commit>`

Example `docker run` on Unraid (output goes straight into the Stash inbox;
change the host path to wherever the files should land):

```bash
mkdir -p /mnt/user/appdata/media-inbox
docker run -d --name media-inbox --restart unless-stopped \
  -p 8787:8787 \
  -v /mnt/user/appdata/media-inbox:/config \
  -v /mnt/user/data/media/inbox:/downloads \
  nofuturekid/media-inbox:latest
```

For Unraid, the template from
[nofuturekid/unraid-templates](https://github.com/nofuturekid/unraid-templates)
can be installed via Community Applications or copied manually to
`/boot/config/plugins/dockerMan/templates-user/my-media-inbox.xml`.

Or adjust the host paths in `compose.yaml` and run `docker compose up -d`
(use `docker compose pull` to update, or `docker compose up -d --build` to
build from a local checkout with `docker build -t media-inbox:local .`).

Inside the container the default output directory is `/downloads`; the config
file is `/config/config.json` (created with defaults if missing). The container
runs as uid `99`, gid `100` (Unraid's `nobody:users`) so scanned files are
readable by Stash. If `/config` is not writable by `99:100`, either
`chown 99:100` it or pre-create `config.json` there. Keep port `8787` inside
the container (the image exposes it and its healthcheck uses it) and map the
host port as needed.

Open `http://<host>:8787/` in the browser. Install the Chrome extension from
the [Chrome Web Store](https://chromewebstore.google.com/detail/media-inbox/obieaaagnpapccafhnjbifdlenpgcdpk), load the Firefox/unpacked build (see
[Browser extension](docs/browser-extension.md)), or drag the bookmarklets you
want to the bookmarks bar. The service resolves URLs
through its bundled site modules and falls back to generic extraction for
everything else. Without an explicit preset (the default **Ask in picker** in
the web form, extension and PWA share), every URL opens the picker first so
preset, subfolder and destination can be chosen; overview pages show a
selectable, paginated picker before downloading.

### Run without a container

```bash
python3 -m media_inbox
```

Requires `yt-dlp`, `ffmpeg` and Pillow on the host. Opens on
<http://127.0.0.1:8787/> and writes to `~/Downloads/media-inbox` by default.
Useful flags: `--config PATH`, `--host ADDRESS`, `--port PORT`, `--version`.

## Documentation

- [Configuration](docs/configuration.md) – `config.json`, `presets.json`,
  Settings UI, queue/history and Stash metadata
- [Authentication (OIDC)](docs/authentication.md) – Authentik setup, sliding
  sessions, API token and Traefik
- [Browser extension & bookmarklets](docs/browser-extension.md)
- [PWA / Android](docs/pwa.md) – installable app, share target and HTTP Shortcuts
- [Development](docs/development.md) – site modules, project internals, tests,
  versioning and API overview
- [AGENTS.md](AGENTS.md) – guide for AI coding agents (architecture, invariants,
  workflows and verification)

## Project layout

```
media_inbox/             Python package (python3 -m media_inbox)
  config.py             defaults, config/presets loading, migration, auth validation
  settings.py           settings snapshot, validation and persistence
  auth.py               optional OIDC login, signed sessions and API tokens
  storage.py            base folders, output paths, folder browser
  naming.py             DOS-safe file and folder name cleaning
  inbox.py              queue, history and job orchestration
  web.py                HTTP server, pages and API routes
  sites/                site modules and registry (URL matching, picker listing,
                        /api/sites metadata)
  downloaders/          download/conversion runners and shared helpers
                        (process handling, cleanup, Kodi NFO sidecars)
  static/
    index.html, app.css, app.js, sw.js, manifest.webmanifest, icons
browser_extension/      web extension (chrome/ and firefox/, load unpacked)
yt_dlp_plugins/         bundled CleanNames yt-dlp postprocessor
tests/                  unittest suite
scripts/                helper scripts (extension updater)
docs/                   detailed documentation
.github/workflows/      CI, container image and extension workflows
AGENTS.md               AI/agent working guide
```
