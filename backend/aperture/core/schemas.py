"""Unified data model shared by providers, storage, analytics and the interface."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class AssetClass(StrEnum):
    EQUITY = "equity"
    ETF = "etf"
    INDEX = "index"
    FX = "fx"
    COMMODITY = "commodity"
    CRYPTO = "crypto"
    RATE = "rate"
    MACRO = "macro"
    IMPORTED = "imported"


class Freshness(StrEnum):
    """How current a number is. The interface must show this and may never upgrade it."""

    STREAMING = "streaming"
    NEAR_REALTIME = "near-real-time"
    DELAYED = "delayed"
    END_OF_DAY = "end-of-day"
    HISTORICAL = "historical"
    ESTIMATED = "estimated"
    DERIVED = "derived"


class Provenance(BaseModel):
    provider: str
    dataset: str = ""
    url: str = ""
    licence: str = ""
    observed_at: datetime | None = None
    retrieved_at: datetime = Field(default_factory=utcnow)
    freshness: Freshness = Freshness.HISTORICAL
    note: str = ""


class Instrument(BaseModel):
    id: str  # canonical, e.g. "crypto:BTC", "equity:US:AAPL", "fx:EURUSD"
    symbol: str  # what the user types
    name: str
    asset_class: AssetClass
    currency: str = "USD"
    unit: str = ""
    exchange: str = ""
    country: str = ""
    sector: str = ""
    industry: str = ""
    refs: dict[str, str] = Field(default_factory=dict)  # provider id -> provider symbol
    aliases: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class Quote(BaseModel):
    instrument_id: str
    last: float
    bid: float | None = None
    ask: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    previous_close: float | None = None
    volume: float | None = None
    provenance: Provenance


class NewsItem(BaseModel):
    url: str
    headline: str
    publisher: str
    published_at: datetime
    retrieved_at: datetime = Field(default_factory=utcnow)
    summary: str = ""
    author: str = ""
    language: str = "en"
    country: str = ""
    source_type: str = "media"  # media | official | regulatory | company | aggregator
    topics: list[str] = Field(default_factory=list)
    instruments: list[str] = Field(default_factory=list)
    sentiment: float | None = None
    provider: str = ""


class Document(BaseModel):
    id: str
    title: str
    kind: str  # 10-K, 10-Q, 8-K, note, upload...
    text: str
    url: str = ""
    entity: str = ""  # symbol it belongs to
    period: str = ""
    published_at: datetime | None = None
    provider: str = ""
    licence: str = ""


class Fact(BaseModel):
    """One reported financial-statement value, exactly as filed."""

    entity: str
    concept: str
    label: str = ""
    unit: str
    start: str | None = None
    end: str
    value: float
    form: str = ""
    fiscal_year: int | None = None
    fiscal_period: str = ""
    filed: str = ""
    accession: str = ""


class DatasetInfo(BaseModel):
    id: str
    name: str
    description: str
    provider: str
    asset_classes: list[str] = Field(default_factory=list)
    coverage: str = ""
    frequency: str = ""
    latency: str = ""
    units: str = ""
    licence: str = ""
    source_url: str = ""
    requires_key: bool = False
    restrictions: str = ""
    used_by: list[str] = Field(default_factory=list)
