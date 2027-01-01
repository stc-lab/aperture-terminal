"""Openly licensed datasets published on GitHub by the Datasets/DataHub project. No key, no account."""

from __future__ import annotations

import io
import time

import pandas as pd

from ..core.errors import ProviderError
from ..core.schemas import AssetClass, DatasetInfo, Instrument
from .base import Provider, ProviderInfo

RAW = "https://raw.githubusercontent.com/datasets"
# H.10 country label -> ISO currency. Every column in this dataset is quoted as units per US dollar.
FX_COUNTRIES = {
    "Australia": "AUD", "Brazil": "BRL", "Canada": "CAD", "China": "CNY", "Denmark": "DKK", "Euro": "EUR",
    "Hong Kong": "HKD", "India": "INR", "Japan": "JPY", "Malaysia": "MYR", "Mexico": "MXN", "New Zealand": "NZD",
    "Norway": "NOK", "Singapore": "SGD", "South Africa": "ZAR", "South Korea": "KRW", "Sweden": "SEK",
    "Switzerland": "CHF", "Taiwan": "TWD", "Thailand": "THB", "United Kingdom": "GBP",
}
FILES = {  # ref -> (repo path, date column, value column, frequency, note)
    "vix": ("finance-vix/main/data/vix-daily.csv", "DATE", "CLOSE", "daily", "Cboe Volatility Index, daily OHLC"),
    "brent": ("oil-prices/main/data/brent-daily.csv", "Date", "Price", "daily", "EIA Europe Brent spot FOB"),
    "wti": ("oil-prices/main/data/wti-daily.csv", "Date", "Price", "daily", "EIA Cushing, OK WTI spot FOB"),
    "natgas": ("natural-gas/main/data/daily.csv", "Date", "Price", "daily", "EIA Henry Hub spot"),
    "gold": ("gold-prices/main/data/monthly.csv", "Date", "Price", "monthly", "World Bank Pink Sheet monthly average"),
    "us10y": ("bond-yields-us-10y/main/data/monthly.csv", "Date", "Rate", "monthly", "Fed H.15 monthly average"),
    "spx": ("s-and-p-500/main/data/data.csv", "Date", "SP500", "monthly", "Shiller: monthly average of daily closes, not a daily close"),
    "spx_pe10": ("s-and-p-500/main/data/data.csv", "Date", "PE10", "monthly", "Shiller cyclically adjusted P/E"),
    "spx_eps": ("s-and-p-500/main/data/data.csv", "Date", "Earnings", "monthly", "Shiller trailing 12-month earnings, interpolated"),
    "spx_div": ("s-and-p-500/main/data/data.csv", "Date", "Dividend", "monthly", "Shiller trailing 12-month dividends, interpolated"),
    "uscpi": ("cpi-us/main/data/cpiai.csv", "Date", "Index", "monthly", "BLS CPI-U, all items, 1982-84=100, not seasonally adjusted"),
}


class OpenDataProvider(Provider):
    info = ProviderInfo(
        id="opendata", name="Open Datasets (GitHub)", url="https://github.com/datasets",
        licence="PDDL-1.0 / CC-BY-4.0 / CC-BY-SA-4.0 (per dataset)", terms_url="https://datahub.io/collections",
        redistribution="open", attribution="Datasets project; original publishers named per series",
        limits="GitHub raw file fair use", notes="A curated mirror of official publications. Check the primary source before relying on a print.")
    hosts = ("raw.githubusercontent.com",)
    per_second, burst = 6, 6
    datasets = [
        DatasetInfo(id="opendata.vix", name="Cboe Volatility Index", provider="opendata", description="Daily VIX OHLC since 1990.",
                    asset_classes=["index"], coverage="1990-", frequency="daily", latency="1 business day", units="index points",
                    licence="PDDL-1.0", source_url="https://github.com/datasets/finance-vix", used_by=["GP", "FNG", "DIAG", "RV"]),
        DatasetInfo(id="opendata.oil", name="Brent and WTI spot", provider="opendata", description="EIA daily spot prices.",
                    asset_classes=["commodity"], coverage="1986-", frequency="daily", latency="1-7 days", units="USD/bbl",
                    licence="PDDL-1.0", source_url="https://github.com/datasets/oil-prices", used_by=["GP", "CORR", "FNG"]),
        DatasetInfo(id="opendata.natgas", name="Henry Hub natural gas", provider="opendata", description="EIA daily spot price.",
                    asset_classes=["commodity"], coverage="1997-", frequency="daily", latency="1-7 days", units="USD/MMBtu",
                    licence="PDDL-1.0", source_url="https://github.com/datasets/natural-gas", used_by=["GP", "CORR"]),
        DatasetInfo(id="opendata.fx", name="H.10 exchange rates", provider="opendata", description="Federal Reserve noon buying rates for 21 currencies.",
                    asset_classes=["fx"], coverage="1971-", frequency="daily", latency="up to 1 week", units="per USD; pairs are derived",
                    licence="PDDL-1.0", source_url="https://github.com/datasets/exchange-rates", used_by=["FXC", "GP", "FNG"]),
        DatasetInfo(id="opendata.shiller", name="Shiller S&P 500 dataset", provider="opendata", description="Index, dividends, earnings, CPI and CAPE.",
                    asset_classes=["index"], coverage="1871-", frequency="monthly", latency="weeks", units="index points / USD",
                    licence="PDDL-1.0", source_url="https://github.com/datasets/s-and-p-500", used_by=["GP", "FNG", "DIAG"]),
        DatasetInfo(id="opendata.listings", name="US listed securities", provider="opendata", description="Nasdaq Trader symbol directory for Nasdaq, NYSE, NYSE American, Arca and Cboe BZX.",
                    asset_classes=["equity", "etf"], frequency="irregular", licence="PDDL-1.0",
                    source_url="https://github.com/datasets/nasdaq-listings", used_by=["SEARCH", "DES"]),
        DatasetInfo(id="opendata.spx_members", name="S&P 500 constituents", provider="opendata", description="Current members with GICS sector and CIK. Current membership only, so historical use carries survivorship bias.",
                    asset_classes=["equity"], frequency="irregular", licence="CC-BY-SA-4.0",
                    source_url="https://github.com/datasets/s-and-p-500-companies", used_by=["SEARCH", "EQS", "DES"]),
        DatasetInfo(id="opendata.gold", name="Gold price", provider="opendata", description="Monthly average, World Bank Pink Sheet.",
                    asset_classes=["commodity"], coverage="1833-", frequency="monthly", units="USD/oz", licence="PDDL-1.0",
                    source_url="https://github.com/datasets/gold-prices", used_by=["GP", "CORR"]),
        DatasetInfo(id="opendata.wdi", name="GDP and inflation by country", provider="opendata", description="World Bank WDI extracts.",
                    asset_classes=["macro"], coverage="1960-", frequency="annual", units="USD / %", licence="CC-BY-4.0",
                    source_url="https://github.com/datasets/gdp", used_by=["ECO"]),
    ]

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._cache: dict[str, tuple[float, pd.DataFrame]] = {}

    async def table(self, path: str, ttl: float = 1800) -> pd.DataFrame:
        hit = self._cache.get(path)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        df = pd.read_csv(io.StringIO(await self.http.text(f"{RAW}/{path}")), keep_default_na=False, na_values=[""])
        if len(self._cache) >= 4:
            self._cache.pop(min(self._cache, key=lambda k: self._cache[k][0]))
        self._cache[path] = (time.monotonic(), df)
        return df

    async def fx_per_usd(self) -> pd.DataFrame:
        key = "fx-wide"
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < 1800:
            return hit[1]
        raw = await self.table("exchange-rates/main/data/daily.csv")
        raw = raw[raw["Country"].isin(FX_COUNTRIES)]
        wide = raw.pivot(index="Date", columns="Country", values="Exchange rate").rename(columns=FX_COUNTRIES)
        wide = wide.apply(pd.to_numeric, errors="coerce")
        wide.index = pd.to_datetime(wide.index)
        wide["USD"] = 1.0
        self._cache.pop("exchange-rates/main/data/daily.csv", None)
        self._cache[key] = (time.monotonic(), wide)
        return wide

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        if ref.startswith("fx:"):
            base, quote = ref[3:].split("/")
            wide = await self.fx_per_usd()
            if base not in wide or quote not in wide:
                raise ProviderError(f"opendata: no H.10 rate for {base}/{quote}")
            pair = (wide[quote] / wide[base]).dropna()
            return self.result(pair, f"H.10 {base}/{quote}", f"{RAW}/exchange-rates/main/data/daily.csv",
                               note="Fed noon buying rate" + ("" if "USD" in (base, quote) else "; cross derived via USD"))
        if ref.startswith("wdi:"):
            _, table, country = ref.split(":")
            path = {"gdp": "gdp/main/data/gdp.csv", "inflation": "inflation/main/data/inflation-consumer.csv"}[table]
            df = await self.table(path)
            df = df[df["Country Code"] == country]
            series = pd.Series(df.iloc[:, -1].values, index=pd.to_datetime(df["Year"].astype(str) + "-12-31"))
            return self.result(series, f"WDI {table} {country}", f"{RAW}/{path}", "annual")
        path, date_col, value_col, freq, note = FILES[ref]
        df = await self.table(path)
        idx = pd.to_datetime(df[date_col], errors="coerce")
        if ref == "vix":
            out = df[["OPEN", "HIGH", "LOW", "CLOSE"]].rename(columns=str.lower).set_axis(idx)
        else:
            out = pd.Series(pd.to_numeric(df[value_col], errors="coerce").values, index=idx)
            if ref.startswith("spx") or ref == "uscpi":
                out = out[out > 0]  # the source writes 0 for "not yet published"
        return self.result(out, ref, f"{RAW}/{path}", freq, note)

    async def equity_universe(self) -> list[Instrument]:
        nasdaq = await self.table("nasdaq-listings/main/data/nasdaq-listed.csv")
        other = await self.table("nyse-other-listings/main/data/other-listed.csv")
        members = await self.table("s-and-p-500-companies/main/data/constituents.csv")
        out: dict[str, Instrument] = {}
        venues = {"N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe BZX", "V": "IEX"}
        for sym, name in zip(nasdaq.iloc[:, 0], nasdaq.iloc[:, 1], strict=False):
            if isinstance(sym, str) and isinstance(name, str):
                etf = any(w in name.upper() for w in (" ETF", " FUND", " ETN"))
                out[sym] = _listed(sym, name, "Nasdaq", etf)
        for row in other.itertuples(index=False):
            if row[7] == "N" and isinstance(row[0], str) and isinstance(row[2], str):
                out[row[0]] = _listed(row[0], row[2], venues.get(row[3], str(row[3])), row[5] == "Y")
        for r in members.to_dict("records"):
            sym = r["Symbol"]
            base = out.get(sym) or _listed(sym, r["Security"], r.get("Exchange") or "", False)
            out[sym] = base.model_copy(update={
                "id": f"equity:US:{sym}", "asset_class": AssetClass.EQUITY, "name": r["Security"],
                "sector": r["GICS Sector"], "industry": r["GICS Sub-Industry"],
                "refs": {**base.refs, "sec": str(int(r["CIK"]))},
                "meta": {"index": "S&P 500", "headquarters": r["Headquarters Location"], "founded": str(r["Founded"])}})
        return list(out.values())


def _listed(symbol: str, name: str, exchange: str, etf: bool) -> Instrument:
    kind = AssetClass.ETF if etf else AssetClass.EQUITY
    clean = name.split(" - ")[0].strip()
    aliases = [symbol.replace(".", "-")] if "." in symbol else []
    return Instrument(id=f"{kind}:US:{symbol}", symbol=symbol, name=clean, asset_class=kind, exchange=exchange,
                      country="US", aliases=aliases)
