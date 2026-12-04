import hashlib
import logging
import time
from dataclasses import dataclass

import httpx
from fastapi import HTTPException, Request

from app import access_control
from app.config import settings

log = logging.getLogger("zammad-pdf-app")

_ADMIN_ROLE_ID = 1
_AGENT_ROLE_ID = 2
_CUSTOMER_ROLE_ID = 3


@dataclass
class SiteUser:
    login: str
    display_name: str
    role: str  # "full" | "edit" | "read_only" | "school"
    is_school: bool
    organization_id: int | None
    can_toggle_signed: bool
    can_delete_documents: bool = False
    can_view_register: bool = False
    can_mark_ministry: bool = False

    @property
    def is_full_access(self) -> bool:
        return self.role == "full"

    @property
    def can_edit(self) -> bool:
        # Schools can never edit issue/resolution text, regardless of role.
        return not self.is_school and self.role in ("full", "edit")


# Each page load fires several API calls and each one used to loop out to
# Zammad. Cache the verified identity briefly; a logout/deactivation takes
# effect within _ME_TTL seconds. Only successful lookups are cached.
_ME_TTL = 30.0
_me_cache: dict[str, tuple[float, dict]] = {}


class NotLoggedIn(Exception):
    """The browser has no valid Zammad session — send them to log in."""


async def _fetch_zammad_current_user(request: Request) -> dict:
    cookie_header = request.headers.get("cookie", "")
    key = hashlib.sha256(cookie_header.encode()).hexdigest()
    hit = _me_cache.get(key)
    if hit and time.monotonic() - hit[0] < _ME_TTL:
        return hit[1]
    # See app.zammad_client for why this timeout is generous: this call
    # loops back out to the public internet and in through nginx, and this
    # host's network has shown multi-second latency spikes.
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=15.0)) as client:
        try:
            r = await client.get(
                f"{settings.zammad_url.rstrip('/')}/api/v1/users/me",
                headers={"Cookie": cookie_header},
            )
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            # Zammad unreachable from this container — not the user's fault,
            # so don't disguise it as "not logged in".
            log.error("users/me call to %s failed: %r", settings.zammad_url, e)
            raise HTTPException(status_code=503, detail="cannot reach Zammad to verify login")
    if r.status_code != 200:
        log.warning(
            "users/me returned %s (cookie sent: %s) body=%s",
            r.status_code,
            "yes" if cookie_header else "NO",
            r.text[:200],
        )
        raise NotLoggedIn()
    data = r.json()
    if len(_me_cache) > 500:
        _me_cache.clear()
    _me_cache[key] = (time.monotonic(), data)
    return data


async def require_zammad_user(request: Request) -> SiteUser:
    """Identifies the visitor via their existing Zammad browser session
    (same-origin cookie, forwarded to Zammad's own API) instead of a
    separate password for this tool. Active Agents/Admins get the normal
    staff roles; active Customers (schools) get a heavily restricted
    'school' role scoped to their own organization's documents. Anyone
    else (inactive, no recognized role) is refused."""
    try:
        user = await _fetch_zammad_current_user(request)
    except NotLoggedIn:
        raise HTTPException(status_code=401, detail="not logged into Zammad")

    if not user.get("active"):
        raise HTTPException(status_code=403, detail="account is not active")

    role_ids = set(user.get("role_ids") or [])
    login = user.get("login", "")
    name = f"{user.get('firstname', '')} {user.get('lastname', '')}".strip() or login

    if role_ids & {_ADMIN_ROLE_ID, _AGENT_ROLE_ID}:
        role = access_control.get_role(login)
        return SiteUser(
            login=login,
            display_name=name,
            role=role,
            is_school=False,
            organization_id=None,
            # Full access can do everything, including Accept/Undo and bulk
            # export; the per-user flag only matters for lower roles.
            can_toggle_signed=role == "full" or access_control.can_toggle_signed(login),
            can_delete_documents=access_control.can_delete_documents(login),
            can_view_register=access_control.can_view_register(login),
            can_mark_ministry=access_control.can_mark_ministry(login),
        )

    if _CUSTOMER_ROLE_ID in role_ids:
        return SiteUser(
            login=login,
            display_name=name,
            role="school",
            is_school=True,
            organization_id=user.get("organization_id"),
            can_toggle_signed=False,
        )

    raise HTTPException(status_code=403, detail="this tool is for support staff and schools only")
