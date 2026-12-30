"""WebSocket API: listing, media token, access rights."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _call(client, **msg):
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_list(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    msg = await _call(client, type="files_browser/list", entry_id=entry.entry_id)
    assert msg["success"], msg
    result = msg["result"]
    assert result["path"] == ""
    types = {e["name"]: e["type"] for e in result["entries"]}
    assert types["photo.jpg"] == "image"
    assert types["clip.mp4"] == "video"
    assert types["script.sh"] == "file"
    assert "outside.jpg" not in types
    assert ".hidden.jpg" not in types
    assert "notes.txt" not in types  # link towards .env
    assert result["download"] is True


async def test_list_subfolder(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    msg = await _call(
        client, type="files_browser/list", entry_id=entry.entry_id, path="Vacances 2026"
    )
    assert [e["name"] for e in msg["result"]["entries"]] == ["img9.jpg", "img10.jpg", "Plage"]
    msg = await _call(
        client, type="files_browser/list", entry_id=entry.entry_id, path="", dirs_only=True
    )
    assert [e["name"] for e in msg["result"]["entries"]] == ["alias", "Documents", "Vacances 2026"]


@pytest.mark.parametrize(
    "path",
    ["../", "outside-dir", "/etc", "photo.jpg", "missing", ".cache", "a\\b", "Vacances 2026/.."],
)
async def test_list_refused(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, path: str
) -> None:
    client = await hass_ws_client(hass)
    msg = await _call(client, type="files_browser/list", entry_id=entry.entry_id, path=path)
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"
    assert "/" not in msg["error"]["message"]  # never a filesystem path


async def test_token(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    first = await _call(client, type="files_browser/token", entry_id=entry.entry_id)
    assert first["success"]
    assert len(first["result"]["token"]) >= 40
    # Same session, same folder: the same token (stable URLs for the browser cache).
    second = await _call(client, type="files_browser/token", entry_id=entry.entry_id)
    assert second["result"]["token"] == first["result"]["token"]


async def test_non_admin_refused_by_default(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client, hass_read_only_access_token
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    for msg in (
        {"type": "files_browser/list", "entry_id": entry.entry_id},
        {"type": "files_browser/token", "entry_id": entry.entry_id},
    ):
        result = await _call(client, **msg)
        assert not result["success"]
        assert result["error"]["code"] == "not_found"


async def test_non_admin_allowed_when_opened(
    hass: HomeAssistant, open_entry: MockConfigEntry, hass_ws_client, hass_read_only_access_token
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    msg = await _call(client, type="files_browser/list", entry_id=open_entry.entry_id)
    assert msg["success"]
    msg = await _call(client, type="files_browser/token", entry_id=open_entry.entry_id)
    assert msg["success"]


async def test_unknown_entry(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    msg = await _call(client, type="files_browser/list", entry_id="nope")
    assert msg["error"]["code"] == "not_found"


async def test_unloaded_entry(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    await hass.config_entries.async_unload(entry.entry_id)
    client = await hass_ws_client(hass)
    msg = await _call(client, type="files_browser/list", entry_id=entry.entry_id)
    assert msg["error"]["code"] == "not_found"


async def test_invalid_payload(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    msg = await _call(client, type="files_browser/list", entry_id=entry.entry_id, path=["a"])
    assert msg["error"]["code"] == "invalid_format"
