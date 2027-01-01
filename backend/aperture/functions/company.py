"""Company research from SEC filings."""

from __future__ import annotations

import asyncio
import re

import numpy as np
import pandas as pd

from ..analytics import fundamentals as fa
from ..core.errors import ApertureError, InsufficientData
from ..core.schemas import AssetClass
from ..nlp.documents import compare_language, theme_rates
from ..nlp.guidance import extract
from ..nlp.sentiment import score
from .base import Param, View, chart, col, function, kv, line, menu, plot, table, text, treemap

SYMBOL = Param("symbol", "symbol", "AAPL", "Company")
EQ = (AssetClass.EQUITY,)
MONEY = {"EBITDA", "Free cash flow", "Total debt", "Net debt"}
MULTIPLE = {"Asset turnover", "Current ratio", "Quick ratio", "Debt / equity", "Net debt / EBITDA", "Interest coverage"}


def _label(end: pd.Timestamp, period: str) -> str:
    return f"{end:%b %Y}" if period == "quarterly" else f"FY {end:%b %y}"


@function("FA", "Financial Analysis", "Company", "Statements as reported and ratios as calculated, from filed XBRL", [
    SYMBOL, Param("period", "choice", "annual", "Period", ("annual", "quarterly")), Param("section", "choice", "all", "Section", ("all", "IS", "BS", "CF", "ratios")), Param("asof", "date", None, "As known on", advanced=True)], aliases=("FINANCIALS",), asset_classes=EQ)
async def fa_fn(ctx, symbol, period, section, asof) -> View:
    inst, facts, prov, warns = await ctx.company.facts(symbol)
    st = fa.statement(facts, period, asof.isoformat() if asof else None)
    n = 8 if period == "annual" else 10
    t = st["table"].iloc[:, -n:]
    cols = [col("line", "USD millions unless noted"), *(col(f"c{i}", _label(c, period), "num") for i, c in enumerate(t.columns)), col("spark", "Trend", "spark")]
    v = View(f"{inst.symbol} Financial Analysis" + (f" as known on {asof}" if asof else ""), symbol=inst.symbol).source(prov).warn(*warns)
    if section in ("all", "IS"):
        end = t.columns[-1]
        flow = fa.income_flow(t[end])
        if flow:
            v.add({"type": "flow", "title": f"Where the money went, {_label(end, period)}, USD", "nodes": flow[0], "links": flow[1]})
        x = [_label(c, period) for c in t.columns]
        bars = [{"name": n, "kind": "bar", "x": x, "y": (t.loc[k] / 1e9).tolist()} for k, n in (("Revenue", "Revenue"), ("Operating income", "Operating profit"), ("Net income", "Net income")) if k in t.index and t.loc[k].notna().any()]
        if bars:
            v.add(plot(bars, "Revenue and profit, USD billion", height=190))
    for key, name in (("IS", "Income statement"), ("BS", "Balance sheet"), ("CF", "Cash flow")):
        if section not in ("all", key):
            continue
        rows = []
        for ln in t.index:
            spec = fa.BY_NAME[ln]
            if spec.statement != key:
                continue
            scale = 1 if spec.unit == "USD/shares" else 1e6
            rows.append({"line": ln + (" (USD)" if scale == 1 else " (m)" if spec.unit == "shares" else ""), **{f"c{i}": t.loc[ln, c] / scale for i, c in enumerate(t.columns)}, "spark": t.loc[ln].tolist(),
                         "_marks": {f"c{i}": "†" for i, c in enumerate(t.columns) if (ln, c) in st["derived"]}, "_tip": st["source"].get((ln, t.columns[-1]), "")})
        if rows:
            v.add(table(cols, rows, f"{name}: as reported", compact=True))
    if section in ("all", "ratios"):
        r = fa.ratios(st).iloc[:, -n:]
        rows = []
        for ln in r.index:
            if r.loc[ln].isna().all():
                continue
            f = "num" if ln in MONEY | MULTIPLE else "pct"
            rows.append({"line": ln, "_fmt": f, **{f"c{i}": x / 1e6 if ln in MONEY else x for i, x in enumerate(r.loc[ln])}, "spark": r.loc[ln].tolist()})
        v.add(table(cols, rows, "Terminal calculations", compact=True))
    if st["derived"]:
        v.warn("† derived by subtracting year-to-date figures; the quarter was not filed on its own")
    if st["restated"]:
        v.add(table([col("line", "Line"), col("period", "Period", "date"), col("first", "First filed", "big"), col("latest", "Latest filed", "big"), col("change", "Change", "chgpct")], sorted(st["restated"], key=lambda x: x["period"], reverse=True)[:12], "Figures later refiled at a different value (restatement, split or reclassification)"))
    return v


async def _price(ctx, inst) -> tuple[float | None, object, str]:
    try:
        q = await ctx.market.quote(inst)
    except ApertureError as exc:
        return None, None, str(exc)
    return q.last, q.provenance, "Valuation uses a proxy price: " + q.provenance.note if "PROXY" in q.provenance.note else ""


@function("VAL", "Valuation", "Company", "Trailing multiples, quality score and what growth the price implies", [SYMBOL, Param("price", "float", None, "Price override", lo=0.0001), Param("discount", "float", 9, "Discount rate %", lo=3, hi=30), Param("terminal", "float", 2.5, "Terminal growth %", lo=-2, hi=5)], aliases=("RVAL",), asset_classes=EQ)
async def val(ctx, symbol, price, discount, terminal) -> View:
    inst, facts, prov, warns = await ctx.company.facts(symbol)
    annual = fa.statement(facts, "annual")
    v = View(f"{inst.symbol} Valuation", symbol=inst.symbol).source(prov).warn(*warns)
    if price is None:
        price, pp, note = await _price(ctx, inst)
        v.source(pp).warn(note)
    try:
        x, basis = fa.ttm(fa.statement(facts, "quarterly")), "trailing twelve months"
    except InsufficientData as exc:
        x, basis = annual["table"].iloc[:, -1].to_dict(), "last fiscal year"
        v.warn(f"{exc}; using the last fiscal year")
    score_ = fa.piotroski(annual)
    if price:
        g = fa.ratios(annual).loc["EPS growth"].dropna()
        m = fa.valuation(price, x, float(g.iloc[-1]) if len(g) else None)
        v.add(kv([("Price", price, "num"), *((k, y, "big" if k in ("Market cap", "Enterprise value") else "pct" if "ield" in k else "num") for k, y in m.items())], f"Multiples on {basis}", 4))
        fcf = x.get("Operating cash flow", np.nan) - x.get("Capital expenditure", np.nan)
        try:
            implied = fa.reverse_dcf(m["Enterprise value"], fcf, discount / 100, terminal / 100)
            past = fa.ratios(annual).loc["Free cash flow"].dropna()
            hist = f" Free cash flow actually grew {(past.iloc[-1] / past.iloc[0]) ** (1 / (len(past) - 1)) - 1:.1%} a year over the {len(past) - 1} years on file." if len(past) > 3 and past.iloc[0] > 0 and past.iloc[-1] > 0 else ""
            v.add(text(f"At a {discount:g}% discount rate and {terminal:g}% terminal growth, today's enterprise value equals ten years of free cash flow growing {implied:.1%} a year.{hist}", "Reverse DCF"))
        except (InsufficientData, ValueError) as exc:
            v.warn(f"Reverse DCF not available: {exc}")
    else:
        v.warn("No price source for this security, so multiples cannot be calculated. Enter a price above.")
    if score_:
        got = [ok for _, ok in score_ if ok is not None]
        v.add(table([col("test", "Test"), col("ok", "Result", "badge")], [{"test": n, "ok": "PASS" if ok else "FAIL" if ok is not None else "NO DATA"} for n, ok in score_], f"Piotroski F-score: {sum(got)} of {len(got)} testable"))
    return v.warn("Forward multiples are absent because no free, licensed source of analyst estimates was found")


@function("EARN", "Earnings Report", "Company", "Latest quarter against history, with market reaction and filing links", [SYMBOL, Param("consensus", "float", None, "Consensus EPS (yours)")], aliases=("EARNINGS", "ERN"), asset_classes=EQ)
async def earn(ctx, symbol, consensus) -> View:
    inst, facts, prov, warns = await ctx.company.facts(symbol)
    st = fa.statement(facts, "quarterly")
    t, r = st["table"], fa.ratios(st)
    last = t.columns[-1]
    v = View(f"{inst.symbol} Earnings: quarter to {last:%d %b %Y}", symbol=inst.symbol).source(prov).warn(*warns)
    year = t.columns[-5] if t.shape[1] > 4 and 350 < (last - t.columns[-5]).days < 380 else None
    rows = []
    for ln in ("Revenue", "Gross profit", "Operating income", "Net income", "EPS diluted", "Operating cash flow", "Capital expenditure", "Buybacks", "Dividends paid"):
        if ln in t.index and pd.notna(t.loc[ln, last]):
            now, ya, pq = t.loc[ln, last], t.loc[ln, year] if year is not None else np.nan, t.loc[ln].iloc[-2] if t.shape[1] > 1 else np.nan
            rows.append({"line": ln, "now": now, "ya": ya, "yoy": now / ya - 1 if ya > 0 else None, "pq": pq, "qoq": now / pq - 1 if pq > 0 else None, "kind": "derived" if (ln, last) in st["derived"] else "reported"})
    v.add(table([col("line", "Line"), col("now", "Quarter", "big"), col("ya", "Year ago", "big"), col("yoy", "YoY", "chgpct"), col("pq", "Prior quarter", "big"), col("qoq", "QoQ", "chgpct"), col("kind", "Basis")], rows, "Results (USD)"))
    mg = [{"line": k, "now": r.loc[k, last], "ya": r.loc[k, year] if year is not None else None, "chg": (r.loc[k, last] - r.loc[k, year]) * 1e4 if year is not None else None} for k in ("Gross margin", "Operating margin", "Net margin", "FCF margin") if pd.notna(r.loc[k, last])]
    v.add(table([col("line", "Margin"), col("now", "Quarter", "pct"), col("ya", "Year ago", "pct"), col("chg", "Change", "bp")], mg, "Margins: terminal calculations"))
    bal = [(k, t.loc[k, last], "big") for k in ("Cash", "Short-term investments", "Inventory", "Total assets", "Long-term debt", "Equity") if k in t.index and pd.notna(t.loc[k, last])]
    v.add(kv([*bal, ("Net debt", r.loc["Net debt", last], "big")], "Balance sheet", 4))
    for k in ("Revenue", "EPS diluted"):
        if k in t.index:
            s = t.loc[k].dropna().iloc[-16:]
            v.add(plot([{"name": k, "kind": "bar", "x": [_label(c, "quarterly") for c in s.index], "y": s.tolist()}], k if k == "Revenue" else "EPS diluted: filed quarters only, a fourth quarter is not filed separately", height=150))
    if consensus is not None and "EPS diluted" in t.index and pd.notna(t.loc["EPS diluted", last]):
        actual = t.loc["EPS diluted", last]
        v.add(kv([("Actual EPS (GAAP, reported)", actual, "num"), ("Consensus (entered by you)", consensus, "num"), ("Surprise", actual - consensus, "chg"), ("Surprise %", (actual - consensus) / abs(consensus) if consensus else None, "chgpct")], "Against expectations", 4))
        v.warn("Consensus often refers to adjusted EPS; the actual here is GAAP")
    else:
        v.warn("No free licensed consensus source exists. Enter a consensus figure above to calculate the surprise.")
    try:
        filings = [f for f in await ctx.company.sec.filings(await ctx.company.cik(inst), {"8-K", "10-Q", "10-K"}, 60) if f["form"] != "8-K" or "2.02" in f["items"]]
        releases = [f for f in filings if f["form"] == "8-K"][:12]
        v.add(table([col("filed", "Filed", "date"), col("form", "Form"), col("description", "Document", url="url"), col("period", "Period", "date")], filings[:12], "Source documents"))
        if releases:
            v.add(await _reaction(ctx, inst, releases))
    except ApertureError as exc:
        v.warn(f"Market reaction not available: {exc}")
    if st["restated"]:
        v.warn(f"{len(st['restated'])} historical figures were later refiled at a different value; see FA")
    return v.add(menu([(f"{inst.symbol} FA quarterly", "Full statements", ""), (f"{inst.symbol} LANG", "Language change", "What management says differently from last time"), (f"{inst.symbol} VAL", "Valuation", "")], "Next"))


async def _reaction(ctx, inst, releases) -> dict:
    h = await ctx.market.history(inst)
    c = h.close.dropna()
    rows = []
    for f in releases:
        # Releases accepted after 16:00 New York time move the next session.
        when = pd.Timestamp(f["accepted"] or f["filed"])
        when = (when.tz_localize("UTC") if when.tzinfo is None else when).tz_convert("America/New_York")
        day = when.tz_localize(None).normalize() + pd.Timedelta(days=int(when.hour >= 16))
        i = c.index.searchsorted(day)
        if 0 < i < len(c) and (c.index[i] - day).days <= 4:
            rows.append({"date": c.index[i], "move": c.iloc[i] / c.iloc[i - 1] - 1, "week": c.iloc[i + 4] / c.iloc[i - 1] - 1 if i + 4 < len(c) else None})
    if not rows:
        raise InsufficientData("price history does not cover the release dates")
    return table([col("date", "Session", "date"), col("move", "First session", "chgpct"), col("week", "Five sessions", "chgpct")], rows, f"Market reaction ({h.provenance.provider} prices)")


@function("FIL", "Filings", "Company", "Recent SEC filings with links to the originals", [SYMBOL, Param("form", "str", "", "Form type")], aliases=("FILINGS", "CF"), asset_classes=(AssetClass.EQUITY, AssetClass.ETF))
async def fil(ctx, symbol, form) -> View:
    inst = ctx.market.resolve(symbol)
    rows = await ctx.company.sec.filings(await ctx.company.cik(inst), {form.upper()} if form else None, 100)
    v = View(f"{inst.symbol} Filings", symbol=inst.symbol).source(ctx.company.sec.provenance("submissions", "https://www.sec.gov/search-filings", rows[0]["filed"] if rows else None))
    return v.add(table([col("filed", "Filed", "date"), col("form", "Form"), col("description", "Document", url="url"), col("period", "Period", "date"), col("items", "8-K items")], rows, f"{len(rows)} filings"), menu([(f"{inst.symbol} IDX", "Index for semantic search", "Downloads the latest 10-K and 10-Qs")], "Next"))


@function("INS", "Insider Transactions", "Company", "Form 4 purchases and sales by officers, directors and 10% owners", [SYMBOL], aliases=("INSIDER",), asset_classes=EQ)
async def ins(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    rows = await ctx.company.sec.insider(await ctx.company.cik(inst), 30)
    codes = {"P": "Open-market buy", "S": "Open-market sale", "A": "Grant", "M": "Option exercise", "F": "Tax withholding", "G": "Gift", "D": "Return to issuer", "C": "Conversion"}
    for r in rows:
        r["kind"], r["value"] = codes.get(r["code"], r["code"]), r["shares"] * r["price"]
    total = lambda c: sum(r["value"] for r in rows if r["code"] == c and np.isfinite(r["value"]))  # noqa: E731
    v = View(f"{inst.symbol} Insider Transactions", symbol=inst.symbol).source(ctx.company.sec.provenance("Form 4", "https://www.sec.gov/search-filings", rows[0]["filed"] if rows else None))
    return v.add(kv([("Open-market buys", total("P"), "big"), ("Open-market sales", total("S"), "big"), ("Transactions", len(rows), "int")], "In the filings shown", 3),
                 table([col("date", "Date", "date"), col("owner", "Owner", url="url"), col("role", "Role"), col("kind", "Type"), col("shares", "Shares", "int"), col("price", "Price", "num"), col("value", "Value", "big"), col("after", "Held after", "int")], rows)).warn("Sales are often pre-scheduled or for tax; only open-market purchases use an insider's own fresh money")


@function("DVD", "Dividends & Capital Returns", "Company", "Dividends, buybacks, issuance and share count from filings", [SYMBOL], aliases=("DIVIDEND",), asset_classes=EQ)
async def dvd(ctx, symbol) -> View:
    inst, facts, prov, warns = await ctx.company.facts(symbol)
    t = fa.statement(facts, "annual")["table"]
    get = lambda n: t.loc[n] if n in t.index else pd.Series(np.nan, t.columns)  # noqa: E731
    d = pd.DataFrame({"dps": get("Dividends per share"), "paid": get("Dividends paid"), "buyback": get("Buybacks"), "sbc": get("Stock compensation"), "shares": get("Diluted shares"), "ni": get("Net income"), "fcf": get("Operating cash flow") - get("Capital expenditure")})
    d["growth"], d["payout"], d["share_chg"] = d["dps"] / d["dps"].shift().where(d["dps"].shift() > 0) - 1, d["paid"] / d["ni"].where(d["ni"] > 0), d["shares"].pct_change(fill_method=None)
    d["returned"] = (d["paid"].fillna(0) + d["buyback"].fillna(0)) / d["fcf"].where(d["fcf"] > 0)
    rows = [{"fy": i, **r} for i, r in d.iloc[::-1].to_dict("index").items()]
    splits = facts[facts["concept"].str.contains("StockSplitConversionRatio")].drop_duplicates(["end", "value"])
    v = View(f"{inst.symbol} Dividends & Capital Returns", symbol=inst.symbol).source(prov).warn(*warns, "Per-share figures are as filed: years before a split are restated only where the company refiled them", "Ex-dividend and payment dates are not in XBRL; see the 8-K links in FIL")
    v.add(table([col("fy", "Year to", "date"), col("dps", "DPS", "num"), col("growth", "Growth", "chgpct"), col("payout", "Payout", "pct"), col("paid", "Dividends", "big"), col("buyback", "Buybacks", "big"), col("sbc", "Stock comp", "big"), col("shares", "Diluted shares", "big"), col("share_chg", "Share change", "chgpct"), col("returned", "Returned / FCF", "pct0")], rows))
    if len(splits):
        v.add(table([col("end", "Date", "date"), col("value", "Ratio", "num"), col("form", "Form"), col("filed", "Filed", "date")], splits.sort_values("end", ascending=False).head(8), "Stock splits tagged in filings"))
    return v


@function("SI", "Short-Sale Volume", "Company", "Daily off-exchange short volume reported to FINRA", [SYMBOL, Param("days", "int", 20, "Days", lo=5, hi=60)], aliases=("SHORT",), asset_classes=(AssetClass.EQUITY, AssetClass.ETF))
async def si(ctx, symbol, days) -> View:
    inst = ctx.market.resolve(symbol)
    df, prov = await ctx.providers["finra"].short_volume(inst.symbol, days)
    return View(f"{inst.symbol} Short-Sale Volume", symbol=inst.symbol).source(prov).add(chart([{**line("Short share of off-exchange volume, %", df["ratio"]), "kind": "histogram"}], "", 200), table([col("date", "Date", "date"), col("short", "Short", "int"), col("total", "Reported total", "int"), col("ratio", "Short %", "num")], [{"date": i, **r} for i, r in df.iloc[::-1].to_dict("index").items()])).warn("This is trading volume, not short interest (open positions)")


MANAGERS = {"Berkshire Hathaway": "1067983", "Bridgewater Associates": "1350694", "Renaissance Technologies": "1037389", "Pershing Square": "1336528", "Scion Asset Management": "1649339", "Tiger Global": "1167483", "Soros Fund Management": "1029160", "Baupost Group": "1061768"}


@function("HOLD", "Institutional Holdings (13F)", "Company", "A manager's reported US equity positions", [Param("manager", "str", "", "Manager name or CIK", rest=True)], aliases=("13F",))
async def hold(ctx, manager) -> View:
    if not manager:
        return View("Institutional Holdings").add(menu([(f"HOLD {c}", n, f"CIK {c}") for n, c in MANAGERS.items()], "Choose a manager, or type HOLD <CIK>"))
    cik = manager if manager.isdigit() else next((c for n, c in MANAGERS.items() if manager.lower() in n.lower()), None)
    if cik is None:
        raise ApertureError("Give the manager's SEC CIK number, or pick one from HOLD")
    df, f = await ctx.company.sec.holdings_13f(cik)
    total = df["value"].sum()
    df["weight"] = df["value"] / total
    hhi = float((df["weight"] ** 2).sum())
    name = (await ctx.company.sec.submissions(cik))["name"]
    return View(f"{name}: 13F for {f['period']}").source(ctx.company.sec.provenance(f"13F-HR {f['accession']}", f["url"], f["filed"])).add(
        kv([("Reported value", total, "big"), ("Positions", len(df), "int"), ("Top 10 share", df["weight"].head(10).sum(), "pct"), ("Effective positions", 1 / hhi, "num1"), ("Filed", f["filed"], "date")], "Summary", 5),
        table([col("issuer", "Issuer"), col("class", "Class"), col("put_call", "Option"), col("shares", "Shares", "int"), col("value", "Value", "big"), col("weight", "Weight", "pct"), col("weight", "", "bar")], df.head(100))).warn("13F covers US-listed long positions only and is up to 45 days old when filed; shorts, cash and foreign holdings are absent")


@function("GUID", "Company Guidance", "Company", "Outlook statements quoted from recent earnings releases", [SYMBOL, Param("count", "int", 4, "Releases", lo=1, hi=12)], aliases=("GUIDANCE",), asset_classes=EQ)
async def guid(ctx, symbol, count) -> View:
    inst = ctx.market.resolve(symbol)
    sec = ctx.company.sec
    rel = await sec.releases(await ctx.company.cik(inst), count)
    if not rel:
        raise InsufficientData(f"{inst.symbol} has no 8-K earnings releases on file")
    v = View(f"{inst.symbol} Guidance", symbol=inst.symbol)
    rows, empty = [], []
    for r in rel:
        found = extract(await sec.document(r["exhibit"])) if r["exhibit"] else []
        rows += [{**g, "filed": r["filed"], "url": r["exhibit"]} for g in found]
        if not found:
            empty.append(r["filed"])
        v.source(sec.provenance(f"8-K exhibit {r['filed']}", r["exhibit"] or r["url"], r["filed"]))
    if rows:
        v.add(table([col("filed", "Released", "date", url="url"), col("metric", "Metric"), col("figure", "Figure quoted"), col("period", "Period named"), col("stance", "Wording"), col("text", "Statement", wrap=True)], rows, f"{len(rows)} statements from {len(rel) - len(empty)} releases"))
    else:
        v.add(text(f"No numeric outlook was found in the last {len(rel)} releases. Many companies give guidance only on the call."))
    if empty:
        v.warn(f"No numeric outlook found in the release{'s' if len(empty) > 1 else ''} filed {', '.join(empty)}")
    return v.warn("Statements are found by pattern matching and quoted as written; open the release to confirm the context")


@function("LANG", "Management Language Change", "Company", "What the latest filing says differently from an earlier one", [SYMBOL, Param("form", "choice", "10-K", "Form", ("10-K", "10-Q")), Param("back", "int", 1, "Compare with N filings earlier", lo=1, hi=8)], aliases=("LANGUAGE",), asset_classes=EQ)
async def lang(ctx, symbol, form, back) -> View:
    inst, ids = await ctx.company.index_filings(symbol, {form}, back + 1)
    if len(ids) <= back:
        raise InsufficientData(f"Only {len(ids)} {form} filings on file")
    new, old = ctx.docs.text(ids[0]), ctx.docs.text(ids[back])
    meta = {r["id"]: r for r in ctx.app.query("SELECT * FROM documents WHERE entity=?", (inst.symbol,))}
    async with ctx.heavy:
        c = await asyncio.to_thread(compare_language, old, new, ctx.embedder)
    v = View(f"{inst.symbol} Language Change: {meta[ids[back]]['period']} to {meta[ids[0]]['period']}", symbol=inst.symbol)
    v.source(ctx.company.sec.provenance(meta[ids[0]]["title"], meta[ids[0]]["url"], meta[ids[0]]["published_at"]), ctx.company.sec.provenance(meta[ids[back]]["title"], meta[ids[back]]["url"], meta[ids[back]]["published_at"]))
    a, b = c["tone"]
    v.add(table([col("m", "Measure"), col("old", "Earlier", "num2"), col("new", "Latest", "num2"), col("chg", "Change", "chg")], [
        {"m": "Tone (-1 to 1)", "old": a.score, "new": b.score, "chg": b.score - a.score}, {"m": "Uncertain words per 1,000", "old": a.uncertainty * 1000, "new": b.uncertainty * 1000, "chg": (b.uncertainty - a.uncertainty) * 1000},
        {"m": "Length, thousand words", "old": a.words / 1000, "new": b.words / 1000, "chg": (b.words - a.words) / 1000}], "Tone and uncertainty"))
    ta, tb = c["themes"]
    v.add(table([col("theme", "Theme"), col("old", "Earlier", "num2"), col("new", "Latest", "num2"), col("chg", "Change", "chg")], sorted([{"theme": k, "old": ta[k], "new": tb[k], "chg": tb[k] - ta[k]} for k in ta], key=lambda r: -abs(r["chg"])), "Theme mentions per 1,000 words"))
    words = [col("w", "Word"), col("old", "Earlier", "int"), col("new", "Latest", "int"), col("z", "z", "num1")]
    v.add(table(words, [dict(zip(("w", "old", "new", "z"), r, strict=True)) for r in c["rising"]], "Used more"), table(words, [dict(zip(("w", "old", "new", "z"), r, strict=True)) for r in c["fading"]], "Used less"))
    if c["new_sentences"]:
        v.add(table([col("nearest", "Closest match", "num2"), col("text", "Sentence with no close counterpart in the earlier filing", wrap=True)], c["new_sentences"], "Materially new statements"))
    elif not ctx.embedder.installed:
        v.warn("Install the local embedding model (MODEL INSTALL) to find new sentences by meaning")
    return v.warn("Word frequency describes a document; it is not evidence of intent")


@function("THEME", "Theme Tracker", "Company", "How often filings mention demand, pricing, debt, AI and other themes over time", [SYMBOL, Param("form", "choice", "10-K", "Form", ("10-K", "10-Q")), Param("count", "int", 6, "Filings", lo=2, hi=12)], asset_classes=EQ)
async def theme(ctx, symbol, form, count) -> View:
    from .base import heatmap

    inst, ids = await ctx.company.index_filings(symbol, {form}, count)
    meta = {r["id"]: r for r in ctx.app.query("SELECT * FROM documents WHERE entity=?", (inst.symbol,))}
    ids = ids[::-1]
    texts = [ctx.docs.text(i) for i in ids]
    rates = pd.DataFrame([theme_rates(x) for x in texts], index=[meta[i]["period"] for i in ids])
    z = (rates - rates.mean()) / rates.std().replace(0, np.nan)
    tones = [score(x) for x in texts]
    v = View(f"{inst.symbol} Theme Tracker", symbol=inst.symbol).source(*(ctx.company.sec.provenance(meta[i]["title"], meta[i]["url"], meta[i]["published_at"]) for i in ids))
    return v.add(heatmap(rates.index, rates.columns, z.T, "Mentions relative to this company's own average (standard deviations)", -2, 2, "num1"), heatmap(rates.index, rates.columns, rates.T, "Mentions per 1,000 words", 0, None, "num1", False),
                 plot([{"name": "Tone", "kind": "line", "x": list(rates.index), "y": [t.score for t in tones]}, {"name": "Uncertainty ×10", "kind": "line", "x": list(rates.index), "y": [t.uncertainty * 10 for t in tones]}], "Tone and uncertainty"))


@function("EQS", "Equity Screener", "Company", "Filter the companies whose filings you have loaded", [
    Param("sector", "str", "", "Sector contains"), Param("min_growth", "float", None, "Min revenue growth %"), Param("min_margin", "float", None, "Min operating margin %"), Param("min_roic", "float", None, "Min ROIC %"), Param("max_leverage", "float", None, "Max net debt/EBITDA"),
    Param("max_pe", "float", None, "Max P/E"), Param("min_f", "int", None, "Min F-score", lo=0, hi=9), Param("sort", "choice", "roic", "Sort by", ("roic", "growth", "margin", "leverage", "pe", "fcf_yield", "fscore"))], aliases=("SCREENER", "SCREEN"))
async def eqs(ctx, sector, min_growth, min_margin, min_roic, max_leverage, max_pe, min_f, sort) -> View:
    loaded = await asyncio.to_thread(ctx.store.fact_entities)
    if not loaded:
        return View("Equity Screener").add(text("The screener works on companies stored locally. Load some first: open any company with FA, or load a whole sector with EQLOAD."), menu([("EQLOAD Energy 20", "Load 20 energy companies", "About one minute at the SEC's fair-access rate"), ("EQLOAD Technology 20", "Load 20 technology companies", "")]))
    rows = []
    for s in loaded:
        inst = ctx.app.instrument(s)
        if inst is None or (sector and sector.lower() not in inst.sector.lower()):
            continue
        try:
            st = fa.statement(await asyncio.to_thread(ctx.store.facts, s), "annual")
        except InsufficientData:
            continue
        r, f = fa.ratios(st).iloc[:, -1], fa.piotroski(st)
        row = {"symbol": s, "name": inst.name, "sector": inst.sector, "fy": st["table"].columns[-1], "revenue": st["table"].iloc[:, -1].get("Revenue"), "growth": r["Revenue growth"], "margin": r["Operating margin"], "roic": r["ROIC"], "leverage": r["Net debt / EBITDA"], "fscore": sum(bool(o) for _, o in f), "pe": None, "fcf_yield": None}
        hist = ctx.store.sources(inst.id)
        if hist:  # local prices only: a screen must not trigger hundreds of downloads
            m = fa.valuation(float(ctx.store.bars(inst.id, hist[0][0])["close"].iloc[-1]), st["table"].iloc[:, -1].to_dict())
            row |= {"pe": m["P/E"], "fcf_yield": m["FCF yield"]}
        rows.append(row)

    def ok(x, limit, up=True, scale=100.0):
        return limit is None or (x is not None and np.isfinite(x) and (x * scale >= limit if up else x * scale <= limit))

    keep = [r for r in rows if ok(r["growth"], min_growth) and ok(r["margin"], min_margin) and ok(r["roic"], min_roic) and ok(r["leverage"], max_leverage, False, 1) and ok(r["pe"], max_pe, False, 1) and ok(r["fscore"], min_f, True, 1)]
    sized = [{"id": r["symbol"], "label": r["symbol"], "sub": r["name"], "group": r["sector"], "size": r["revenue"], "value": r["growth"] if r["growth"] is not None and np.isfinite(r["growth"]) else None}
             for r in keep if r["revenue"] is not None and np.isfinite(r["revenue"]) and r["revenue"] > 0]
    sized = list({re.sub(r" \(Class \w\)$", "", r["sub"] or r["id"]): r for r in reversed(sized)}.values())[::-1]  # a second share class reports the same accounts
    down = sort in ("pe", "leverage")
    keep.sort(key=lambda r: (r[sort] is None or not np.isfinite(r[sort]), (r[sort] or 0) * (1 if down else -1)))
    v = View("Equity Screener")
    if len(sized) > 1:
        v.add(treemap(sized, "Revenue and how it changed", "revenue", "revenue growth", 0.25, "chgpct1", link="{id} FA"))
    return v.add(table([col("symbol", "Ticker", link="{symbol} FA"), col("name", "Name"), col("sector", "Sector"), col("fy", "FY end", "date"), col("revenue", "Revenue", "big"), col("growth", "Growth", "chgpct"), col("margin", "Op margin", "pct"), col("roic", "ROIC", "pct"),
                                              col("leverage", "ND/EBITDA", "num1"), col("fscore", "F-score", "int"), col("pe", "P/E", "num1"), col("fcf_yield", "FCF yield", "pct")], keep, f"{len(keep)} of {len(rows)} companies loaded locally")).warn("P/E and FCF yield appear only where a price is stored locally; missing values never pass a filter").source(ctx.company.sec.provenance("XBRL company facts", "https://www.sec.gov/search-filings"))


@function("EQLOAD", "Load Fundamentals", "Company", "Download filed facts for part of the S&P 500 into the screener", [Param("sector", "str", "Energy", "Sector contains"), Param("count", "int", 20, "Companies", lo=1, hi=120)], mutates=True)
async def eqload(ctx, sector, count) -> View:
    picks = [i for i in ctx.app.instruments(AssetClass.EQUITY) if i.sector and sector.lower() in i.sector.lower()][:count]
    if not picks:
        raise ApertureError(f"No S&P 500 sector matches {sector!r}")
    done, failed = 0, []
    for i in picks:
        try:
            await ctx.company.facts(i.symbol)
            done += 1
        except ApertureError as exc:
            failed.append(f"{i.symbol}: {exc}")
            if len(failed) >= 3 and not done:
                raise ApertureError(f"Stopped after repeated failures. {failed[-1]}") from exc
    return View("Load Fundamentals").add(text(f"Loaded {done} of {len(picks)} companies."), menu([(f"EQS sector={sector}", "Open the screener", "")], "Next")).warn(*failed[:5])
