"""Shared outbound HTTP: host allow-list, rate limit, retry with backoff, circuit breaker, health."""

from __future__ import annotations

import asyncio
import email.utils
import logging
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from .. import __version__
from .errors import ProviderError, ProviderUnavailable
from .schemas import utcnow

log = logging.getLogger(__name__)
RETRYABLE = {429, 500, 502, 503, 504}
MAX_BYTES = 64 * 1024 * 1024


class FetchRefused(httpx.ConnectError):
    """Browser edition: the page could not read a source. Browsers do not reveal why."""


class RateLimiter:
    """Spaces calls at least ``1/rate`` seconds apart, allowing a small burst."""

    def __init__(self, per_second: float, burst: int = 1):
        self.per_second, self.burst = per_second, max(1, burst)
        self._tokens, self._last = float(self.burst), time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            self._tokens = min(self.burst, self._tokens + (now - self._last) * self.per_second)
            self._last = now
            if self._tokens < 1:
                wait = (1 - self._tokens) / self.per_second
                await asyncio.sleep(wait)
                self._last = time.monotonic()
                self._tokens = 1
            self._tokens -= 1


@dataclass
class Health:
    ok: int = 0
    failed: int = 0
    consecutive_failures: int = 0
    last_ok: datetime | None = None
    last_error: str = ""
    last_error_at: datetime | None = None
    latency_ms: float | None = None
    open_until: float = 0.0
    trips: int = 0

    @property
    def state(self) -> str:
        if self.open_until > time.monotonic():
            return "DOWN"
        if self.consecutive_failures:
            return "DEGRADED"
        return "OK" if self.ok else "IDLE"

    def success(self, latency_ms: float) -> None:
        self.ok += 1
        self.consecutive_failures = 0
        self.trips = 0
        self.last_ok = utcnow()
        self.latency_ms = latency_ms if self.latency_ms is None else 0.8 * self.latency_ms + 0.2 * latency_ms

    def failure(self, message: str, threshold: int = 4) -> None:
        self.failed += 1
        self.consecutive_failures += 1
        self.last_error, self.last_error_at = message[:300], utcnow()
        if self.consecutive_failures >= threshold:
            self.trips += 1
            self.open_until = time.monotonic() + min(30 * 2 ** (self.trips - 1), 900)


@dataclass
class HttpClient:
    provider: str
    hosts: tuple[str, ...]
    per_second: float = 2.0
    burst: int = 2
    retries: int = 2
    timeout: float = 25.0
    concurrency: int = 6
    headers: dict[str, str] = field(default_factory=dict)
    transport: httpx.AsyncBaseTransport | None = None
    offline: bool = False

    def __post_init__(self) -> None:
        self.health = Health()  # what HLTH shows for the provider as a whole
        self._hosts = {h: Health() for h in self.hosts}  # what decides whether to pause: one dead publisher must not pause the others
        self._limiter = RateLimiter(self.per_second, self.burst)
        self._sem = asyncio.Semaphore(self.concurrency)
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": f"ApertureTerminal/{__version__}", **self.headers},
                transport=self.transport,
                follow_redirects=False,
            )
        return self._client

    def set_headers(self, headers: dict[str, str]) -> None:
        self.headers = headers
        if self._client is not None:
            self._client.headers.update({"User-Agent": f"ApertureTerminal/{__version__}", **headers})

    def _check_host(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in self.hosts:
            raise ProviderError(f"{self.provider}: refusing to contact {parts.hostname!r}")

    async def get(
        self, url: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None,
        ok_missing: bool = False, missing: tuple[int, ...] = (404,),
    ) -> httpx.Response:
        """GET with resilience. With ``ok_missing`` a 404 (or the codes in ``missing``) is returned rather than counted as a failure."""
        if self.offline:
            raise ProviderUnavailable(f"{self.provider}: offline mode is on")
        self._check_host(url)
        host = self._hosts[urlsplit(url).hostname]
        if host.state == "DOWN":
            raise ProviderUnavailable(f"{self.provider}: paused after repeated failures ({host.last_error})")
        async with self._sem:
            for attempt in range(self.retries + 1):
                await self._limiter.acquire()
                started = time.monotonic()
                try:
                    response = await self._fetch(url, params, headers)
                except (httpx.ConnectError, httpx.ProxyError) as exc:
                    # Refused connections are rarely transient; one quick retry is enough.
                    error, retry_after = f"cannot connect ({exc if isinstance(exc, FetchRefused) else type(exc).__name__})", 0.5
                    if attempt >= 1:
                        return self._fail(error, host)
                except httpx.HTTPError as exc:
                    error, retry_after = f"network error ({type(exc).__name__})", None
                else:
                    if response.status_code < 400 or (ok_missing and response.status_code in missing):
                        for h in (self.health, host):
                            h.success((time.monotonic() - started) * 1000)
                        return response
                    error = f"HTTP {response.status_code}"
                    if response.status_code not in RETRYABLE:
                        return self._fail(error, host)
                    retry_after = _retry_after(response)
                if attempt < self.retries:
                    delay = retry_after if retry_after is not None else 0.6 * 2**attempt + random.random() * 0.4
                    if delay > 60:
                        return self._fail(f"{error}; provider asked us to wait {delay:.0f}s", host)
                    await asyncio.sleep(delay)
            return self._fail(error, host)

    async def _fetch(self, url: str, params: Any, headers: Any) -> httpx.Response:
        client = self._get_client()
        for _ in range(4):
            async with client.stream("GET", url, params=params, headers=headers) as response:
                if response.is_redirect and response.next_request is not None:
                    url, params = str(response.next_request.url), None
                    self._check_host(url)  # a redirect may not leave the allow-list
                    continue
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ProviderError(f"{self.provider}: response larger than {MAX_BYTES >> 20} MB")
                    chunks.append(chunk)
                clean = {k: v for k, v in response.headers.items() if k.lower() != "content-encoding"}
                return httpx.Response(response.status_code, headers=clean, content=b"".join(chunks),
                                      request=response.request)
        raise ProviderError(f"{self.provider}: too many redirects")

    def _fail(self, error: str, host: Health) -> httpx.Response:
        for h in (self.health, host):
            h.failure(error)
        raise ProviderUnavailable(f"{self.provider}: {error}")

    async def json(self, url: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
        response = await self.get(url, params, **kw)
        try:
            return response.json()
        except ValueError as exc:
            self.health.failure("invalid JSON")
            raise ProviderError(f"{self.provider}: response was not valid JSON") from exc

    async def text(self, url: str, params: dict[str, Any] | None = None, **kw: Any) -> str:
        return (await self.get(url, params, **kw)).text

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    if raw.isdigit():
        return float(raw)
    try:
        return max(0.0, (email.utils.parsedate_to_datetime(raw) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None
