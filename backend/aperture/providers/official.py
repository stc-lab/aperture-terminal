"""Official statistics: Treasury, New York Fed, OFR, World Bank, ECB, CFTC, FINRA, BLS and DBnomics."""

from __future__ import annotations

import io
from datetime import timedelta

import pandas as pd

from ..config import IN_BROWSER
from ..core.errors import ProviderError
from ..core.schemas import AssetClass, DatasetInfo, Freshness, Instrument, utcnow
from .base import Provider, ProviderInfo

TENORS = {"1 Mo": 1 / 12, "2 Mo": 2 / 12, "3 Mo": 0.25, "4 Mo": 4 / 12, "6 Mo": 0.5, "1 Yr": 1, "2 Yr": 2, "3 Yr": 3,
          "5 Yr": 5, "7 Yr": 7, "10 Yr": 10, "20 Yr": 20, "30 Yr": 30}


class TreasuryProvider(Provider):
    info = ProviderInfo(
        id="treasury", name="US Treasury", url="https://home.treasury.gov", licence="US Government work (public domain)",
        terms_url="https://fiscaldata.treasury.gov/api-documentation/#license-and-authorization",
        redistribution="public-domain", limits="none published")
    hosts = ("home.treasury.gov", "api.fiscaldata.treasury.gov")
    datasets = [
        DatasetInfo(id="treasury.curve", name="Par yield curve", provider="treasury", description="Daily nominal and real par yields.",
                    asset_classes=["rate"], coverage="1990- (nominal), 2003- (real)", frequency="daily", latency="same evening", units="%",
                    licence="Public domain", source_url="https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics",
                    used_by=["CRV", "YAS", "DIAG", "FNG"]),
        DatasetInfo(id="treasury.auctions", name="Treasury auctions", provider="treasury", description="Results, bid-to-cover, high yield.",
                    asset_classes=["rate"], coverage="1979-", frequency="per auction", units="USD, %", licence="Public domain",
                    source_url="https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/", used_by=["AUCT"]),
        DatasetInfo(id="treasury.debt", name="Debt to the penny", provider="treasury", description="Total public debt outstanding.",
                    asset_classes=["macro"], coverage="1993-", frequency="daily", units="USD", licence="Public domain",
                    source_url="https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/", used_by=["AUCT"])]
    FISCAL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._years: dict[tuple[str, int], tuple[pd.Timestamp, pd.DataFrame]] = {}

    async def curve(self, year: int, real: bool = False) -> pd.DataFrame:
        kind = "daily_treasury_real_yield_curve" if real else "daily_treasury_yield_curve"
        hit = self._years.get((kind, year))
        now = pd.Timestamp(utcnow()).tz_localize(None)
        if hit and (year < now.year or now - hit[0] < pd.Timedelta(hours=1)):
            return hit[1]
        url = f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
        # A year has no file until its first trading day, so early in January a missing one is expected.
        new_year = year == now.year and now.dayofyear <= 10
        text = "Date"
        try:
            r = await self.http.get(url, {"type": kind, "field_tdr_date_value": year, "page": "", "_format": "csv"}, ok_missing=new_year)
            if r.status_code != 404:
                text = r.text
        except ProviderError:
            if not (new_year and IN_BROWSER):  # a page sees only that the site holds no copy of it
                raise
        df = pd.read_csv(io.StringIO(text))
        if "Date" not in df:
            raise ProviderError("treasury: unexpected yield-curve format")
        df.index = pd.to_datetime(df.pop("Date"), format="%m/%d/%Y")
        df.columns = [c.strip().title() for c in df.columns]
        df = df[[c for c in TENORS if c in df.columns]].apply(pd.to_numeric, errors="coerce").sort_index()
        self._years[(kind, year)] = (now, df)
        return df

    async def bars(self, inst, start=None):
        kind, tenor = inst.refs[self.id].split(":")
        now = utcnow()
        first = pd.Timestamp(start).year if start else now.year - 5
        frames = []
        for year in range(max(first, 2003 if kind == "real" else 1990), now.year + 1):
            frame = await self.curve(year, kind == "real")
            if len(frame):
                frames.append(frame)
        if not frames:
            raise ProviderError("treasury: nothing published for these dates yet")
        table = pd.concat(frames)
        if tenor not in table:
            raise ProviderError(f"treasury: tenor {tenor} not published")
        return self.result(table[tenor].dropna(), f"{kind} par yield {tenor}", self.datasets[0].source_url,
                           note="Constant-maturity par yield, not a traded price")

    async def fiscal(self, path: str, params: dict) -> pd.DataFrame:
        d = await self.http.json(f"{self.FISCAL}/{path}", params)
        return pd.DataFrame(d.get("data", [])).replace("null", None)

    async def auctions(self) -> pd.DataFrame:
        return await self.fiscal("v1/accounting/od/auctions_query", {
            "fields": "auction_date,issue_date,maturity_date,security_type,security_term,cusip,offering_amt,high_yield,"
                      "high_investment_rate,bid_to_cover_ratio,total_tendered,total_accepted",
            "sort": "-auction_date", "page[size]": 60})

    async def debt(self) -> pd.DataFrame:
        return await self.fiscal("v2/accounting/od/debt_to_penny", {
            "fields": "record_date,tot_pub_debt_out_amt,debt_held_public_amt,intragov_hold_amt", "sort": "-record_date", "page[size]": 400})


class NyFedProvider(Provider):
    info = ProviderInfo(
        id="nyfed", name="New York Fed Markets", url="https://markets.newyorkfed.org",
        licence="NY Fed terms of use, attribution required", terms_url="https://www.newyorkfed.org/termsofuse.html",
        redistribution="attribution", attribution="Federal Reserve Bank of New York", limits="none published")
    hosts = ("markets.newyorkfed.org",)
    datasets = [DatasetInfo(id="nyfed.rates", name="Reference rates", provider="nyfed", description="SOFR, EFFR, OBFR, TGCR and BGCR with volumes.",
                            asset_classes=["rate"], coverage="2018- (SOFR)", frequency="daily", latency="next morning", units="%",
                            licence="NY Fed terms", source_url="https://markets.newyorkfed.org/static/docs/markets-api.html", used_by=["MMKT", "GP"])]
    BASE = "https://markets.newyorkfed.org/api"

    async def latest(self) -> list[dict]:
        return (await self.http.json(f"{self.BASE}/rates/all/latest.json"))["refRates"]

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        since = pd.Timestamp(start) if start else pd.Timestamp("2018-04-02")
        d = await self.http.json(f"{self.BASE}/rates/{ref}/search.json",
                                 {"startDate": since.strftime("%Y-%m-%d"), "endDate": utcnow().strftime("%Y-%m-%d")})
        rows = d.get("refRates", [])
        return self.result(pd.Series({pd.Timestamp(r["effectiveDate"]): r.get("percentRate") for r in rows}, dtype=float),
                           ref, self.BASE, note="Volume-weighted median")


class OfrProvider(Provider):
    info = ProviderInfo(
        id="ofr", name="Office of Financial Research", url="https://www.financialresearch.gov", licence="US Government work (public domain)",
        terms_url="https://www.financialresearch.gov/financial-stress-index/", redistribution="public-domain")
    hosts = ("www.financialresearch.gov",)
    datasets = [DatasetInfo(id="ofr.fsi", name="OFR Financial Stress Index", provider="ofr",
                            description="Daily global stress index built from 33 market variables, with five category contributions.",
                            asset_classes=["index"], coverage="2000-", frequency="daily", latency="2 business days", units="index, 0 = average stress",
                            licence="Public domain", source_url="https://www.financialresearch.gov/financial-stress-index/", used_by=["FNG", "DIAG"])]

    async def bars(self, inst, start=None):
        url = "https://www.financialresearch.gov/financial-stress-index/data/fsi.csv"
        df = pd.read_csv(io.StringIO(await self.http.text(url)))
        column = inst.refs[self.id]
        if column not in df:
            raise ProviderError(f"ofr: column {column!r} missing")
        return self.result(pd.Series(df[column].values, index=pd.to_datetime(df["Date"])), column, self.datasets[0].source_url)


WB_INDICATORS = {
    "NY.GDP.MKTP.KD.ZG": ("Real GDP growth", "%"), "NY.GDP.MKTP.CD": ("GDP, current US$", "USD"),
    "NY.GDP.PCAP.CD": ("GDP per capita", "USD"), "FP.CPI.TOTL.ZG": ("CPI inflation", "%"),
    "SL.UEM.TOTL.ZS": ("Unemployment rate (ILO)", "%"), "SL.TLF.CACT.ZS": ("Labour participation", "%"),
    "BN.CAB.XOKA.GD.ZS": ("Current account / GDP", "%"), "GC.DOD.TOTL.GD.ZS": ("Central government debt / GDP", "%"),
    "NE.TRD.GNFS.ZS": ("Trade / GDP", "%"), "FI.RES.TOTL.CD": ("Reserves incl. gold", "USD"),
    "NV.IND.MANF.ZS": ("Manufacturing / GDP", "%"), "SP.POP.TOTL": ("Population", "people"),
    "SP.POP.65UP.TO.ZS": ("Population aged 65+", "%"), "EG.IMP.CONS.ZS": ("Net energy imports", "% of use"),
}


class WorldBankProvider(Provider):
    info = ProviderInfo(
        id="worldbank", name="World Bank", url="https://data.worldbank.org", licence="CC-BY-4.0",
        terms_url="https://www.worldbank.org/en/about/legal/terms-of-use-for-datasets", redistribution="attribution",
        attribution="World Bank, World Development Indicators")
    hosts = ("api.worldbank.org",)
    refresh_hours, freshness = 24 * 7, Freshness.HISTORICAL
    datasets = [DatasetInfo(id="worldbank.wdi", name="World Development Indicators", provider="worldbank",
                            description="Annual indicators for over 200 economies. Any code works as WB:<indicator>:<ISO2>.",
                            asset_classes=["macro"], coverage="1960-", frequency="annual", latency="months", licence="CC-BY-4.0",
                            source_url="https://data.worldbank.org", used_by=["ECO", "GP", "CORR"])]

    def resolve(self, symbol):
        parts = symbol.split(":")
        if len(parts) != 3 or parts[0] != "WB":
            return None
        name, unit = WB_INDICATORS.get(parts[1], (parts[1], ""))
        return Instrument(id=f"macro:{symbol}", symbol=symbol, name=f"{name} ({parts[2]})", asset_class=AssetClass.MACRO,
                          unit=unit, currency="", country=parts[2], refs={"worldbank": f"{parts[1]}:{parts[2]}"})

    async def panel(self, indicator: str, countries: list[str], since: int = 1990) -> pd.DataFrame:
        d = await self.http.json(f"https://api.worldbank.org/v2/country/{';'.join(countries)}/indicator/{indicator}",
                                 {"format": "json", "per_page": 5000, "date": f"{since}:{utcnow().year}"})
        if not isinstance(d, list) or len(d) < 2 or not d[1]:
            raise ProviderError(f"worldbank: no data for {indicator}")
        df = pd.DataFrame([{"c": r["country"]["id"], "y": r["date"], "v": r["value"]} for r in d[1]])
        out = df.pivot(index="y", columns="c", values="v").astype(float)
        out.index = pd.to_datetime(out.index + "-12-31")
        return out.dropna(how="all")

    async def bars(self, inst, start=None):
        indicator, country = inst.refs[self.id].split(":")
        panel = await self.panel(indicator, [country], 1960)
        return self.result(panel.iloc[:, 0].dropna(), indicator, f"https://data.worldbank.org/indicator/{indicator}?locations={country}", "annual")


class DbnomicsProvider(Provider):
    info = ProviderInfo(
        id="dbnomics", name="DBnomics", url="https://db.nomics.world", licence="Per source provider; aggregation under ODbL",
        terms_url="https://db.nomics.world/legal/terms", redistribution="attribution", attribution="DBnomics and the original institute")
    hosts = ("api.db.nomics.world",)
    refresh_hours, freshness = 24, Freshness.HISTORICAL
    datasets = [DatasetInfo(id="dbnomics.series", name="Aggregated official statistics", provider="dbnomics",
                            description="IMF, OECD, Eurostat, BIS, BLS, ONS, ECB and many more. Any series works as DBN:<provider>/<dataset>/<series>.",
                            asset_classes=["macro", "rate"], frequency="varies", latency="hours to days after the source", licence="Per source",
                            source_url="https://db.nomics.world", used_by=["GP", "ECO", "CORR", "SRCH"])]
    BASE = "https://api.db.nomics.world/v22"

    def resolve(self, symbol):
        if not symbol.upper().startswith("DBN:") or symbol.count("/") != 2:
            return None
        return Instrument(id=f"macro:{symbol}", symbol=symbol, name=symbol[4:], asset_class=AssetClass.MACRO, currency="",
                          refs={"dbnomics": symbol[4:]})

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        d = await self.http.json(f"{self.BASE}/series/{ref}", {"observations": 1})
        docs = d.get("series", {}).get("docs", [])
        if not docs:
            raise ProviderError(f"dbnomics: series {ref} not found")
        doc = docs[0]
        values = pd.to_numeric(pd.Series(doc["value"], index=pd.to_datetime(doc["period_start_day"])), errors="coerce")
        freq = {"annual": "annual", "quarterly": "quarterly", "monthly": "monthly", "weekly": "weekly"}.get(doc.get("@frequency", ""), "daily")
        return self.result(values, doc.get("series_name", ref), f"https://db.nomics.world/{ref}", freq, note="Dated at period start")

    async def search(self, text: str) -> list[dict]:
        d = await self.http.json(f"{self.BASE}/search", {"q": text, "limit": 20})
        return [{"provider": r.get("provider_code"), "dataset": r.get("code"), "name": r.get("name"), "series": r.get("nb_series")}
                for r in d.get("results", {}).get("docs", [])]


class BlsProvider(Provider):
    info = ProviderInfo(
        id="bls", name="US Bureau of Labor Statistics", url="https://www.bls.gov", licence="US Government work (public domain)",
        terms_url="https://www.bls.gov/developers/termsOfService.htm", redistribution="public-domain", limits="25 queries/day without a key",
        attribution="BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.")
    hosts = ("api.bls.gov",)
    refresh_hours = 24
    datasets = [DatasetInfo(id="bls.series", name="BLS time series", provider="bls", description="CPI, payrolls, unemployment; recent years only without a key.",
                            asset_classes=["macro"], frequency="monthly", latency="on release", licence="Public domain",
                            source_url="https://www.bls.gov/data/", used_by=["ECO", "GP"])]

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        d = await self.http.json(f"https://api.bls.gov/publicAPI/v1/timeseries/data/{ref}")
        if d.get("status") != "REQUEST_SUCCEEDED":
            raise ProviderError(f"bls: {'; '.join(d.get('message', [])) or 'request failed'}")
        rows = {pd.Timestamp(int(r["year"]), int(r["period"][1:]), 1): r["value"]
                for r in d["Results"]["series"][0]["data"] if r["period"] != "M13"}
        return self.result(pd.to_numeric(pd.Series(rows), errors="coerce"), ref, f"https://data.bls.gov/timeseries/{ref}", "monthly")


class EcbProvider(Provider):
    info = ProviderInfo(
        id="ecb", name="European Central Bank", url="https://data.ecb.europa.eu", licence="ESCB free reuse, attribution required",
        terms_url="https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html",
        redistribution="attribution", attribution="European Central Bank")
    hosts = ("data-api.ecb.europa.eu",)
    datasets = [DatasetInfo(id="ecb.sdw", name="ECB Data Portal", provider="ecb", description="Reference exchange rates, policy rates, euro-area curve.",
                            asset_classes=["fx", "rate", "macro"], coverage="1999-", frequency="daily", latency="about 16:00 CET", licence="ESCB reuse policy",
                            source_url="https://data.ecb.europa.eu", used_by=["GP", "CRV"])]

    async def bars(self, inst, start=None):
        flow, key = inst.refs[self.id].split("/", 1)
        params = {"format": "csvdata"} | ({"startPeriod": pd.Timestamp(start).strftime("%Y-%m-%d")} if start else {})
        df = pd.read_csv(io.StringIO(await self.http.text(f"https://data-api.ecb.europa.eu/service/data/{flow}/{key}", params)))
        return self.result(pd.Series(df["OBS_VALUE"].values, index=pd.to_datetime(df["TIME_PERIOD"].astype(str))), f"{flow}.{key}",
                           f"https://data.ecb.europa.eu/data/datasets/{flow}/{flow}.{key}")


COT_CODES = {"ES": ("13874A", "E-mini S&P 500"), "NQ": ("209742", "Nasdaq-100 mini"), "VX": ("1170E1", "VIX futures"),
             "ZN": ("043602", "10Y T-Note"), "EUR": ("099741", "Euro FX"), "GBP": ("096742", "British pound"),
             "JPY": ("097741", "Japanese yen"), "BTC": ("133741", "Bitcoin CME"), "GOLD": ("088691", "Gold"),
             "SILVER": ("084691", "Silver"), "COPPER": ("085692", "Copper"), "WTI": ("067651", "WTI crude"),
             "NATGAS": ("023651", "Henry Hub gas"), "CORN": ("002602", "Corn"), "WHEAT": ("001602", "Wheat SRW"),
             "SOY": ("005602", "Soybeans")}


class CftcProvider(Provider):
    info = ProviderInfo(
        id="cftc", name="CFTC Commitments of Traders", url="https://publicreporting.cftc.gov", licence="US Government work (public domain)",
        terms_url="https://www.cftc.gov/WebPolicy/index.htm", redistribution="public-domain", limits="Socrata fair use")
    hosts = ("publicreporting.cftc.gov",)
    datasets = [DatasetInfo(id="cftc.cot", name="Commitments of Traders (legacy, futures only)", provider="cftc",
                            description="Commercial and non-commercial positioning by contract.", asset_classes=["index", "commodity", "fx", "crypto"],
                            coverage="1986-", frequency="weekly", latency="Tuesday positions, published Friday", units="contracts",
                            licence="Public domain", source_url="https://publicreporting.cftc.gov", used_by=["COT", "FNG"])]

    async def positions(self, code: str, weeks: int = 260) -> tuple[pd.DataFrame, object]:
        rows = await self.http.json("https://publicreporting.cftc.gov/resource/6dca-aqww.json", {
            "cftc_contract_market_code": COT_CODES[code][0], "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": weeks})
        if not rows:
            raise ProviderError(f"cftc: no reports for {code}")
        df = pd.DataFrame(rows)
        num = lambda c: pd.to_numeric(df[c], errors="coerce")  # noqa: E731
        out = pd.DataFrame({"open_interest": num("open_interest_all"),
                            "noncommercial": num("noncomm_positions_long_all") - num("noncomm_positions_short_all"),
                            "commercial": num("comm_positions_long_all") - num("comm_positions_short_all")})
        out.index = pd.to_datetime(df["report_date_as_yyyy_mm_dd"])
        out = out.sort_index()
        return out, self.provenance(f"COT {COT_CODES[code][1]}", self.info.url, out.index[-1], note="Positions as of Tuesday, published the following Friday")


class FinraProvider(Provider):
    info = ProviderInfo(
        id="finra", name="FINRA", url="https://www.finra.org/finra-data", licence="FINRA terms of use, non-commercial",
        terms_url="https://www.finra.org/terms-of-use", redistribution="personal", limits="static files")
    hosts = ("cdn.finra.org",)
    datasets = [DatasetInfo(id="finra.shortvol", name="Daily short-sale volume", provider="finra",
                            description="Off-exchange short-sale volume reported to FINRA facilities. Not short interest.",
                            asset_classes=["equity", "etf"], frequency="daily", latency="same evening", units="shares", licence="FINRA terms",
                            source_url="https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data", restrictions="Non-commercial", used_by=["SI"])]

    async def short_volume(self, symbol: str, days: int = 15) -> tuple[pd.DataFrame, object]:
        import asyncio

        async def day(d: pd.Timestamp):
            r = await self.http.get(f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d:%Y%m%d}.txt", ok_missing=True, missing=(403, 404))
            if r.status_code != 200:
                return None  # holiday or not yet published: the file store answers 403 for a file that does not exist
            for line in r.text.splitlines():
                f = line.split("|")
                if len(f) >= 5 and f[1] == symbol:
                    return {"date": d, "short": float(f[2]), "exempt": float(f[3]), "total": float(f[4])}
            return None

        dates = pd.bdate_range(end=utcnow().replace(tzinfo=None) - timedelta(hours=22), periods=days).normalize()
        rows = [r for r in await asyncio.gather(*(day(d) for d in dates)) if r]
        if not rows:
            raise ProviderError(f"finra: no short-sale volume for {symbol}")
        df = pd.DataFrame(rows).set_index("date")
        df["ratio"] = df["short"] / df["total"] * 100
        return df, self.provenance("Reg SHO daily", self.datasets[0].source_url, df.index[-1],
                                   note="Off-exchange volume only; market makers short routinely, so a high ratio is not itself bearish")
