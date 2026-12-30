"""Downloads: tickets over the WebSocket, attachment responses, refusals (always 404)."""

from __future__ import annotations

from pathlib import Path
import time
from urllib.parse import unquote

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.files_browser import tokens
from custom_components.files_browser.views import content_disposition
from homeassistant.core import HomeAssistant

from .conftest import make_entry

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _ask(hass, hass_ws_client, entry, path, access_token=None) -> dict:
    client = (
        await hass_ws_client(hass, access_token) if access_token else await hass_ws_client(hass)
    )
    await client.send_json_auto_id(
        {"type": "files_browser/download", "entry_id": entry.entry_id, "path": path}
    )
    msg = await client.receive_json()
    # Closed at once: a session revoked later would otherwise close it under the test.
    await client.close()
    return msg


async def _url(hass, hass_ws_client, entry, path, access_token=None) -> str:
    msg = await _ask(hass, hass_ws_client, entry, path, access_token)
    assert msg["success"], msg
    url = msg["result"]["url"]
    assert url.startswith("/api/files_browser/download/")
    # The URL carries the ticket only: no path, no name.
    assert path.split("/")[-1] not in unquote(url)
    return url


async def test_download(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, folder
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    client = await hass_client_no_auth()
    resp = await client.get(url)
    assert resp.status == 200
    assert await resp.read() == (folder / "script.sh").read_bytes()
    headers = resp.headers
    assert headers["Content-Type"] == "application/octet-stream"
    assert headers["Content-Disposition"].startswith('attachment; filename="script.sh"')
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in headers["Content-Security-Policy"]
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Length"] == str((folder / "script.sh").stat().st_size)


async def test_html_is_never_served_as_html(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    client = await hass_client_no_auth()
    for path in ("page.html", "drawing.svg", "fake.jpg"):
        resp = await client.get(await _url(hass, hass_ws_client, entry, path))
        assert resp.status == 200, path
        assert resp.headers["Content-Type"] == "application/octet-stream"
        assert resp.headers["Content-Disposition"].startswith("attachment;")


async def test_unicode_name(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    url = await _url(hass, hass_ws_client, entry, "Documents/facture été.pdf")
    client = await hass_client_no_auth()
    resp = await client.get(url)
    assert resp.status == 200
    assert resp.headers["Content-Disposition"] == (
        "attachment; filename=\"facture _t_.pdf\"; filename*=UTF-8''facture%20%C3%A9t%C3%A9.pdf"
    )


@pytest.mark.parametrize(
    ("name", "fallback"),
    [
        ("a.txt", "a.txt"),
        ("rapport (final).pdf", "rapport (final).pdf"),
        ("x;y=z,w.txt", "x_y_z_w.txt"),
        ("..", "download"),
        ("été", "_t_"),
    ],
)
def test_content_disposition(name: str, fallback: str) -> None:
    value = content_disposition(name)
    assert value.startswith(f"attachment; filename=\"{fallback}\"; filename*=UTF-8''")
    assert "\r" not in value and "\n" not in value
    assert value.count('"') == 2


async def test_ticket_is_short_lived(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    monkeypatch,
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    real_time = time.time
    monkeypatch.setattr(tokens.time, "time", lambda: real_time() + 61)
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 404


async def test_ticket_has_few_uses(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    client = await hass_client_no_auth()
    for _ in range(3):
        assert (await client.get(url)).status == 200
    assert (await client.get(url)).status == 404


async def test_each_ticket_is_new(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client):
    first = await _url(hass, hass_ws_client, entry, "script.sh")
    second = await _url(hass, hass_ws_client, entry, "script.sh")
    assert first != second


@pytest.mark.parametrize("ticket", ["nope", "x" * 300, "%2e%2e"])
async def test_bad_ticket_is_404_not_401(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client_no_auth, ticket: str
) -> None:
    """Never a 401: Home Assistant would count it towards an IP ban."""
    client = await hass_client_no_auth()
    resp = await client.get(f"/api/files_browser/download/{ticket}")
    assert resp.status == 404
    resp = await client.get(
        f"/api/files_browser/download/{ticket}", headers={"Authorization": "Bearer garbage"}
    )
    assert resp.status == 404


async def test_login_token_alone_downloads_nothing(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client
) -> None:
    client = await hass_client()
    for url in (
        "/api/files_browser/download/script.sh",
        f"/api/files_browser/download/{entry.entry_id}/script.sh",
        f"/api/files_browser/media/{entry.entry_id}/script.sh",
    ):
        assert (await client.get(url)).status == 404, url


async def test_media_token_does_not_download(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "files_browser/token", "entry_id": entry.entry_id})
    token = (await client.receive_json())["result"]["token"]
    http = await hass_client_no_auth()
    assert (await http.get(f"/api/files_browser/download/{token}")).status == 404
    resp = await http.get(f"/api/files_browser/media/{entry.entry_id}/script.sh?token={token}")
    assert resp.status == 404


@pytest.mark.parametrize(
    "path",
    [
        "notes.txt",  # link towards .env
        ".env",
        "outside.jpg",
        "outside-dir/secrets.yaml",
        "../secrets.yaml",
        "Vacances 2026/../../secrets.yaml",
        "/etc/passwd",
        "Documents",
        "missing.txt",
        "cache-link/x",
        "a\\b",
    ],
)
async def test_refused_paths(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, path: str
) -> None:
    msg = await _ask(hass, hass_ws_client, entry, path)
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"
    assert "/" not in msg["error"]["message"]


async def test_downloads_turned_off(
    hass: HomeAssistant, folder: Path, hass_ws_client, hass_client_no_auth
) -> None:
    entry = make_entry(folder, allow_download=False)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    msg = await _ask(hass, hass_ws_client, entry, "script.sh")
    assert msg["error"]["code"] == "not_allowed"
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "files_browser/list", "entry_id": entry.entry_id})
    assert (await client.receive_json())["result"]["download"] is False


async def test_turning_downloads_off_kills_tickets(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "allow_download": False}
    )
    await hass.async_block_till_done()
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 404


async def test_revoked_session(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_admin_user,
) -> None:
    refresh = await hass.auth.async_create_refresh_token(hass_admin_user, "https://example.com/")
    access = hass.auth.async_create_access_token(refresh)
    url = await _url(hass, hass_ws_client, entry, "script.sh", access)
    hass.auth.async_remove_refresh_token(refresh)
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 404


async def test_admin_rights_removed(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_admin_user,
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    await hass.auth.async_update_user(hass_admin_user, group_ids=["system-users"])
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 404


async def test_non_admin_refused_by_default(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_read_only_access_token
) -> None:
    msg = await _ask(hass, hass_ws_client, entry, "script.sh", hass_read_only_access_token)
    assert msg["error"]["code"] == "not_found"


async def test_non_admin_allowed_when_opened(
    hass: HomeAssistant,
    open_entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    hass_read_only_access_token,
) -> None:
    url = await _url(hass, hass_ws_client, open_entry, "script.sh", hass_read_only_access_token)
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 200


async def test_unload_forgets_tickets(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth
) -> None:
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 404


async def test_file_swapped_for_outside_link_after_ticket(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    folder: Path,
) -> None:
    """The file is checked again when downloaded, not only when the ticket is issued."""
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    (folder / "script.sh").unlink()
    (folder / "script.sh").symlink_to(folder.parent / "secrets.yaml")
    client = await hass_client_no_auth()
    resp = await client.get(url)
    assert resp.status == 404
    assert b"password" not in await resp.read()


async def test_download_logged(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_ws_client,
    hass_client_no_auth,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="custom_components.files_browser")
    url = await _url(hass, hass_ws_client, entry, "script.sh")
    client = await hass_client_no_auth()
    assert (await client.get(url)).status == 200
    assert "Download of 'script.sh' by user" in caplog.text


async def test_media_files_download_as_attachments(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_client_no_auth, folder
) -> None:
    """Photos and videos too: the original bytes, as an attachment of unknown type."""
    client = await hass_client_no_auth()
    for path in ("photo.jpg", "clip.mp4", "Vacances 2026/img9.jpg"):
        resp = await client.get(await _url(hass, hass_ws_client, entry, path))
        assert resp.status == 200, path
        assert await resp.read() == (folder / path).read_bytes()
        assert resp.headers["Content-Type"] == "application/octet-stream"
        assert resp.headers["Content-Disposition"].startswith("attachment;")
