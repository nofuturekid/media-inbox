# Presets and folders

A preset defines how something is downloaded. The type, the site and the category decide where it
goes; a preset can add a subfolder.

A preset can have a button of its own beside *Video* and *Audio* when a link is asked about. Mark it
in the preset. The default presets need no such button, because the large ones already use them.

Every other preset is behind *More …*. Once one is chosen there, a single button is left that
downloads with it. *Always do this* is not available then, because a site only remembers the type.

## Audio: bitrate

- **Best quality** is the default. The bitrate varies, and a source that already has the wanted
  format is taken over unchanged.
- **320, 256, 192 or 128 kbit/s, fixed:** the audio is always converted. Some car radios need this
  to show the right length. It never sounds better than the source.

The bitrate exists for MP3, M4A and Opus. MP3 files get the same bitrate in every frame; the M4A
encoder only keeps close to it. FLAC and *best* have no bitrate to choose, and the server refuses
one.

## Folders

```text
<own folder of the user>/<folder of the site or type>/<category>/<subfolder>
```

The subfolder comes from the preset, for example `Car`: audio then goes to `music/Car`, or with
the category *Rock* to `music/Rock/Car`. A folder entered for a single download replaces the
subfolder of the preset. Every folder stays inside the download folder.
