"""Crypto derivatives, order books, options and on-chain data."""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd

from ..analytics import options as opt
from ..core.errors import ApertureError
from ..core.schemas import AssetClass, utcnow
from .base import Param, View, chart, col, function, heatmap, kv, line, plot, table, text

SYMBOL = Param("symbol", "symbol", "BTC", "Coin")
CC = (AssetClass.CRYPTO,)


@function("FUND", "Funding & Positioning", "Crypto", "Perpetual funding, open interest, long/short ratios and basis", [SYMBOL], aliases=("FUNDING", "OI"), asset_classes=CC)
async def fund(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    v = View(f"{inst.symbol} Funding & Positioning", symbol=inst.symbol)
    try:
        s = await ctx.providers["okx"].swap(inst)
        v.source(s["provenance"]).add(kv([("Perpetual", s["last"], "num"), ("Index", s["index"], "num"), ("Basis", s["basis_bps"], "bp"), ("Current funding", s["funding_pct"] / 100, "chgpct4"), ("Annualised (×3×365)", s["funding_pct"] / 100 * 3 * 365, "chgpct"), ("Open interest", s["oi_usd"], "big"), ("Next funding", s["next_funding"], "datetime")], "OKX swap, live", 4))
    except (ApertureError, KeyError) as exc:
        v.warn(str(exc))
    names = (("FUND", "Funding paid per day, %", "histogram"), ("OI", "Open interest, USD", "area"), ("LS", "Accounts long / short", "line"), ("TAKER", "Taker buy / sell volume", "line"))
    for key, title, kind in names:
        if not ctx.app.instrument(f"{inst.symbol}.{key}"):
            v.warn(f"No archived {title.lower()} for {inst.symbol}")
            continue
        try:
            h = await ctx.market.history(f"{inst.symbol}.{key}")
        except ApertureError as exc:
            v.warn(str(exc))
            continue
        c = h.close.iloc[-900:]
        v.add(chart([{**line(title, c), "kind": kind}], f"{title}. Latest {c.iloc[-1]:,.4g} on {c.index[-1]:%d %b %Y}, {(h.close <= c.iloc[-1]).mean():.0%} percentile of stored history", 150)).source(h.provenance)
    if not v.blocks:
        raise ApertureError("; ".join(v.warnings) or f"No derivatives data for {inst.symbol}")
    return v.warn("Positive funding means longs pay shorts. Accounts ratios count accounts, not money.")


@function("BOOK", "Order Book", "Crypto", "Depth, spread and price impact", [SYMBOL, Param("size", "float", 100000, "Order size USD", lo=100, hi=1e9)], aliases=("DEPTH",), asset_classes=CC)
async def book(ctx, symbol, size) -> View:
    inst = ctx.market.resolve(symbol)
    if "coinbase" not in inst.refs:
        raise ApertureError(f"No public order book for {inst.symbol}")
    b = await ctx.providers["coinbase"].book(inst, 400)
    bids, asks = np.array(b["bids"]), np.array(b["asks"])
    mid = (bids[0, 0] + asks[0, 0]) / 2

    def impact(side):
        cost, notional = 0.0, 0.0
        for p, q in side:
            take = min(q * p, size - notional)
            cost, notional = cost + take / p, notional + take
            if notional >= size:
                return abs(size / cost / mid - 1) * 1e4
        return None

    band = lambda side, bps: float((side[:, 0] * side[:, 1])[np.abs(side[:, 0] / mid - 1) <= bps / 1e4].sum())  # noqa: E731
    top = [{"bq": bids[i, 1], "bid": bids[i, 0], "ask": asks[i, 0], "aq": asks[i, 1]} for i in range(min(15, len(bids), len(asks)))]
    bd, ad = band(bids, 25), band(asks, 25)
    v = View(f"{inst.symbol} Order Book", symbol=inst.symbol, live=[inst.id], refresh=5).source(b["provenance"])
    return v.add(kv([("Mid", mid, "num"), ("Spread", (asks[0, 0] - bids[0, 0]) / mid * 1e4, "bp"), ("Depth ±25bp, bids", bd, "big"), ("Depth ±25bp, asks", ad, "big"), ("Imbalance", (bd - ad) / (bd + ad) if bd + ad else None, "chgpct"), (f"Buy {size:,.0f} USD", impact(asks), "bp"), (f"Sell {size:,.0f} USD", impact(bids), "bp")], "Liquidity", 4),
                 plot([{"name": "Bids", "kind": "area", "x": bids[::-1, 0], "y": np.cumsum(bids[:, 0] * bids[:, 1])[::-1], "tone": "up"}, {"name": "Asks", "kind": "area", "x": asks[:, 0], "y": np.cumsum(asks[:, 0] * asks[:, 1]), "tone": "down"}], "Cumulative depth, USD", "price"),
                 table([col("bq", "Size", "num4"), col("bid", "Bid", "num"), col("ask", "Ask", "num"), col("aq", "Size", "num4")], top)).warn("One venue's book; total market depth is larger")


@function("XVEN", "Cross-Venue Prices", "Crypto", "The same coin on several exchanges", [SYMBOL], aliases=("VENUES",), asset_classes=CC)
async def xven(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)

    async def one(pid):
        try:
            return await ctx.providers[pid].quote(inst)
        except (ApertureError, KeyError, ValueError) as exc:
            return str(exc)

    got = await asyncio.gather(*(one(p) for p in ("coinbase", "kraken")))
    quotes = [q for q in got if not isinstance(q, str)]
    if not quotes:
        raise ApertureError("; ".join(got))
    ref = np.mean([q.last for q in quotes])
    rows = [{"venue": q.provenance.provider, "last": q.last, "bid": q.bid, "ask": q.ask, "spread": (q.ask - q.bid) / q.last * 1e4 if q.bid and q.ask else None, "gap": (q.last / ref - 1) * 1e4, "volume": (q.volume or 0) * q.last, "t": q.provenance.observed_at} for q in quotes]
    return View(f"{inst.symbol} Across Venues", symbol=inst.symbol, refresh=15).source(*(q.provenance for q in quotes)).add(table([col("venue", "Venue"), col("last", "Last", "num"), col("bid", "Bid", "num"), col("ask", "Ask", "num"), col("spread", "Spread", "bp"), col("gap", "vs mean", "bp"), col("volume", "24h volume USD", "big"), col("t", "Time", "datetime")], rows)).warn(*(g for g in got if isinstance(g, str)))


@function("OMON", "Options Monitor", "Crypto", "Listed option chain, skew and positioning by expiry", [Param("symbol", "symbol", "BTC", "Coin"), Param("expiry", "str", "", "Expiry, e.g. 26 Mar 27")], aliases=("OPTIONS",), asset_classes=CC)
async def omon(ctx, symbol, expiry) -> View:
    inst = ctx.market.resolve(symbol)
    if inst.symbol not in ("BTC", "ETH"):
        raise ApertureError("Free option chains exist only for BTC and ETH (Deribit). US equity option quotes are licensed by OPRA; price any option yourself with OVME.")
    chain, prov = await ctx.providers["deribit"].chain(inst.symbol)
    now = pd.Timestamp(utcnow()).tz_localize(None)
    s = opt.chain_summary(chain, now)
    if s.empty:
        raise ApertureError("Deribit returned no usable option quotes")
    pick = s["expiry"].iloc[(s["days"] - 30).abs().argmin()]
    if expiry:
        want = pd.to_datetime(expiry, errors="coerce", dayfirst=True)
        if pd.isna(want):
            raise ApertureError(f"Cannot read expiry {expiry!r}")
        pick = s["expiry"].iloc[(s["expiry"] - want).abs().argmin()]
    fwd = float(s[s["expiry"] == pick]["forward"].iloc[0])
    t = (pick - now).total_seconds() / 86400 / 365
    g = chain[chain["expiry"] == pick]
    c, p = (g[g["type"] == k].set_index("strike").sort_index() for k in "CP")
    near = sorted(set(c.index) & set(p.index), key=lambda k: abs(k - fwd))[:24]
    rows = [{"strike": k, "civ": c["iv"][k], "cmark": c["mark"][k], "cdelta": opt.bsm(fwd, k, t, 0, (c["iv"][k] or 0) / 100)["delta"], "coi": c["oi"][k], "piv": p["iv"][k], "pmark": p["mark"][k], "pdelta": opt.bsm(fwd, k, t, 0, (p["iv"][k] or 0) / 100, kind="P")["delta"], "poi": p["oi"][k]} for k in sorted(near)]
    v = View(f"{inst.symbol} Options", symbol=inst.symbol).source(prov)
    v.add(table([col("label", "Expiry", link=f"{inst.symbol} OMON expiry='{{label}}'"), col("days", "Days", "num1"), col("forward", "Forward", "num"), col("atm", "ATM IV", "num1"), col("rr25", "25Δ RR", "chg"), col("fly25", "25Δ fly", "chg"), col("move", "±1σ move %", "num1"), col("pc_oi", "Put/call OI", "num2"), col("max_pain", "Max pain", "num0"), col("oi", "Open interest", "int"), col("volume", "24h volume", "int")], [{**r, "label": f"{r['expiry']:%d %b %y}"} for r in s.to_dict("records")], "By expiry"),
          plot([{"name": "Calls", "kind": "line", "x": c.index, "y": c["iv"]}, {"name": "Puts", "kind": "line", "x": p.index, "y": p["iv"]}], f"Smile, {pick:%d %b %Y}", "strike", "IV %", mark=fwd),
          table([col("coi", "OI", "num1"), col("cdelta", "Delta", "num2"), col("cmark", "Call", "num4"), col("civ", "IV", "num1"), col("strike", "Strike", "num0"), col("piv", "IV", "num1"), col("pmark", "Put", "num4"), col("pdelta", "Delta", "num2"), col("poi", "OI", "num1")], rows, f"Chain, {pick:%d %b %Y}: marks in {inst.symbol}", compact=True),
          plot([{"name": "Call OI", "kind": "bar", "x": c.index, "y": c["oi"], "tone": "up"}, {"name": "Put OI", "kind": "bar", "x": p.index, "y": -p["oi"], "tone": "down"}], "Open interest by strike", "strike"))
    return v.warn("RR = 25-delta call IV minus put IV; negative means downside protection costs more. Max pain is a statistic, not a forecast.")


@function("VOLS", "Volatility Surface", "Crypto", "Implied volatility by moneyness and expiry", [Param("symbol", "symbol", "BTC", "Coin")], aliases=("SURFACE", "OVDV"), asset_classes=CC)
async def vols(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    if inst.symbol not in ("BTC", "ETH"):
        raise ApertureError("Free option chains exist only for BTC and ETH")
    chain, prov = await ctx.providers["deribit"].chain(inst.symbol)
    grid = np.arange(0.6, 1.61, 0.05)
    labels, z = opt.surface(chain, pd.Timestamp(utcnow()).tz_localize(None), grid)
    x = [f"{m:.0%}" for m in grid]
    return View(f"{inst.symbol} Implied Volatility Surface", symbol=inst.symbol).source(prov).add({"type": "surface", "title": "Drag to rotate", "x": x, "y": labels, "z": z.tolist()}, heatmap(x, labels, z, "Implied volatility, %, by strike / forward", None, None, "num0", False)).warn("Cells without quotes stay empty; nothing is extrapolated")


@function("TERM", "Futures Term Structure", "Crypto", "Basis by expiry", [Param("symbol", "symbol", "BTC", "Coin")], asset_classes=CC)
async def term(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    df, prov = await ctx.providers["deribit"].futures(inst.symbol)
    now = pd.Timestamp(utcnow()).tz_localize(None)
    df = df.dropna(subset=["mark"])
    spot = float(df["index"].dropna().iloc[0])
    dated = df[df["expiry"].notna()].sort_values("expiry").copy()
    dated["days"] = (pd.to_datetime(dated["expiry"]) - now).dt.total_seconds() / 86400
    dated["basis"] = dated["mark"] / spot - 1
    dated["ann"] = dated["basis"] * 365 / dated["days"].clip(lower=1)
    return View(f"{inst.symbol} Futures Curve", symbol=inst.symbol).source(prov).add(plot([{"name": "Annualised basis, %", "kind": "line", "x": dated["days"], "y": dated["ann"] * 100}], "Annualised premium to index", "days to expiry", "%"),
                                                                                  table([col("name", "Contract"), col("days", "Days", "num1"), col("mark", "Mark", "num"), col("basis", "Basis", "chgpct"), col("ann", "Annualised", "chgpct"), col("oi", "Open interest", "big"), col("volume_usd", "24h volume USD", "big")], dated))


@function("CHAIN", "Bitcoin On-Chain", "Crypto", "Mempool, fees, activity, hash rate and miner revenue", aliases=("ONCHAIN",))
async def chain_fn(ctx) -> View:
    v = View("Bitcoin On-Chain")
    try:
        d, prov = await ctx.providers["mempool"].snapshot()
        v.source(prov).add(kv([("Fast fee", f"{d['fees']['fastestFee']} sat/vB"), ("One-hour fee", f"{d['fees']['hourFee']} sat/vB"), ("Unconfirmed transactions", d["mempool"]["count"], "int"), ("Backlog", f"{d['mempool']['vsize'] / 1e6:,.1f} vMB"), ("Next difficulty change", d["difficulty"]["difficultyChange"] / 100, "chgpct"), ("Blocks to retarget", d["difficulty"]["remainingBlocks"], "int")], "Network now", 3))
    except (ApertureError, KeyError) as exc:
        v.warn(str(exc))
    for s in ("BTC.ADDR", "BTC.TX", "BTC.FEES", "BTC.HASH", "BTC.MINER"):
        try:
            h = await ctx.market.history(s, 5)
        except ApertureError as exc:
            v.warn(str(exc))
            continue
        c = h.close
        v.add(chart([line("Daily", c), line("30-day mean", c.rolling(30).mean())], f"{h.inst.name} ({h.inst.unit})", 150)).source(h.provenance)
    if not v.blocks:
        raise ApertureError("; ".join(v.warnings))
    return v.warn("One address is not one person: exchanges batch thousands of users into single transactions")


@function("DEFI", "DeFi & Stablecoins", "Crypto", "Value locked by protocol and stablecoin supply", aliases=("TVL",))
async def defi(ctx) -> View:
    v = View("DeFi & Stablecoins")
    rows, prov = await ctx.providers["defillama"].protocols()
    cats = pd.DataFrame(rows).groupby("category")["tvl"].sum().sort_values(ascending=False).head(12)
    for s in ("DEFITVL", "STABLES"):
        h = await ctx.market.history(s, 5)
        v.add(chart([{**line(h.inst.name, h.close), "kind": "area"}], h.inst.name + ", USD", 170)).source(h.provenance)
    return v.source(prov).add(plot([{"name": "TVL", "kind": "bar", "x": list(cats.index), "y": cats / 1e9}], "By category, USD billion"), table([col("name", "Protocol"), col("category", "Category"), col("tvl", "TVL", "big"), col("d1", "1D %", "chg"), col("d7", "7D %", "chg"), col("mcap", "Market cap", "big"), col("chains", "Chains", "int")], rows[:60])).warn("TVL double-counts assets that pass through several protocols")


@function("OVME", "Option Pricer", "Rates & FX", "Black-Scholes-Merton and American values, Greeks and implied volatility", [
    Param("spot", "float", 100, "Spot", lo=1e-6), Param("strike", "float", 100, "Strike", lo=1e-6), Param("days", "float", 30, "Days", lo=0, hi=20000), Param("vol", "float", 25, "Volatility %", lo=0, hi=1000), Param("kind", "choice", "C", "Type", ("C", "P")), Param("rate", "float", 4, "Rate %", lo=-10, hi=100), Param("yield_", "float", 0, "Yield %", lo=-10, hi=100), Param("price", "float", None, "Market price (solves IV)", lo=0)], aliases=("BSM", "OV"))
async def ovme(ctx, spot, strike, days, vol, kind, rate, yield_, price) -> View:
    t, r, q = days / 365, rate / 100, yield_ / 100
    sigma = opt.implied_vol(price, spot, strike, t, r, q, kind) if price is not None else vol / 100
    g = opt.bsm(spot, strike, t, r, sigma, q, kind)
    am = opt.american(spot, strike, t, r, sigma, q, kind) if t > 0 and sigma > 0 else None
    xs = np.linspace(spot * 0.6, spot * 1.4, 81)
    v = View(f"Option Pricer: {'Call' if kind == 'C' else 'Put'} {strike:g}, {days:g} days")
    v.add(kv([("Implied volatility" if price is not None else "Volatility", sigma, "pct"), ("European value", g["price"], "num4"), ("American value (CRR 500)", am, "num4"), ("Early-exercise premium", am - g["price"] if am is not None else None, "num4"), ("Delta", g["delta"], "num4"), ("Gamma", g["gamma"], "num4"), ("Theta / day", g["theta"], "num4"),
              ("Vega / vol point", g["vega"], "num4"), ("Rho / rate point", g["rho"], "num4"), ("Risk-neutral P(ITM)", g["prob_itm"], "pct"), ("Break-even at expiry", strike + g["price"] * (1 if kind == "C" else -1), "num")], "", 4),
          plot([{"name": "Today", "kind": "line", "x": xs, "y": [opt.bsm(x, strike, t, r, sigma, q, kind)["price"] for x in xs]}, {"name": "Expiry", "kind": "line", "x": xs, "y": np.maximum((xs - strike) * (1 if kind == "C" else -1), 0)}], "Value by spot", "spot", mark=spot),
          plot([{"name": n, "kind": "line", "x": xs, "y": [opt.bsm(x, strike, t, r, sigma, q, kind)[n.lower()] for x in xs]} for n in ("Delta", "Vega")], "Delta and vega by spot", "spot", mark=spot, height=180))
    return v.add(text("Assumes lognormal prices, constant volatility and rates, and no transaction costs. Real option prices show skew that this model does not explain."))
