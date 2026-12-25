"""Plain names for files, folders and tags: no emoji, no look-alike characters.

Car radios show such characters as boxes, if they accept the file at all.
Switched on in Media Inbox as postprocessor "CleanNames" with
"when": "pre_process", so it runs before the file name is made.
"""

from yt_dlp.postprocessor.common import PostProcessor

from media_inbox.naming import clean_name

FIELDS = (
    "title",
    "track",
    "artist",
    "artists",
    "creator",
    "creators",
    "uploader",
    "channel",
    "album",
    "album_artist",
    "album_artists",
    "playlist_title",
    "playlist",
)


class CleanNamesPP(PostProcessor):
    # pylint: disable=arguments-renamed
    """yt-dlp postprocessor that cleans emoji and odd characters."""

    def run(self, info):
        """Clean metadata fields before file names are generated."""
        for field in FIELDS:
            value = info.get(field)
            if isinstance(value, str):
                info[field] = clean_name(value) or value
            elif isinstance(value, list):
                info[field] = [clean_name(item) or item for item in value]
        if not clean_name(info.get("title") or ""):
            info["title"] = info["id"]
        # Clean static folder names in the output template as well.
        templates = self._downloader.params["outtmpl"]
        folder, slash, name = templates["default"].rpartition("/")
        if slash and "%(" not in folder:
            parts = [clean_name(part) or part for part in folder.split("/")]
            templates["default"] = "/".join(parts) + slash + name
        return [], info
