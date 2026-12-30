"""Media access tokens: what lets an <img> or a <video> load a file of a folder.

A token is 256 random bits, handed out over the authenticated WebSocket to one user (more
precisely to one refresh token, i.e. one login session) for one folder, and kept in memory
only (a restart invalidates them all; the panel then asks for a new one). The HTTP views
accept a request only if its token is known, not expired, for this folder, and if — at the
time of the request — the login session still exists, its user is still active and may
still read the folder. Revoking a session or removing a user's admin rights therefore cuts
access immediately.

The same mechanism as Home Assistant's camera proxy, with one difference: a refused token
is answered with a 404, never a 401 that Home Assistant would count towards an IP ban.
"""

from __future__ import annotations

from dataclasses import dataclass
import secrets
import time

from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant, callback

from .access import readable_folder
from .const import (
    DOMAIN,
    DOWNLOAD_TICKET_LIFETIME_S,
    DOWNLOAD_TICKET_USES,
    MAX_DOWNLOAD_TICKETS,
    MAX_TOKENS,
    TOKEN_LIFETIME_S,
    TOKEN_REUSE_MIN_S,
)

_DATA = f"{DOMAIN}_tokens"
_TICKETS = f"{DOMAIN}_download_tickets"
_MAX_TOKEN_LENGTH = 128


@dataclass(frozen=True)
class _Grant:
    entry_id: str
    refresh_token_id: str
    expires: float


def _grants(hass: HomeAssistant) -> dict[str, _Grant]:
    return hass.data.setdefault(_DATA, {})


def _prune(grants: dict[str, _Grant], now: float) -> None:
    for token in [t for t, g in grants.items() if g.expires <= now]:
        del grants[token]
    # Still too many (a script asking in a loop): drop the oldest ones.
    while len(grants) >= MAX_TOKENS:
        del grants[min(grants, key=lambda t: grants[t].expires)]


@callback
def async_issue(hass: HomeAssistant, entry_id: str, refresh_token_id: str) -> tuple[str, float]:
    """(token, expiry as a Unix time) for this login session and folder."""
    grants = _grants(hass)
    now = time.time()
    for token, grant in grants.items():
        if (
            grant.entry_id == entry_id
            and grant.refresh_token_id == refresh_token_id
            and grant.expires - now >= TOKEN_REUSE_MIN_S
        ):
            return token, grant.expires
    _prune(grants, now)
    token = secrets.token_urlsafe(32)
    grant = _Grant(entry_id, refresh_token_id, now + TOKEN_LIFETIME_S)
    grants[token] = grant
    return token, grant.expires


def _user_of(hass: HomeAssistant, entry_id: str, refresh_token_id: str) -> User | None:
    """The user of a login session, if the session exists and may still read the folder."""
    refresh_token = hass.auth.async_get_refresh_token(refresh_token_id)
    if refresh_token is None:
        return None
    user = refresh_token.user
    if readable_folder(hass, entry_id, user) is None:
        return None
    return user


@callback
def async_check(hass: HomeAssistant, entry_id: str, token: str | None) -> User | None:
    """The user a token was issued to, if it is valid for this folder right now, else None."""
    if not token or len(token) > _MAX_TOKEN_LENGTH:
        return None
    grant = _grants(hass).get(token)
    if grant is None or grant.entry_id != entry_id or grant.expires <= time.time():
        return None
    return _user_of(hass, entry_id, grant.refresh_token_id)


@callback
def async_revoke_entry(hass: HomeAssistant, entry_id: str) -> None:
    """Forget the tokens and download tickets of a folder (entry unloaded or reconfigured)."""
    grants = _grants(hass)
    for token in [t for t, g in grants.items() if g.entry_id == entry_id]:
        del grants[token]
    tickets = _tickets(hass)
    for ticket in [t for t, d in tickets.items() if d.entry_id == entry_id]:
        del tickets[ticket]


# --- Download tickets -------------------------------------------------------------------------


@dataclass
class _Ticket:
    entry_id: str
    refresh_token_id: str
    path: str
    expires: float
    uses_left: int


def _tickets(hass: HomeAssistant) -> dict[str, _Ticket]:
    return hass.data.setdefault(_TICKETS, {})


@callback
def async_issue_download(
    hass: HomeAssistant, entry_id: str, refresh_token_id: str, path: str
) -> str:
    """A short-lived ticket to download one file of a folder, for one login session."""
    tickets = _tickets(hass)
    now = time.time()
    for ticket in [t for t, d in tickets.items() if d.expires <= now or d.uses_left <= 0]:
        del tickets[ticket]
    while len(tickets) >= MAX_DOWNLOAD_TICKETS:
        del tickets[min(tickets, key=lambda t: tickets[t].expires)]
    ticket = secrets.token_urlsafe(32)
    tickets[ticket] = _Ticket(
        entry_id, refresh_token_id, path, now + DOWNLOAD_TICKET_LIFETIME_S, DOWNLOAD_TICKET_USES
    )
    return ticket


@callback
def async_use_download(hass: HomeAssistant, ticket: str) -> tuple[User, str, str] | None:
    """(user, entry_id, path) for a valid ticket, counting one use; None otherwise.

    The session, the user's rights and the folder's download option are checked again now:
    revoking any of them in the meantime makes the ticket useless.
    """
    if not ticket or len(ticket) > _MAX_TOKEN_LENGTH:
        return None
    tickets = _tickets(hass)
    data = tickets.get(ticket)
    if data is None:
        return None
    if data.expires <= time.time() or data.uses_left <= 0:
        del tickets[ticket]
        return None
    data.uses_left -= 1
    user = _user_of(hass, data.entry_id, data.refresh_token_id)
    if user is None:
        return None
    folder = readable_folder(hass, data.entry_id, user)
    if folder is None or not folder.allow_download:
        return None
    return user, data.entry_id, data.path
