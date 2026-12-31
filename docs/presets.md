# Presets and folders

Loading takes two steps. A preset answers *what do you want to load*, a folder answers *where should
it go*. Neither decides anything about the other.

## What is suggested

Nothing has to be set up for this; the app remembers what you did.

- **Step 1** shows every preset as a button, for each type the link offers. The big one is the preset
  you used last for this site, else the one you used last for this type, else the first.
- **Step 2** preselects a folder and says why: *fits this link* if exactly one folder has a tag of
  the link, else the folder *last used for* this site and type, else the one *last used* for this
  type, else the shared main folder of the type. From 12 folders on, a search finds names and paths.
- **Always do this for …** remembers both answers, and links of this site start at once. The list
  *No more questions* under *My presets* undoes that. If the preset or the folder is deleted, or the
  link was loaded before, the app asks again.

A site is the host of the link. All of this is kept for each user.

## Presets

A preset is a choice of format and quality. Its name follows the choice, for example `720p (MKV)` or
`MP3 (192 kbit)`, until you write your own. If a link offers less than the preset asks for, you get
the best it has.

### Audio: bitrate

- **Variable** is the default: as much as the sound needs at each moment. A source that already has
  the wanted format is taken over unchanged. Opus aims at about 160 kbit/s for stereo.
- **320, 256, 192 or 128 kbit/s, fixed:** the audio is always converted. Some car radios need this
  for MP3 to show the right length. It never sounds better than the source.

The bitrate exists for MP3, M4A, Opus and OGG (Vorbis). MP3 and Opus keep it exactly; M4A and OGG
only stay close to it. A single channel gets at most 256 kbit/s with Opus and 240 with OGG, because
the encoders allow no more. FLAC and *As delivered* have no bitrate to choose, and the server refuses
one.

## Folders

Folders are nested as in a file manager, up to four levels deep. A main folder decides type, owner,
`.nfo` files and detailed file names; everything inside takes these over and adds only a name, a path
and tags.

Three shared folders always exist: *Videos* (`videos`), *Music* (`music`) and *Pictures*
(`pictures`). They can be renamed and get another path, but they cannot be deleted.

- **On disk**, a new folder is called after its name, by the same rules as file names: `Live concerts`
  becomes `Live_concerts`. A new main folder lies in the folder of its type, for example
  `videos/Films`. Both can be changed, and every folder stays inside the download folder.
- **Changing the path** moves no files. New downloads go to the new path.
- **Deleting a folder** removes it from the app, together with those inside, and never from the disk.
- **Changing the folder of a finished download** in the history moves its files.

From 12 folders on, the pages in the settings show only the main folders at first, with the number of
folders inside. A click opens one.

### My folders and shared folders

Shared folders and presets are offered to all users, and administrators change them. Your own are
offered only to you. This does not protect the files: whoever can open the download folder can open
them. Everybody can copy a shared main folder; administrators can also move one between the two.

### File names

A video is called after its title: `A_Day_Out.mp4`. With *Performers and resolution in file names* it
becomes `Ann_Example_and_Ben_Example_-_A_Day_Out_[1080p].mp4`:

- Performers are used only if a [package](site-packages.md) or yt-dlp names them. A name the title
  begins with is not repeated.
- The resolution is the height of the finished file. If it cannot be read, it is left out.
- Audio and images always use the title alone.

All names are reduced to the letters A to Z, digits, dots, hyphens and underscores, which also
replace spaces. Accents are dropped (`ò` becomes `o`), and umlauts are spelled out (`ä` becomes `ae`,
`ß` becomes `ss`). Long titles of videos are cut between two words, and a name that is taken gets a
number such as `_(2)`. Existing files are never changed.

With *Write .nfo files*, a file for media managers lies beside each video and in each folder of
images. It has the name of its video and contains the original title, without performers and
resolution.
