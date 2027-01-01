"""Cross-market monitors."""

from __future__ import annotations

import asyncio

import numpy as np

from ..core.errors import ApertureError
from ..core.schemas import AssetClass, utcnow
from ..services.market import is_difference_series
from .base import (
    CATEGORIES,
    FUNCTIONS,
    Param,
    View,
    chart,
    col,
    function,
    heatmap,
    kv,
    line,
    menu,
    points,
    rank,
    table,
    text,
    treemap,
)

GROUPS = {
    "Volatility & stress": ["VIX", "OFRFSI", "BTC.DVOL"], "US rates": ["US3M", "US2Y", "US10Y", "US30Y", "SOFR", "EFFR"], "FX": ["EURUSD", "GBPUSD", "USDJPY", "USDCNY", "AUDUSD", "USDMXN"],
    "Commodities": ["BRENT", "WTI", "NATGAS", "GOLD"], "Equity index": ["SPX", "CAPE"], "Crypto": ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"],
}
COLUMNS = [col("symbol", "Ticker", link="{symbol} DES"), col("name", "Name"), col("last", "Last", "num"), col("chg", "Chg", "chg"), col("pct", "%Chg", "chgpct"), col("w", "1W", "chgpct"), col("m", "1M", "chgpct"),
           col("ytd", "YTD", "chgpct"), col("spark", "3M", "spark"), col("date", "As of", "date"), col("src", "Source")]


def snapshot(h) -> dict:
    """Changes in percent for prices and in absolute points for rates and stress indices."""
    s = h.close.dropna()
    diff = is_difference_series(h.inst)
    last, when = float(s.iloc[-1]), s.index[-1]

    def back(days: int):
        prior = s[s.index <= when - np.timedelta64(days, "D")]
        return None if prior.empty or diff or prior.iloc[-1] <= 0 else last / float(prior.iloc[-1]) - 1

    before = s[s.index.year < when.year]
    prev = float(s.iloc[-2]) if len(s) > 1 else None
    return {"symbol": h.inst.symbol, "name": h.inst.name, "last": last, "chg": last - prev if prev is not None else None, "pct": last / prev - 1 if prev and prev > 0 and not diff else None,
            "w": back(7) if h.frequency == "daily" else None, "m": back(30) if h.frequency in ("daily", "weekly") else None, "ytd": last / float(before.iloc[-1]) - 1 if len(before) and not diff and before.iloc[-1] > 0 else None,
            "spark": [round(float(x), 6) for x in s.iloc[-63:]], "date": when, "src": h.provenance.provider, "freq": h.frequency}


async def gather(ctx, symbols: list[str], limit: int = 6) -> tuple[list, list[str]]:
    sem = asyncio.Semaphore(limit)

    async def one(s):
        async with sem:
            try:
                return await ctx.market.history(s)
            except ApertureError as exc:
                return f"{s}: {exc}"

    got = await asyncio.gather(*(one(s) for s in symbols))
    return [g for g in got if not isinstance(g, str)], [g for g in got if isinstance(g, str)]


@function("HOME", "Main Menu", "Markets", "Start here: every area of the terminal by number", aliases=("MAIN", "MENU"))
async def home(ctx) -> View:
    first = {}
    for f in FUNCTIONS.values():
        first.setdefault(f.category, []).append(f)
    order = [c for c in CATEGORIES if c in first]
    items = [(f"HELP {c}", c, ", ".join(f.code for f in first[c][:9])) for c in order]
    starts = [("OVER", "Market overview", "Heat map, movers and rates at a glance"), ("WMAP", "World economic map", "Growth, prices, jobs and age by country"), ("MKT", "Global market monitor", "Rates, FX, commodities, volatility and crypto on one page"), ("BTC GP", "Chart a security", "Candles, studies and drawdown"), ("FNG CRYPTO", "Sentiment centre", "Transparent fear and greed scores"),
              ("DIAG BTC", "Regime diagnostics", "Trend, volatility, liquidity and divergence checks"), ("AAPL FA", "Company financials", "Statements built from SEC filings"), ("BTC ML", "Model laboratory", "Walk-forward model competition"),
              ("DATA", "Data catalogue", "Every dataset with licence and freshness")]
    return View("Main Menu").add(menu(starts, "Common starting points"), menu(items, "Functions by area"), text("Type a security, a function, or a number, then press Enter. Ctrl+K focuses the command line. Alt+1 to Alt+4 switch panels. HELP <function> explains any screen."))


@function("OVER", "Market Overview", "Markets", "One look at the day: crypto heat map, what moved across assets, and the yield curve", aliases=("DASH", "OVERVIEW"))
async def over(ctx) -> View:
    view = View("Market Overview", refresh=300)
    coinbase = ctx.providers["coinbase"]

    async def day():
        try:
            return await coinbase.day(ctx.app.instruments(AssetClass.CRYPTO))
        except ApertureError as exc:
            return f"Crypto: {exc}"

    coins, (others, errs) = await asyncio.gather(day(), gather(ctx, ["BTC", "ETH", *GROUPS["FX"], *GROUPS["Commodities"], "VIX", "US2Y", "US10Y", "US30Y", "OFRFSI"]))
    if isinstance(coins, str):
        errs, coins = [coins, *errs], []
    if coins:
        view.add(treemap(coins, "Crypto, last 24 hours", "traded value, USD", "24h change", 0.06, link="{id} GP", height=250)).source(coinbase.provenance("24-hour statistics", "https://exchange.coinbase.com", utcnow()))
    board = {h.inst.symbol: snapshot(h) for h in others}
    facts = [(n, board[k]["last"], "num") for k, n in (("VIX", "VIX"), ("OFRFSI", "Financial stress"), ("US2Y", "US 2Y %"), ("US10Y", "US 10Y %"), ("US30Y", "US 30Y %")) if k in board]
    if "US2Y" in board and "US10Y" in board:
        facts.append(("2s10s", (board["US10Y"]["last"] - board["US2Y"]["last"]) * 100, "bp"))
    if facts:
        view.add(kv(facts, "Risk and rates", 3))
    month = [(k, s["name"], s["m"]) for k, s in board.items() if s["m"] is not None]
    if month:
        view.add(rank([(k, k, m) for k, _, m in month], "One month", link="{id} GP"))
    if not view.blocks:
        raise ApertureError("No market data source is reachable. Check HLTH. " + "; ".join(errs[:2]))
    return view.source(*(h.provenance for h in others)).warn(*errs, "Traded value is Coinbase's own, not the whole market" if coins else "").add(
        menu([("MKT", "Every market", "Levels, changes and trends"), ("WMAP", "World economic map", "Growth, prices, jobs and age by country"), ("HMAP", "Performance heat map", "Returns from one day to three years")], "Next"))


@function("MKT", "Global Market Monitor", "Markets", "Latest level, change and trend across every asset class", aliases=("WEI", "GLOBAL"))
async def mkt(ctx) -> View:
    view = View("Global Market Monitor", refresh=300)
    for name, symbols in GROUPS.items():
        hist, errs = await gather(ctx, symbols)
        if hist:
            view.add(table(COLUMNS, [snapshot(h) for h in hist], name, compact=True)).source(*(h.provenance for h in hist))
        view.warn(*errs)
    view.live = [f"crypto:{s}" for s in GROUPS["Crypto"]]
    if not view.blocks:
        raise ApertureError("No market data source is reachable. Check HLTH. " + "; ".join(view.warnings[:2]))
    return view.warn("Rows update on different schedules: read the as-of date. Yields and stress indices show changes in points, not percent.")


@function("CSCR", "Crypto Monitor & Screener", "Crypto", "Rank and filter the tracked coins", [Param("sort", "choice", "volume", "Sort by", ("volume", "pct", "m", "ytd", "vol", "dd", "gap200")), Param("sector", "str", "", "Sector contains"),
          Param("min_m", "float", None, "Min 1M %"), Param("max_vol", "float", None, "Max volatility %"), Param("above200", "choice", "", "Trend", ("", "above", "below"))], aliases=("CRYPTO", "CMON"))
async def cscr(ctx, sort, sector, min_m, max_vol, above200) -> View:
    _, prices, prov, errs = await ctx.sentiment.crypto_breadth()
    rows = []
    for sym in prices:
        h = await ctx.market.history(f"crypto:{sym}")
        s, r = snapshot(h), np.log(h.close).diff()
        c = h.close.dropna()
        s |= {"sector": h.inst.sector, "vol": float(r.iloc[-30:].std() * np.sqrt(365)), "dd": float(c.iloc[-1] / c.max() - 1), "volume": float(h.df["volume"].iloc[-1]) if np.isfinite(h.df["volume"].iloc[-1]) else None,
              "gap200": float(c.iloc[-1] / c.iloc[-200:].mean() - 1) if len(c) >= 200 else None}
        rows.append(s)
    keep = [r for r in rows if (not sector or sector.lower() in r["sector"].lower()) and (min_m is None or (r["m"] or -9) * 100 >= min_m) and (max_vol is None or r["vol"] * 100 <= max_vol)
            and (not above200 or (r["gap200"] is not None and (r["gap200"] > 0) == (above200 == "above")))]
    keep.sort(key=lambda r: -(r[sort] if r[sort] is not None else -1e18))
    cols = [col("symbol", "Ticker", link="{symbol} GP"), col("name", "Name"), col("sector", "Sector"), col("last", "Last", "num"), col("pct", "1D", "chgpct"), col("w", "1W", "chgpct"), col("m", "1M", "chgpct"), col("ytd", "YTD", "chgpct"),
            col("volume", "24h vol", "big"), col("vol", "30d σ", "pct"), col("gap200", "vs 200d", "chgpct"), col("dd", "Drawdown", "chgpct"), col("spark", "3M", "spark")]
    v = View("Crypto Monitor & Screener", live=[f"crypto:{r['symbol']}" for r in keep[:20]]).add(table(cols, keep, f"{len(keep)} of {len(rows)} coins")).source(*prov)
    return v.warn(*errs, "Volume is the quoted venue's own volume, not the whole market")


@function("BRTH", "Market Breadth", "Markets", "How many constituents take part in a move", [Param("years", "float", 3, "Years", lo=0.5, hi=8)], aliases=("BREADTH",))
async def brth(ctx, years) -> View:
    table_, prices, prov, errs = await ctx.sentiment.crypto_breadth()
    t = table_[table_.index >= table_.index[-1] - np.timedelta64(int(years * 365), "D")]
    last = t.iloc[-1]
    ew = (1 + prices.pct_change(fill_method=None).mean(axis=1)).cumprod().reindex(t.index)
    btc = prices["BTC"].reindex(t.index)
    v = View("Market Breadth: crypto universe").source(*prov).warn(*errs[:3], "Universe is today's coin list, so older readings exclude coins that failed (survivorship bias)", "Listed-equity breadth needs constituent prices; free licensed bulk history does not exist. Import your own to extend this.")
    return v.add({"type": "kv", "title": f"As of {t.index[-1]:%d %b %Y}, {int(last['count'])} coins", "cols": 4, "items": [
        {"k": "Advancing / declining", "v": f"{int(last['adv'])} / {int(last['dec'])}", "fmt": "text"}, *({"k": f"Above {n}-day average", "v": last[f"above{n}"] / 100, "fmt": "pct0"} for n in (20, 50, 100, 200)),
        {"k": "New 52-week highs", "v": last["new_highs"], "fmt": "int"}, {"k": "New 52-week lows", "v": last["new_lows"], "fmt": "int"}, {"k": "Up-volume share", "v": last["up_volume"] / 100, "fmt": "pct0"}]},
        chart([line("Above 50d", t["above50"]), line("Above 200d", t["above200"])], "Share of coins above moving average, %"), chart([line("Advance-decline line", t["ad_line"])], "Cumulative advances minus declines", 180),
        chart([line("Equal weight", ew / ew.iloc[0] * 100), line("BTC", btc / btc.iloc[0] * 100)], "Equal-weighted universe versus BTC, start = 100", 200))


@function("HMAP", "Performance Heatmap", "Markets", "Returns by security and horizon", [Param("symbols", "symbols", None, "Securities")], aliases=("HEAT",))
async def hmap(ctx, symbols) -> View:
    names = symbols or ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "BRENT", "WTI", "NATGAS", "BTC", "ETH", "SOL", "XRP", "BNB", "LINK", "AVAX", "DOGE"]
    hist, errs = await gather(ctx, names)
    if not hist:
        raise ApertureError("; ".join(errs))
    spans = (("1D", 1), ("1W", 7), ("1M", 30), ("3M", 91), ("6M", 182), ("1Y", 365), ("3Y", 1096))
    z = []
    for h in hist:
        s = h.close.dropna()
        row = []
        for _, d in spans:
            p = s[s.index <= s.index[-1] - np.timedelta64(d, "D")]
            row.append(100 * (s.iloc[-1] / p.iloc[-1] - 1) if len(p) and p.iloc[-1] > 0 and not is_difference_series(h.inst) else np.nan)
        z.append(row)
    return View("Performance Heatmap").add(heatmap([n for n, _ in spans], [h.inst.symbol for h in hist], z, "Return, %", -25, 25, "num1", rowlink="{y} GP")).source(*(h.provenance for h in hist)).warn(*errs)


@function("WL", "Watchlists", "Portfolio", "Create, edit and monitor watchlists", [Param("name", "str", "MAIN", "List"), Param("action", "choice", "view", "Action", ("view", "add", "del", "drop")), Param("symbols", "symbols", None, "Securities")], aliases=("WATCH", "W"), mutates=True)
async def wl(ctx, name, action, symbols) -> View:
    name = name.upper()
    items = ctx.app.get("watchlist", name, ["BTC", "ETH", "EURUSD", "WTI", "VIX"] if name == "MAIN" else [])
    if action == "add":
        items = list(dict.fromkeys([*items, *(ctx.market.resolve(s).symbol for s in symbols or [])]))[:60]
        ctx.app.put("watchlist", name, items)
    elif action == "del":
        items = [s for s in items if s.upper() not in {x.upper() for x in symbols or []}]
        ctx.app.put("watchlist", name, items)
    elif action == "drop":
        ctx.app.delete("watchlist", name)
        return View("Watchlists").add(text(f"Deleted watchlist {name}"))
    hist, errs = await gather(ctx, items)
    rows = [{**snapshot(h), "del": "✕"} for h in hist]
    others = [n for n in ctx.app.all("watchlist") if n != name]
    v = View(f"Watchlist {name}", refresh=300, live=[h.inst.id for h in hist if h.inst.asset_class == AssetClass.CRYPTO]).source(*(h.provenance for h in hist)).warn(*errs)
    v.add(table([*COLUMNS, col("del", "", link=f"WL {name} del {{symbol}}")], rows, f"{len(items)} securities") if rows else text(f"{name} is empty. Add with: WL {name} add BTC EURUSD"))
    v.add(menu([(f"WLA {name}", "Analyse this list", "Shared exposures, anomalies, news and regime for every member"), *((f"WL {n}", n, "Open watchlist") for n in others)], "Next"))
    return v


@function("COMP", "Compare Securities", "Quant", "Relative performance, risk and correlation side by side", [Param("symbols", "symbols", None, "Securities"), Param("years", "float", 2, "Years", lo=0.1, hi=50)], aliases=("COMPARE", "RELATIVE"))
async def comp(ctx, symbols, years) -> View:
    from ..analytics.risk import metrics

    if not symbols or len(symbols) < 2:
        raise ApertureError("Compare needs at least two securities, for example COMP BTC ETH")
    f = await ctx.market.frame(symbols, years)
    m = {s: metrics(f.returns[s], f.periods_per_year) for s in f.returns}
    base = f.prices / f.prices.iloc[0] * 100
    cols = [col("symbol", "Ticker", link="{symbol} DES"), col("return_ann", "CAGR", "chgpct"), col("vol_ann", "Volatility", "pct"), col("sharpe", "Sharpe", "num2"), col("sharpe_se", "± s.e.", "num2"), col("max_dd", "Max drawdown", "chgpct"), col("cvar95", "CVaR 95%", "pct"), col("hit", "Up days", "pct0")]
    v = View("Comparison: " + " / ".join(f.returns), provenance=[]).source(*f.provenance).warn(*f.warnings)
    v.add(chart([line(s, base[s]) for s in base], f"Indexed to 100 on {base.index[0]:%d %b %Y}"), table(cols, [{"symbol": s, **x} for s, x in m.items()], f"{len(f.returns)} common {f.frequency} returns"))
    if len(f.returns.columns) > 1:
        c = f.returns.corr()
        v.add(heatmap(c.columns, c.index, c, "Return correlation", -1, 1, "num2"))
    return v


def candle_series(h, name: str) -> dict:
    df = h.df.dropna(subset=["close"])
    if df["open"].notna().mean() > 0.9:
        d = df.dropna(subset=["open", "high", "low"]).iloc[-4000:]
        t = d.index.as_unit("s").asi8
        return {"name": name, "kind": "candles", "data": [[int(a), *map(float, b)] for a, b in zip(t, d[["open", "high", "low", "close"]].to_numpy(), strict=True)]}
    return {"name": name, "kind": "area", "data": points(df["close"], 6000)}
