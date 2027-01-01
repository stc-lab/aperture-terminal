"""Economies, energy, weather, hazards, research activity and attention."""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd

from ..core.errors import ApertureError
from ..core.schemas import utcnow
from ..providers.official import WB_INDICATORS
from .base import Param, View, chart, col, function, heatmap, kv, line, plot, table, text, world_map
from .markets import gather, snapshot

ISO3 = {"US": "USA", "GB": "GBR", "UK": "GBR", "DE": "DEU", "FR": "FRA", "IT": "ITA", "ES": "ESP", "JP": "JPN", "CN": "CHN", "IN": "IND", "BR": "BRA", "CA": "CAN", "AU": "AUS", "MX": "MEX", "KR": "KOR", "ZA": "ZAF", "TR": "TUR", "SA": "SAU", "CH": "CHE", "NL": "NLD", "SE": "SWE", "NO": "NOR", "PL": "POL", "ID": "IDN", "AR": "ARG", "NG": "NGA"}


@function("ECO", "Economy Profile", "Macro", "Growth, prices, labour, debt and trade for one country", [Param("country", "str", "US", "Country (ISO code)")], aliases=("MACRO", "ECST"))
async def eco(ctx, country) -> View:
    c = country.upper()
    c = "GB" if c == "UK" else c
    p = ctx.providers["worldbank"]
    v = View(f"Economy Profile: {c}")
    if c == "US":
        hist, errs = await gather(ctx, ["USCPI", "USCORECPI", "USUNEMP", "USNFP", "USAHE", "EFFR", "US10Y"])
        rows = []
        for h in hist:
            s = h.close.dropna()
            yoy = s.iloc[-1] / s[s.index <= s.index[-1] - pd.DateOffset(years=1)].iloc[-1] - 1 if h.inst.unit != "%" and len(s) > 13 and h.frequency == "monthly" else None
            rows.append({"symbol": h.inst.symbol, "name": h.inst.name, "last": s.iloc[-1], "prev": s.iloc[-2], "chg": s.iloc[-1] - s.iloc[-2], "yoy": yoy, "date": s.index[-1], "src": h.provenance.provider, "state": "STALE" if h.quality.stale_days else "CURRENT", "spark": s.iloc[-36:].tolist()})
            v.source(h.provenance)
        if rows:
            v.add(table([col("symbol", "Series", link="{symbol} GP"), col("name", "Name"), col("last", "Latest", "num"), col("prev", "Previous", "num"), col("chg", "Change", "chg"), col("yoy", "YoY", "chgpct"), col("state", "", "badge"), col("spark", "Trend", "spark"), col("date", "Period", "date"), col("src", "Source")], rows, "High-frequency indicators"))
        v.warn(*errs)

    async def one(code):
        try:
            return code, (await p.panel(code, [c], 1995)).iloc[:, 0].dropna()
        except (ApertureError, IndexError) as exc:
            return code, str(exc)

    got = dict(await asyncio.gather(*(one(k) for k in WB_INDICATORS)))
    ok = {k: s for k, s in got.items() if isinstance(s, pd.Series) and len(s)}
    if ok:
        v.source(p.provenance("World Development Indicators", f"https://data.worldbank.org/country/{c}", max(s.index[-1] for s in ok.values())))
        v.add(table([col("code", "Indicator", link=f"WB:{{code}}:{c} GP"), col("name", "Name"), col("last", "Latest", "big"), col("avg", "10Y mean", "big"), col("unit", "Unit"), col("spark", "Since 1995", "spark"), col("date", "Year", "date")], [{"code": k, "name": WB_INDICATORS[k][0], "unit": WB_INDICATORS[k][1], "last": s.iloc[-1], "avg": s.iloc[-10:].mean(), "spark": s.tolist(), "date": s.index[-1]} for k, s in ok.items()], "Structural indicators (annual)"))
        return v
    v.warn(next((s for s in got.values() if isinstance(s, str)), ""))
    iso3 = ISO3.get(c, c)
    od = ctx.providers["opendata"]
    for name, path, unit in (("GDP, current USD", "gdp/main/data/gdp.csv", 1e9), ("CPI inflation, %", "inflation/main/data/inflation-consumer.csv", 1)):
        df = await od.table(path)
        df = df[df["Country Code"] == iso3]
        if len(df):
            s = pd.Series(pd.to_numeric(df.iloc[:, -1]).values / unit, index=pd.to_datetime(df["Year"].astype(str) + "-12-31")).dropna()
            v.add(chart([line(name, s)], name + (" (billion)" if unit > 1 else "") + f". Latest {s.iloc[-1]:,.1f} in {s.index[-1]:%Y}", 170)).source(od.provenance(name, f"https://github.com/datasets/{path.split('/')[0]}", s.index[-1]))
    if not v.blocks:
        raise ApertureError(f"No macro data for {c}. " + "; ".join(v.warnings[:2]))
    return v


@function("ECOC", "Compare Economies", "Macro", "One World Bank indicator across countries", [Param("indicator", "str", "NY.GDP.MKTP.KD.ZG", "Indicator code"), Param("countries", "str", "US GB DE JP CN IN", "Countries", rest=True)], aliases=("WB",))
async def ecoc(ctx, indicator, countries) -> View:
    ps = [c.upper() for c in countries.replace(",", " ").split()][:15]
    p = ctx.providers["worldbank"]
    df = await p.panel(indicator, ["GB" if c == "UK" else c for c in ps], 1995)
    name, unit = WB_INDICATORS.get(indicator, (indicator, ""))
    last = [{"c": c, "v": df[c].dropna().iloc[-1], "y": df[c].dropna().index[-1], "spark": df[c].dropna().tolist()} for c in df if df[c].notna().any()]
    return View(f"{name} ({unit})").source(p.provenance(indicator, f"https://data.worldbank.org/indicator/{indicator}", df.index[-1])).add(chart([line(c, df[c]) for c in df], ""), table([col("c", "Country", link="ECO {c}"), col("v", "Latest", "big"), col("spark", "Since 1995", "spark"), col("y", "Year", "date")], sorted(last, key=lambda r: -r["v"])))


# Indicator, what it is, colour range and whether the middle of the range is neutral. The range is fixed, so a colour means the same every year.
WORLD = {
    "growth": ("NY.GDP.MKTP.KD.ZG", -8, 8, True, "num1"), "inflation": ("FP.CPI.TOTL.ZG", 0, 15, False, "num1"), "unemployment": ("SL.UEM.TOTL.ZS", 0, 20, False, "num1"),
    "ageing": ("SP.POP.65UP.TO.ZS", 0, 30, False, "num1"), "income": ("NY.GDP.PCAP.CD", 0, 80000, False, "num0"), "balance": ("BN.CAB.XOKA.GD.ZS", -10, 10, True, "num1")}
# Countries drawn on the map: ISO codes of the Natural Earth outlines in frontend/src/blocks/world.json.
DRAWN = set("AE AF AL AM AO AR AT AU AZ BA BD BE BF BG BI BJ BN BO BR BS BT BW BY BZ CA CD CF CG CH CI CL CM CN CO CR CU CY CZ DE DJ DK DO DZ EC EE EG EH ER ES ET FI FJ FK FR GA GB GE "
            "GH GL GM GN GQ GR GT GW GY HN HR HT HU ID IE IL IN IQ IR IS IT JM JO JP KE KG KH KP KR KW KZ LA LB LK LR LS LT LU LV LY MA MD ME MG MK ML MM MN MR MW MX MY MZ NA NC NE NG "
            "NI NL NO NP NZ OM PA PE PG PH PK PL PR PS PT PY QA RO RS RU RW SA SB SD SE SI SK SL SN SO SR SS SV SY SZ TD TF TG TH TJ TL TM TN TR TT TW TZ UA UG US UY UZ VE VN VU XK YE "
            "ZA ZM ZW".split())


@function("WMAP", "World Economic Map", "Macro", "One World Bank figure for every country, on a map", [Param("show", "choice", "growth", "Show", tuple(WORLD))], aliases=("WORLD",))
async def wmap(ctx, show) -> View:
    code, lo, hi, diverging, fmt = WORLD[show]
    name, unit = WB_INDICATORS[code]
    p = ctx.providers["worldbank"]
    this = utcnow().year
    df = await p.panel(code, ["all"], this - 6)
    latest = {c: s for c in df if c in DRAWN and len(s := df[c].dropna())}
    if not latest:
        raise ApertureError(f"The World Bank has no recent figures for {name}")
    rows = sorted(({"c": c, "v": float(s.iloc[-1]), "prev": float(s.iloc[-2]) if len(s) > 1 else None, "y": s.index[-1]} for c, s in latest.items()), key=lambda r: -r["v"])
    return View("World Economic Map").source(p.provenance(code, f"https://data.worldbank.org/indicator/{code}", max(r["y"] for r in rows))).add(
        world_map([{"c": r["c"], "v": r["v"], "y": r["y"]} for r in rows], f"{name}, {unit}", lo, hi, fmt, diverging, link="ECO {c}"),
        table([col("c", "Country", "country", link="ECO {c}"), col("v", f"Latest, {unit}", fmt), col("prev", "Year before", fmt), col("y", "Year", "year")], rows, f"{len(rows)} countries, highest first")).warn(
        "Annual figures. The latest year differs by country and is shown for each; figures older than six years are left out")


@function("DBN", "Find Economic Data", "Macro", "Search about 100 statistical institutes through DBnomics", [Param("query", "str", "consumer price index", "Search", rest=True)], aliases=("ECOS",))
async def dbn(ctx, query) -> View:
    p = ctx.providers["dbnomics"]
    rows = await p.search(query)
    for r in rows:
        r["url"] = f"https://db.nomics.world/{r['provider']}/{r['dataset']}"
    return View(f"Economic Data: {query}").source(p.provenance("search", "https://db.nomics.world")).add(table([col("provider", "Institute"), col("dataset", "Dataset", url="url"), col("name", "Name", wrap=True), col("series", "Series", "int")], rows), text("Chart any series with: DBN:<institute>/<dataset>/<series> GP"))


@function("ENRG", "Energy Monitor", "Macro", "Oil and gas prices, spreads, volatility and correlation", aliases=("OILGAS", "CMDTY"))
async def enrg(ctx) -> View:
    f = await ctx.market.frame(["BRENT", "WTI", "NATGAS"], 5)
    v = View("Energy Monitor").source(*f.provenance).warn(*f.warnings)
    spread = f.prices["BRENT"] - f.prices["WTI"]
    vol = f.returns.rolling(30).std() * np.sqrt(252) * 100
    from .markets import COLUMNS
    v.add(table(COLUMNS, [snapshot(h) for h in f.histories.values()]), chart([line("Brent", f.prices["BRENT"]), line("WTI", f.prices["WTI"])], "Crude spot, USD/bbl"), chart([line("Brent minus WTI", spread)], "Transatlantic spread, USD/bbl", 150), chart([line(c, vol[c]) for c in vol], "30-day realised volatility, %", 170), heatmap(f.returns.columns, f.returns.columns, f.returns.corr(), "Return correlation, 5 years", -1, 1, "num2"))
    return v.warn("Spot prices from EIA lag by up to a week. Storage and refinery data need a free EIA key and are on the roadmap.")


@function("WX", "Crop-Belt Weather", "Alternative", "Rain and temperature in major growing regions", aliases=("WEATHER",))
async def wx(ctx) -> View:
    rows, prov = await ctx.providers["openmeteo"].belts()
    return View("Crop-Belt Weather").source(prov).add(table([col("region", "Region"), col("rain_past", "Rain, past 14 days mm", "num0"), col("rain_next", "Forecast, 7 days mm", "num0"), col("tmax", "Forecast high °C", "num1"), col("tmin", "Forecast low °C", "num1")], rows)).warn("Single representative points, not regional averages")


@function("HAZ", "Hazard Monitor", "Alternative", "Significant earthquakes and severe US weather", aliases=("HAZARD", "QUAKE"))
async def haz(ctx) -> View:
    p, v = ctx.providers["hazards"], View("Hazard Monitor")
    for name, fn, cols in (("Earthquakes, magnitude 4.5+, past week", p.quakes, [col("mag", "Mag", "num1"), col("place", "Place", url="url"), col("time", "Time", "datetime")]), ("Severe US weather alerts", p.alerts, [col("event", "Event"), col("severity", "Severity"), col("area", "Area", wrap=True), col("ends", "Ends", "datetime")])):
        try:
            rows = await fn()
            v.add(table(cols, sorted(rows, key=lambda r: -r.get("mag", 0))[:40], f"{name}: {len(rows)}"))
        except ApertureError as exc:
            v.warn(str(exc))
    if not v.blocks:
        raise ApertureError("; ".join(v.warnings))
    return v.source(p.provenance("hazard feeds", p.info.url))


@function("GRID", "GB Power Grid", "Alternative", "Generation mix and carbon intensity", aliases=("CARBON",))
async def grid(ctx) -> View:
    d, prov = await ctx.providers["carbongb"].now()
    mix = sorted(d["mix"].items(), key=lambda x: -x[1])
    i = d["intensity"]
    return View("GB Power Grid", refresh=1800).source(prov).add(kv([("Carbon intensity, actual", f"{i.get('actual') if i.get('actual') is not None else 'pending'} gCO₂/kWh"), ("Forecast", f"{i['forecast']} gCO₂/kWh"), ("Index", i["index"], "badge")], "", 3), plot([{"name": "Share", "kind": "bar", "x": [k for k, _ in mix], "y": [x for _, x in mix]}], "Generation mix, %"))


@function("RSCH", "Research Activity", "Alternative", "Scholarly output on a technology or topic", [Param("topic", "str", "solid state battery", "Topic", rest=True)], aliases=("SCIENCE",))
async def rsch(ctx, topic) -> View:
    d, prov = await ctx.providers["openalex"].topic(topic)
    years = {y: n for y, n in sorted(d["years"].items()) if 1990 <= y <= pd.Timestamp.now().year}
    rows = [{**r, "url": r.get("doi") or r["id"]} for r in d["top"]]
    return View(f"Research Activity: {topic}").source(prov).add(plot([{"name": "Works", "kind": "bar", "x": list(years), "y": list(years.values())}], "Publications per year (latest year is incomplete)"), table([col("publication_year", "Year", "int0"), col("title", "Most cited", url="url", wrap=True), col("cited_by_count", "Citations", "int")], rows)).warn("Counts depend on wording and database coverage")


@function("ATTN", "Media Attention", "Alternative", "Share of worldwide coverage and its tone over three months", [Param("query", "str", "inflation", "Topic", rest=True)], aliases=("TREND",))
async def attn(ctx, query) -> View:
    g = ctx.providers["gdelt"]
    vol, p1 = await g.timeline(query, "timelinevol")
    tone, p2 = await g.timeline(query, "timelinetone")
    d = vol.resample("D").mean()
    z = (d.iloc[-1] - d.mean()) / d.std() if d.std() else 0
    return View(f"Media Attention: {query}").source(p1, p2).add(kv([("Latest share of coverage", d.iloc[-1] / 100, "pct4"), ("Against 3-month mean", f"{z:+.1f} σ")], "", 2), chart([{**line("Share of coverage, %", d), "kind": "area"}], "Volume"), chart([line("Tone", tone.resample("D").mean())], "GDELT average tone (negative is critical)", 160))
