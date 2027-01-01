"""Statistical and econometric research."""

from __future__ import annotations

import asyncio
import re

import numpy as np
import pandas as pd

from ..analytics import events, ml, statistics
from ..core.errors import ApertureError, InsufficientData
from ..core.schemas import AssetClass
from ..services.market import annualisation, to_returns
from .base import Param, View, chart, col, function, heatmap, kv, line, plot, table, text

DEFAULT = ["BTC", "ETH", "VIX", "WTI", "EURUSD", "USDJPY"]


@function("CORR", "Correlation Matrix", "Quant", "Pairwise correlation with significance and a rolling view", [Param("symbols", "symbols", None, "Securities"), Param("years", "float", 2, "Years", lo=0.2, hi=50), Param("window", "int", 60, "Rolling window", lo=10, hi=500), Param("method", "choice", "pearson", "Method", ("pearson", "spearman"))], aliases=("CORRELATION", "PRTU"))
async def corr(ctx, symbols, years, window, method) -> View:
    f = await ctx.market.frame(symbols or DEFAULT, years)
    if f.returns.shape[1] < 2:
        raise ApertureError("Correlation needs at least two securities. " + "; ".join(f.warnings))
    c, n = f.returns.corr(method=method), len(f.returns)
    v = View("Correlation: " + " / ".join(c.columns[:6])).source(*f.provenance).warn(*f.warnings)
    v.add(heatmap(c.columns, c.index, c, f"{method.title()} correlation of {n} {f.frequency} returns", -1, 1, "num2"))
    pairs = [(a, b) for i, a in enumerate(c) for b in list(c)[i + 1:]]
    rows = []
    for a, b in pairs[:60]:
        lo, hi = statistics.correlation_ci(c.loc[a, b], n)
        roll = f.returns[a].rolling(window).corr(f.returns[b]).dropna()
        rows.append({"pair": f"{a} / {b}", "rho": c.loc[a, b], "ci": f"{lo:.2f} to {hi:.2f}", "now": roll.iloc[-1] if len(roll) else None, "min": roll.min() if len(roll) else None, "max": roll.max() if len(roll) else None, "cmd": f"PAIR {a} {b}", "go": "analyse"})
    v.add(table([col("pair", "Pair"), col("rho", "Correlation", "num2"), col("ci", "95% interval"), col("now", f"Latest {window}", "num2"), col("min", "Lowest", "num2"), col("max", "Highest", "num2"), col("go", "", link="{cmd}")], sorted(rows, key=lambda r: -abs(r["rho"]))))
    v.add(chart([line(f"{a}/{b}", f.returns[a].rolling(window).corr(f.returns[b])) for a, b in sorted(pairs, key=lambda p: -abs(c.loc[p]))[:4]], f"Rolling {window}-period correlation"))
    return v


@function("PAIR", "Pair Analysis", "Quant", "Regression, lead-lag, cointegration and Granger precedence for two series", [Param("symbols", "symbols", None, "Two securities"), Param("years", "float", 3, "Years", lo=0.5, hi=50)], aliases=("HRA", "REG"))
async def pair(ctx, symbols, years) -> View:
    if not symbols or len(symbols) != 2:
        raise ApertureError("Give exactly two securities, for example PAIR ETH BTC")
    f = await ctx.market.frame(symbols, years, 100)
    if f.returns.shape[1] != 2:
        raise ApertureError("; ".join(f.warnings))
    y, x = f.returns.columns
    ry, rx = f.returns[y], f.returns[x]
    fit = statistics.ols(ry, rx.to_frame(x))
    v = View(f"Pair: {y} on {x}").source(*f.provenance).warn(*f.warnings)
    v.add(kv([("Beta", fit["params"][x], "num2"), ("t (Newey-West)", fit["t"][x], "num2"), ("p", fit["p"][x], "num4"), ("R²", fit["r2"], "pct"), ("Alpha, annualised", fit["params"]["const"] * f.periods_per_year, "chgpct"), ("p(alpha)", fit["p"]["const"], "num4"), ("Observations", fit["n"], "int")], "Regression of returns", 4))
    lo, hi = np.quantile(rx, [0.005, 0.995])
    v.add(plot([{"name": "Returns, %", "kind": "scatter", "x": rx * 100, "y": ry * 100}, {"name": "Fit", "kind": "line", "x": [lo * 100, hi * 100], "y": [(fit["params"]["const"] + fit["params"][x] * k) * 100 for k in (lo, hi)]}], "", x, y))
    ll = statistics.lead_lag(rx, ry)
    v.add(plot([{"name": "Correlation", "kind": "bar", "x": list(ll.index), "y": ll.tolist()}], f"Lead-lag: positive lags mean {x} moved first (±{1.96 / np.sqrt(len(rx)):.2f} is noise)", "lag, periods", height=170))
    v.add(chart([line("60-period beta", statistics.rolling_beta(ry, rx, 60))], "Rolling beta", 150))
    if (f.prices > 0).all().all():
        c = statistics.cointegration(f.prices[y], f.prices[x])
        p = min(c["p_yx"], c["p_xy"])
        v.add(kv([(f"p, {y} on {x}", c["p_yx"], "num4"), (f"p, {x} on {y}", c["p_xy"], "num4"), ("Log hedge ratio", c["hedge"], "num2"), ("Spread half-life", f"{c['half_life']:.0f} bars" if np.isfinite(c["half_life"]) else "no reversion"), ("Spread z now", c["z"].iloc[-1], "num2")], "Engle-Granger cointegration", 5), chart([line("Spread z-score", c["z"])], "Cointegrating residual" if p < 0.05 else "Residual (not cointegrated at 5%: do not expect reversion)", 160))
    g = statistics.var_model(f.returns)
    v.add(table([col("q", "Does the past of…"), col("p", "p", "num4"), col("r", "Reading")], [{"q": f"{a} help forecast {b}?", "p": p, "r": "Yes, at 5%" if p < 0.05 else "No evidence"} for (a, b), p in g["granger"].items()], f"Granger tests, VAR({g['lag']})"))
    irf = g["irf"]
    v.add(plot([{"name": f"{b} after a shock to {a}", "kind": "line", "x": list(range(irf.shape[0])), "y": irf[:, j, i] * 100} for i, a in enumerate(g["columns"]) for j, b in enumerate(g["columns"]) if i != j], "Impulse responses to one standard deviation, %", "periods", height=170))
    return v.warn(f"Granger precedence is about forecasting, not cause. Impulse responses assume {y} can affect {x} within the period but not the reverse.")


@function("STAT", "Statistical Profile", "Quant", "Distribution, stationarity, autocorrelation and structural breaks", [Param("symbol", "symbol", "BTC", "Series"), Param("years", "float", 5, "Years", lo=0.5, hi=150)], aliases=("STATS",))
async def stat(ctx, symbol, years) -> View:
    from .security import histogram

    h = await ctx.market.history(symbol, years)
    c = h.close.dropna()
    r = to_returns(h.inst, c)[0].dropna()
    if len(r) < 60:
        raise InsufficientData("At least 60 observations are needed")
    ann = annualisation(r.index, h.frequency)
    d, a = statistics.describe(r, ann), statistics.autocorrelation(r, min(20, len(r) // 4))
    level, diff = statistics.stationarity(np.log(c) if (c > 0).all() else c), statistics.stationarity(r)
    v = View(f"{h.inst.symbol} Statistical Profile", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(kv([("Observations", d["n"], "int"), ("Mean, annualised", d["mean_ann"], "chgpct"), ("p (mean = 0)", d["p_mean"], "num2"), ("Volatility", d["vol_ann"], "pct"), ("Skew", d["skew"], "num2"), ("Excess kurtosis", d["ex_kurt"], "num2"), ("Jarque-Bera p", d["jb_p"], "num4"), ("5th / 95th percentile", f"{d['p5']:.2%} / {d['p95']:.2%}")], "Returns", 4),
          table([col("t", "Test"), col("p", "p", "num4"), col("r", "Reading", wrap=True)], [{"t": "ADF, level", "p": level["adf_p"], "r": level["verdict"]}, {"t": "KPSS, level", "p": level["kpss_p"], "r": "p is bounded to 0.01-0.10 by the published table"}, {"t": "ADF, returns", "p": diff["adf_p"], "r": diff["verdict"]},
                {"t": "Ljung-Box(10), returns", "p": a["lb_p"], "r": "returns are autocorrelated" if a["lb_p"] < 0.05 else "no autocorrelation detected"}, {"t": "ARCH-LM(10)", "p": a["arch_p"], "r": "volatility clusters" if a["arch_p"] < 0.05 else "no volatility clustering detected"}], "Tests"),
          histogram(r * 100, "Distribution, %"), plot([{"name": "ACF", "kind": "bar", "x": list(range(1, len(a["acf"]) + 1)), "y": a["acf"].tolist()}], f"Autocorrelation of returns (band ±{a['band']:.3f})", "lag", height=150))
    if len(r) > 120:
        cps = statistics.change_points(r.to_numpy())
        edges = [0, *cps, len(r)]
        v.add(table([col("a", "From", "date"), col("b", "To", "date"), col("mean", "Mean, annualised", "chgpct"), col("vol", "Volatility", "pct"), col("n", "Bars", "int")], [{"a": r.index[i], "b": r.index[j - 1], "mean": r.iloc[i:j].mean() * ann, "vol": r.iloc[i:j].std() * np.sqrt(ann), "n": j - i} for i, j in zip(edges, edges[1:], strict=False)], f"{len(cps)} structural breaks in mean or variance"))
    return v


@function("FCST", "ARIMA Forecast", "Quant", "Baseline time-series forecast with honest intervals", [Param("symbol", "symbol", "WTI", "Series"), Param("horizon", "int", 20, "Steps", lo=1, hi=120), Param("years", "float", 3, "Years", lo=0.5, hi=60)], aliases=("ARIMA",))
async def fcst(ctx, symbol, horizon, years) -> View:
    h = await ctx.market.history(symbol, years)
    c = h.close.dropna()
    if len(c) < 60:
        raise InsufficientData("At least 60 observations are needed")
    logs = bool((c > 0).all())
    async with ctx.heavy:
        m = await asyncio.to_thread(statistics.arima, np.log(c) if logs else c, None, horizon)
    f = np.exp if logs else (lambda z: z)
    step = pd.Series(c.index).diff().median()
    crypto = h.inst.asset_class == AssetClass.CRYPTO
    future = pd.bdate_range(c.index[-1], periods=horizon + 1)[1:] if step == pd.Timedelta(days=1) and not crypto else pd.DatetimeIndex([c.index[-1] + step * (i + 1) for i in range(horizon)])
    v = View(f"{h.inst.symbol} ARIMA{m['order']}", symbol=h.inst.symbol).source(h.provenance).warn(*h.warnings)
    v.add(chart([line("Observed", c.iloc[-250:]), line("Forecast", pd.Series(f(m["mean"]), future)), line("95% low", pd.Series(f(m["ci"][:, 0]), future), dashed=True), line("95% high", pd.Series(f(m["ci"][:, 1]), future), dashed=True)], "", 300),
          kv([("Order chosen by AIC", str(m["order"])), ("AIC", m["aic"], "num2"), (f"Forecast in {horizon}", f(m["mean"])[-1], "num"), ("95% interval", f"{f(m['ci'][-1, 0]):,.2f} to {f(m['ci'][-1, 1]):,.2f}")], "", 4))
    return v.warn("Order (0, 1, 0) is a random walk: the data offered no usable structure. Intervals assume constant variance, so they are too narrow when volatility clusters.")


@function("PCA", "Principal Components", "Quant", "Common factors behind a group of securities", [Param("symbols", "symbols", None, "Securities"), Param("years", "float", 2, "Years", lo=0.5, hi=20)])
async def pca(ctx, symbols, years) -> View:
    f = await ctx.market.frame(symbols or ["BTC", "ETH", "SOL", "LINK", "AAVE", "VIX", "WTI", "BRENT", "EURUSD", "GBPUSD", "AUDUSD", "USDJPY"], years, 60)
    if f.returns.shape[1] < 3:
        raise ApertureError("PCA needs at least three securities")
    p = statistics.pca(f.returns)
    pcs = list(p["loadings"].columns)
    return View("Principal Components").source(*f.provenance).warn(*f.warnings).add(plot([{"name": "Variance explained, %", "kind": "bar", "x": pcs, "y": p["explained"] * 100}], "Variance explained, %", height=160), heatmap(pcs, p["loadings"].index, p["loadings"], "Loadings", -0.8, 0.8, "num"),
        chart([line(c, p["scores"][c].cumsum()) for c in pcs[:3]], "Cumulative component scores"), text(f"The first component explains {p['explained'][0]:.0%} of standardised variance. With unrelated series it would be about {1 / f.returns.shape[1]:.0%}."))


@function("CLUS", "Correlation Clusters", "Quant", "Which securities move together", [Param("symbols", "symbols", None, "Securities"), Param("years", "float", 1, "Years", lo=0.3, hi=20)], aliases=("CLUSTER",))
async def clus(ctx, symbols, years) -> View:
    f = await ctx.market.frame(symbols or [i.symbol for i in ctx.app.instruments(AssetClass.CRYPTO)][:24] + ["VIX", "WTI", "EURUSD", "USDJPY", "GBPUSD"], years, 60)
    c = ml.clusters(f.returns)
    order = c["labels"].sort_values().index
    groups = [{"g": int(g), "m": " ".join(x.index), "n": len(x), "rho": float(c["corr"].loc[x.index, x.index].to_numpy()[np.triu_indices(len(x), 1)].mean()) if len(x) > 1 else None} for g, x in c["labels"].groupby(c["labels"])]
    return View("Correlation Clusters").source(*f.provenance).warn(*f.warnings).add(table([col("g", "Cluster", "int"), col("n", "Members", "int"), col("rho", "Mean internal correlation", "num2"), col("m", "Securities", wrap=True)], groups, f"{len(groups)} clusters, silhouette {c['silhouette']:.2f}"), heatmap(order, order, c["corr"].loc[order, order], "Correlation, ordered by cluster", -1, 1, "num1"))


def _parse_dates(raw: str) -> list[pd.Timestamp]:
    out = []
    for piece in re.split(r"[,;\s]+", raw.strip()):
        if piece:
            t = pd.to_datetime(piece, format="%Y-%m-%d", errors="coerce")
            if pd.isna(t):
                raise ApertureError(f"{piece!r} is not a date in YYYY-MM-DD form")
            out.append(t)
    return out


@function("EVT", "Event Study", "Quant", "Abnormal returns around dates you choose or detected shocks", [
    Param("symbol", "symbol", "BTC", "Security"), Param("dates", "text", "", "Dates (YYYY-MM-DD, …)"), Param("bench", "str", "", "Benchmark"), Param("trigger", "choice", "earnings", "If no dates, use", ("earnings", "vix_spike", "oil_shock", "drop")), Param("before", "int", 5, "Bars before", lo=1, hi=60), Param("after", "int", 10, "Bars after", lo=1, hi=120), Param("estimation", "int", 120, "Estimation bars", lo=30, hi=750, advanced=True)], aliases=("EVENT",))
async def evt(ctx, symbol, dates, bench, trigger, before, after, estimation) -> View:
    inst = ctx.market.resolve(symbol)
    f = await ctx.market.frame([symbol, *([bench] if bench else [])], None, 200)
    r = f.returns.iloc[:, 0]
    v = View(f"{inst.symbol} Event Study", symbol=inst.symbol).source(*f.provenance).warn(*f.warnings)
    if dates:
        when, label = _parse_dates(dates), "your dates"
    elif trigger == "earnings" and inst.asset_class == AssetClass.EQUITY:
        fil = await ctx.company.sec.filings(await ctx.company.cik(inst), {"8-K"}, 400)
        when, label = [], "earnings releases (8-K item 2.02)"
        for x in fil:
            if "2.02" in x["items"] and x["accepted"]:
                t = pd.Timestamp(x["accepted"])
                t = (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert("America/New_York").tz_localize(None)
                when.append(t.normalize() + pd.Timedelta(days=int(t.hour >= 16)))  # after the close: the next session reacts
    elif trigger in ("vix_spike", "earnings"):
        s = (await ctx.market.history("VIX")).close
        when, label = list(s.index[(s.pct_change() > 0.25)] + pd.Timedelta(days=1)), "sessions after VIX rose more than 25% in a day"
    elif trigger == "oil_shock":
        s = (await ctx.market.history("WTI")).close
        when, label = list(s.index[s.where(s > 0).pct_change(fill_method=None).abs() > 0.08] + pd.Timedelta(days=1)), "sessions after WTI moved more than 8% in a day"
    else:
        z = r / r.rolling(60).std().shift()
        when, label = list(r.index[z < -3] + pd.Timedelta(days=1)), "sessions after this security fell more than 3σ"
    e = events.event_study(r, f.returns.iloc[:, 1] if bench and f.returns.shape[1] > 1 else None, when, (-before, after), estimation)
    x = list(e["offsets"])
    v.add(plot([{"name": "95% band", "kind": "band", "x": x, "y": (e["caar"] - 1.96 * e["se"]) * 100, "y2": (e["caar"] + 1.96 * e["se"]) * 100}, {"name": "Average CAR, %", "kind": "line", "x": x, "y": e["caar"] * 100}], f"{e['n']} events: {label}", "bars from event", "%", mark=0),
          kv([("Average CAR", e["caar"][-1], "chgpct"), ("Cross-sectional t p", e["t_p"], "num4"), ("Patell Z", e["patell_z"], "num2"), ("Patell p", e["patell_p"], "num4"), ("Sign test p", e["sign_p"], "num4"), ("Events used", e["n"], "int"), ("Skipped", len(e["skipped"]), "int")], "Window result", 4),
          table([col("date", "Event bar", "date"), col("car", "CAR", "chgpct"), col("beta", "Beta", "num2")], sorted(e["events"], key=lambda k: k["date"], reverse=True)[:60]))
    if e["skipped"]:
        v.add(table([col("d", "Date", "date"), col("why", "Reason")], [{"d": d, "why": w} for d, w in e["skipped"][-20:]], "Skipped"))
    return v.warn("Constant-mean model: add a benchmark to remove market moves" if not bench else "", "An event study measures association around dates. It does not show that the event caused the move.")


@function("FACT", "Factor Exposure", "Quant", "CAPM, Fama-French and momentum regression for a US security", [Param("symbol", "symbol", "AAPL", "Security"), Param("model", "choice", "FF5M", "Model", ("CAPM", "FF3", "FF5", "FF5M")), Param("years", "float", 5, "Years", lo=1, hi=50)], aliases=("FACTOR",))
async def fact(ctx, symbol, model, years) -> View:
    factors, prov = await ctx.providers["kenfrench"].factors()
    use = {"CAPM": ["MKT-RF"], "FF3": ["MKT-RF", "SMB", "HML"], "FF5": ["MKT-RF", "SMB", "HML", "RMW", "CMA"], "FF5M": ["MKT-RF", "SMB", "HML", "RMW", "CMA", "MOM"]}[model]
    h = await ctx.market.history(symbol)
    if h.frequency != "daily":
        raise ApertureError("Factor regression needs daily prices")
    r = to_returns(h.inst, h.close.dropna())[0]
    d = pd.concat([r.rename("r"), factors / 100], axis=1, join="inner").dropna()
    d = d[d.index >= d.index[-1] - pd.Timedelta(days=365.25 * years)]
    y = d["r"] - d["RF"]
    fit = statistics.ols(y, d[use])
    v = View(f"{h.inst.symbol} Factor Exposure ({model})", symbol=h.inst.symbol).source(h.provenance, prov).warn(*h.warnings)
    v.add(table([col("f", "Factor"), col("b", "Loading", "num2"), col("t", "t", "num2"), col("p", "p", "num4"), col("contrib", "Return contribution a year", "chgpct")], [{"f": "Alpha", "b": fit["params"]["const"] * 252, "t": fit["t"]["const"], "p": fit["p"]["const"], "contrib": fit["params"]["const"] * 252}, *({"f": k, "b": fit["params"][k], "t": fit["t"][k], "p": fit["p"][k], "contrib": fit["params"][k] * d[k].mean() * 252} for k in use)], f"R² {fit['r2']:.1%}, {fit['n']} days, Newey-West errors"))
    roll = {k: statistics.rolling_beta(y, d[k], 250) for k in use[:3]}
    return v.add(chart([line(k, s) for k, s in roll.items()], "Rolling 250-day single-factor beta")).warn(f"The factor library ends {factors.index[-1]:%d %b %Y}; later prices are not used", "US factors: loadings for non-US or crypto assets are descriptive only")
