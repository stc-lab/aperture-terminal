"""Sentiment centre and regime diagnostics."""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd

from ..analytics import diagnostics as dg
from ..analytics import sentiment_index as si
from ..analytics.ml import anomalies
from ..core.errors import ApertureError
from ..core.schemas import AssetClass
from ..services.market import annualisation, to_returns
from .base import Param, View, chart, col, function, gauge, heatmap, kv, line, table, text


@function("FNG", "Sentiment Centre", "Sentiment", "Transparent 0-100 fear and greed scores for ten markets", [Param("market", "choice", "", "Market", ("", *si.RECIPES))], aliases=("SENTIMENT", "FEAR", "GREED"))
async def fng(ctx, market) -> View:
    if not market:
        async def one(rid):
            try:
                return rid, await ctx.sentiment.index(rid)
            except ApertureError as exc:
                return rid, str(exc)

        rows, missing, v = [], [], View("Sentiment Centre")
        for rid, r in await asyncio.gather(*(one(k) for k in si.RECIPES)):
            name = si.RECIPES[rid].name
            if isinstance(r, str):
                missing.append({"id": rid, "name": name, "note": r})
                continue
            s = r["index"]
            back = lambda n, s=s: float(s.iloc[-1] - s.iloc[-1 - n]) if len(s) > n else None  # noqa: E731
            rows.append({"id": rid, "name": name, "score": s.iloc[-1], "label": si.label(s.iloc[-1]), "d": back(1), "w": back(5), "m": back(21), "complete": r["completeness"], "agree": r["agreement"], "date": s.index[-1], "spark": s.iloc[-120:].tolist()})
            v.source(*r["provenance"])
        v.add(table([col("id", "Market", link="FNG {id}"), col("name", "Name"), col("score", "Score", "num0"), col("score", "", "bar100"), col("label", "Reading", "badge"), col("d", "1D", "chg1"), col("w", "5D", "chg1"), col("m", "21D", "chg1"), col("complete", "Data", "pct0"), col("agree", "Agreement", "pct0"), col("spark", "120D", "spark"), col("date", "As of", "date")], rows))
        if missing:
            v.add(table([col("id", "Market"), col("name", "Name"), col("note", "Why there is no score", wrap=True)], missing, "Not available"))
        return v.warn("Each score ranks measurable market conditions against their own last three years. It does not measure what investors feel.")
    r = await ctx.sentiment.index(market)
    recipe, s = r["recipe"], r["index"]
    now, latest = float(s.iloc[-1]), r["scores"].iloc[:].reindex(s.index).iloc[-1]
    v = View(f"Sentiment: {recipe.name}").source(*r["provenance"])
    v.add(gauge(now, si.label(now), f"As of {s.index[-1]:%d %b %Y}"))
    back = lambda n: float(s.iloc[-1 - n]) if len(s) > n else None  # noqa: E731
    v.add(kv([("Previous day", back(1), "num0"), ("Week ago", back(5), "num0"), ("Month ago", back(21), "num0"), ("Percentile of own history", (s <= now).mean(), "pct0"), ("Data completeness", r["completeness"], "pct0"), ("Component agreement", r["agreement"], "pct0"), ("Independent inputs", f"{r['effective']:.1f} of {len(r['corr'])}"), ("Confidence", "HIGH" if r["completeness"] > 0.85 and r["agreement"] > 0.5 else "LOW" if r["completeness"] < 0.6 or r["agreement"] < 0.25 else "MEDIUM", "badge")], "Context", 4))
    rows = []
    for c in recipe.components:
        if c.name in r["missing"]:
            rows.append({"name": c.name, "weight": c.weight, "label": "MISSING", "formula": f"{c.formula}. {r['missing'][c.name]}"})
            continue
        x = latest.get(c.name)
        rows.append({"name": c.name, "weight": c.weight, "raw": r["raw"][c.name].iloc[-1], "score": x, "label": si.label(x) if pd.notna(x) else "STALE", "pull": (x - 50) * c.weight if pd.notna(x) else None, "side": None if pd.isna(x) else "contradicts" if (x - 50) * (now - 50) < 0 else "supports", "formula": c.formula})
    v.add(table([col("name", "Component"), col("weight", "Weight", "pct0"), col("raw", "Raw value", "num4"), col("score", "Score", "num0"), col("score", "", "bar100"), col("label", "Reading", "badge"), col("side", "Direction"), col("pull", "Pull", "chg1"), col("formula", "Formula", wrap=True)], rows, "Components"))
    series = [line("Score", s)]
    if market == "CRYPTO":
        try:
            h = await ctx.market.history("CFNG")
            joined = pd.concat([s, h.close], axis=1).dropna()
            series.append(line("Alternative.me", h.close[h.close.index >= s.index[0]]))
            v.source(h.provenance).warn(f"Correlation with the published Alternative.me index: {joined.corr().iloc[0, 1]:.2f} over {len(joined)} days")
        except ApertureError as exc:
            v.warn(f"Published index for comparison is unavailable: {exc}")
    v.add(chart(series, "History", bands=[20, 80]))
    if r["target"] is not None:
        horizon = 20
        v.add(table([col("band", "Band"), col("days", "Days", "int"), col("independent", "Independent samples", "int"), col("mean", "Mean", "chgpct"), col("median", "Median", "chgpct"), col("hit", "Positive", "pct0")], si.what_followed(s, r["target"], horizon), f"{recipe.target} return over the next {horizon} days by score band"))
        v.warn("The band table is an in-sample description. With so few independent samples it is not evidence that the score predicts returns.")
    if len(r["corr"]) > 1:
        v.add(heatmap(r["corr"].columns, r["corr"].index, r["corr"], "Overlap between components (correlation of scores)", -1, 1, "num2"))
    return v.add(text("Each raw value is ranked within its trailing three years (at least one), giving 0 to 100; the score is the weighted mean of the components available. " + recipe.note, "Method")).warn(*r["errors"].values())


@function("DIAG", "Regime Diagnostics", "Sentiment", "Trend, volatility, liquidity, correlation, stress and divergence checks with evidence", [Param("symbol", "symbol", "BTC", "Security")], aliases=("REGIME", "HEALTH"))
async def diag(ctx, symbol) -> View:
    h = await ctx.market.history(symbol)
    inst, price = h.inst, h.close.dropna()
    if len(price) < 80:
        raise ApertureError(f"{inst.symbol} has only {len(price)} observations")
    v = View(f"{inst.symbol} Regime Diagnostics", symbol=inst.symbol).source(h.provenance).warn(*h.warnings)
    rows = dg.asset_regime(h.df, annualisation(price.index, h.frequency))
    extra: dict = {}

    async def load(key, sym):
        try:
            x = await ctx.market.history(sym)
            extra[key] = x.close
            v.source(x.provenance)
        except ApertureError as exc:
            v.warn(str(exc))

    jobs = [load("vix", "VIX"), load("credit", "FSICREDIT")]
    if ctx.app.instrument(f"{inst.symbol}.FUND"):
        jobs.append(load("funding", f"{inst.symbol}.FUND"))
    await asyncio.gather(*jobs)
    rets = None
    if inst.asset_class == AssetClass.CRYPTO:
        try:
            b, prices, prov, _ = await ctx.sentiment.crypto_breadth()
            extra["above50"] = b["above50"]
            v.source(*prov)
            wide = prices.iloc[-1100:].dropna(axis=1)
            rets = np.log(wide).diff().dropna()
            rows.append({"dimension": "Breadth", "state": "BROAD" if b["above50"].iloc[-1] > 65 else "NARROW" if b["above50"].iloc[-1] < 35 else "MIXED", "value": b["above50"].iloc[-1] / 100, "fmt": "pct", "evidence": f"{b['above50'].iloc[-1]:.0f}% of coins above their 50-day average"})
            ac = dg.average_correlation(rets).dropna()
            p = dg.percentile(ac)
            rows.append({"dimension": "Correlation", "state": "HIGH" if p > 80 else "LOW" if p < 20 else "NORMAL", "value": ac.iloc[-1], "fmt": "num", "evidence": f"mean pairwise 60-day correlation {ac.iloc[-1]:.2f}, {p:.0f}th percentile"})
            extra["sentiment"] = (await ctx.sentiment.index("CRYPTO"))["index"]
        except ApertureError as exc:
            v.warn(str(exc))
    if "vix" in extra:
        p = dg.percentile(extra["vix"])
        rows.append({"dimension": "Equity volatility", "state": "STRESS" if p > 80 else "CALM" if p < 40 else "NORMAL", "value": extra["vix"].iloc[-1], "fmt": "num", "evidence": f"VIX {extra['vix'].iloc[-1]:.1f}, {p:.0f}th percentile of 3 years"})
    if "credit" in extra:
        x = extra["credit"].iloc[-1]
        rows.append({"dimension": "Credit stress", "state": "STRESS" if x > 0.5 else "CALM" if x < 0 else "NORMAL", "value": x, "fmt": "num", "evidence": f"OFR credit contribution {x:+.2f}; zero is the long-run average"})
    # Each dimension votes once; the vote is shown so the label can be checked by hand.
    good, bad = {"BULLISH TREND", "BROAD", "CALM", "SHALLOW", "AMPLE"}, {"BEARISH TREND", "NARROW", "STRESS", "DEEP", "STRAINED"}
    plus, minus = sum(r["state"] in good for r in rows), sum(r["state"] in bad for r in rows)
    label = "RISK-ON" if plus - minus >= 2 else "RISK-OFF" if minus - plus >= 2 else "MIXED"
    v.add(kv([("Overall", label, "badge"), ("Supportive readings", plus, "int"), ("Adverse readings", minus, "int"), ("Neutral", len(rows) - plus - minus, "int")], "", 4))
    v.add(table([col("dimension", "Dimension"), col("state", "State", "badge"), col("evidence", "Evidence", wrap=True)], rows, "Current regime"))
    div = dg.divergences(price, **{k: x for k, x in extra.items() if k in ("above50", "funding", "vix", "credit", "sentiment")})
    v.add(table([col("check", "Divergence check"), col("flag", "Status", "badge"), col("evidence", "Evidence", wrap=True)], [{**d, "flag": "ACTIVE" if d["active"] else "CLEAR"} for d in div], "Divergences: research prompts, not signals"))
    if rets is not None and len(rets) > 250:
        async with ctx.heavy:
            a = await asyncio.to_thread(anomalies, rets)
        t = a["table"]
        recent = t[t["both"]].iloc[-10:][::-1]
        v.add(table([col("d", "Date", "date"), col("driver", "Largest mover", link="{driver} GP"), col("z", "Its move, prior σ", "chg1"), col("forest", "Isolation forest", "num2"), col("autoencoder", "Autoencoder error", "num2")], [{"d": i, **r} for i, r in recent.to_dict("index").items()], "Days both anomaly detectors flagged (in-sample, top 2% each)"))
    if h.quality.issues:
        v.warn("Data anomalies: " + "; ".join(h.quality.issues))
    return v


@function("HMM", "Regime Switching Model", "Sentiment", "Markov-switching volatility states with persistence", [Param("symbol", "symbol", "BTC", "Security"), Param("states", "int", 2, "States", lo=2, hi=3), Param("years", "float", 6, "Years", lo=2, hi=30)], aliases=("MARKOV",))
async def hmm(ctx, symbol, states, years) -> View:
    from ..analytics.statistics import markov_regimes

    h = await ctx.market.history(symbol, years)
    r = to_returns(h.inst, h.close.dropna())[0].dropna()
    if len(r) < 300:
        raise ApertureError("Regime switching needs at least 300 observations")
    async with ctx.heavy:
        m = await asyncio.to_thread(markov_regimes, r, states)
    ann = annualisation(r.index, h.frequency)
    names = ["Calm", "Turbulent"] if states == 2 else ["Calm", "Normal", "Turbulent"]
    now = m["filtered"].iloc[-1]
    v = View(f"{h.inst.symbol} Regime Switching", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(kv([("Most likely state now", names[int(np.argmax(now))].upper(), "badge"), *((f"P({n})", now[i], "pct0") for i, n in enumerate(names))], "", 4),
          table([col("n", "State"), col("mean", "Mean, annualised", "chgpct"), col("vol", "Volatility", "pct"), col("stay", "P(stay)", "pct"), col("dur", "Expected length, bars", "num0")], [{"n": n, "mean": m["mean"][i] * ann, "vol": m["vol"][i] * np.sqrt(ann), "stay": m["stay"][i], "dur": m["duration"][i]} for i, n in enumerate(names)]),
          chart([{**line("P(turbulent), filtered", m["filtered"].iloc[:, -1]), "kind": "area"}], "Probability using data up to each date", 170), chart([line(h.inst.symbol, h.close)], "Price", 200))
    return v.warn("Filtered probabilities use past data at each date, but the parameters were estimated on the whole sample")
