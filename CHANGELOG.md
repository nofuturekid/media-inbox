# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.3.2] - 2026-12-31

### Fixed

- Links of sites that offer only one type no longer start at once if there are categories to choose
  from. The app and the browser extension now ask, as they do for other sites.

## [2.3.1] - 2026-12-30

### Changed

- Once a preset is chosen, a single button such as "Download audio" replaces "Video", "Audio" and the
  buttons of other presets, in the app and in the browser extension. Preset and subfolder are now
  above the buttons in the app, too.
- When the browser extension is connected and has no page to send, it offers a large button that
  opens Media Inbox. "Disconnect" is a small link at the bottom.

## [2.3.0] - 2026-12-30

### Added

- The menu of an item in the inbox opens its link in a new tab.
- Several links in the inbox can be decided on together: select them and press "Download" to choose
  type, category, preset and subfolder once for all of them.
- "More …" in the browser extension offers preset and subfolder right there instead of opening a tab.

### Changed

- File names contain the letters A to Z only: `ò` becomes `o`, `ä` becomes `ae` and `ß` becomes `ss`.
  Underscores replace spaces, as in `Ann_Example_-_A_Day_Out.mp3`.
  Titles in the app, tags inside the files and existing files stay as they are.

### Fixed

- YouTube links with a mix (`&list=RD…&start_radio=1`) load their video instead of trying to read the
  endless mix. Playlists still offer their entries.
- "Download" for several selected links in the inbox no longer silently skips those that offer more
  than one type.
- The tab in which the browser extension offers the items of a list always closes itself after the
  choice, and the page you came from is in front again.
- "Change" and the way to the downloads after sharing a link no longer end with a closed window.

## [2.2.0] - 2026-12-28

### Added

- A preset can have a button of its own beside "Video" and "Audio".
- The new browser extension opens at its icon. It connects with one click on your server and gets a
  key of its own that can only add links.

### Changed

- "Media Inbox" at the top of the sidebar leads to the inbox, and your name at its bottom
  to your profile.
- Dialogs put the cursor into their text field, so you can type at once.
- Phones have their own symbol under "My devices", and new devices suggest their model as the name.
- The choices for deleting say more clearly what happens to the file and the link.

### Fixed

- Changes right after opening the app are no longer missed.
- "Add links only" is no longer offered for phones and browsers, where it broke the app.
- If a site blocks the server as a bot, the message says so instead of naming options of yt-dlp.
- Deleting many entries shows how far it is. "Cancel" stops it; before, it went on unnoticed.
- Dialogs fill the whole width on phones, and their radio buttons all have the same size.

## [2.1.2] - 2026-12-28

### Changed

- Single tracks on SoundCloud and shows on Mixcloud start at once, because there is nothing to ask.
- Title and picture of links to Dailymotion appear almost at once.
- A title that a phone or the browser extension sends along is shown at once for every site,
  also if it is part of the shared text.

## [2.1.1] - 2026-12-28

### Changed

- Title and picture of links to YouTube, YouTube Music and Vimeo appear almost at once instead of
  after several seconds. Site packages can do the same with `oembed`.

### Fixed

- Closing the question after sharing or pasting a link discards the link. Before, it always ended up
  in the inbox. "Decide later" still puts it there, and the page for shared links has "Cancel".

## [2.1.0] - 2026-12-28

### Added

- Long playlists can be filtered by words; a minus in front of a word hides entries. "Select all" then
  changes only what is shown.
- Conversions have their own limit, "Simultaneous conversions". Downloads go on while finished ones
  are converted.
- A conversion shows how far it is.
- Links to single videos on YouTube, YouTube Music, Vimeo, Dailymotion and Twitch can be chosen at
  once. The title follows a moment later, and nobody has to wait for it. Site packages can do the
  same with `single`.

### Changed

- A conversion that was interrupted by a restart continues without loading the file again.
- A download that is not loading yet shows "Preparing" instead of 0%.
- Nothing is selected at first in playlists with 50 entries or more.
- "Select all" leaves out entries that were downloaded before. They can still be selected one by one.

## [2.0.2] - 2026-12-27

### Changed

- File names contain Latin letters, digits and a few characters such as hyphens only. Players such as
  car radios cannot show other scripts. Existing files keep their names.
- A click on "2 failed" of a playlist shows exactly these downloads, and "Retry all" repeats them.
- A playlist has a box above the list that selects everything or nothing. The button "None" did not
  say what it does.
- A long playlist scrolls by itself, so the buttons for video and audio stay visible.
- The bar of a conversion is calmer.

### Fixed

- The columns of the downloads no longer move while the status changes.

## [2.0.1] - 2026-12-27

### Changed

- Links to YouTube are read faster.

### Fixed

- A link counts as new again after its download was deleted together with the files.
- A download could seem stuck at some percentage until it was done. The last progress is always
  shown now, and while the file is converted, for example to MP3, it says so.
- An error in the log when a download was deleted right after it had finished.

## [2.0.0] - 2026-12-27

Version 2 is a complete rewrite and starts from zero. Coming from version 1, start it with an
empty config folder. Files that were downloaded already are not touched.

### Added

- Accounts for a household, with a password or without any sign-in. Everybody sees all downloads
  or only their own.
- An external provider with OpenID Connect, such as Authentik, can be linked to an account. The
  password keeps working when the provider is down, and groups of the provider can decide who is
  an administrator.
- Phones are connected with a one-time code. On Android the app appears in the share menu.
- An inbox for links to decide on later, and categories to sort downloads.
- Site packages add sites with special needs from a Git repository.
- Presets with a fixed audio bitrate, which older car radios need, and with a subfolder.
- yt-dlp updates itself without a new image and can be rolled back.
- Something urgent can overtake the rest of the queue.

### Changed

- The web page is new, in English and German, for phone and desktop.
- Downloads that were running continue after a restart.
- The browser extension opens the page of the server in a small window. After its update it needs
  the address of the server again.

### Removed

- Settings, history, presets and API tokens of version 1 are not read.
- Bookmarklets; the share menu and the browser extension replace them.

[Unreleased]: https://github.com/nofuturekid/media-inbox/compare/v2.3.1...HEAD
[2.3.1]: https://github.com/nofuturekid/media-inbox/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/nofuturekid/media-inbox/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/nofuturekid/media-inbox/compare/v2.1.2...v2.2.0
[2.1.2]: https://github.com/nofuturekid/media-inbox/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/nofuturekid/media-inbox/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/nofuturekid/media-inbox/compare/v2.0.2...v2.1.0
[2.0.2]: https://github.com/nofuturekid/media-inbox/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/nofuturekid/media-inbox/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/nofuturekid/media-inbox/releases/tag/v2.0.0
