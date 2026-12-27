# Development

```sh
uv run python -m media_inbox --config-dir ./config
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
```

The end-to-end tests need `ffmpeg`. They run the real server and yt-dlp against a local web
server and include killing the server during a download.

## Structure

| File | Task |
| --- | --- |
| `app.py` | HTTP API and access rules |
| `jobs.py` | Queue, restarts, moving finished files |
| `loaders/` | Fetch files into a work folder |
| `sites.py`, `packages.py` | Site format, installing packages |
| `ytdlp.py` | Running and updating yt-dlp |
| `users.py` | Users, devices, pairing |
| `db.py` | Database and its schema |

A download is fetched into `<downloads>/.media-inbox/<id>`. When it is complete, the planned
moves are stored before the first file is moved, so a crash at any point can be completed.

## Builds and releases

There is one workflow, `build.yml`.

- **Every push** to `main` or `v2` is tested and published as image tag `next`.
- **Documentation and extension changes** do not start it.
- **A release** is a button: *Actions → Build → Run workflow* on `main`, then choose patch, minor
  or major. Version number, image tags and release notes are created automatically.
