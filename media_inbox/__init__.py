"""Media Inbox: a self-hosted inbox for video, audio and image downloads."""

import os

# Release builds pass the version in; there is no version number to edit by hand.
__version__ = os.environ.get("MEDIA_INBOX_VERSION") or "0.0.0.dev0"
