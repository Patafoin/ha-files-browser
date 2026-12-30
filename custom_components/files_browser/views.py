"""HTTP views serving the images and videos of a folder, and image thumbnails.

The only way file content leaves the server. Reached through URLs carrying a media token
(`tokens.py`), because an <img> or a <video> cannot send the bearer token. The views:
- check the token, then the user behind it, on every request;
- open the file through `paths.open_media` (confinement, image/video allowlist, signature);
- answer with headers that keep the file inert even if opened on its own: Content-Type from
  the allowlist, `nosniff`, and a sandboxing Content-Security-Policy;
- support byte ranges, so that a video can be sought without downloading it whole;
- answer every refusal with a 404. `requires_auth` is off on purpose: Home Assistant's own
  check would answer 401, which counts towards an IP ban (see `const.py`).
"""

from __future__ import annotations

import logging
import os
import re
from urllib.parse import quote

from aiohttp import hdrs, web

from homeassistant.components.http import HomeAssistantView
from homeassistant.helpers.http import KEY_HASS

from . import paths, thumbnails, tokens
from .const import (
    DOWNLOAD_URL_PREFIX,
    IMAGE_TYPES,
    MAX_IMAGE_BYTES,
    MEDIA_TYPES,
    MEDIA_URL_PREFIX,
    STREAM_CHUNK,
    THUMB_URL_PREFIX,
    TOKEN_LIFETIME_S,
)

_LOGGER = logging.getLogger(__name__)

_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; sandbox"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": f"private, max-age={TOKEN_LIFETIME_S}",
}
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
# A download is never shown by the browser: unknown type, attachment, nothing cached.
_DOWNLOAD_HEADERS = {
    "Content-Type": "application/octet-stream",
    "X-Content-Type-Options": "nosniff",
    "X-Download-Options": "noopen",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
_UNSAFE_FILENAME = re.compile(r"[^A-Za-z0-9._()\- ]")


def log_refused(user: object, rel: str) -> None:
    _LOGGER.warning(
        "Refused path %r requested by user %s",
        rel[:200],
        getattr(user, "name", None) or getattr(user, "id", "?"),
    )


def content_disposition(name: str) -> str:
    """`attachment` with the file name: plain ASCII fallback + UTF-8 form (RFC 6266)."""
    fallback = _UNSAFE_FILENAME.sub("_", name).strip(" .") or "download"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) byte for a single "bytes=" range, None for the whole file.

    Raises HTTPRequestRangeNotSatisfiable for a range outside the file. Several ranges in
    one request are answered with the whole file, which the standard allows.
    """
    if not header:
        return None
    match = _RANGE.match(header.strip())
    if match is None:
        return None
    first, last = match.groups()
    if first == "" and last == "":
        return None
    if first == "":  # the last N bytes
        length = int(last)
        if length == 0 or size == 0:
            raise _unsatisfiable(size)
        return max(size - length, 0), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start >= size or end < start:
        raise _unsatisfiable(size)
    return start, end


def _unsatisfiable(size: int) -> web.HTTPRequestRangeNotSatisfiable:
    return web.HTTPRequestRangeNotSatisfiable(headers={hdrs.CONTENT_RANGE: f"bytes */{size}"})


class _FolderView(HomeAssistantView):
    requires_auth = False  # the media token is checked instead; refusals are 404s

    def _folder(self, request: web.Request, entry_id: str):
        hass = request.app[KEY_HASS]
        user = tokens.async_check(hass, entry_id, request.query.get("token"))
        if user is None:
            raise web.HTTPNotFound
        return hass, user, hass.config_entries.async_get_entry(entry_id).runtime_data


class MediaView(_FolderView):
    """An image or a video of a folder, as is, with byte ranges."""

    url = MEDIA_URL_PREFIX + "/{entry_id}/{path:.+}"
    name = "api:files_browser:media"

    async def get(self, request: web.Request, entry_id: str, path: str) -> web.StreamResponse:
        hass, user, data = self._folder(request, entry_id)
        try:
            opened = await hass.async_add_executor_job(
                paths.open_media, data.root, path, MEDIA_TYPES, None
            )
        except paths.PathRefused:
            log_refused(user, path)
            raise web.HTTPNotFound from None
        except (paths.FileMissing, paths.FileTooLarge):
            raise web.HTTPNotFound from None

        try:
            if opened.ext in IMAGE_TYPES and opened.size > MAX_IMAGE_BYTES:
                raise web.HTTPNotFound
            span = parse_range(request.headers.get(hdrs.RANGE), opened.size)
            first, last = span if span is not None else (0, opened.size - 1)
            length = last - first + 1 if opened.size else 0
            response = web.StreamResponse(status=206 if span is not None else 200)
            response.headers.update(_HEADERS)
            response.headers[hdrs.CONTENT_TYPE] = MEDIA_TYPES[opened.ext]
            response.headers[hdrs.ACCEPT_RANGES] = "bytes"
            response.content_length = length
            if span is not None:
                response.headers[hdrs.CONTENT_RANGE] = f"bytes {first}-{last}/{opened.size}"
            await response.prepare(request)
            offset, remaining = first, length
            while remaining > 0:
                chunk = await hass.async_add_executor_job(
                    paths.read_at, opened.fd, offset, min(STREAM_CHUNK, remaining)
                )
                if not chunk:  # the file was truncated meanwhile
                    break
                await response.write(chunk)
                offset += len(chunk)
                remaining -= len(chunk)
            await response.write_eof()
            return response
        finally:
            os.close(opened.fd)


class ThumbnailView(_FolderView):
    """A small copy of an image of a folder, re-encoded by Pillow."""

    url = THUMB_URL_PREFIX + "/{entry_id}/{path:.+}"
    name = "api:files_browser:thumb"

    async def get(self, request: web.Request, entry_id: str, path: str) -> web.Response:
        hass, user, data = self._folder(request, entry_id)
        try:
            content, content_type = await thumbnails.async_get_thumbnail(hass, data.root, path)
        except paths.PathRefused:
            log_refused(user, path)
            raise web.HTTPNotFound from None
        except (paths.FileMissing, paths.FileTooLarge, thumbnails.ThumbnailFailed):
            raise web.HTTPNotFound from None
        return web.Response(body=content, content_type=content_type, headers=_HEADERS)


class DownloadView(HomeAssistantView):
    """One file of a folder, any type, as an attachment, against a download ticket.

    The URL holds nothing but the ticket (see `tokens.async_issue_download`): no path, no
    reusable token. The ticket is checked and counted, then the user and the folder's options
    again, then the file is opened through `paths.open_download`. Every refusal is a 404.
    """

    url = DOWNLOAD_URL_PREFIX + "/{ticket}"
    name = "api:files_browser:download"
    requires_auth = False  # the ticket is checked instead; refusals are 404s

    async def get(self, request: web.Request, ticket: str) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        if (granted := tokens.async_use_download(hass, ticket)) is None:
            raise web.HTTPNotFound
        user, entry_id, path = granted
        data = hass.config_entries.async_get_entry(entry_id).runtime_data
        try:
            opened = await hass.async_add_executor_job(paths.open_download, data.root, path)
        except paths.PathRefused:
            log_refused(user, path)
            raise web.HTTPNotFound from None
        except (paths.FileMissing, paths.FileTooLarge):
            raise web.HTTPNotFound from None

        _LOGGER.info(
            "Download of %r by user %s",
            path[:200],
            getattr(user, "name", None) or getattr(user, "id", "?"),
        )
        try:
            response = web.StreamResponse(status=200)
            response.headers.update(_DOWNLOAD_HEADERS)
            response.headers[hdrs.CONTENT_DISPOSITION] = content_disposition(
                path.rsplit("/", 1)[-1]
            )
            response.content_length = opened.size
            await response.prepare(request)
            offset = 0
            while offset < opened.size:
                chunk = await hass.async_add_executor_job(
                    paths.read_at, opened.fd, offset, min(STREAM_CHUNK, opened.size - offset)
                )
                if not chunk:  # the file was truncated meanwhile
                    break
                await response.write(chunk)
                offset += len(chunk)
            await response.write_eof()
            return response
        finally:
            os.close(opened.fd)
