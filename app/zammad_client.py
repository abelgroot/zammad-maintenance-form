import asyncio

import httpx

from app.config import settings

# This host's network has demonstrated multi-second latency spikes (and even
# outright stalls on larger transfers) throughout deployment; httpx's default
# 5s timeout is too tight for a call that loops back out to the public
# internet and back in through nginx. A generous timeout plus one retry
# absorbs that without masking a genuinely dead endpoint.
_TIMEOUT = httpx.Timeout(30.0, connect=15.0)
_RETRIES = 2


class ZammadClient:
    def __init__(self):
        self._base = settings.zammad_url.rstrip("/")
        self._headers = {"Authorization": f"Token token={settings.zammad_token}"}

    async def _get(self, path: str, params: dict | None = None) -> dict:
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            for attempt in range(_RETRIES + 1):
                try:
                    r = await client.get(f"{self._base}{path}", params=params, headers=self._headers)
                    r.raise_for_status()
                    return r.json()
                except (httpx.TimeoutException, httpx.ConnectError) as e:
                    last_error = e
                    if attempt < _RETRIES:
                        await asyncio.sleep(1.5 * (attempt + 1))
        raise last_error

    async def get_ticket(self, ticket_id: int) -> dict:
        return await self._get(f"/api/v1/tickets/{ticket_id}", params={"expand": "true"})

    async def list_all_tickets(self, per_page: int = 100, max_pages: int = 1000) -> list[dict]:
        """Every ticket, newest data included (read-only). Pages until a short page."""
        out: list[dict] = []
        for page in range(1, max_pages + 1):
            batch = await self._get(
                "/api/v1/tickets", params={"page": page, "per_page": per_page, "expand": "true"}
            )
            out.extend(batch)
            if len(batch) < per_page:
                break
        return out

    async def get_article(self, article_id: int) -> dict:
        return await self._get(f"/api/v1/ticket_articles/{article_id}")

    async def get_organization(self, org_id: int) -> dict:
        return await self._get(f"/api/v1/organizations/{org_id}")

    async def get_user(self, user_id: int) -> dict:
        return await self._get(f"/api/v1/users/{user_id}")

    async def add_internal_note(self, ticket_id: int, body: str) -> dict:
        """Writes to Zammad. Only ever called when settings.write_back_to_zammad is True."""
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.post(
                f"{self._base}/api/v1/ticket_articles",
                headers=self._headers,
                json={
                    "ticket_id": ticket_id,
                    "body": body,
                    "type": "note",
                    "internal": True,
                },
            )
            r.raise_for_status()
            return r.json()


zammad_client = ZammadClient()
