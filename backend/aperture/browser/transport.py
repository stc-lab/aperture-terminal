"""Network access under browser rules.

A web page may only read a source that opts in (CORS). For sources that do not, the site can carry its own daily copy if
the data is in the public domain. Everything else fails with an explanation. Requests never pass through a third party.
"""

from __future__ import annotations

import asyncio
import gzip
from collections.abc import Awaitable, Callable
from datetime import datetime

import httpx

from ..core.errors import ProviderUnavailable
from ..core.http import FetchRefused

# Checked by request with an Origin header; see docs/BROWSER_EDITION.md.
CLOSED = {
    "https://home.treasury.gov/": "The US Treasury does not let web pages read its yield curve",
    "https://www.financialresearch.gov/": "The Office of Financial Research does not let web pages read its data",
    "https://data.sec.gov/api/xbrl/": "The SEC does not let web pages read financial statements",
    "https://www.sec.gov/": "The SEC does not let web pages read filing documents",
    "https://mba.tuck.dartmouth.edu/": "The Kenneth French data library does not let web pages read its files",
    "https://api.blockchain.info/": "Blockchain.com does not let web pages read its charts",
    "https://www.federalreserve.gov/": "The Federal Reserve does not let web pages read its feeds",
    "https://www.eia.gov/": "The EIA does not let web pages read its feeds",
    "https://www.ecb.europa.eu/": "The ECB does not let web pages read its feeds",
    "https://feeds.bbci.co.uk/": "The BBC does not let web pages read its feeds",
}
UNSENT = {"host", "user-agent", "accept", "accept-encoding", "connection", "content-length"}  # the browser sets these itself
Fetch = Callable[[str, dict[str, str], float], Awaitable[tuple[int, dict[str, str], bytes]]]


class BrowserTransport(httpx.AsyncBaseTransport):
    def __init__(self, fetch: Fetch, copy: Callable[[str], Awaitable[bytes]], manifest: dict | None = None):
        self.fetch, self.copy = fetch, copy
        self.files: dict[str, str] = (manifest or {}).get("files", {})
        self.sources = {k: datetime.fromisoformat(v) for k, v in (manifest or {}).get("sources", {}).items()}

    def copied_at(self, url: str) -> datetime | None:
        """When the site copied this source, or None if the browser reads it directly."""
        return next((at for prefix, at in self.sources.items() if url.startswith(prefix)), None)

    def closed(self, host: str) -> bool:
        """Whether nothing at all from this host can be shown."""
        prefix = f"https://{host}/"
        return prefix in CLOSED and self.copied_at(prefix) is None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if name := self.files.get(url):
            try:
                body = gzip.decompress(await self.copy(name))
            except (OSError, EOFError) as exc:
                raise FetchRefused("this site's copy could not be loaded") from exc
            return httpx.Response(200, content=body, request=request)
        if reason := next((r for prefix, r in CLOSED.items() if url.startswith(prefix)), None):
            has = ", and this site has no copy of this item" if self.copied_at(url) else ""
            raise ProviderUnavailable(f"{reason}{has}. The installed version of Aperture can.")
        headers = {k: v for k, v in request.headers.items() if k.lower() not in UNSENT}
        seconds = request.extensions.get("timeout", {}).get("read") or 25
        try:
            status, received, body = await asyncio.wait_for(self.fetch(url, headers, seconds), seconds)
        except TimeoutError as exc:
            raise httpx.ReadTimeout("timed out", request=request) from exc
        received = {k: v for k, v in received.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
        return httpx.Response(status, headers=received, content=body, request=request)
