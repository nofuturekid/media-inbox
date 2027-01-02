# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.1.0] - 2027-01-02

### Changed

- The statistics cover all users, also if everyone sees only their own downloads: all users now see
  how much each person has downloaded. Sites are shown only to the user who loaded from them, folded
  until opened (#42).

### Fixed

- Long names in the statistics no longer run into their bars (#42).

## [3.0.0] - 2027-01-01

**Folders and presets have to be set up again after this update.** Version 3 replaces categories,
folders of sites, personal folders and presets by a simpler idea and starts with fresh ones. The app
no longer includes any sites, because it reads every link by the same general means.

- **Your files are not touched**, moved or renamed.
- **What stays:** users, sign-in, connected devices, installed packages, inbox, history, statistics
  and all other settings. Downloads that wait in the queue continue to their old folder.
- **What starts new:** folders, presets and "always". The first folders are `videos`, `music` and
  `pictures`. Other folders of version 2 stay on the disk, but new downloads go there only after you
  create a folder with this path.
- `.nfo` files and detailed file names are off at first, also for downloads that wait in the queue
  during the update. Turn them on in a main folder.
- Sites that were turned off ask again.
- An update cannot be undone inside the app. To be able to return to version 2, copy the folder
  `config` before.

### Added

- Folders, nested as in a file manager. A main folder decides type, `.nfo` files and detailed file
  names for everything inside. "My folders" are offered only to you, "Shared folders" to all users.
- Loading asks in two steps: what, then where. Step one shows every preset as a button, step two the
  folders with a suggestion and its reason, the full path, and a way to create a new folder. The
  suggestion is a folder with a matching tag, else the one used last for the site, else the one used
  last for the type. Target and button stay in sight, however many folders there are.
- With 12 or more folders, they can be searched while loading, and main folders are folded in the
  settings. On a phone, each folder there is one row.
- Several links can be pasted at once under "Paste a link" and decided on together. Text around the
  links is ignored. What is named as not being a link is an address of another kind, such as
  `ftp://…`, and a line of a single word that is no link, such as a mail address.
- OGG Vorbis as an audio format.
- Lists are read 100 entries at a time, so long and endless ones appear quickly. If a link names one
  item and a list, "Only this item" loads just that one.
- The browser extension asks in the same two steps.

### Changed

- Presets contain only format and quality. Each choice is explained, and the name follows the choice
  until you write your own.
- The preset you used last becomes the big button, for each site and type. This replaces default
  presets, "Show as a button of its own" and "More …".
- "Best quality" for audio is now called "Variable", because that is what it means. Opus gets a target
  of about 160 kbit/s for stereo; before, files could end up very small.
- Every link offers sound as well as video, also from sites for which the app offered only video.
- Packages only read pages. Their fields `folder`, `nfo` and `detailed_names` are ignored, and older
  packages keep working. They have a page of their own in the settings.
- Title and picture come from the page itself, for every site instead of a few.
- Browser extension 3.0 with a server of version 2 can only open its page to choose, or keep the link
  in the inbox. The extension of version 2 keeps working with this server.

### Removed

- The included sites and the page "Sites", categories, the personal folder, and the subfolder of
  presets and downloads.

### Fixed

- Videos that do not fit into MP4 as they are, such as old Theora or VP8 files, are converted. Before,
  such a download failed at the very end. Only what does not fit is converted, the rest stays as it is.
- Audio can be loaded as FLAC. Every such download failed with the message `'bitrate'`.
- The note on what stays in the inbox when several links are decided on together also counts links
  that do not have the chosen type.
- Moving several downloads checks all of them first. Before, some files could already have moved when
  a later one was refused.
- The same item under an address with and without `www.` is recognized as loaded before.
- Audio with one channel can be converted to Opus with 320 kbit/s, and audio with surround layouts
  such as 5.1(side) can be converted to Opus.
- Clearing the filter of the history no longer breaks the page while a list is open.
- The last shared preset of a type can no longer be deleted, which left nothing to choose.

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

[Unreleased]: https://github.com/nofuturekid/media-inbox/compare/v3.1.0...HEAD
[3.1.0]: https://github.com/nofuturekid/media-inbox/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/nofuturekid/media-inbox/compare/v2.3.2...v3.0.0
[2.3.2]: https://github.com/nofuturekid/media-inbox/compare/v2.3.1...v2.3.2
[2.3.1]: https://github.com/nofuturekid/media-inbox/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/nofuturekid/media-inbox/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/nofuturekid/media-inbox/compare/v2.1.2...v2.2.0
[2.1.2]: https://github.com/nofuturekid/media-inbox/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/nofuturekid/media-inbox/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/nofuturekid/media-inbox/compare/v2.0.2...v2.1.0
[2.0.2]: https://github.com/nofuturekid/media-inbox/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/nofuturekid/media-inbox/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/nofuturekid/media-inbox/releases/tag/v2.0.0
