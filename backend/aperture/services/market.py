"""History, quotes and aligned frames. The one path by which analytics obtain market data."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..core import quality
from ..core.errors import ApertureError, InsufficientData, NotFound, ProviderError
from ..core.schemas import AssetClass, Freshness, Instrument, Provenance, Quote, utcnow
from ..providers.base import BarsResult, Provider, ProviderSet
from ..providers.catalog import CURRENCIES, HISTORY_ORDER, QUOTE_ORDER, fx
from ..storage.app import AppStore
from ..storage.market import MarketStore

log = logging.getLogger(__name__)
FREQ_RANK = {"daily": 0, "weekly": 1, "monthly": 2, "quarterly": 3, "annual": 4}
RESAMPLE = {"weekly": "W-FRI", "monthly": "ME", "quarterly": "QE", "annual": "YE"}
ADJUSTED = {"tiingo", "twelvedata"}  # past values are restated after corporate actions


@dataclass
class History:
    inst: Instrument
    df: pd.DataFrame
    provenance: Provenance
    frequency: str
    quality: quality.QualityReport
    warnings: list[str] = field(default_factory=list)

    @property
    def close(self) -> pd.Series:
        return self.df["close"].rename(self.inst.symbol)

    @property
    def persistable(self) -> bool:
        return self.provenance.provider != "fred"


@dataclass
class Frame:
    """Closing values of several instruments on common dates, with everything needed to explain them."""

    prices: pd.DataFrame
    returns: pd.DataFrame
    histories: dict[str, History]
    frequency: str
    warnings: list[str]

    @property
    def periods_per_year(self) -> float:
        return annualisation(self.returns.index, self.frequency)

    @property
    def provenance(self) -> list[Provenance]:
        return [h.provenance for h in self.histories.values()]


def annualisation(index: pd.Index, frequency: str = "daily") -> float:
    fixed = {"weekly": 52.0, "monthly": 12.0, "quarterly": 4.0, "annual": 1.0}
    if frequency in fixed:
        return fixed[frequency]
    if len(index) < 20:
        return 252.0
    days = (index[-1] - index[0]).days or 1
    return 365.0 if len(index) / days > 0.9 else 252.0


def is_difference_series(inst: Instrument) -> bool:
    """Yields, spreads, funding and stress indices change by differences; prices change by ratios."""
    return inst.asset_class == AssetClass.RATE or inst.unit.startswith("%") or inst.id.startswith("index:FSI") or inst.id == "index:OFRFSI"


def to_returns(inst: Instrument, close: pd.Series) -> tuple[pd.Series, str | None]:
    if is_difference_series(inst):
        return close.diff() / 100, None
    positive = close.where(close > 0)
    note = None
    if positive.isna().sum() > close.isna().sum():
        note = f"{inst.symbol}: returns undefined around non-positive prices and left missing"
    if positive.notna().sum() < 2:
        return close.diff(), f"{inst.symbol}: non-positive series, using differences"
    return positive / positive.shift(1) - 1, note


class MarketService:
    def __init__(self, store: MarketStore, app: AppStore, providers: ProviderSet):
        self.store, self.app, self.providers = store, app, providers
        self._locks: dict[str, asyncio.Lock] = {}
        self._memory: dict[str, tuple[float, BarsResult]] = {}
        self._failed: dict[tuple[str, str], tuple[float, str]] = {}
        self._quotes: dict[str, tuple[float, Quote]] = {}
        self.live_ticks: dict[str, Quote] = {}

    # -- identity -------------------------------------------------------------------------------------
    def resolve(self, symbol: str) -> Instrument:
        symbol = symbol.strip()
        inst = self.app.instrument(symbol)
        if inst:
            return inst
        pair = symbol.upper().replace("/", "")
        if len(pair) == 6 and pair[:3] in CURRENCIES and pair[3:] in CURRENCIES and pair[:3] != pair[3:]:
            return fx(pair)
        for p in self.providers.items.values():
            inst = p.resolve(symbol)
            if inst:
                return inst
        near = ", ".join(i.symbol for i in self.app.search_instruments(symbol, 4))
        raise NotFound(f"Unknown security {symbol!r}." + (f" Did you mean {near}?" if near else " Try the search box."))

    # -- history --------------------------------------------------------------------------------------
    def _candidates(self, inst: Instrument) -> list[Provider]:
        preferred = self.app.get("settings", "sources", {}).get(inst.asset_class)
        order = ([preferred] if preferred else []) + [p for p in HISTORY_ORDER if p != preferred]
        extra = [p for p in self.providers.items if p not in order]
        return [p for pid in [*order, *extra] if (p := self.providers.items.get(pid)) and p.id not in self.providers.disabled
                and p.supports_bars(inst) and p.configured]

    async def history(self, symbol: str | Instrument, years: float | None = None) -> History:
        inst = symbol if isinstance(symbol, Instrument) else self.resolve(symbol)
        async with self._locks.setdefault(inst.id, asyncio.Lock()):
            hist = await self._history(inst)
        if years:
            cut = hist.df.index[-1] - pd.Timedelta(days=365.25 * years)
            hist = History(inst, hist.df[hist.df.index >= cut], hist.provenance, hist.frequency, hist.quality, hist.warnings)
        return hist

    async def _history(self, inst: Instrument) -> History:
        """The first source that answers with current data, or failing that the freshest answer."""
        warnings: list[str] = []
        old: list[History] = []  # sources that answered but have stopped updating
        stored = {s[0]: s for s in await asyncio.to_thread(self.store.sources, inst.id)}
        if "user_import" in stored:
            return await self._from_store(inst, "user_import", warnings)
        candidates = self._candidates(inst)
        for p in candidates:
            mem = self._memory.get(f"{p.id}:{inst.id}")
            if mem and time.monotonic() - mem[0] < 3600:
                hist = self._wrap(inst, mem[1], warnings)
                if not hist.quality.stale_days:
                    return hist
                old.append(hist)
                continue
            sync = await asyncio.to_thread(self.store.last_sync, f"hist:{inst.id}:{p.id}")
            if sync and p.id in stored and (utcnow().replace(tzinfo=None) - sync[1]).total_seconds() < p.refresh_hours * 3600:
                hist = await self._from_store(inst, p.id, warnings)
                if not hist.quality.stale_days:
                    return hist
                old.append(hist)
                continue
            failed = self._failed.get((inst.id, p.id))
            if failed and time.monotonic() - failed[0] < 300:
                warnings.append(failed[1])
                continue
            try:
                result = await self._sync(inst, p, stored.get(p.id))
            except ApertureError as exc:
                self._failed[(inst.id, p.id)] = (time.monotonic(), str(exc))
                warnings.append(str(exc))
            except (KeyError, ValueError, TypeError, IndexError) as exc:
                log.exception("%s returned an unexpected payload for %s", p.id, inst.id)
                message = f"{p.id}: unexpected response format ({type(exc).__name__})"
                self._failed[(inst.id, p.id)] = (time.monotonic(), message)
                warnings.append(message)
            else:
                hist = result if isinstance(result, History) else self._wrap(inst, result, warnings)
                if not hist.quality.stale_days:
                    return hist
                old.append(hist)
        if old:
            best = max(old, key=lambda h: h.df.index[-1])
            best.warnings = [*warnings, f"{inst.symbol} is out of date: no available source has data after {best.df.index[-1]:%d %b %Y}"]
            return best
        if stored:
            best = max(stored.values(), key=lambda s: s[3])
            return await self._from_store(inst, best[0], [*warnings, "Providers unavailable: showing the last locally stored data"])
        if warnings:
            raise ProviderError(f"No history for {inst.symbol}. " + "; ".join(warnings))
        hint = " Add a free Twelve Data or Tiingo key in SET, or import a CSV with IMPORT." if inst.asset_class in (AssetClass.EQUITY, AssetClass.ETF) else ""
        raise ProviderError(f"No enabled source serves history for {inst.symbol}.{hint}")

    async def _sync(self, inst: Instrument, p: Provider, stored: tuple | None) -> BarsResult | History:
        start = (pd.Timestamp(stored[3]) - pd.Timedelta(days=12)).to_pydatetime() if stored else None
        result = await p.bars(inst, start)
        if not p.info.persist:
            self._memory[f"{p.id}:{inst.id}"] = (time.monotonic(), result)
            return result
        if stored and p.id in ADJUSTED:
            old = await asyncio.to_thread(self.store.bars, inst.id, p.id, pd.Timestamp(start))
            check = quality.compare_sources(result.df["close"].iloc[:-1], old["close"], 0.001)
            if check["breaches"]:
                log.info("%s restated %s; reloading full history", p.id, inst.id)
                result = await p.bars(inst, None)
        df, dup = quality.clean_frame(result.df)
        await asyncio.to_thread(self.store.upsert_bars, inst.id, p.id, df)
        detail = f"{result.frequency}|{dup}|{result.provenance.freshness}|{result.provenance.dataset}|{result.provenance.url}|{result.provenance.note}"
        await asyncio.to_thread(self.store.mark_sync, f"hist:{inst.id}:{p.id}", p.id, detail)
        return await self._from_store(inst, p.id, [])

    async def _from_store(self, inst: Instrument, source: str, warnings: list[str]) -> History:
        df = await asyncio.to_thread(self.store.bars, inst.id, source)
        sync = await asyncio.to_thread(self.store.last_sync, f"hist:{inst.id}:{source}")
        freq, dup, fresh, dataset, url, note = (sync[2].split("|", 5) if sync else ["daily", "0", "historical", "", "", ""])
        provider = self.providers.items.get(source)
        prov = Provenance(provider=source, dataset=dataset, url=url, licence=provider.info.licence if provider else "User-provided",
                          observed_at=df.index[-1].tz_localize("UTC").to_pydatetime(), freshness=Freshness(fresh), note=note,
                          retrieved_at=sync[1].replace(tzinfo=utcnow().tzinfo) if sync else utcnow())
        return self._wrap(inst, BarsResult(df, prov, freq), warnings, int(dup))

    def _wrap(self, inst: Instrument, r: BarsResult, warnings: list[str], dup: int = 0) -> History:
        report = quality.inspect(r.df, r.frequency, duplicates=dup, trades_weekends=inst.asset_class == AssetClass.CRYPTO)
        return History(inst, r.df, r.provenance, r.frequency, report, warnings)

    async def frame(self, symbols: list[str], years: float | None = 3, min_rows: int = 30) -> Frame:
        """Load several histories concurrently and align them on common dates, coarsening if needed."""
        unique = list(dict.fromkeys(s for s in symbols if s))
        if not unique:
            raise InsufficientData("No securities given")
        if len(unique) > 60:
            raise InsufficientData("At most 60 securities per analysis")
        sem = asyncio.Semaphore(6)

        async def one(s: str):
            async with sem:
                try:
                    return await self.history(s)
                except ApertureError as exc:
                    return exc

        got = await asyncio.gather(*(one(s) for s in unique))
        warnings = [str(g) for g in got if isinstance(g, Exception)]
        hist = {g.inst.symbol: g for g in got if isinstance(g, History)}
        if not hist:
            raise ProviderError("; ".join(warnings))
        freq = max((h.frequency for h in hist.values()), key=lambda f: FREQ_RANK.get(f, 0))
        columns = {}
        for sym, h in hist.items():
            s = h.close.dropna()
            s.index = s.index.normalize()
            s = s[~s.index.duplicated(keep="last")]
            if freq != "daily":
                s = s.resample(RESAMPLE[freq]).last()
            columns[sym] = s
            warnings += [f"{sym}: {w}" for w in h.warnings]
            if h.quality.stale_days:
                warnings.append(f"{sym}: {h.quality.issues[0]}")
        if freq != "daily" and any(h.frequency == "daily" for h in hist.values()):
            warnings.append(f"Mixed frequencies: every series was reduced to {freq} period-end values")
        prices = pd.concat(columns, axis=1, join="inner" if len(columns) > 1 else "outer").dropna()
        if years and len(prices):
            prices = prices[prices.index >= prices.index[-1] - pd.Timedelta(days=365.25 * years)]
        returns = {}
        for sym in prices:
            returns[sym], note = to_returns(hist[sym].inst, prices[sym])
            if note:
                warnings.append(note)
        rets = pd.DataFrame(returns).dropna()
        if len(rets) < min_rows:
            raise InsufficientData(f"Only {len(rets)} common observations; need at least {min_rows}. " + "; ".join(warnings))
        return Frame(prices, rets, hist, freq, warnings)

    # -- quotes ---------------------------------------------------------------------------------------
    async def quote(self, symbol: str | Instrument) -> Quote:
        """Live quote if one is available, otherwise the last stored close, labelled as what it is."""
        inst = symbol if isinstance(symbol, Instrument) else self.resolve(symbol)
        tick = self.live_ticks.get(inst.id)
        if tick and tick.provenance.observed_at and (utcnow() - tick.provenance.observed_at).total_seconds() < 30:
            return tick
        hit = self._quotes.get(inst.id)
        if hit and time.monotonic() - hit[0] < 8:
            return hit[1]
        for pid in QUOTE_ORDER:
            p = self.providers.items.get(pid)
            if p is None or pid in self.providers.disabled or not p.supports_quote(inst) or p.http.health.state == "DOWN":
                continue
            failed = self._failed.get((inst.id, pid + ":quote"))
            if failed and time.monotonic() - failed[0] < 300:
                continue
            try:
                q = await p.quote(inst)
            except (ApertureError, KeyError, ValueError, StopIteration) as exc:
                self._failed[(inst.id, pid + ":quote")] = (time.monotonic(), str(exc))
            else:
                self._quotes[inst.id] = (time.monotonic(), q)
                return q
        h = await self.history(inst)
        close = h.df["close"].dropna()
        last = h.df.iloc[-1]
        val = lambda k: float(last[k]) if k in last and np.isfinite(last[k]) else None  # noqa: E731
        return Quote(instrument_id=inst.id, last=float(close.iloc[-1]), open=val("open"), high=val("high"), low=val("low"),
                     previous_close=float(close.iloc[-2]) if len(close) > 1 else None, volume=val("volume"), provenance=h.provenance)
