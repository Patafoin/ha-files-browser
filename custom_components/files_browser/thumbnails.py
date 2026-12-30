"""Image thumbnails, made with Pillow (shipped with Home Assistant) and kept in memory.

Decoding a file from a shared folder is the riskiest thing this integration does, so:
- the file is opened by `paths.open_media` (confinement, type allowlist, signature check);
- Pillow is told which single decoder to use (`formats=`), from the extension: it never
  guesses, so no EPS (Ghostscript), PSD, or any other exotic format is ever parsed;
- the pixel count is checked before decoding (decompression bombs), the file size too;
- the browser only ever receives an image re-encoded by Pillow, never the original bytes;
- at most `THUMB_WORKERS` thumbnails are made at the same time.

Videos have no server-side thumbnail: the browser shows their first frame itself.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import io
import os

from PIL import Image, ImageOps, features

from homeassistant.core import HomeAssistant

from . import paths
from .const import (
    DOMAIN,
    IMAGE_TYPES,
    MAX_IMAGE_BYTES,
    MAX_THUMB_SOURCE_PIXELS,
    PILLOW_FORMATS,
    THUMB_CACHE_BYTES,
    THUMB_SIZE,
    THUMB_WORKERS,
)

_DATA = f"{DOMAIN}_thumbnails"


class ThumbnailFailed(Exception):
    """The image cannot be thumbnailed (unsupported, damaged, too large)."""


class _Cache:
    def __init__(self) -> None:
        self.items: OrderedDict[tuple, tuple[bytes, str]] = OrderedDict()
        self.size = 0
        self.lock = asyncio.Semaphore(THUMB_WORKERS)

    def get(self, key: tuple) -> tuple[bytes, str] | None:
        if (item := self.items.get(key)) is not None:
            self.items.move_to_end(key)
        return item

    def put(self, key: tuple, item: tuple[bytes, str]) -> None:
        if key in self.items:
            return
        self.items[key] = item
        self.size += len(item[0])
        while self.size > THUMB_CACHE_BYTES and self.items:
            _, (data, _type) = self.items.popitem(last=False)
            self.size -= len(data)


def _cache(hass: HomeAssistant) -> _Cache:
    if (cache := hass.data.get(_DATA)) is None:
        cache = hass.data[_DATA] = _Cache()
    return cache


def _output_format() -> tuple[str, str]:
    return ("WEBP", "image/webp") if features.check("webp") else ("JPEG", "image/jpeg")


def _stat_key(root: str, rel: str) -> tuple:
    """Cache key for a file: real path, size and date (an edited photo gets a new thumbnail)."""
    real = paths.resolve(root, rel)
    try:
        info = os.stat(real)
    except OSError as err:
        raise paths.FileMissing from err
    return (real, info.st_size, info.st_mtime_ns)


def make_thumbnail(root: str, rel: str) -> tuple[tuple, bytes, str]:
    """(cache key, thumbnail bytes, Content-Type). Blocking: run in an executor."""
    opened = paths.open_media(root, rel, IMAGE_TYPES, MAX_IMAGE_BYTES)
    key = (opened.real, opened.size, opened.mtime_ns)
    out_format, content_type = _output_format()
    buffer = io.BytesIO()
    with os.fdopen(opened.fd, "rb", closefd=True) as handle:
        try:
            with Image.open(handle, formats=[PILLOW_FORMATS[opened.ext]]) as image:
                width, height = image.size
                if width * height > MAX_THUMB_SOURCE_PIXELS:
                    raise ThumbnailFailed
                if image.format == "JPEG":
                    image.draft("RGB", (THUMB_SIZE * 2, THUMB_SIZE * 2))
                image.load()
                small = ImageOps.exif_transpose(image) or image
                small.thumbnail((THUMB_SIZE, THUMB_SIZE))
                if small.mode not in ("RGB", "RGBA"):
                    has_alpha = "A" in small.mode or "transparency" in small.info
                    small = small.convert("RGBA" if has_alpha else "RGB")
                if out_format == "JPEG" and small.mode == "RGBA":
                    small = small.convert("RGB")
                small.save(buffer, format=out_format, quality=75)
        except ThumbnailFailed:
            raise
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as err:
            # Damaged file, unsupported variant (e.g. AVIF without codec), bomb...
            raise ThumbnailFailed from err
    return key, buffer.getvalue(), content_type


async def async_get_thumbnail(hass: HomeAssistant, root: str, rel: str) -> tuple[bytes, str]:
    """Thumbnail of an image of the folder, from the cache or made now."""
    cache = _cache(hass)
    key = await hass.async_add_executor_job(_stat_key, root, rel)
    if (item := cache.get(key)) is not None:
        return item
    async with cache.lock:
        if (item := cache.get(key)) is not None:  # made while we were waiting
            return item
        real_key, data, content_type = await hass.async_add_executor_job(make_thumbnail, root, rel)
    cache.put(real_key, (data, content_type))
    return data, content_type
