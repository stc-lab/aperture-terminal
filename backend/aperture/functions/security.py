"""Single-security screens."""

from __future__ import annotations

import asyncio
from datetime import date

import numpy as np
import pandas as pd

from ..analytics import risk, statistics, technical
from ..core.errors import ApertureError
from ..services.market import annualisation, is_difference_series, to_returns
from .base import FUNCTIONS, Param, View, chart, col, function, heatmap, kv, line, menu, plot, table, text
from .markets import candle_series, snapshot

SYMBOL = Param("symbol", "symbol", "BTC", "Security")


def related(inst) -> list[tuple[str, str, str]]:
    return [(f"{inst.symbol} {f.code}", f.title, f.summary) for f in FUNCTIONS.values() if f.needs_symbol and f.code != "DES" and (not f.asset_classes or inst.asset_class in f.asset_classes)]


@function("DES", "Security Description", "Security", "Identity, latest quote, key statistics and every function that applies", [SYMBOL], aliases=("DESC", "Q"))
async def des(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    v = View(f"{inst.symbol}  {inst.name}", symbol=inst.symbol, live=[inst.id])
    try:
        q, h = await asyncio.gather(ctx.market.quote(inst), ctx.market.history(inst))
    except ApertureError as exc:
        v.warn(str(exc))
    else:
        s, c = snapshot(h), h.close.dropna()
        year = c[c.index >= c.index[-1] - pd.Timedelta(days=365)]
        diff = is_difference_series(inst)
        chg = q.last - q.previous_close if q.previous_close else None
        v.add({"type": "quote", "id": inst.id, "last": q.last, "chg": chg, "pct": chg / q.previous_close if chg is not None and q.previous_close > 0 and not diff else None, "bid": q.bid, "ask": q.ask, "unit": inst.unit or inst.currency,
               "freshness": q.provenance.freshness, "as_of": q.provenance.observed_at, "source": q.provenance.provider, "note": q.provenance.note})
        r, _ = to_returns(inst, c)
        ann = annualisation(c.index, h.frequency)
        stats = [("Open", q.open, "num"), ("High", q.high, "num"), ("Low", q.low, "num"), ("Previous", q.previous_close, "num"), ("Volume", q.volume, "big"), ("52-week high", year.max(), "num"), ("52-week low", year.min(), "num"), ("1 month", s["m"], "chgpct"),
                 ("Year to date", s["ytd"], "chgpct"), ("From all-time high", c.iloc[-1] / c.max() - 1 if c.max() > 0 and not diff else None, "chgpct"), ("60-obs volatility", r.iloc[-60:].std() * np.sqrt(ann) if not diff else None, "pct"), ("History from", c.index[0], "date")]
        v.add(kv(stats, "Key figures", 4), chart([candle_series(h, inst.symbol)], "", 230)).source(q.provenance, h.provenance).warn(*h.warnings)
        if h.quality.issues:
            v.warn("Data quality: " + "; ".join(h.quality.issues))
    v.add(kv([("Asset class", inst.asset_class), ("Exchange", inst.exchange or None), ("Sector", inst.sector or None), ("Industry", inst.industry or None), ("Country", inst.country or None), ("Currency / unit", inst.unit or inst.currency or None),
              *((k.replace("_", " ").title(), x) for k, x in inst.meta.items()), ("Identifier", inst.id)], "Identity", 3), menu(related(inst), "Functions for this security"))
    return v


INTERVALS = {"D": None, "W": "W-SUN", "M": "ME"}


@function("GP", "Price Chart", "Security", "Candles or line with studies, volume and support levels", [
    SYMBOL, Param("study", "str", "SMA:50,SMA:200", "Studies (code:period, ...)"), Param("years", "float", 2, "Years", lo=0.05, hi=160), Param("interval", "choice", "D", "Interval", tuple(INTERVALS)),
    Param("levels", "choice", "off", "Support / resistance", ("off", "on"), advanced=True), Param("scale", "choice", "linear", "Scale", ("linear", "log"), advanced=True)], aliases=("CHART", "G"))
async def gp(ctx, symbol, study, years, interval, levels, scale) -> View:
    h = await ctx.market.history(symbol)
    df = h.df.copy()
    if INTERVALS[interval]:
        has_volume = df["volume"].notna().any()
        df = df.resample(INTERVALS[interval]).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
        if not has_volume:
            df["volume"] = np.nan
    cut = df.index[-1] - pd.Timedelta(days=365.25 * years)
    view = View(f"{h.inst.symbol}  {h.inst.name}", symbol=h.inst.symbol, live=[h.inst.id]).source(h.provenance).warn(*h.warnings)
    shown = type(h)(h.inst, df[df.index >= cut], h.provenance, h.frequency, h.quality)
    main, panes = [candle_series(shown, h.inst.symbol)], []
    for item in [x for x in study.replace(" ", "").upper().split(",") if x and x != "NONE"][:8]:
        code, _, raw = item.partition(":")
        ind = technical.INDICATORS.get(code)
        if ind is None:
            view.warn(f"Unknown study {code}. Available: {', '.join(technical.INDICATORS)}")
            continue
        if any(df[n].isna().all() for n in ind.needs):
            view.warn(f"{ind.name} needs {', '.join(ind.needs)}; this source publishes closes only")
            continue
        n = int(raw) if raw.isdigit() and 0 < int(raw) <= 1000 else ind.default
        out = ind.fn(df, n)  # computed on full history, so the first visible value is already warmed up
        lines = out.to_frame(f"{code} {n}" if n > 1 else code) if isinstance(out, pd.Series) else out
        drawn = [{**line(str(k), lines[k][lines.index >= cut]), **({"kind": "histogram"} if k == "hist" else {})} for k in lines]
        if ind.overlay:
            main += drawn
        else:
            panes.append(chart(drawn, f"{ind.name} ({n})" if n > 1 else ind.name, 120))
    extra = {}
    if levels == "on":
        found = technical.pivots(df[df.index >= cut])[:6]
        extra["levels"] = [{"price": p["level"], "label": f"{p['side']} ×{p['touches']}"} for p in found]
    view.add(chart(main, "", 360, log=scale == "log", **extra))
    if df["volume"].notna().any():
        vol = df["volume"][df.index >= cut]
        view.add(chart([{**line("Volume", vol), "kind": "histogram"}], "Volume", 90))
    return view.add(*panes)


@function("HP", "Historical Prices", "Security", "Price table with source, quality report and revisions", [SYMBOL, Param("rows", "int", 60, "Rows", lo=5, hi=1000)], aliases=("HIST",))
async def hp(ctx, symbol, rows) -> View:
    h = await ctx.market.history(symbol)
    d = h.df.copy()
    d["chg"] = to_returns(h.inst, d["close"])[0]
    rate = is_difference_series(h.inst)
    if rate:
        d["chg"] = d["close"].diff()
    q, tail = h.quality, d.iloc[-rows:][::-1]
    cols = [col("date", "Date", "date"), *(col(c, c.title(), "num") for c in ("open", "high", "low", "close") if d[c].notna().any()), *([col("volume", "Volume", "big")] if d["volume"].notna().any() else []), col("chg", "Change", "chg" if rate else "chgpct")]
    v = View(f"{h.inst.symbol} Historical Prices", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(kv([("Quality", q.status, "badge"), ("Observations", q.rows, "int"), ("First", q.first, "date"), ("Last", q.last, "date"), ("Duplicates", q.duplicates, "int"), ("Gaps", q.gaps, "int"), ("Outliers flagged", len(q.outliers), "int"), ("Invalid bars", q.invalid_bars, "int")], "Data quality", 4))
    revised = ctx.store.revisions(h.inst.id, 15)
    v.add(table(cols, [{"date": i, **r} for i, r in tail.to_dict("index").items()], f"Last {len(tail)}"))
    if revised:
        v.add(table([col("source", "Source"), col("ts", "Date", "date"), col("old", "Was", "num4"), col("new", "Now", "num4"), col("seen", "Noticed", "datetime")], [dict(zip(("source", "ts", "old", "new", "seen"), r, strict=True)) for r in revised], "Revisions by the source"))
    return v


@function("RV", "Volatility Analysis", "Security", "Realised volatility cone, GARCH forecast and distribution", [SYMBOL, Param("years", "float", 5, "Years", lo=1, hi=40)], aliases=("HVT", "VOLA"))
async def rv(ctx, symbol, years) -> View:
    h = await ctx.market.history(symbol, years)
    r = to_returns(h.inst, h.close.dropna())[0].dropna()
    if len(r) < 260:
        raise ApertureError(f"Volatility analysis needs 260 observations; {h.inst.symbol} has {len(r)}")
    ann = annualisation(r.index, h.frequency)
    windows = [5, 10, 20, 60, 120, 250]
    vols = {w: r.rolling(w).std().dropna() * np.sqrt(ann) * 100 for w in windows}
    q = lambda p: [float(vols[w].quantile(p)) for w in windows]  # noqa: E731
    async with ctx.heavy:
        g = await asyncio.to_thread(statistics.garch, r, 21, ann)
    d = statistics.describe(r, ann)
    v = View(f"{h.inst.symbol} Volatility", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(kv([("20-day realised", vols[20].iloc[-1] / 100, "pct"), ("60-day realised", vols[60].iloc[-1] / 100, "pct"), ("Percentile (20d)", (vols[20] <= vols[20].iloc[-1]).mean(), "pct0"), ("GARCH 21-day forecast", float(np.sqrt((g["forecast"] ** 2).mean())) / 100, "pct"),
              ("GARCH long run", g["long_run"] / 100, "pct"), ("Shock half-life", f"{g['half_life']:.0f} bars" if np.isfinite(g["half_life"]) else "none (persistence ≥ 1)"), ("Skew", d["skew"], "num2"), ("Excess kurtosis", d["ex_kurt"], "num2")], "Summary", 4),
          chart([line("20-day realised", vols[20]), line("GARCH(1,1)-t", g["conditional"])], f"Annualised volatility, % (×√{ann:.0f})"),
          plot([{"name": "10th to 90th percentile", "kind": "band", "x": windows, "y": q(0.1), "y2": q(0.9)}, {"name": "Median", "kind": "line", "x": windows, "y": q(0.5)}, {"name": "Now", "kind": "line", "x": windows, "y": [float(vols[w].iloc[-1]) for w in windows]}], "Volatility cone", "window, bars", "%", logx=True),
          histogram(r * 100, "Return distribution, %"))
    if not g["converged"]:
        v.warn("GARCH optimiser did not fully converge; treat the forecast with caution")
    return v


def histogram(x: pd.Series, title: str, bins: int = 60) -> dict:
    x = x.dropna()
    lo, hi = x.quantile([0.002, 0.998])
    n, edges = np.histogram(x.clip(lo, hi), bins)
    mid = (edges[1:] + edges[:-1]) / 2
    normal = len(x) * (edges[1] - edges[0]) * np.exp(-((mid - x.mean()) ** 2) / 2 / x.var()) / np.sqrt(2 * np.pi * x.var())
    return plot([{"name": "Observed", "kind": "bar", "x": mid, "y": n}, {"name": "Normal", "kind": "line", "x": mid, "y": normal}], title)


@function("RISK", "Risk Profile", "Security", "Return, drawdown, tail loss, beta and a VaR backtest", [SYMBOL, Param("bench", "str", "", "Benchmark"), Param("years", "float", 5, "Years", lo=0.5, hi=40), Param("rf", "float", 0, "Risk-free %", lo=-5, hi=50, advanced=True)], aliases=("BETA",))
async def risk_fn(ctx, symbol, bench, years, rf) -> View:
    f = await ctx.market.frame([symbol, *([bench] if bench else [])], years, 60)
    s = f.returns.columns[0]
    r, b = f.returns[s], f.returns.iloc[:, 1] if f.returns.shape[1] > 1 else None
    m = risk.metrics(r, f.periods_per_year, rf / 100, b)
    var = {lv: risk.value_at_risk(r, lv) for lv in (0.95, 0.99)}
    v = View(f"{s} Risk Profile", symbol=s).source(*f.provenance).warn(*f.warnings)
    lo, hi = statistics.bootstrap_ci(r.to_numpy(), lambda x: x.mean() / x.std() * np.sqrt(f.periods_per_year))
    v.add(kv([("CAGR", m["return_ann"], "chgpct"), ("Volatility", m["vol_ann"], "pct"), ("Sharpe", m["sharpe"], "num2"), ("Sharpe 95% interval", f"{lo:.2f} to {hi:.2f}"), ("Sortino", m["sortino"], "num2"), ("Calmar", m["calmar"], "num2"), ("Max drawdown", m["max_dd"], "chgpct"),
              ("Current drawdown", m["current_dd"], "chgpct"), ("Best", m["best"], "chgpct"), ("Worst", m["worst"], "chgpct"), ("Up periods", m["hit"], "pct0"), ("Observations", len(r), "int")], f"{r.index[0]:%d %b %Y} to {r.index[-1]:%d %b %Y}", 4))
    v.add(table([col("level", "Level"), col("historical", "Historical", "pct"), col("gaussian", "Gaussian", "pct"), col("cornish_fisher", "Cornish-Fisher", "pct"), col("cvar", "CVaR (historical)", "pct"), col("gaussian_cvar", "CVaR (Gaussian)", "pct")],
                [{"level": f"{lv:.0%}", **x} for lv, x in var.items()], "One-period value at risk (loss)"))
    if b is not None:
        beta = statistics.rolling_beta(r, b, 60)
        v.add(kv([("Beta", m["beta"], "num2"), ("Alpha, annualised", m["alpha_ann"], "chgpct"), ("Correlation", m["corr"], "num2"), ("Tracking error", m["tracking"], "pct"), ("Information ratio", m["info"], "num2")], f"Versus {b.name}", 5), chart([line("60-period beta", beta)], f"Rolling beta to {b.name}", 160))
    v.add(chart([{**line("Drawdown", risk.drawdown(r) * 100), "kind": "area"}], "Drawdown, %", 170))
    try:
        k = risk.kupiec(r)
        v.add(text(f"Rolling 250-period 95% VaR was breached {k['breaches']} times in {k['n']}, against {k['expected']:.0f} expected (Kupiec p = {k['p']:.3f}). " + ("The breach rate is consistent with the stated level." if k["p"] > 0.05 else "The breach rate differs from the stated level: do not rely on this VaR."), "VaR backtest"))
    except ApertureError as exc:
        v.warn(str(exc))
    return v


@function("TECH", "Technical Summary", "Security", "Current reading of each indicator with its definition", [SYMBOL], aliases=("TA",))
async def tech(ctx, symbol) -> View:
    h = await ctx.market.history(symbol)
    df = h.df
    rows = []
    for ind in technical.INDICATORS.values():
        if any(df[n].isna().all() for n in ind.needs):
            continue
        out = ind.fn(df, ind.default)
        out = out.to_frame("value") if isinstance(out, pd.Series) else out
        rows.append({"code": ind.code, "name": ind.name, "period": ind.default, "now": "   ".join(f"{k} {x:,.2f}" if k != "value" else f"{x:,.2f}" for k, x in out.iloc[-1].items()), "chart": "chart", "cmd": f"{h.inst.symbol} GP {ind.code}:{ind.default}"})
    levels = technical.pivots(df.iloc[-500:])[:8] if len(df) > 60 else []
    v = View(f"{h.inst.symbol} Technical Summary", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(table([col("code", "Code"), col("name", "Study"), col("period", "Period", "int"), col("now", "Latest"), col("chart", "", link="{cmd}")], rows, f"As of {df.index[-1]:%d %b %Y}"), table([col("side", "Type"), col("level", "Level", "num"), col("touches", "Touches", "int"), col("distance", "Distance", "chgpct")], levels, "Swing levels, last 500 bars"))
    if df["volume"].notna().any() and df["high"].notna().any():
        p = technical.volume_profile(df.iloc[-250:])
        v.add(plot([{"name": "Volume at price", "kind": "bar", "x": p["price"], "y": p["volume"]}], "Volume profile, last 250 bars", "price"))
    return v


@function("SEAG", "Seasonality", "Security", "Average return by month and weekday, with sample sizes and significance", [SYMBOL], aliases=("SEASON",))
async def seag(ctx, symbol) -> View:
    h = await ctx.market.history(symbol)
    if is_difference_series(h.inst):
        raise ApertureError("Seasonality is defined here for prices, not for rates")
    c = h.close.dropna()
    m = c.resample("ME").last().pct_change(fill_method=None).dropna().iloc[:-1]
    if len(m) < 24:
        raise ApertureError("Seasonality needs at least two years of history")
    from scipy import stats as st
    names = [date(2000, i, 1).strftime("%b") for i in range(1, 13)]
    pivot = pd.DataFrame({"y": m.index.year, "m": m.index.month, "r": m.values * 100}).pivot(index="y", columns="m", values="r").reindex(columns=range(1, 13)).iloc[-15:]
    rows = []
    for i, n in enumerate(names, 1):
        x = m[m.index.month == i]
        rows.append({"month": n, "mean": x.mean(), "median": x.median(), "hit": (x > 0).mean(), "n": len(x), "p": st.ttest_1samp(x, m.mean()).pvalue if len(x) > 3 else None})
    return View(f"{h.inst.symbol} Seasonality", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings, "Twelve months are tested at once: one p-value below 0.08 is expected by chance alone").add(
        heatmap(names, pivot.index, pivot, "Monthly return, %", -30, 30, "num1"), table([col("month", "Month"), col("mean", "Mean", "chgpct"), col("median", "Median", "chgpct"), col("hit", "Up", "pct0"), col("n", "Years", "int"), col("p", "p vs other months", "num")], rows, "By calendar month"))


@function("SRC", "Source Comparison", "Security", "Every stored source for a security and how closely they agree", [SYMBOL], aliases=("SOURCES",))
async def src(ctx, symbol) -> View:
    from ..core.quality import compare_sources

    inst = ctx.market.resolve(symbol)
    v = View(f"{inst.symbol} Sources", symbol=inst.symbol)
    got = {}
    for p in ctx.market._candidates(inst):
        try:
            r = await p.bars(inst, (pd.Timestamp.now() - pd.Timedelta(days=200)).to_pydatetime())
        except (ApertureError, KeyError, ValueError) as exc:
            v.warn(str(exc))
            continue
        got[p.id] = r
        v.source(r.provenance)
    if not got:
        raise ApertureError("No source answered. " + "; ".join(v.warnings))
    ref = next(iter(got))
    rows = []
    for pid, r in got.items():
        c = compare_sources(r.df["close"], got[ref].df["close"]) if pid != ref else {}
        rows.append({"source": pid, "last": r.df["close"].iloc[-1], "date": r.df.index[-1], "freq": r.frequency, "overlap": c.get("overlap"), "median": c.get("median_abs_diff"), "max": c.get("max_abs_diff"), "note": r.provenance.note})
    return v.add(table([col("source", "Source"), col("last", "Last", "num"), col("date", "Date", "date"), col("freq", "Frequency"), col("overlap", "Days in common", "int"), col("median", f"Median gap vs {ref}", "pct"), col("max", "Largest gap", "pct"), col("note", "Note")], rows, "Values are compared, never averaged"))
