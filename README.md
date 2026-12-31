# Media Inbox

A self-hosted inbox for video, audio and image downloads, for one person or a household.
Share a link, choose what you want, and the server downloads it.

## What it does

- **Downloads** of video, audio and images. Almost every site works through
  [yt-dlp](https://github.com/yt-dlp/yt-dlp); sites with special needs are added as
  [packages](docs/site-packages.md).
- **Two questions**: what to load, and where it should go. The app suggests what you took last for
  the same site, and remembers "always".
- **[Folders](docs/presets.md#folders)**, nested as in a file manager, shared or just for you. You can
  create one while loading, and changing the folder later moves the files.
- **[Presets](docs/presets.md)** for quality, format and bitrate, shared or just for you.
- **File names you can keep**: only a title, or for chosen folders also performers and resolution.
- **An inbox** for links you want to decide on later. Paste a whole list of links at once.
- **A queue that survives restarts**, including downloads that were running.
- **yt-dlp updates without a new image**: automatic or on request, tested before use, and
  reversible.
- **For phone and desktop**, in English and German. On Android it can be installed and appears in
  the share menu.
- **From the browser**: a small extension sends the current page or a link.
- **Users and devices**: sign-in is optional, also with an external provider such as Authentik.
  Phones are connected with a one-time code and stay signed in until you remove them.

## Start

```sh
docker compose up -d
```

[`compose.yaml`](compose.yaml) uses the folders `config` and `downloads` next to it. The
container runs as user 99 and group 100; both folders must be writable for them, or set `user:`.
Open `http://<server>:8787`. The API is described at `/api/docs`.

To keep unfinished downloads away from the target, for example on an SSD, mount a folder at
`/work`. Finished files are then copied to the target in one step.

Sign-in is off at first: everyone who can reach the server can use it. Do not expose it to the
internet that way.

## Configuration

Almost everything is a setting inside the app. Only what is needed at startup, or must not be
changed remotely, is in `config/config.toml`. All entries are optional:

| Setting | Meaning |
| --- | --- |
| `public_url` | Address behind a reverse proxy, for example `https://inbox.example.com` |
| `allowed_hosts` | More host names. IP addresses and local names always work |
| `allow_private_urls` | Allow downloads from the local network. Default: `false` |
| `package_sources` | [Site packages](docs/site-packages.md) to install |
| `work_dir` | Where unfinished downloads are kept. Default: hidden inside the download folder |
| `host`, `port`, `download_dir` | Listening address, port and target folder |

`host`, `port`, `download_dir`, `work_dir` and `public_url` can also be set as environment
variables, for example `MEDIA_INBOX_PUBLIC_URL`.

How to turn on sign-in, use Authentik, and what to do if you are locked out:
[Signing in](docs/authentication.md).

[Development](docs/development.md) · [License](LICENSE)
