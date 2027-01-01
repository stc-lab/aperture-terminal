"""On-chain, sentiment, academic, entity, weather and hazard sources. All key-free."""

from __future__ import annotations

import io
import re
import zipfile

import pandas as pd

from ..core.errors import ProviderError
from ..core.schemas import AssetClass, DatasetInfo, Freshness, Instrument, utcnow
from .base import Provider, ProviderInfo


class AlternativeMeProvider(Provider):
    info = ProviderInfo(
        id="alternativeme", name="Alternative.me", url="https://alternative.me/crypto/fear-and-greed-index/",
        licence="Free with attribution beside the data", terms_url="https://alternative.me/crypto/fear-and-greed-index/",
        redistribution="attribution", attribution="Alternative.me Crypto Fear & Greed Index", limits="60 requests/minute")
    hosts = ("api.alternative.me",)
    datasets = [DatasetInfo(id="alternativeme.fng", name="Crypto Fear & Greed Index", provider="alternativeme", description="Published third-party 0-100 index.",
                            asset_classes=["crypto"], coverage="2018-", frequency="daily", latency="00:00 UTC", units="0-100", licence="Attribution",
                            source_url="https://alternative.me/crypto/fear-and-greed-index/", used_by=["FNG", "GP"])]

    async def bars(self, inst, start=None):
        d = await self.http.json("https://api.alternative.me/fng/", {"limit": 0, "format": "json"})
        s = pd.Series({pd.to_datetime(int(r["timestamp"]), unit="s").normalize(): float(r["value"]) for r in d["data"]})
        return self.result(s, "Crypto Fear & Greed", self.info.url)


class BlockchainInfoProvider(Provider):
    info = ProviderInfo(
        id="blockchaincom", name="Blockchain.com charts", url="https://www.blockchain.com/explorer/charts", licence="Blockchain.com terms, attribution",
        terms_url="https://www.blockchain.com/legal/terms", redistribution="personal", attribution="Blockchain.com", limits="1 request / 10 s suggested")
    hosts = ("api.blockchain.info",)
    per_second, burst = 0.5, 3
    datasets = [DatasetInfo(id="blockchaincom.charts", name="Bitcoin network statistics", provider="blockchaincom",
                            description="Active addresses, transactions, fees, hash rate, difficulty, miner revenue.", asset_classes=["crypto"],
                            coverage="2009-", frequency="daily", latency="1 day", licence="Attribution", source_url="https://www.blockchain.com/explorer/charts",
                            used_by=["CHAIN", "GP", "CORR"])]

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        d = await self.http.json(f"https://api.blockchain.info/charts/{ref}", {"timespan": "6years", "format": "json", "sampled": "false"})
        s = pd.Series({pd.to_datetime(v["x"], unit="s").normalize(): v["y"] for v in d["values"]})
        return self.result(s, d.get("name", ref), f"https://www.blockchain.com/explorer/charts/{ref}")


class MempoolProvider(Provider):
    info = ProviderInfo(id="mempool", name="mempool.space", url="https://mempool.space", licence="AGPL software; public API",
                        terms_url="https://mempool.space/terms-of-service", redistribution="attribution", attribution="mempool.space", limits="undisclosed; be gentle")
    hosts = ("mempool.space",)
    per_second, burst, freshness = 1, 3, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="mempool.state", name="Bitcoin mempool and fees", provider="mempool", description="Recommended fees, backlog, difficulty adjustment.",
                            asset_classes=["crypto"], frequency="streaming", latency="seconds", units="sat/vB", licence="Public API",
                            source_url="https://mempool.space/docs/api", used_by=["CHAIN"])]

    async def snapshot(self) -> tuple[dict, object]:
        base = "https://mempool.space/api"
        out = {"fees": await self.http.json(f"{base}/v1/fees/recommended"), "mempool": await self.http.json(f"{base}/mempool"),
               "difficulty": await self.http.json(f"{base}/v1/difficulty-adjustment")}
        return out, self.provenance("mempool snapshot", self.info.url, utcnow())


class DefiLlamaProvider(Provider):
    info = ProviderInfo(id="defillama", name="DefiLlama", url="https://defillama.com", licence="Free public API",
                        terms_url="https://defillama.com/terms", redistribution="attribution", attribution="DefiLlama", limits="500 requests/minute")
    hosts = ("api.llama.fi", "stablecoins.llama.fi")
    datasets = [DatasetInfo(id="defillama.tvl", name="DeFi TVL and stablecoins", provider="defillama", description="TVL by protocol and chain; stablecoin supply.",
                            asset_classes=["crypto"], coverage="2019-", frequency="daily", latency="hourly", units="USD", licence="Attribution",
                            source_url="https://api-docs.defillama.com", used_by=["DEFI", "GP"])]

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        if ref == "tvl":
            d = await self.http.json("https://api.llama.fi/v2/historicalChainTvl")
            s = pd.Series({pd.to_datetime(int(r["date"]), unit="s"): r["tvl"] for r in d})
        elif ref == "stablecoins":
            d = await self.http.json("https://stablecoins.llama.fi/stablecoincharts/all")
            s = pd.Series({pd.to_datetime(int(r["date"]), unit="s"): r["totalCirculatingUSD"].get("peggedUSD") for r in d})
        else:
            raise ProviderError(f"defillama: unknown series {ref}")
        return self.result(s, ref, self.info.url)

    async def protocols(self) -> tuple[list[dict], object]:
        d = await self.http.json("https://api.llama.fi/protocols")
        rows = [{"name": p["name"], "category": p.get("category"), "tvl": p.get("tvl") or 0, "d1": p.get("change_1d"), "d7": p.get("change_7d"),
                 "mcap": p.get("mcap"), "chains": len(p.get("chains", []))} for p in d if p.get("category") != "CEX"]
        return sorted(rows, key=lambda r: -r["tvl"]), self.provenance("protocols", self.info.url, utcnow())


class KenFrenchProvider(Provider):
    info = ProviderInfo(id="kenfrench", name="Kenneth R. French Data Library", url="https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html",
                        licence="Copyright Fama and French; free academic access", terms_url="https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html",
                        redistribution="restricted", attribution="Kenneth R. French Data Library")
    hosts = ("mba.tuck.dartmouth.edu",)
    refresh_hours, freshness = 24 * 7, Freshness.HISTORICAL
    datasets = [DatasetInfo(id="kenfrench.ff5", name="Fama-French factors and momentum", provider="kenfrench", description="US daily Mkt-RF, SMB, HML, RMW, CMA, RF and MOM.",
                            asset_classes=["equity"], coverage="1963-", frequency="daily", latency="1-2 months", units="% per day", licence="Academic use",
                            source_url="https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html", used_by=["FACT"])]
    BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp"
    FILES = {"ff5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip", "mom": "F-F_Momentum_Factor_daily_CSV.zip"}

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._table: pd.DataFrame | None = None

    async def factors(self) -> tuple[pd.DataFrame, object]:
        if self._table is None:
            parts = [parse_french((await self.http.get(f"{self.BASE}/{f}")).content) for f in self.FILES.values()]
            self._table = parts[0].join(parts[1], how="left")
        return self._table, self.provenance("FF5 + MOM daily", self.info.url, self._table.index[-1])


def parse_french(payload: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    first = next(i for i, ln in enumerate(lines) if re.match(r"\s*\d{8}\s*,", ln))
    header = ["date", *[h.strip().upper() for h in lines[first - 1].split(",")[1:]]]
    rows = [ln.split(",") for ln in lines[first:] if re.match(r"\s*\d{8}\s*,", ln)]
    df = pd.DataFrame(rows, columns=header)
    df.index = pd.to_datetime(df.pop("date").str.strip())
    return df.astype(float).replace({-99.99: float("nan"), -999.0: float("nan")})


class GleifProvider(Provider):
    info = ProviderInfo(id="gleif", name="GLEIF", url="https://www.gleif.org", licence="CC0-1.0", terms_url="https://www.gleif.org/en/meta/lei-data-terms-of-use",
                        redistribution="public-domain", limits="60 requests/minute")
    hosts = ("api.gleif.org",)
    per_second = 1
    datasets = [DatasetInfo(id="gleif.lei", name="Legal Entity Identifiers", provider="gleif", description="Entity reference data and parent relationships.",
                            asset_classes=["equity"], frequency="daily", licence="CC0-1.0", source_url="https://api.gleif.org/docs", used_by=["LEI", "GRAPH"])]

    async def search(self, name: str) -> tuple[list[dict], object]:
        d = await self.http.json("https://api.gleif.org/api/v1/lei-records", {"filter[fulltext]": name, "page[size]": 25})
        rows = []
        for r in d.get("data", []):
            e = r["attributes"]["entity"]
            rows.append({"lei": r["id"], "name": e["legalName"]["name"], "jurisdiction": e.get("jurisdiction"), "status": e.get("status"),
                         "city": (e.get("headquartersAddress") or {}).get("city"), "country": (e.get("headquartersAddress") or {}).get("country")})
        return rows, self.provenance("LEI records", self.info.url, utcnow())

    async def children(self, lei: str) -> list[dict]:
        d = await self.http.json(f"https://api.gleif.org/api/v1/lei-records/{lei}/direct-children", {"page[size]": 100})
        return [{"lei": r["id"], "name": r["attributes"]["entity"]["legalName"]["name"], "country": r["attributes"]["entity"].get("jurisdiction")}
                for r in d.get("data", [])]


class OpenAlexProvider(Provider):
    info = ProviderInfo(id="openalex", name="OpenAlex", url="https://openalex.org", licence="CC0-1.0", terms_url="https://docs.openalex.org",
                        redistribution="public-domain", limits="free tier, daily allowance")
    hosts = ("api.openalex.org",)
    datasets = [DatasetInfo(id="openalex.works", name="Scholarly output", provider="openalex", description="Publications by topic and year, a proxy for research activity.",
                            asset_classes=["macro"], frequency="daily", licence="CC0-1.0", source_url="https://docs.openalex.org", used_by=["RSCH"])]

    async def topic(self, text: str) -> tuple[dict, object]:
        years = await self.http.json("https://api.openalex.org/works", {"search": text, "group_by": "publication_year"})
        top = await self.http.json("https://api.openalex.org/works", {
            "search": text, "sort": "cited_by_count:desc", "per-page": 15, "select": "id,title,publication_year,cited_by_count,doi"})
        return {"years": {int(g["key"]): g["count"] for g in years["group_by"] if str(g["key"]).isdigit()}, "top": top["results"]}, \
            self.provenance(f"works: {text}", self.info.url, utcnow())


class HazardProvider(Provider):
    info = ProviderInfo(id="hazards", name="USGS and US National Weather Service", url="https://earthquake.usgs.gov", licence="US Government work (public domain)",
                        terms_url="https://www.weather.gov/disclaimer", redistribution="public-domain")
    hosts = ("earthquake.usgs.gov", "api.weather.gov")
    freshness = Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="hazards.events", name="Earthquakes and severe weather", provider="hazards", description="M4.5+ earthquakes in the past week and active severe US weather alerts.",
                            asset_classes=["commodity", "macro"], frequency="continuous", latency="minutes", licence="Public domain",
                            source_url="https://earthquake.usgs.gov/earthquakes/feed/", used_by=["HAZ"])]

    async def quakes(self) -> list[dict]:
        d = await self.http.json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson")
        return [{"time": pd.to_datetime(f["properties"]["time"], unit="ms"), "mag": f["properties"]["mag"], "place": f["properties"]["place"],
                 "url": f["properties"]["url"], "tsunami": bool(f["properties"]["tsunami"])} for f in d["features"]]

    async def alerts(self) -> list[dict]:
        d = await self.http.json("https://api.weather.gov/alerts/active", {"severity": "Extreme,Severe", "status": "actual"})
        return [{"event": f["properties"]["event"], "severity": f["properties"]["severity"], "area": f["properties"]["areaDesc"][:120],
                 "ends": f["properties"].get("ends")} for f in d["features"]]


CROP_BELTS = {"US corn belt": (41.9, -93.6), "US wheat plains": (38.5, -98.8), "Brazil soy (Mato Grosso)": (-12.5, -55.7),
              "Brazil coffee (Minas Gerais)": (-21.2, -45.4), "Ivory Coast cocoa": (6.8, -5.3), "Ukraine wheat": (48.5, 32.3),
              "India rice (Punjab)": (30.9, 75.9), "Australia wheat (WA)": (-31.6, 117.5)}


class OpenMeteoProvider(Provider):
    info = ProviderInfo(id="openmeteo", name="Open-Meteo", url="https://open-meteo.com", licence="CC-BY-4.0, non-commercial API use",
                        terms_url="https://open-meteo.com/en/terms", redistribution="non-commercial", attribution="Weather data by Open-Meteo.com", limits="10,000 calls/day")
    hosts = ("api.open-meteo.com",)
    freshness = Freshness.ESTIMATED
    datasets = [DatasetInfo(id="openmeteo.crops", name="Crop-belt weather", provider="openmeteo", description="Past 14 days and 7-day forecast at representative points.",
                            asset_classes=["commodity"], frequency="hourly", units="°C, mm", licence="CC-BY-4.0", source_url="https://open-meteo.com",
                            restrictions="Non-commercial", used_by=["WX"])]

    async def belts(self) -> tuple[list[dict], object]:
        lat, lon = zip(*CROP_BELTS.values(), strict=True)
        d = await self.http.json("https://api.open-meteo.com/v1/forecast", {
            "latitude": ",".join(map(str, lat)), "longitude": ",".join(map(str, lon)), "past_days": 14, "forecast_days": 7,
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "timezone": "UTC"})
        rows = []
        for name, r in zip(CROP_BELTS, d, strict=True):
            day = r["daily"]
            total = lambda xs: sum(x or 0 for x in xs)  # noqa: E731
            rows.append({"region": name, "tmax": max(day["temperature_2m_max"][-7:]), "tmin": min(day["temperature_2m_min"][-7:]),
                         "rain_past": total(day["precipitation_sum"][:14]), "rain_next": total(day["precipitation_sum"][-7:])})
        return rows, self.provenance("crop belts", self.info.url, utcnow(), note="Forecast values are model estimates")


class CarbonIntensityProvider(Provider):
    info = ProviderInfo(id="carbongb", name="GB Carbon Intensity", url="https://carbonintensity.org.uk", licence="CC-BY-4.0",
                        terms_url="https://carbonintensity.org.uk", redistribution="attribution", attribution="National Energy System Operator")
    hosts = ("api.carbonintensity.org.uk",)
    freshness = Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="carbongb.mix", name="GB grid mix and intensity", provider="carbongb", description="Generation mix and carbon intensity.",
                            asset_classes=["commodity"], frequency="30 min", latency="minutes", units="gCO2/kWh, %", licence="CC-BY-4.0",
                            source_url="https://carbon-intensity.github.io/api-definitions/", used_by=["GRID"])]

    async def now(self) -> tuple[dict, object]:
        i = (await self.http.json("https://api.carbonintensity.org.uk/intensity"))["data"][0]
        g = (await self.http.json("https://api.carbonintensity.org.uk/generation"))["data"]
        return {"intensity": i["intensity"], "mix": {m["fuel"]: m["perc"] for m in g["generationmix"]}}, self.provenance("GB grid", self.info.url, i["from"])


class FredProvider(Provider):
    info = ProviderInfo(
        id="fred", name="FRED (St. Louis Fed)", url="https://fred.stlouisfed.org", licence="FRED terms; some series are third-party copyright",
        terms_url="https://fred.stlouisfed.org/docs/api/terms_of_use.html", redistribution="restricted", key_id="fred",
        key_signup="https://fred.stlouisfed.org/docs/api/api_key.html", limits="120 requests/minute", persist=False,
        attribution="This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.",
        notes="The API terms prohibit storing or caching content and using it to train models, so FRED data is held in memory only and is refused by ML.")
    hosts = ("api.stlouisfed.org",)
    datasets = [DatasetInfo(id="fred.series", name="FRED series", provider="fred", description="Any series works as FRED:<id>, e.g. FRED:BAMLH0A0HYM2.",
                            asset_classes=["macro", "rate", "index"], frequency="varies", licence="FRED terms", source_url="https://fred.stlouisfed.org",
                            requires_key=True, restrictions="No local caching; no ML training", used_by=["GP", "CORR", "FNG"])]

    def resolve(self, symbol):
        if not re.fullmatch(r"FRED:[A-Z0-9_]{2,40}", symbol.upper()):
            return None
        code = symbol.upper()[5:]
        return Instrument(id=f"macro:FRED:{code}", symbol=f"FRED:{code}", name=f"FRED {code}", asset_class=AssetClass.MACRO, currency="", refs={"fred": code})

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        d = await self.http.json("https://api.stlouisfed.org/fred/series/observations", {"series_id": ref, "api_key": self.key, "file_type": "json"})
        s = pd.Series({pd.Timestamp(o["date"]): o["value"] for o in d["observations"] if o["value"] != "."}, dtype=object).astype(float)
        gap = s.index.to_series().diff().dt.days.median()
        freq = "daily" if gap < 5 else "weekly" if gap < 20 else "monthly" if gap < 60 else "quarterly" if gap < 200 else "annual"
        return self.result(s, ref, f"https://fred.stlouisfed.org/series/{ref}", freq)
