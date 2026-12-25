# Configuration

All files live next to the config file: by default
`~/.config/media-inbox/config.json`, or `/config/config.json` in the container.
Override the config path with `--config PATH` or the `MEDIA_INBOX_CONFIG`
environment variable. `presets.json`, `queue.json` and `history.json` are
stored in the same directory.

## Settings UI

The **Settings** modal uses a sidebar with three sections:

- **General** – paging (picker/queue/history rows per page), parallel downloads
  and behavior switches (CleanNames, playlist/video-list detection)
- **Storage** – named base folders and the default destination
- **Authentication** – optional OIDC login, sessions and API token, see
  [Authentication](authentication.md)

Changes are collected across all sections and saved together with **Save
settings**. Closing a modal with unsaved changes asks for confirmation before
discarding them.

Presets live in their own **Presets** modal with a preset sidebar, drag-and-drop
and arrow-key reordering, copy/delete (also multi-select with Ctrl/Cmd), and a
star button that sets the preferred preset for the selected preset kind. The
preferred preset is preselected in the picker (and for single items in the
picker's one-entry view); it does not cause automatic downloads without an
explicit preset.

## config.json

`config.json` holds general settings and is created on first start when missing:

```json
{
  "config_version": 1,
  "bases": {
    "default": {
      "label": "Downloads",
      "path": "/home/user/Downloads"
    }
  },
  "output_base": "default",
  "output_path": "media-inbox",
  "clean_names": true,
  "detect_lists": true,
  "port": 8787,
  "page_size": 10,
  "jobs_page_size": 10,
  "parallel_jobs": 5
}
```

- `bases`: named base folders (`id` -> `label` and absolute `path`). All
  destinations are configured relative to a base folder. The folder browser
  starts at a base and cannot navigate above it. Use multiple bases for
  separate disks/volumes (for example downloads, music and pictures); in the
  container each base path should be a mounted volume such as `/downloads` or
  `/music`.
- `output_base` / `output_path`: default destination for gallery jobs and for
  presets without their own base/path. `output_path` is relative to the selected
  base and may be empty for the base root.
- `clean_names`: apply the bundled CleanNames postprocessor to media file and
  folder names.
- `detect_lists`: probe other URLs for playlist or video-list pages and show
  them in the picker.
- `port`: local HTTP port (default `8787`). In the container keep `8787`; map
  the host port instead.
- `page_size` / `jobs_page_size`: default rows per page in the picker / in
  Queue and History (default `10`; selectable in the UI as 10, 25, 50, 100 or
  All). Larger source API pages are split into UI pages.
- `parallel_jobs`: number of queued jobs downloaded at the same time (default
  `5`, range `1`–`8`). Editable in Settings → General and applied immediately
  without a restart. Gallery jobs use parallel image connections internally.
- `auth`: optional authentication block, disabled by default. See
  [Authentication](authentication.md).

`config_version` is the schema version of `config.json` (currently `1`).
Configs written by a newer schema version are rejected instead of being
silently modified. Older configs with `output_dir`, `browse_root`, inline
`presets`/`default_preset` and preset `output_dir` are migrated automatically
when loaded: inline presets are moved to `presets.json` and removed from
`config.json`; schema 1 presets are upgraded to typed presets with a default
gallery preset.

## presets.json

`presets.json` sits next to `config.json` and stores typed presets (`video`,
`audio` or `gallery`):

```json
{
  "schema_version": 2,
  "default_presets": {
    "video": "video",
    "audio": "audio",
    "gallery": "gallery"
  },
  "presets": {
    "video": {
      "label": "Video (1080p)",
      "kind": "video",
      "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
      "merge_output_format": "mp4",
      "base": "",
      "path": "",
      "subfolder": "",
      "args": []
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
      "args": []
    },
    "gallery": {
      "label": "Gallery (WebP)",
      "kind": "gallery",
      "image_format": "webp",
      "base": "",
      "path": "",
      "subfolder": ""
    }
  }
}
```

- `default_presets`: preferred preset id per preset kind (`video`, `audio`,
  `gallery`), stored in `presets.json` and editable via the ★ button in the
  preset sidebar. These only preselect a preset inside the picker; without an
  explicitly supplied preset (main form default **Ask in picker**, PWA share,
  extension default) Media Inbox always opens the picker first instead of
  downloading automatically.
- `presets`: typed presets. Video/audio presets are yt-dlp presets with a
  `format`, optional `merge_output_format`, optional
  `audio_format`/`audio_quality`, optional `base`/relative `path`, `subfolder`
  and extra yt-dlp `args`. Gallery presets have `kind: "gallery"` and
  `image_format` (`webp`, `jpg`, `png`) plus destination fields; they are used
  for gallery sites. When `base` is empty, `path` is relative to the default
  base; when both are empty the global/default destination is used.
- `schema_version`: schema version of the presets file (currently `2`).
  Version 1 files are migrated automatically. Newer versions are rejected
  instead of being modified.

Playlists/channels are detected via yt-dlp and shown in the picker. The bundled
`CleanNames` yt-dlp postprocessor removes emoji/unusual characters from media
titles used for file names.

## Queue and history

Jobs in the **Queue** can be paused, resumed or canceled from the web UI,
individually or for all queued jobs at once. The queue is persisted in
`queue.json` next to the config file (`/config/queue.json` in the container)
and resumes after a restart (was-running jobs become queued again; paused jobs
stay paused).

Finished jobs are kept in `history.json` next to the config file
(`/config/history.json` in the container). The web UI shows queue and finished
jobs separately and supports retrying or deleting history entries as well as a
**Clear history** button.

## Metadata for Stash

- Galleries: each gallery is a folder with numbered images and a JSON metadata
  sidecar (`title`, `url`, source id, `count`).
- Videos: yt-dlp writes its standard `.info.json` next to the file (title,
  uploader, URL, description, tags, etc.). Kodi NFO sidecars are written as
  well.
- If the output volume is the Stash inbox folder, the existing `stash_inbox`
  user script will scan it; otherwise point Stash at the output directory.
