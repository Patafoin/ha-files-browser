"""Media and thumbnail views: tokens, access rights, inert responses, byte ranges."""

from __future__ import annotations

import io
import time

from PIL import Image
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.files_browser import tokens
from homeassistant.core import HomeAssistant

from .conftest import FAKE_MP4

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _token(hass, hass_ws_client, entry, access_token=None) -> str:
    client = (
        await hass_ws_client(hass, access_token) if access_token else await hass_ws_client(hass)
    )
    await client.send_json_auto_id({"type": "files_browser/token", "entry_id": entry.entry_id})
    msg = await client.receive_json()
    # Closed at once: a session revoked later would otherwise close it under the test.
    await client.close()
    assert msg["success"], msg
    return msg["result"]["token"]


def _media(entry, path: str, token: str, kind: str = "media") -> str:
    return f"/api/files_browser/{kind}/{entry.entry_id}/{path}?token={token}"


async def test_image(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, folder
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    resp = await client.get(_media(entry, "photo.jpg", token))
    assert resp.status == 200
    assert await resp.read() == (folder / "photo.jpg").read_bytes()
    assert resp.headers["Content-Type"] == "image/jpeg"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in resp.headers["Content-Security-Policy"]
    assert "default-src 'none'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["Accept-Ranges"] == "bytes"


async def test_image_in_subfolder_with_space(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    resp = await client.get(_media(entry, "Vacances%202026/img9.jpg", token))
    assert resp.status == 200


async def test_video_ranges(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    url = _media(entry, "clip.mp4", token)
    size = len(FAKE_MP4)

    resp = await client.get(url)
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "video/mp4"
    assert await resp.read() == FAKE_MP4

    resp = await client.get(url, headers={"Range": "bytes=10-19"})
    assert resp.status == 206
    assert resp.headers["Content-Range"] == f"bytes 10-19/{size}"
    assert await resp.read() == FAKE_MP4[10:20]

    resp = await client.get(url, headers={"Range": "bytes=100-"})
    assert resp.status == 206
    assert await resp.read() == FAKE_MP4[100:]

    resp = await client.get(url, headers={"Range": "bytes=-5"})
    assert resp.status == 206
    assert await resp.read() == FAKE_MP4[-5:]

    resp = await client.get(url, headers={"Range": f"bytes=0-{size * 2}"})
    assert resp.status == 206
    assert await resp.read() == FAKE_MP4

    resp = await client.get(url, headers={"Range": f"bytes={size}-"})
    assert resp.status == 416
    assert resp.headers["Content-Range"] == f"bytes */{size}"

    # Several ranges, or nonsense: the whole file.
    for header in ("bytes=0-1,5-6", "items=0-1", "bytes=a-b"):
        resp = await client.get(url, headers={"Range": header})
        assert resp.status == 200, header
        assert await resp.read() == FAKE_MP4


async def test_thumbnail(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    for path in ("photo.jpg", "logo.png"):
        resp = await client.get(_media(entry, path, token, "thumb"))
        assert resp.status == 200, path
        assert resp.headers["Content-Type"] in ("image/webp", "image/jpeg")
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        with Image.open(io.BytesIO(await resp.read())) as image:
            assert max(image.size) <= 320
    # Served from the cache the second time: same bytes.
    first = await (await client.get(_media(entry, "photo.jpg", token, "thumb"))).read()
    again = await (await client.get(_media(entry, "photo.jpg", token, "thumb"))).read()
    assert first == again


@pytest.mark.parametrize(
    "path", ["clip.mp4", "fake.jpg", "script.jpg", "script.sh", "drawing.svg", "outside.jpg"]
)
async def test_thumbnail_refused(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, path: str
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, path, token, "thumb"))).status == 404


async def test_thumbnail_damaged_image(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, folder
) -> None:
    (folder / "broken.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 100)
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "broken.jpg", token, "thumb"))).status == 404


async def test_thumbnail_pixel_bomb(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    folder,
    monkeypatch,
) -> None:
    monkeypatch.setattr("custom_components.files_browser.thumbnails.MAX_THUMB_SOURCE_PIXELS", 100)
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token, "thumb"))).status == 404


@pytest.mark.parametrize(
    "path",
    [
        "script.sh",
        "page.html",
        "drawing.svg",
        "fake.jpg",  # HTML disguised as a photo
        "script.jpg",  # link named as a photo towards a script
        "outside.jpg",
        "outside-dir/secrets.yaml",
        "../secret.jpg",
        "%2e%2e/secret.jpg",
        "Vacances%202026/%2e%2e/%2e%2e/secret.jpg",
        "..%2fsecret.jpg",
        "missing.jpg",
        ".hidden.jpg",
        "Vacances%202026",
    ],
)
async def test_refused_paths_are_404(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, path: str
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    resp = await client.get(_media(entry, path, token))
    # 400: stopped earlier by Home Assistant's security filter. Never a 401 (IP ban).
    assert resp.status in (400, 404)


@pytest.mark.parametrize("token", ["", "nope", "x" * 500])
async def test_bad_token_is_404_not_401(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client_no_auth, token: str
) -> None:
    """Never a 401: Home Assistant would count it towards an IP ban."""
    client = await hass_client_no_auth()
    for kind in ("media", "thumb"):
        assert (await client.get(_media(entry, "photo.jpg", token, kind))).status == 404
        resp = await client.get(
            f"/api/files_browser/{kind}/{entry.entry_id}/photo.jpg",
            headers={"Authorization": "Bearer garbage"},
        )
        assert resp.status == 404


async def test_bearer_token_alone_is_not_enough(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client
) -> None:
    """Only media tokens open files: a stolen URL never carries the login token."""
    client = await hass_client()
    assert (await client.get(f"/api/files_browser/media/{entry.entry_id}/photo.jpg")).status == 404


async def test_token_bound_to_folder(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    tmp_path,
) -> None:
    from .conftest import image_bytes, make_entry

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    (other_dir / "photo.jpg").write_bytes(image_bytes("JPEG", (10, 10)))
    other = make_entry(other_dir)
    other.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        other, data={**other.data, "url_path": "files-browser-other"}
    )
    assert await hass.config_entries.async_setup(other.entry_id)
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 200
    assert (await client.get(_media(other, "photo.jpg", token))).status == 404


async def test_expired_token(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, monkeypatch
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    real_time = time.time
    monkeypatch.setattr(tokens.time, "time", lambda: real_time() + 5 * 3600)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 404
    # A new token is handed out.
    assert await _token(hass, hass_ws_client, entry) != token


async def test_revoked_session(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_admin_user,
) -> None:
    refresh = await hass.auth.async_create_refresh_token(hass_admin_user, "https://example.com/")
    access = hass.auth.async_create_access_token(refresh)
    token = await _token(hass, hass_ws_client, entry, access)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 200
    hass.auth.async_remove_refresh_token(refresh)
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 404


async def test_admin_rights_removed(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_admin_user,
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 200
    await hass.auth.async_update_user(hass_admin_user, group_ids=["system-users"])
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 404


async def test_non_admin_allowed_when_opened(
    hass: HomeAssistant,
    open_entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_read_only_access_token,
) -> None:
    token = await _token(hass, hass_ws_client, open_entry, hass_read_only_access_token)
    client = await hass_client_no_auth()
    assert (await client.get(_media(open_entry, "photo.jpg", token))).status == 200
    # Closed again to non-admins: the token stops working at once.
    hass.config_entries.async_update_entry(
        open_entry, options={**open_entry.options, "admin_only": True}
    )
    await hass.async_block_till_done()
    assert (await client.get(_media(open_entry, "photo.jpg", token))).status == 404


async def test_unload_forgets_tokens(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await hass_client_no_auth()
    assert (await client.get(_media(entry, "photo.jpg", token))).status == 404


async def test_unknown_entry_is_404(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    token = await _token(hass, hass_ws_client, entry)
    client = await hass_client_no_auth()
    resp = await client.get(f"/api/files_browser/media/nope/photo.jpg?token={token}")
    assert resp.status == 404
