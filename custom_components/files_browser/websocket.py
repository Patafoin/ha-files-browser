"""WebSocket API used by the panel.

`files_browser/list` returns the content of one folder (names, kinds, sizes, dates — never
file content); `files_browser/token` hands out the media token that the image and video URLs
carry; `files_browser/download` checks one file and hands out a short-lived ticket to
download it. All of them check, on every call, that the user may read the folder; paths are
relative to the folder and checked by `paths`. Errors never reveal a filesystem path.
"""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from . import paths, tokens
from .access import readable_folder
from .const import DOMAIN, DOWNLOAD_URL_PREFIX, MAX_RELATIVE_PATH_LENGTH
from .views import log_refused

ERR_NOT_FOUND = "not_found"
ERR_NO_SESSION = "no_session"
ERR_NOT_ALLOWED = "not_allowed"

_ENTRY_ID = vol.All(str, vol.Length(min=1, max=64))
_REL_PATH = vol.All(str, vol.Length(max=MAX_RELATIVE_PATH_LENGTH))


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_token)
    websocket_api.async_register_command(hass, ws_download)


def _folder(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict):
    if (data := readable_folder(hass, msg["entry_id"], connection.user)) is None:
        # Unknown entry and forbidden entry look the same from outside.
        connection.send_error(msg["id"], ERR_NOT_FOUND, "Folder not found")
    return data


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/list",
        vol.Required("entry_id"): _ENTRY_ID,
        vol.Optional("path", default=""): _REL_PATH,
        vol.Optional("dirs_only", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_list(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    if (data := _folder(hass, connection, msg)) is None:
        return
    rel: str = msg["path"]
    try:
        listing = await hass.async_add_executor_job(
            lambda: paths.list_dir(data.root, rel, dirs_only=msg["dirs_only"])
        )
    except paths.PathRefused:
        log_refused(connection.user, rel)
        connection.send_error(msg["id"], ERR_NOT_FOUND, "Folder not found")
        return
    except paths.FileMissing:
        connection.send_error(msg["id"], ERR_NOT_FOUND, "Folder not found")
        return
    listing["download"] = data.allow_download
    connection.send_result(msg["id"], listing)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/token", vol.Required("entry_id"): _ENTRY_ID}
)
@callback
def ws_token(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if _folder(hass, connection, msg) is None:
        return
    if not connection.refresh_token_id:
        # Without a login session of its own, a token could not be revoked with it.
        connection.send_error(msg["id"], ERR_NO_SESSION, "No login session")
        return
    token, expires = tokens.async_issue(hass, msg["entry_id"], connection.refresh_token_id)
    connection.send_result(msg["id"], {"token": token, "expires": expires})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/download",
        vol.Required("entry_id"): _ENTRY_ID,
        vol.Required("path"): vol.All(str, vol.Length(min=1, max=MAX_RELATIVE_PATH_LENGTH)),
    }
)
@websocket_api.async_response
async def ws_download(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    if (data := _folder(hass, connection, msg)) is None:
        return
    if not data.allow_download:
        connection.send_error(msg["id"], ERR_NOT_ALLOWED, "Downloads are turned off")
        return
    if not connection.refresh_token_id:
        connection.send_error(msg["id"], ERR_NO_SESSION, "No login session")
        return
    rel: str = msg["path"]
    try:
        await hass.async_add_executor_job(paths.check_downloadable, data.root, rel)
    except paths.PathRefused:
        log_refused(connection.user, rel)
        connection.send_error(msg["id"], ERR_NOT_FOUND, "File not found")
        return
    except (paths.FileMissing, paths.FileTooLarge):
        connection.send_error(msg["id"], ERR_NOT_FOUND, "File not found")
        return
    ticket = tokens.async_issue_download(hass, msg["entry_id"], connection.refresh_token_id, rel)
    connection.send_result(msg["id"], {"url": f"{DOWNLOAD_URL_PREFIX}/{ticket}"})
