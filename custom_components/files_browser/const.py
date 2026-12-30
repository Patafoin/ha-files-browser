"""Constants for Files Browser."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "files_browser"

# Entry data / options.
CONF_ROOT: Final = "root"  # data: folder as typed by the user
CONF_URL_PATH: Final = "url_path"  # data: sidebar URL, fixed at creation
CONF_TITLE: Final = "title"  # options
CONF_ICON: Final = "icon"  # options
CONF_ADMIN_ONLY: Final = "admin_only"  # options
CONF_ALLOW_DOWNLOAD: Final = "allow_download"  # options

DEFAULT_ICON: Final = "mdi:folder-multiple-image"
URL_PATH_PREFIX: Final = "files-browser-"

# Frontend.
PANEL_ELEMENT: Final = "files-browser-panel"
PANEL_JS_URL: Final = "/files_browser_static/files-browser-panel.js"

# HTTP views serving the images and videos of a folder. An <img> or a <video> cannot send the
# bearer token, so the URL carries an opaque access token (`?token=`) handed out over the
# authenticated WebSocket, like Home Assistant's camera proxy. The views do not use Home
# Assistant's authentication at all: every refusal, expired token included, is a 404, never a
# 401 (Home Assistant counts each 401 as a failed login and bans the IP address).
MEDIA_URL_PREFIX: Final = "/api/files_browser/media"
THUMB_URL_PREFIX: Final = "/api/files_browser/thumb"
TOKEN_LIFETIME_S: Final = 4 * 3600
# A token is handed out again while it has at least this much time left: URLs stay the same
# during a session, so the browser cache keeps working.
TOKEN_REUSE_MIN_S: Final = 2 * 3600
MAX_TOKENS: Final = 1000

# Downloads (any file of the folder, when the option allows it). The panel asks for a ticket
# over the authenticated WebSocket, for one file; the URL carries nothing but the ticket.
# A ticket is tied to the login session, the folder and the file, lives one minute and can be
# used a few times only (some apps, such as the Android companion app, request the file a
# second time through their download manager). Nothing reusable is ever handed out.
DOWNLOAD_URL_PREFIX: Final = "/api/files_browser/download"
DOWNLOAD_TICKET_LIFETIME_S: Final = 60
DOWNLOAD_TICKET_USES: Final = 3
MAX_DOWNLOAD_TICKETS: Final = 200

# What can be opened: a fixed list of image and video types. The served Content-Type comes
# from this list, never from the file's content; the first bytes must also match the type
# (`paths.signature_matches`). Everything else is listed by name only, and only ever read
# to be downloaded as an attachment (if the folder's options allow it).
# SVG is left out on purpose: it is an XML document that can carry scripts.
IMAGE_TYPES: Final = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
}
VIDEO_TYPES: Final = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".ogv": "video/ogg",
}
MEDIA_TYPES: Final = {**IMAGE_TYPES, **VIDEO_TYPES}

# Pillow decoder allowed for each image type: Pillow never guesses (no EPS, no PSD...).
PILLOW_FORMATS: Final = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".gif": "GIF",
    ".webp": "WEBP",
    ".avif": "AVIF",
    ".bmp": "BMP",
}

# Limits: a shared folder is not trusted to be small or well formed.
MAX_IMAGE_BYTES: Final = 100 * 1024 * 1024  # an image served whole, or thumbnailed
MAX_THUMB_SOURCE_PIXELS: Final = 80_000_000
THUMB_SIZE: Final = 320
THUMB_CACHE_BYTES: Final = 64 * 1024 * 1024
THUMB_WORKERS: Final = 2
MAX_DIR_ENTRIES: Final = 20_000
MAX_RELATIVE_PATH_LENGTH: Final = 4096
STREAM_CHUNK: Final = 256 * 1024
