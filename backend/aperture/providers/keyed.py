"""Optional equity price connectors. Each needs the user's own free key and stays off until one is set."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from ..core.errors import ProviderError
from ..core.schemas import AssetClass, DatasetInfo, utcnow
from .base import Provider, ProviderInfo


class _EquityKeyed(Provider):
    def supports_bars(self, inst):
        return self.configured and inst.asset_class in (AssetClass.EQUITY, AssetClass.ETF) and inst.country == "US"


class TwelveDataProvider(_EquityKeyed):
    info = ProviderInfo(id="twelvedata", name="Twelve Data", url="https://twelvedata.com", licence="Twelve Data terms, personal use on the free plan",
                        terms_url="https://twelvedata.com/terms", redistribution="personal", key_id="twelvedata", key_signup="https://twelvedata.com/register",
                        limits="8 requests/minute, 800/day on the free plan")
    hosts = ("api.twelvedata.com",)
    per_second, burst = 8 / 60, 8
    datasets = [DatasetInfo(id="twelvedata.daily", name="US equity daily bars", provider="twelvedata", description="Split-adjusted daily OHLCV.",
                            asset_classes=["equity", "etf"], coverage="up to 5,000 bars", frequency="daily", latency="end of day", units="USD", licence="Personal use",
                            source_url="https://twelvedata.com/docs", requires_key=True, restrictions="No redistribution", used_by=["GP", "EQS", "PORT", "FACT"])]

    async def bars(self, inst, start=None):
        d = await self.http.json("https://api.twelvedata.com/time_series", {"symbol": inst.symbol, "interval": "1day", "outputsize": 5000, "apikey": self.key,
                                                                          **({"start_date": f"{pd.Timestamp(start):%Y-%m-%d}"} if start else {})})
        if d.get("status") == "error" or "values" not in d:
            raise ProviderError(f"twelvedata: {str(d.get('message', 'no data'))[:160]}")
        df = pd.DataFrame(d["values"])
        df.index = pd.to_datetime(df.pop("datetime"))
        return self.result(df, f"{inst.symbol} 1day", self.info.url, note="Split-adjusted, not dividend-adjusted")


class TiingoProvider(_EquityKeyed):
    info = ProviderInfo(id="tiingo", name="Tiingo", url="https://www.tiingo.com", licence="Tiingo terms, internal personal use", terms_url="https://www.tiingo.com/about/terms",
                        redistribution="personal", key_id="tiingo", key_signup="https://www.tiingo.com/account/api/token", limits="see your Tiingo account page")
    hosts = ("api.tiingo.com",)
    per_second, burst = 0.2, 10
    datasets = [DatasetInfo(id="tiingo.daily", name="US equity daily bars", provider="tiingo", description="Dividend- and split-adjusted OHLCV.",
                            asset_classes=["equity", "etf"], coverage="1962-", frequency="daily", latency="end of day", units="USD", licence="Personal use",
                            source_url="https://www.tiingo.com/documentation/end-of-day", requires_key=True, restrictions="No redistribution", used_by=["GP", "EQS", "PORT", "FACT"])]

    async def bars(self, inst, start=None):
        since = pd.Timestamp(start) if start else pd.Timestamp(utcnow() - timedelta(days=365 * 12)).tz_localize(None)
        d = await self.http.json(f"https://api.tiingo.com/tiingo/daily/{inst.symbol.replace('.', '-')}/prices", {"startDate": f"{since:%Y-%m-%d}"},
                                 headers={"Authorization": f"Token {self.key}"})
        if not isinstance(d, list) or not d:
            raise ProviderError(f"tiingo: no prices for {inst.symbol}")
        raw = pd.DataFrame(d)
        df = raw[["adjOpen", "adjHigh", "adjLow", "adjClose", "adjVolume"]].set_axis(["open", "high", "low", "close", "volume"], axis=1)
        df.index = pd.to_datetime(raw["date"]).dt.tz_localize(None)
        return self.result(df, f"{inst.symbol} daily", self.info.url, note="Adjusted for splits and dividends; history changes after each distribution")


class AlphaVantageProvider(_EquityKeyed):
    info = ProviderInfo(id="alphavantage", name="Alpha Vantage", url="https://www.alphavantage.co", licence="Alpha Vantage terms, personal use", terms_url="https://www.alphavantage.co/terms_of_service/",
                        redistribution="personal", key_id="alphavantage", key_signup="https://www.alphavantage.co/support/#api-key", limits="25 requests/day on the free plan")
    hosts = ("www.alphavantage.co",)
    per_second, burst = 1, 1
    refresh_hours = 20
    datasets = [DatasetInfo(id="alphavantage.daily", name="US equity daily bars (compact)", provider="alphavantage", description="Last 100 unadjusted daily bars.",
                            asset_classes=["equity", "etf"], coverage="100 bars", frequency="daily", latency="end of day", units="USD", licence="Personal use",
                            source_url="https://www.alphavantage.co/documentation/", requires_key=True, restrictions="No redistribution", used_by=["GP"])]

    async def bars(self, inst, start=None):
        d = await self.http.json("https://www.alphavantage.co/query", {"function": "TIME_SERIES_DAILY", "symbol": inst.symbol, "outputsize": "compact", "apikey": self.key})
        rows = d.get("Time Series (Daily)")
        if not rows:
            raise ProviderError("alphavantage: " + str(d.get("Note") or d.get("Information") or d.get("Error Message") or "no data")[:160])
        df = pd.DataFrame(rows).T.set_axis(["open", "high", "low", "close", "volume"], axis=1)
        df.index = pd.to_datetime(df.index)
        return self.result(df, f"{inst.symbol} daily", self.info.url, note="As traded: not adjusted for splits or dividends")
