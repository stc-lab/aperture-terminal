"""Connector contract. A provider declares what it is allowed to do, then implements what it can."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

import httpx
import pandas as pd

from ..config import Credentials, Settings
from ..core.errors import MissingKey, ProviderError
from ..core.http import HttpClient
from ..core.schemas import DatasetInfo, Freshness, Instrument, Provenance, Quote


@dataclass
class BarsResult:
    """Prices or observations indexed by naive-UTC timestamps. Observation series only fill ``close``."""

    df: pd.DataFrame
    provenance: Provenance
    frequency: str = "daily"


@dataclass
class ProviderInfo:
    id: str
    name: str
    url: str
    licence: str
    terms_url: str
    redistribution: str  # "public-domain" | "open" | "attribution" | "non-commercial" | "personal" | "restricted"
    attribution: str = ""
    key_id: str | None = None
    key_signup: str = ""
    limits: str = ""
    persist: bool = True  # False: terms forbid local caching, so data stays in memory only
    default_enabled: bool = True
    notes: str = ""


class Provider:
    info: ClassVar[ProviderInfo]
    hosts: ClassVar[tuple[str, ...]] = ()
    per_second: ClassVar[float] = 2.0
    burst: ClassVar[int] = 2
    concurrency: ClassVar[int] = 6
    datasets: ClassVar[list[DatasetInfo]] = []
    freshness: ClassVar[Freshness] = Freshness.END_OF_DAY
    refresh_hours: ClassVar[float] = 6.0

    def __init__(self, settings: Settings, credentials: Credentials,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.settings, self.credentials = settings, credentials
        self.http = HttpClient(self.info.id, self.hosts, self.per_second, self.burst, concurrency=self.concurrency,
                               headers=self.request_headers(), transport=transport, offline=settings.offline)

    def request_headers(self) -> dict[str, str]:
        return {}

    @property
    def id(self) -> str:
        return self.info.id

    @property
    def key(self) -> str:
        if not self.info.key_id:
            return ""
        value = self.credentials.get(self.info.key_id)
        if not value:
            raise MissingKey(f"{self.info.name} needs your own free key. Add it in SET (Settings), or use {self.info.key_signup}")
        return value

    @property
    def configured(self) -> bool:
        return not self.info.key_id or bool(self.credentials.get(self.info.key_id))

    @property
    def closed(self) -> bool:
        """Browser edition only: whether every address of this provider refuses web pages."""
        check = getattr(self.http.transport, "closed", None)
        return bool(check) and all(map(check, self.hosts))

    # -- capabilities ---------------------------------------------------------------------------------
    def supports_bars(self, inst: Instrument) -> bool:
        return self.id in inst.refs

    def supports_quote(self, inst: Instrument) -> bool:
        return False

    def resolve(self, symbol: str) -> Instrument | None:
        """Turn a provider-specific code (e.g. ``FRED:DGS10``) into an instrument, if recognised."""
        return None

    async def bars(self, inst: Instrument, start: datetime | None = None) -> BarsResult:
        raise ProviderError(f"{self.id} does not serve history")

    async def quote(self, inst: Instrument) -> Quote:
        raise ProviderError(f"{self.id} does not serve quotes")

    # -- helpers --------------------------------------------------------------------------------------
    def provenance(self, dataset: str, url: str, observed: Any = None, freshness: Freshness | None = None,
                   note: str = "", fetched: str = "") -> Provenance:
        """``fetched`` is the address the data came from, when it differs from the page shown as its source."""
        when = pd.Timestamp(observed).to_pydatetime() if observed is not None else None
        if when is not None and when.tzinfo is None:
            from datetime import UTC
            when = when.replace(tzinfo=UTC)
        out = Provenance(provider=self.id, dataset=dataset, url=url, licence=self.info.licence, observed_at=when,
                         freshness=freshness or self.freshness, note=note)
        copied_at = getattr(self.http.transport, "copied_at", None)  # only the browser edition has one
        if copied_at and (at := copied_at(fetched or url)):
            out.retrieved_at = at
            out.note = f"{note}{'. ' if note else ''}Read from this site's copy of the source, made {at:%d %b %Y %H:%M} UTC"
        return out

    def result(self, series: pd.Series | pd.DataFrame, dataset: str, url: str, frequency: str = "daily",
               note: str = "", freshness: Freshness | None = None) -> BarsResult:
        df = series.to_frame("close") if isinstance(series, pd.Series) else series
        df = df.apply(pd.to_numeric, errors="coerce")
        df.index = pd.DatetimeIndex(df.index)
        if df.index.tz is not None:
            df.index = df.index.tz_convert("UTC").tz_localize(None)
        df = df[df.index.notna()].dropna(subset=["close"]).sort_index()
        df.index.name = "ts"
        if df.empty:
            raise ProviderError(f"{self.id}: no observations returned for {dataset}")
        return BarsResult(df, self.provenance(dataset, url, df.index[-1], freshness, note), frequency)

    async def close(self) -> None:
        await self.http.close()


@dataclass
class ProviderSet:
    """All connectors, addressable by id, with the preference order used for fallback."""

    items: dict[str, Provider] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)

    def add(self, provider: Provider) -> None:
        self.items[provider.id] = provider
        if not provider.info.default_enabled:
            self.disabled.add(provider.id)

    def __getitem__(self, key: str) -> Any:
        return self.items[key]

    def active(self) -> list[Provider]:
        return [p for p in self.items.values() if p.id not in self.disabled]

    async def close(self) -> None:
        for p in self.items.values():
            await p.close()
