# Development

```sh
uv run python -m media_inbox --config-dir ./config
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
```

The end-to-end tests need `ffmpeg`. They run the real server and yt-dlp against a local web
server and include killing the server during a download.

## Web interface

The folder `web` contains the interface, written in Svelte and TypeScript. It is built into
`media_inbox/web`, from where the server delivers it.

```sh
cd web
npm install
npm run build
npm run check          # types and formatting
npm test               # clicks through the interface in a real browser
npm run dev            # with a running server, for working on the interface
```

`uv run python web/tests/server.py` starts a server with invented sites for trying things out.
Texts are in `src/lib/en.ts` and `de.ts`; the compiler reports missing translations.

## Structure

| File | Task |
| --- | --- |
| `app.py` | HTTP API and access rules |
| `jobs.py` | Queue, restarts, moving finished files |
| `loaders/` | Fetch files into a work folder |
| `library.py` | Folders, presets, and what is suggested for a link |
| `inbox.py` | Links that wait for a decision |
| `naming.py` | Names of video files |
| `nfo.py` | Optional `.nfo` files |
| `sites.py`, `packages.py` | Reading links, site format, installing packages |
| `ytdlp.py` | Running and updating yt-dlp |
| `users.py`, `usernames.py`, `oidc.py` | Users, devices, pairing, external sign-in |
| `db.py` | Database and its schema |

A download is fetched into `<downloads>/.media-inbox/<id>`. When it is complete, the planned
moves are stored before the first file is moved, so a crash at any point can be completed. It keeps
its path and the switches of its folder itself, so a change to a folder never affects the queue.

## Database

Installations are in use, so every change must work with their data: append a new step to
`MIGRATIONS` in `db.py`, never edit an existing one, and never require a fresh database.

## Container

The [Unraid template](https://github.com/nofuturekid/unraid-templates) and existing installations
rely on these points. Do not change them without changing the template:

- Port `8787`, folders `/config` and `/downloads`, optionally `/work`; user 99, group 100.
- The icon stays at `media_inbox/static/icon-512.png`, because the template links to it.

## Builds and releases

The app has one workflow, `build.yml`. `main` accepts only signed commits with a green `required` check, its first
job; the rules shared by all repositories are in [repo-standards](https://github.com/nofuturekid/repo-standards).

- **Every push** to `main` is tested and published as image tag `next`.
- **Documentation and extension changes** do not start it.
- **A release** is a button: *Actions → Build → Run workflow* on `main`, then choose patch, minor
  or major. Version number and image tags are created automatically. The release note is the section
  of that version in `CHANGELOG.md`; without it the release stops before anything is built. Rename
  *Unreleased* to the new version before a release, and add a new empty one.
- **A release also submits the browser extension** to the Chrome Web Store if it changed since the
  last release. It is published after the review by Google.

## Browser extension

The folder `extension` contains the extension for Chrome. It has no build step.

- `popup.js` asks what to download, below the icon. It uses the API of the server with a key of its
  own that may only add links. It asks in the same two steps as the app; lists and new folders are
  left to the share page of the server. With a server older than 3.0, everything is left to that page.
- `page.js` reads title and picture from the open page, only after a click.
- `background.js` adds the entry to the context menu.
- The server accepts requests from extensions, but never with the cookie of the browser, and only
  for adding links (`from_extension` in `app.py`).

- To try it: open `chrome://extensions`, turn on developer mode, *Load unpacked*, choose the folder.
- The workflow `extension.yml` tests and packs it when it changes. The first two parts of the version
  are in `manifest.json`, the last one is the number of the run. Only a release of the app sends it to
  the store, or the button *Actions → Extension → Run workflow* with a choice other than
  *package only*.
- Texts and pictures of the store entry are in `extension/store`.
