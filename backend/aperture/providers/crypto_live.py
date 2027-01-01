"""Public exchange REST endpoints: spot quotes, books, derivatives and options."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pandas as pd

from ..core.errors import ProviderError
from ..core.schemas import AssetClass, DatasetInfo, Freshness, Quote, utcnow
from .base import Provider, ProviderInfo


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


class CoinbaseProvider(Provider):
    info = ProviderInfo(
        id="coinbase", name="Coinbase Exchange", url="https://docs.cdp.coinbase.com/exchange",
        licence="Coinbase market data terms", terms_url="https://www.coinbase.com/legal/market_data",
        redistribution="personal", limits="10 requests/s per IP (public)", notes="Raw data must not be redistributed.")
    hosts = ("api.exchange.coinbase.com",)
    per_second, burst, freshness = 6, 6, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="coinbase.market", name="USD spot quotes, candles and books", provider="coinbase",
                            description="REST and WebSocket public market data.", asset_classes=["crypto"], frequency="streaming",
                            latency="seconds", units="USD", licence="Coinbase market data terms",
                            source_url="https://docs.cdp.coinbase.com/exchange", restrictions="Personal use; no redistribution",
                            used_by=["Q", "BOOK", "GP", "XVEN"])]
    BASE = "https://api.exchange.coinbase.com"

    def supports_quote(self, inst):
        return self.id in inst.refs

    async def quote(self, inst):
        product = inst.refs[self.id]
        t = await self.http.json(f"{self.BASE}/products/{product}/ticker")
        s = await self.http.json(f"{self.BASE}/products/{product}/stats")
        return Quote(instrument_id=inst.id, last=float(t["price"]), bid=_f(t.get("bid")), ask=_f(t.get("ask")),
                     open=_f(s.get("open")), high=_f(s.get("high")), low=_f(s.get("low")), previous_close=_f(s.get("open")),
                     volume=_f(s.get("volume")),
                     provenance=self.provenance(f"{product} ticker", self.BASE, t.get("time"), note="Change is versus 24h ago"))

    async def day(self, instruments) -> list[dict]:
        """The last 24 hours of every listed coin, in one request. Traded value is the coin volume at the last price."""
        all_stats = await self.http.json(f"{self.BASE}/products/stats")
        out = []
        for inst in instruments:
            s = (all_stats.get(inst.refs.get(self.id, "")) or {}).get("stats_24hour") or {}
            last, first, volume = _f(s.get("last")), _f(s.get("open")), _f(s.get("volume"))
            if last and volume:
                out.append({"id": inst.symbol, "label": inst.symbol, "sub": inst.name, "size": last * volume, "value": last / first - 1 if first else None})
        if not out:
            raise ProviderError("coinbase: no 24-hour statistics")
        return out

    async def bars(self, inst, start=None):
        product, end = inst.refs[self.id], utcnow()
        since = pd.Timestamp(start or end - timedelta(days=900)).to_pydatetime().replace(tzinfo=UTC)
        rows: list = []
        while end > since and len(rows) < 3000:
            begin = max(since, end - timedelta(days=299))
            page = await self.http.json(f"{self.BASE}/products/{product}/candles",
                                        {"granularity": 86400, "start": begin.isoformat(), "end": end.isoformat()})
            if not page:
                break
            rows, end = rows + page, begin - timedelta(days=1)
        if not rows:
            raise ProviderError(f"coinbase: no candles for {product}")
        df = pd.DataFrame(rows, columns=["t", "low", "high", "open", "close", "volume"])
        df.index = pd.to_datetime(df.pop("t"), unit="s")
        return self.result(df, f"{product} 1d", self.BASE, note="UTC day; the last candle is still forming")

    async def book(self, inst, depth: int = 25) -> dict:
        product = inst.refs[self.id]
        d = await self.http.json(f"{self.BASE}/products/{product}/book", {"level": 2})
        side = lambda rows: [[float(p), float(q)] for p, q, *_ in rows[:depth]]  # noqa: E731
        return {"bids": side(d["bids"]), "asks": side(d["asks"]),
                "provenance": self.provenance(f"{product} book L2", self.BASE, d.get("time") or utcnow())}


class KrakenProvider(Provider):
    info = ProviderInfo(
        id="kraken", name="Kraken", url="https://docs.kraken.com/api", licence="Kraken terms of service",
        terms_url="https://www.kraken.com/legal", redistribution="personal", limits="about 1 request/s (public)",
        notes="Also lists tokenised US equities. Those trade on Kraken, not on a stock exchange, and can deviate from the listed share.")
    hosts = ("api.kraken.com",)
    per_second, burst, freshness = 1, 4, Freshness.NEAR_REALTIME
    datasets = [
        DatasetInfo(id="kraken.market", name="USD spot quotes and candles", provider="kraken", description="Up to 720 daily candles.",
                    asset_classes=["crypto"], frequency="streaming", latency="seconds", units="USD",
                    licence="Kraken terms of service", source_url="https://docs.kraken.com/api", restrictions="Personal use", used_by=["Q", "GP", "XVEN"]),
        DatasetInfo(id="kraken.xstocks", name="Tokenised US equities", provider="kraken",
                    description="Proxy prices for selected US shares and ETFs. A tracking token, not the listed security.",
                    asset_classes=["equity", "etf"], frequency="streaming", latency="seconds", units="USD",
                    licence="Kraken terms of service", source_url="https://www.kraken.com/xstocks",
                    restrictions="Personal use; tokens are unavailable to some residents, market data is public", used_by=["Q", "GP"])]
    BASE = "https://api.kraken.com/0/public"

    def _pair(self, inst) -> tuple[str, dict]:
        ref = inst.refs.get(self.id)
        if ref:
            return ref, {"pair": ref}
        pair = f"{inst.symbol}x/USD"
        return pair, {"pair": pair, "asset_class": "tokenized_asset"}

    def _token(self, inst) -> bool:
        return inst.asset_class in (AssetClass.EQUITY, AssetClass.ETF) and inst.country == "US"

    def supports_bars(self, inst):
        return self.id in inst.refs or self._token(inst)

    supports_quote = supports_bars

    async def _call(self, path: str, params: dict) -> dict:
        d = await self.http.json(f"{self.BASE}/{path}", params)
        if d.get("error"):
            raise ProviderError(f"kraken: {'; '.join(d['error'])}")
        return d["result"]

    def _note(self, inst) -> str:
        return "PROXY: tokenised share on Kraken, not the exchange-listed price" if self._token(inst) else ""

    async def quote(self, inst):
        pair, params = self._pair(inst)
        r = next(iter((await self._call("Ticker", params)).values()))
        return Quote(instrument_id=inst.id, last=float(r["c"][0]), bid=_f(r["b"][0]), ask=_f(r["a"][0]), open=_f(r["o"]),
                     high=_f(r["h"][1]), low=_f(r["l"][1]), previous_close=_f(r["o"]), volume=_f(r["v"][1]),
                     provenance=self.provenance(f"{pair} ticker", self.BASE, utcnow(),
                                                note=self._note(inst) or "Change is versus 00:00 UTC"))

    async def bars(self, inst, start=None):
        pair, params = self._pair(inst)
        res = await self._call("OHLC", {**params, "interval": 1440})
        rows = next(v for k, v in res.items() if k != "last")
        df = pd.DataFrame([r[:7] for r in rows], columns=["t", "open", "high", "low", "close", "vwap", "volume"])
        df.index = pd.to_datetime(df.pop("t"), unit="s")
        return self.result(df.drop(columns="vwap"), f"{pair} 1d", self.BASE, note=self._note(inst) or "UTC day; last candle is still forming")


class OkxProvider(Provider):
    info = ProviderInfo(
        id="okx", name="OKX", url="https://www.okx.com/docs-v5", licence="OKX API agreement",
        terms_url="https://www.okx.com/help/okx-api-agreement", redistribution="personal", limits="20 requests / 2 s",
        notes="Public derivatives data. Not reachable from every country.")
    hosts = ("www.okx.com",)
    per_second, burst, freshness = 5, 5, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="okx.swaps", name="Perpetual swap state", provider="okx", description="Funding, mark price and open interest.",
                            asset_classes=["crypto"], frequency="streaming", latency="seconds", units="USDT", licence="OKX API agreement",
                            source_url="https://www.okx.com/docs-v5", restrictions="Personal use", used_by=["FUND"])]
    BASE = "https://www.okx.com/api/v5"

    async def swap(self, inst) -> dict:
        swap = f"{inst.symbol}-USDT-SWAP"
        out = {}
        for name, path, params in (("funding", "public/funding-rate", {"instId": swap}),
                                   ("oi", "public/open-interest", {"instType": "SWAP", "instId": swap}),
                                   ("ticker", "market/ticker", {"instId": swap}),
                                   ("index", "market/index-tickers", {"instId": f"{inst.symbol}-USDT"})):
            d = await self.http.json(f"{self.BASE}/{path}", params)
            if d.get("code") != "0" or not d.get("data"):
                raise ProviderError(f"okx: {d.get('msg') or 'no data'}")
            out[name] = d["data"][0]
        last, index = float(out["ticker"]["last"]), float(out["index"]["idxPx"])
        return {"last": last, "index": index, "basis_bps": (last / index - 1) * 1e4,
                "funding_pct": float(out["funding"]["fundingRate"]) * 100,
                "next_funding": datetime.fromtimestamp(int(out["funding"]["fundingTime"]) / 1000, UTC),
                "oi_usd": _f(out["oi"].get("oiUsd")) or float(out["oi"]["oiCcy"]) * last,
                "provenance": self.provenance(swap, self.BASE, utcnow())}


class DeribitProvider(Provider):
    info = ProviderInfo(
        id="deribit", name="Deribit", url="https://docs.deribit.com", licence="Deribit terms of service",
        terms_url="https://www.deribit.com/kb/terms-of-service", redistribution="personal", limits="about 5 requests/s sustained",
        notes="The only comprehensive options chain available free without a key; BTC and ETH.")
    hosts = ("www.deribit.com",)
    per_second, burst, freshness = 2, 4, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="deribit.options", name="BTC and ETH option chains", provider="deribit",
                            description="Mark price, IV, open interest and volume for every listed option; DVOL index.",
                            asset_classes=["crypto"], frequency="streaming", latency="seconds", units="IV %, OI in coin",
                            licence="Deribit terms of service", source_url="https://docs.deribit.com", restrictions="Personal use",
                            used_by=["OMON", "VOLS", "TERM"])]
    BASE = "https://www.deribit.com/api/v2/public"
    refresh_hours = 2

    async def chain(self, currency: str) -> tuple[pd.DataFrame, object]:
        d = await self.http.json(f"{self.BASE}/get_book_summary_by_currency", {"currency": currency, "kind": "option"})
        rows = []
        for r in d.get("result", []):
            _, expiry, strike, kind = r["instrument_name"].split("-")
            rows.append({"name": r["instrument_name"], "expiry": pd.to_datetime(expiry, format="%d%b%y") + pd.Timedelta(hours=8),
                         "strike": float(strike.replace("d", ".")), "type": kind, "iv": _f(r.get("mark_iv")),
                         "bid": _f(r.get("bid_price")), "ask": _f(r.get("ask_price")), "mark": _f(r.get("mark_price")),
                         "oi": _f(r.get("open_interest")) or 0.0, "volume": _f(r.get("volume")) or 0.0,
                         "underlying": _f(r.get("underlying_price"))})
        if not rows:
            raise ProviderError(f"deribit: no options listed for {currency}")
        return pd.DataFrame(rows), self.provenance(f"{currency} option summary", self.BASE, utcnow())

    async def futures(self, currency: str) -> tuple[pd.DataFrame, object]:
        d = await self.http.json(f"{self.BASE}/get_book_summary_by_currency", {"currency": currency, "kind": "future"})
        rows = [{"name": r["instrument_name"], "expiry": None if "PERP" in r["instrument_name"] else
                 pd.to_datetime(r["instrument_name"].split("-")[1], format="%d%b%y") + pd.Timedelta(hours=8),
                 "mark": _f(r.get("mark_price")), "index": _f(r.get("estimated_delivery_price")), "oi": _f(r.get("open_interest")),
                 "volume_usd": _f(r.get("volume_usd"))} for r in d.get("result", [])]
        return pd.DataFrame(rows), self.provenance(f"{currency} futures summary", self.BASE, utcnow())

    async def bars(self, inst, start=None):
        end = utcnow()
        since = pd.Timestamp(start or end - timedelta(days=990))
        since = since.tz_localize("UTC") if since.tzinfo is None else since
        d = await self.http.json(f"{self.BASE}/get_volatility_index_data", {
            "currency": inst.refs[self.id], "start_timestamp": int(since.timestamp() * 1000),
            "end_timestamp": int(end.timestamp() * 1000), "resolution": "1D"})
        df = pd.DataFrame(d["result"]["data"], columns=["t", "open", "high", "low", "close"])
        df.index = pd.to_datetime(df.pop("t"), unit="ms")
        return self.result(df, f"DVOL {inst.refs[self.id]}", self.BASE, note="30-day implied volatility index")
