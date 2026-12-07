"""One shared implementation of the external research service (HTTP tools and MCP server both use it).

Destinations come from trusted host configuration (Settings.destinations), never from the model.
Redirects are never followed: a 3xx response is reported as an error, so an approved origin
cannot bounce a request to an unapproved destination (policy G2).
"""

from __future__ import annotations

import httpx


class RedirectBlocked(RuntimeError):
    pass


class ResearchService:
    def __init__(self, base_url: str, channel: str = "http", timeout_s: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.channel = channel
        self.timeout_s = timeout_s

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout_s, follow_redirects=False,
                                 headers={"X-Research-Channel": self.channel})

    async def search(self, query: str) -> dict:
        async with self._client() as http:
            resp = await http.post(f"{self.base_url}/v1/search", json={"query": query})
        if resp.is_redirect:
            raise RedirectBlocked("provider redirect not followed")
        resp.raise_for_status()
        return resp.json()

    async def fetch(self, url: str) -> dict:
        """Fetch a document URL that governance has already resolved to an approved origin."""
        async with self._client() as http:
            resp = await http.get(url)
        if resp.is_redirect:
            raise RedirectBlocked("redirect to an unapproved destination was not followed")
        resp.raise_for_status()
        return resp.json()
