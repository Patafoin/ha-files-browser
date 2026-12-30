"""Fixtures for Files Browser tests."""

from __future__ import annotations

import io
import os
from pathlib import Path

from PIL import Image
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.files_browser.const import (
    CONF_ADMIN_ONLY,
    CONF_ALLOW_DOWNLOAD,
    CONF_ICON,
    CONF_ROOT,
    CONF_TITLE,
    CONF_URL_PATH,
    DOMAIN,
)
from homeassistant.core import HomeAssistant

# A few bytes that look like an MP4 to anyone reading the first 12 bytes.
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(range(256)) * 40


def image_bytes(fmt: str, size: tuple[int, int] = (800, 600), mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 128)).save(
        buffer, format=fmt
    )
    return buffer.getvalue()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Photos and videos, plus traps: scripts, disguised files, links to the outside."""
    root = tmp_path / "media"
    (root / "Vacances 2026" / "Plage").mkdir(parents=True)
    (root / ".cache").mkdir()
    (root / "photo.jpg").write_bytes(image_bytes("JPEG"))
    (root / "logo.png").write_bytes(image_bytes("PNG", (64, 64), "RGBA"))
    (root / "clip.mp4").write_bytes(FAKE_MP4)
    (root / "Vacances 2026" / "img10.jpg").write_bytes(image_bytes("JPEG", (100, 100)))
    (root / "Vacances 2026" / "img9.jpg").write_bytes(image_bytes("JPEG", (100, 100)))
    (root / "script.sh").write_text("#!/bin/sh\nrm -rf /\n")
    (root / "page.html").write_text("<script>alert(1)</script>")
    (root / "drawing.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>')
    # A web page renamed as a photo: listed as an image, refused when opened.
    (root / "fake.jpg").write_text("<html><script>alert(1)</script></html>")
    (root / ".hidden.jpg").write_bytes(image_bytes("JPEG", (10, 10)))
    (tmp_path / "secret.jpg").write_bytes(image_bytes("JPEG", (10, 10)))
    (tmp_path / "secrets.yaml").write_text("password: x\n")
    os.symlink(tmp_path / "secret.jpg", root / "outside.jpg")
    os.symlink(tmp_path, root / "outside-dir")
    os.symlink(root / "script.sh", root / "script.jpg")  # inside, named as an image
    os.symlink(root / "Vacances 2026", root / "alias")  # inside: followed
    # Hidden things inside the folder, and ordinary-looking links towards them.
    (root / ".env").write_text("SECRET=1\n")
    os.symlink(root / ".env", root / "notes.txt")
    os.symlink(root / ".cache", root / "cache-link")
    (root / "Documents").mkdir()
    (root / "Documents" / "facture été.pdf").write_bytes(b"%PDF-1.4 fake\n")
    return root


def make_entry(
    folder: Path, *, admin_only: bool = True, allow_download: bool = True
) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Photos",
        unique_id=os.path.normcase(os.path.realpath(folder)),
        data={CONF_ROOT: str(folder), CONF_URL_PATH: "files-browser-photos"},
        options={
            CONF_TITLE: "Photos",
            CONF_ICON: "mdi:image",
            CONF_ADMIN_ONLY: admin_only,
            CONF_ALLOW_DOWNLOAD: allow_download,
        },
    )


@pytest.fixture
async def entry(hass: HomeAssistant, folder: Path) -> MockConfigEntry:
    entry = make_entry(folder)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def open_entry(hass: HomeAssistant, folder: Path) -> MockConfigEntry:
    """Same folder, opened to every user."""
    entry = make_entry(folder, admin_only=False)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
