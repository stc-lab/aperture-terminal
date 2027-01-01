"""Portfolio analytics, watchlist intelligence and alerts."""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd

from ..analytics import risk, statistics
from ..config import HERE
from ..core.errors import ApertureError
from ..services.alerts import METRICS
from .base import Param, View, chart, col, function, heatmap, kv, line, menu, plot, table, text, treemap
from .markets import gather, snapshot

NAME = Param("name", "str", "MAIN", "Portfolio")


@function("PORT", "Portfolio", "Portfolio", "Positions, value, profit and risk; add or remove holdings", [NAME, Param("action", "choice", "view", "Action", ("view", "add", "del", "drop")), Param("symbol", "str", "", "Security"), Param("quantity", "float", None, "Quantity"), Param("cost", "float", None, "Unit cost", lo=0)], aliases=("PORTFOLIO", "PRTF"), mutates=True)
async def port(ctx, name, action, symbol, quantity, cost) -> View:
    name, p = name.upper(), ctx.portfolio
    if action == "add":
        if not symbol or quantity is None:
            raise ApertureError(f"Usage: PORT {name} add <SECURITY> <quantity> <unit cost>")
        p.add(name, symbol, quantity, cost)
    elif action == "del":
        p.remove(name, symbol)
    elif action == "drop":
        ctx.app.delete("portfolio", name)
        return View("Portfolio").add(text(f"Deleted portfolio {name}"))
    if not p.positions(name):
        return View(f"Portfolio {name}").add(text(f"Empty. Add a holding with the form above, or type: PORT {name} add BTC 0.5 60000\nPositions stay {HERE}."), menu([(f"PORT {n}", n, "Open") for n in p.names() if n != name] or [("HELP PORT", "How portfolios work", "")]))
    x = await p.value(name)
    v = View(f"Portfolio {name}", refresh=120).source(*x.frame.provenance).warn(*x.frame.warnings)
    cost_known = [r for r in x.rows if r.get("pnl") is not None]
    m = risk.metrics(x.returns, x.frame.periods_per_year)
    v.add(kv([("Net value USD", x.total, "big"), ("Unrealised profit", sum(r["pnl"] for r in cost_known) if cost_known else None, "chg"), ("Volatility", m["vol_ann"], "pct"), ("1-day VaR 95%", m["var95"] * abs(x.total), "big"), ("1-day CVaR 95%", m["cvar95"] * abs(x.total), "big"), ("Max drawdown (3Y, held)", m["max_dd"], "chgpct"), ("Effective positions", 1 / float(((x.weights.abs() / x.weights.abs().sum()) ** 2).sum()), "num1"), ("Positions", len(x.rows), "int")], "", 4))
    v.add(table([col("symbol", "Ticker", link="{symbol} DES"), col("name", "Name"), col("quantity", "Quantity", "num4"), col("cost", "Cost", "num2"), col("last", "Last", "num2"), col("day", "1D", "chgpct"), col("value", "Value USD", "big"), col("weight", "Weight", "pct"), col("weight", "", "bar"), col("pnl", "Profit", "chg"), col("pnl_pct", "%", "chgpct"), col("as_of", "Priced", "date"), col("del", "", link=f"PORT {name} del {{symbol}}")], [{**r, "del": "✕"} for r in x.rows], "Holdings"))
    sized = [{"id": r["symbol"], "label": r["symbol"], "sub": r["name"], "size": abs(r["value"]), "value": r.get("day")} for r in x.rows if r.get("value")]
    if len(sized) > 1:
        v.add(treemap(sized, "Positions", "value, USD", "last day", 0.05, link="{id} GP", height=170))
    by = pd.DataFrame([r for r in x.rows if r.get("value") is not None]).groupby("sector")["value"].sum().sort_values(ascending=False)
    v.add(plot([{"name": "Value", "kind": "bar", "x": list(by.index), "y": by.tolist()}], "By sector, USD", height=150), chart([line("Growth of 100", (1 + x.returns).cumprod() * 100)], "Today's weights held for three years: a risk illustration, not your record", 180))
    return v.add(menu([(f"PRISK {name}", "Risk decomposition", "Contribution, stress tests, factor links"), (f"OPT {name}", "Optimiser", "Efficient frontier, minimum variance, risk parity"), (f"MC {name}", "Monte Carlo", "Range of outcomes")], "Next"))


SCENARIOS = {  # stated shocks in decimals; the factor regressions translate them to each holding
    "Equity volatility shock": {"VIX": 1.0}, "Oil spike +40%": {"WTI": 0.4}, "Oil collapse -40%": {"WTI": -0.4}, "Dollar rally: EURUSD -8%": {"EURUSD": -0.08}, "Yen surge: USDJPY -10%": {"USDJPY": -0.10}, "Crypto crash: BTC -50%": {"BTC": -0.5}}


@function("PRISK", "Portfolio Risk", "Portfolio", "Risk contribution, correlation, historical stress and scenarios", [NAME, Param("years", "float", 3, "Years", lo=0.5, hi=20)], aliases=("PORTRISK",))
async def prisk(ctx, name, years) -> View:
    x = await ctx.portfolio.value(name, years)
    r, w = x.frame.returns[x.weights.index], x.weights
    cov = risk.shrunk_cov(r).to_numpy() if r.shape[1] > 1 else r.cov().to_numpy()
    rc = risk.risk_contribution(w.to_numpy(), cov)
    ann = x.frame.periods_per_year
    alone = r.std() * np.sqrt(ann)
    v = View(f"Portfolio {name.upper()} Risk").source(*x.frame.provenance).warn(*x.frame.warnings)
    v.add(table([col("s", "Holding"), col("w", "Weight", "pct"), col("rc", "Share of risk", "pct"), col("rc", "", "bar"), col("vol", "Own volatility", "pct"), col("beta", "Beta to portfolio", "num2")], sorted([{"s": s, "w": w[s], "rc": rc[i], "vol": alone[s], "beta": np.cov(r[s], x.returns)[0, 1] / x.returns.var()} for i, s in enumerate(w.index)], key=lambda k: -k["rc"]), "Risk contribution (Ledoit-Wolf covariance)"))
    port_vol = x.returns.std() * np.sqrt(ann)
    v.add(kv([("Portfolio volatility", port_vol, "pct"), ("Weighted average volatility", float((w.abs() * alone).sum()), "pct"), ("Diversification ratio", float((w.abs() * alone).sum() / port_vol), "num")], "Diversification", 3))
    if r.shape[1] > 1:
        c = r.corr()
        v.add(heatmap(c.columns, c.index, c, "Correlation", -1, 1, "num2"))
    names = sorted({k for s in SCENARIOS.values() for k in s})
    hist, errs = await gather(ctx, names)
    v.warn(*errs).source(*(h.provenance for h in hist))
    rows = []
    for title, shock in SCENARIOS.items():
        key, size = next(iter(shock.items()))
        h = next((h for h in hist if h.inst.symbol == key), None)
        if h is None:
            continue
        f = h.close.where(h.close > 0).pct_change(fill_method=None)
        f.index = f.index.normalize()
        fit = statistics.ols(x.returns, f.rename(key).to_frame())
        rows.append({"s": title, "beta": fit["params"][key], "t": fit["t"][key], "loss": fit["params"][key] * size, "usd": fit["params"][key] * size * x.total, "r2": fit["r2"]})
    v.add(table([col("s", "Scenario"), col("beta", "Sensitivity", "num2"), col("t", "t", "num1"), col("r2", "R²", "pct"), col("loss", "Estimated effect", "chgpct"), col("usd", "USD", "chg0")], rows, "Single-factor scenarios (linear, from historical sensitivity)"))
    worst = x.returns.rolling(5).sum().nsmallest(40)
    picked: list = []
    for d, val in worst.items():
        if all(abs((d - q).days) > 10 for q, _ in picked):
            picked.append((d, val))
    v.add(table([col("d", "Five days to", "date"), col("r", "Return", "chgpct")], [{"d": d, "r": z} for d, z in picked[:6]], "Worst weeks for today's weights"))
    return v.warn("Scenario effects extrapolate a linear fit well beyond ordinary moves. A |t| below 2 means the link itself is not established.")


@function("OPT", "Portfolio Optimiser", "Portfolio", "Efficient frontier, minimum variance, maximum Sharpe and risk parity", [NAME, Param("symbols", "symbols", None, "Or these securities"), Param("years", "float", 3, "Years", lo=0.5, hi=20), Param("cap", "float", 100, "Max weight %", lo=5, hi=100), Param("rf", "float", 0, "Risk-free %", lo=-5, hi=30)], aliases=("OPTIMIZE", "OPTIMISE"))
async def optimiser(ctx, name, symbols, years, cap, rf) -> View:
    if symbols:
        f, now = await ctx.market.frame(symbols, years, 100), None
    else:
        x = await ctx.portfolio.value(name, years)
        f, now = x.frame, x.weights
        f.returns = f.returns[now.index]
    r = f.returns
    if r.shape[1] < 2:
        raise ApertureError("Optimisation needs at least two priced securities. Example: OPT symbols=BTC,ETH,EURUSD,WTI")
    ann = f.periods_per_year
    mu, cov = r.mean().to_numpy() * ann, risk.shrunk_cov(r).to_numpy() * ann
    limit = cap / 100
    if limit * r.shape[1] < 1:
        raise ApertureError(f"With {r.shape[1]} securities the cap must be at least {100 / r.shape[1]:.0f}%")
    sols = {"Equal weight": np.full(len(mu), 1 / len(mu)), "Minimum variance": risk.min_variance(cov, limit), "Maximum Sharpe": risk.max_sharpe(mu, cov, rf / 100, limit), "Risk parity": risk.risk_parity(cov)}
    if now is not None and (now >= 0).all():
        sols = {"Current": now.to_numpy() / now.sum(), **sols}
    fr = risk.frontier(mu, cov, 25, limit)
    pt = lambda w: (float(np.sqrt(w @ cov @ w) * 100), float(w @ mu * 100))  # noqa: E731
    # Out-of-sample check: solve on the first two thirds, measure on the rest.
    k = int(len(r) * 2 / 3)
    a, b = r.iloc[:k], r.iloc[k:]
    ma, ca = a.mean().to_numpy() * ann, risk.shrunk_cov(a).to_numpy() * ann
    oos = {"Equal weight": sols["Equal weight"], "Minimum variance": risk.min_variance(ca, limit), "Maximum Sharpe": risk.max_sharpe(ma, ca, rf / 100, limit), "Risk parity": risk.risk_parity(ca)}
    rows = []
    for n, w in sols.items():
        vol, ret = pt(w)
        row = {"n": n, "ret": ret / 100, "vol": vol / 100, "sr": (ret - rf) / vol, **{s: w[i] for i, s in enumerate(r)}}
        if n in oos:
            q = b @ oos[n]
            row |= {"oret": q.mean() * ann, "ovol": q.std() * np.sqrt(ann), "osr": (q.mean() * ann - rf / 100) / (q.std() * np.sqrt(ann))}
        rows.append(row)
    v = View("Portfolio Optimiser").source(*f.provenance).warn(*f.warnings)
    v.add(plot([{"name": "Efficient frontier", "kind": "line", "x": fr["vol"] * 100, "y": fr["ret"] * 100}, {"name": "Securities", "kind": "scatter", "x": np.sqrt(np.diag(cov)) * 100, "y": mu * 100, "labels": list(r)}, {"name": "Solutions", "kind": "scatter", "x": [pt(w)[0] for w in sols.values()], "y": [pt(w)[1] for w in sols.values()], "labels": list(sols), "big": True}], "", "volatility, %", "return, %", 300),
          table([col("n", "Portfolio"), col("ret", "Return", "chgpct"), col("vol", "Volatility", "pct"), col("sr", "Sharpe", "num2"), col("osr", "Sharpe on held-out third", "num2"), col("oret", "Return, held-out", "chgpct"), *(col(s, s, "pct0") for s in r)], rows, "In-sample solutions and a held-out check"))
    return v.warn(f"Held-out columns use weights solved on data to {a.index[-1]:%d %b %Y}", "Mean returns are estimated very imprecisely, so maximum-Sharpe weights are unstable; compare its held-out Sharpe with equal weight before trusting it")


@function("MC", "Monte Carlo", "Portfolio", "Range of outcomes from resampled history", [Param("target", "str", "MAIN", "Portfolio or security"), Param("horizon", "int", 252, "Bars", lo=5, hi=2520), Param("paths", "int", 5000, "Paths", lo=200, hi=20000), Param("years", "float", 5, "Sample years", lo=0.5, hi=40)], aliases=("SIMULATE",))
async def mc(ctx, target, horizon, paths, years) -> View:
    from .security import histogram

    if target.upper() in ctx.portfolio.names():
        x = await ctx.portfolio.value(target, years)
        r, prov, warns, label = x.returns, x.frame.provenance, x.frame.warnings, f"Portfolio {target.upper()}"
    elif target.upper() == "MAIN":
        raise ApertureError("Portfolio MAIN is empty. Simulate a security instead, for example MC BTC")
    else:
        f = await ctx.market.frame([target], years, 100)
        r, prov, warns, label = f.returns.iloc[:, 0], f.provenance, f.warnings, f.returns.columns[0]
    async with ctx.heavy:
        s = await asyncio.to_thread(risk.monte_carlo, r, horizon, paths)
    q, xs = s["quantiles"] * 100, list(range(1, horizon + 1))
    step = max(1, horizon // 300)
    cut = lambda a: a[::step].tolist()  # noqa: E731
    end = np.quantile(s["terminal"], [0.05, 0.5, 0.95])
    v = View(f"Monte Carlo: {label}").source(*prov).warn(*warns)
    return v.add(plot([{"name": "5-95%", "kind": "band", "x": xs[::step], "y": cut(q[0]), "y2": cut(q[4])}, {"name": "25-75%", "kind": "band", "x": xs[::step], "y": cut(q[1]), "y2": cut(q[3])}, {"name": "Median", "kind": "line", "x": xs[::step], "y": cut(q[2])}], "Value of 100", "bars", height=280),
                 kv([("Probability of loss", s["p_loss"], "pct0"), ("5th percentile", end[0] - 1, "chgpct"), ("Median", end[1] - 1, "chgpct"), ("95th percentile", end[2] - 1, "chgpct"), ("Median worst drawdown", float(np.median(s["max_dd"])), "chgpct"), ("Paths", paths, "int")], "", 3), histogram(pd.Series((s["terminal"] - 1) * 100), "Final return, %")).warn(f"Resamples 10-bar blocks from {len(r)} past returns. Events absent from that sample cannot appear, and past average growth is assumed to continue.")


@function("WLA", "Watchlist Intelligence", "Portfolio", "Regime, anomalies, news and shared exposure for a whole list", [Param("name", "str", "MAIN", "Watchlist")], aliases=("BRIEF",))
async def wla(ctx, name) -> View:
    symbols = ctx.app.get("watchlist", name.upper(), ["BTC", "ETH", "EURUSD", "WTI", "VIX"] if name.upper() == "MAIN" else [])
    if not symbols:
        raise ApertureError(f"Watchlist {name.upper()} is empty")
    from ..analytics.diagnostics import asset_regime
    from ..services.market import annualisation, to_returns

    await ctx.news.refresh()
    hist, errs = await gather(ctx, symbols)
    v = View(f"Watchlist Intelligence: {name.upper()}").source(*(h.provenance for h in hist)).warn(*errs)
    rows, flags = [], []
    for h in hist:
        r = to_returns(h.inst, h.close.dropna())[0].dropna()
        z = float(r.iloc[-1] / r.iloc[-61:-1].std()) if len(r) > 61 and r.iloc[-61:-1].std() else None
        reg = {d["dimension"]: d["state"] for d in asset_regime(h.df, annualisation(r.index, h.frequency))} if len(r) > 60 else {}
        n = len(ctx.app.news(h.inst.id, limit=100))
        rows.append({**snapshot(h), "z": z, "trend": reg.get("Trend"), "volr": reg.get("Volatility"), "news": n, "quality": h.quality.status})
        if z is not None and abs(z) > 2.5:
            flags.append({"s": h.inst.symbol, "f": "Unusual move", "e": f"last change is {z:+.1f} times its 60-period volatility"})
        if reg.get("Volatility") == "HIGH":
            flags.append({"s": h.inst.symbol, "f": "High volatility", "e": "20-period volatility above its 80th percentile"})
        if h.quality.issues:
            flags.append({"s": h.inst.symbol, "f": "Data", "e": "; ".join(h.quality.issues)})
    v.add(table([col("s", "Ticker", link="{s} DIAG"), col("f", "Flag", "badge"), col("e", "Evidence", wrap=True)], flags, "Needs attention") if flags else text("Nothing unusual in the latest observations."))
    v.add(table([col("symbol", "Ticker", link="{symbol} DES"), col("last", "Last", "num2"), col("pct", "1D", "chgpct"), col("m", "1M", "chgpct"), col("z", "Move, σ", "chg1"), col("trend", "Trend", "badge"), col("volr", "Volatility", "badge"), col("news", "Stories", "int"), col("quality", "Data", "badge"), col("date", "As of", "date")], rows, "By security"))
    try:
        f = await ctx.market.frame(symbols, 1, 60)
        if f.returns.shape[1] > 2:
            p = statistics.pca(f.returns, 2)
            top = p["loadings"]["PC1"].abs().nlargest(4).index
            v.add(text(f"One common factor explains {p['explained'][0]:.0%} of the list's movement over the past year, led by {', '.join(top)}. " + ("The list behaves like one position." if p["explained"][0] > 0.6 else "The list is reasonably diverse."), "Shared exposure"), heatmap(f.returns.columns, f.returns.columns, f.returns.corr(), "Correlation, 1 year", -1, 1, "num2"))
    except ApertureError as exc:
        v.warn(str(exc))
    return v


@function("ALRT", "Alerts", "Portfolio", "Conditions the terminal checks every minute while it runs", [Param("action", "choice", "view", "Action", ("view", "add", "del", "toggle")), Param("symbol", "str", "", "Security, index or alert id"), Param("metric", "choice", "price", "Metric", tuple(METRICS)), Param("op", "choice", "above", "Condition", ("above", "below")), Param("level", "float", None, "Level"), Param("cooldown", "float", 12, "Quiet hours", lo=0.1, hi=720, advanced=True)], aliases=("ALERT", "ALERTS"), mutates=True)
async def alrt(ctx, action, symbol, metric, op, level, cooldown) -> View:
    s = ctx.alerts
    if action == "add":
        if not symbol or level is None:
            raise ApertureError("Usage: ALRT add <SECURITY> <metric> above|below <level>, for example ALRT add BTC vol above 80")
        s.add(symbol, metric, op, level, cooldown)
    elif action in ("del", "toggle"):
        rule = ctx.app.get("alert", symbol.lower())
        if rule is None:
            raise ApertureError(f"No alert {symbol}")
        if action == "del":
            ctx.app.delete("alert", symbol.lower())
        else:
            s._save(symbol.lower(), enabled=not rule["enabled"])
    rows = [{"id": k, **r, "status": "ERROR" if r.get("error") else "OFF" if not r["enabled"] else "TRIGGERED" if r["state"] else "WATCHING", "cond": f"{METRICS[r['metric']]} {r['op']}", "x": "✕", "t": "on/off"} for k, r in s.rules().items()]
    v = View("Alerts", refresh=60).add(table([col("id", "Id"), col("symbol", "Security"), col("cond", "Condition"), col("level", "Level", "num2"), col("last_value", "Now", "num2"), col("status", "Status", "badge"), col("last_fired", "Last fired", "datetime"), col("error", "Problem", wrap=True), col("t", "", link="ALRT toggle symbol={id}"), col("x", "", link="ALRT del symbol={id}")], rows, f"{len(rows)} rules") if rows else text("No alerts. Example: ALRT add BTC change below -5"))
    ev = ctx.app.query("SELECT at, message FROM alert_events ORDER BY id DESC LIMIT 50")
    if ev:
        v.add(table([col("at", "Time", "datetime"), col("message", "What happened", wrap=True)], [dict(e) for e in ev], "History"))
    return v.warn("Alerts fire when a condition becomes true, not while it stays true. They run only while the terminal is open.")
