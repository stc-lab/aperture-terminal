"""Fixed income and foreign exchange."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from ..analytics import fixed_income as fi
from ..core.errors import ApertureError
from ..core.schemas import utcnow
from ..providers.catalog import FX_MAJORS
from ..providers.official import TENORS
from .base import Param, View, chart, col, function, heatmap, kv, line, plot, table, text
from .markets import gather


@function("CRV", "US Yield Curve", "Rates & FX", "Par, zero, forward and real curves with slopes over time", [Param("compare", "date", None, "Compare with")], aliases=("GC", "CURVE", "YCRV"))
async def crv(ctx, compare) -> View:
    p = ctx.providers["treasury"]
    year = utcnow().year
    cur = await p.curve(year)
    past = await p.curve(year - 1)
    hist = pd.concat([past, cur])
    last = hist.dropna(how="all").iloc[-1]
    v = View("US Treasury Curve").source(p.provenance("Daily par yield curve", p.datasets[0].source_url, last.name, note="Constant-maturity par yields"))
    ref_day = pd.Timestamp(compare) if compare else last.name - pd.Timedelta(days=365)
    base = hist if ref_day >= hist.index[0] else await p.curve(ref_day.year)
    prior = base[base.index <= ref_day]
    ref = prior.iloc[-1] if len(prior) else None
    x = lambda s: ([TENORS[k] for k in s.dropna().index], s.dropna().tolist())  # noqa: E731
    tx, ty = x(last)
    boot = fi.bootstrap(np.array(tx), np.array(ty))
    series = [{"name": f"{last.name:%d %b %Y}", "kind": "line", "x": tx, "y": ty}]
    if ref is not None:
        series.append({"name": f"{ref.name:%d %b %Y}", "kind": "line", "x": x(ref)[0], "y": x(ref)[1]})
    m = fi.curve_metrics(dict(zip(tx, ty, strict=True)))
    rows = [{"t": k, "now": last[k], "d1": (last[k] - hist[k].iloc[-2]) * 100, "m1": (last[k] - hist[k].iloc[-22]) * 100 if len(hist) > 22 else None, "ref": ref[k] if ref is not None and k in ref else None} for k in last.dropna().index]
    v.add(plot(series, "Par yields", "maturity, years", "%"), kv([(k, y, "bp" if k != "level" else "num") for k, y in m.items()] + [("Recession probability, 12 months", fi.recession_probability(m["3m10y"]), "pct0")], "Shape", 3),
          table([col("t", "Tenor"), col("now", "Yield", "num"), col("d1", "1D bp", "chg"), col("m1", "1M bp", "chg"), col("ref", f"{ref.name:%d %b %y}" if ref is not None else "", "num")], rows),
          plot([{"name": n.title(), "kind": "line", "x": boot["tenor"], "y": boot[n]} for n in ("par", "zero", "forward")], "Bootstrapped zero and six-month forward rates", "years", "%"),
          chart([line("2s10s", (hist["10 Yr"] - hist["2 Yr"]) * 100), line("3m10y", (hist["10 Yr"] - hist["3 Mo"]) * 100)], "Slopes, basis points", 180))
    try:
        real = pd.concat([await p.curve(year - 1, True), await p.curve(year, True)]).iloc[-1]
        rx, ry = x(real)
        be = [n - r for n, r in zip(np.interp(rx, tx, ty), ry, strict=True)]
        v.add(plot([{"name": "Real yield", "kind": "line", "x": rx, "y": ry}, {"name": "Breakeven inflation", "kind": "line", "x": rx, "y": be}], "TIPS real yields and breakevens", "years", "%", 180))
    except (ApertureError, IndexError) as exc:
        v.warn(f"Real curve: {exc}")
    return v.warn("Recession probability is the New York Fed probit specification (Estrella and Trubin 2006). It has given false signals; the 2022-24 inversion is a recent example.")


@function("YAS", "Bond Calculator", "Rates & FX", "Yield, price, duration, convexity and cash flows for any fixed-coupon bond", [
    Param("coupon", "float", 4, "Coupon %", lo=0, hi=50), Param("maturity", "date", None, "Maturity"), Param("price", "float", None, "Clean price", lo=0.01, hi=1000), Param("yield_", "float", None, "Yield %", lo=-20, hi=500), Param("settle", "date", None, "Settlement"), Param("freq", "int", 2, "Coupons a year", lo=1, hi=4), Param("basis", "choice", "ACT/ACT", "Day count", ("ACT/ACT", "30/360"))], aliases=("BOND", "YA"))
async def yas(ctx, coupon, maturity, price, yield_, settle, freq, basis) -> View:
    settle = settle or utcnow().date() + relativedelta(days=1)
    maturity = maturity or date(settle.year + 10, settle.month, min(settle.day, 28))
    if price is None and yield_ is None:
        price = 100.0
    b = fi.bond(settle, maturity, coupon, freq, price=price, yld=None if price is not None else yield_, basis=basis)
    ys = np.linspace(b["ytm"] - 3, b["ytm"] + 3, 61)
    px = [fi.bond(settle, maturity, coupon, freq, yld=y, basis=basis)["price"] for y in ys]
    approx = [b["price"] + b["dirty"] * (-b["modified"] * (y - b["ytm"]) / 100 + b["convexity"] / 2 * ((y - b["ytm"]) / 100) ** 2) for y in ys]
    v = View(f"Bond Calculator: {coupon:g}% due {maturity:%d %b %Y}")
    v.add(kv([("Clean price", b["price"], "num4"), ("Accrued", b["accrued"], "num4"), ("Dirty price", b["dirty"], "num4"), ("Yield to maturity", b["ytm"] / 100, "pct4"), ("Current yield", b["current_yield"] / 100, "pct"), ("Macaulay duration", b["macaulay"], "num2"), ("Modified duration", b["modified"], "num2"), ("Convexity", b["convexity"], "num2"), ("DV01 per 100", b["dv01"], "num4"), ("Settlement", settle, "date")], "Analysis", 4),
          plot([{"name": "Exact", "kind": "line", "x": ys, "y": px}, {"name": "Duration + convexity", "kind": "line", "x": ys, "y": approx}], "Price by yield", "yield %", mark=b["ytm"]),
          table([col("move", "Shift bp", "chg0"), col("price", "Price", "num"), col("pnl", "Change", "chgpct")], [{"move": s, "price": (n := fi.bond(settle, maturity, coupon, freq, yld=b["ytm"] + s / 100, basis=basis)["price"]), "pnl": (n - b["price"]) / b["dirty"]} for s in (-200, -100, -50, -25, 25, 50, 100, 200)], "Parallel shifts"),
          table([col("d", "Date", "date"), col("f", "Cash flow", "num"), col("pv", "Present value", "num")], [{"d": d, "f": f, "pv": x} for d, f, x in zip(b["dates"], b["flows"], b["pv"], strict=True)][:80], "Cash flows"))
    return v.warn("Street convention. Coupon dates are not moved for holidays, and odd first or last coupons are not modelled.")


@function("AUCT", "Treasury Auctions & Debt", "Rates & FX", "Recent results, demand and total debt outstanding", aliases=("AUCTION",))
async def auct(ctx) -> View:
    p = ctx.providers["treasury"]
    df, debt = await p.auctions(), await p.debt()
    num = ["offering_amt", "high_yield", "high_investment_rate", "bid_to_cover_ratio"]
    df[num] = df[num].apply(pd.to_numeric, errors="coerce")
    done = df[df["bid_to_cover_ratio"].notna()].copy()
    done["rate"] = done["high_yield"].fillna(done["high_investment_rate"])
    d = pd.Series(pd.to_numeric(debt["tot_pub_debt_out_amt"], errors="coerce").values, index=pd.to_datetime(debt["record_date"])).sort_index()
    pending = df[df["bid_to_cover_ratio"].isna()]
    v = View("Treasury Auctions & Debt").source(p.provenance("Auction results", p.datasets[1].source_url, done["auction_date"].iloc[0] if len(done) else None), p.provenance("Debt to the penny", p.datasets[2].source_url, d.index[-1]))
    v.add(kv([("Total public debt", d.iloc[-1], "big"), ("Change over a year", d.iloc[-1] - d[d.index <= d.index[-1] - pd.Timedelta(days=365)].iloc[-1] if (d.index[-1] - d.index[0]).days > 365 else None, "big"), ("As of", d.index[-1], "date")], "", 3))
    if len(pending):
        v.add(table([col("auction_date", "Auction", "date"), col("security_term", "Term"), col("security_type", "Type"), col("offering_amt", "Offering", "big")], pending, "Announced"))
    return v.add(table([col("auction_date", "Auction", "date"), col("security_term", "Term"), col("security_type", "Type"), col("cusip", "CUSIP"), col("offering_amt", "Offering", "big"), col("rate", "High rate %", "num"), col("bid_to_cover_ratio", "Bid / cover", "num"), col("maturity_date", "Maturity", "date")], done, "Results"), chart([{**line("Debt outstanding", d), "kind": "area"}], "Total public debt, USD", 160))


@function("MMKT", "Money Markets", "Rates & FX", "Secured and unsecured overnight rates with volumes", aliases=("SOFRRATE", "REPO"))
async def mmkt(ctx) -> View:
    p = ctx.providers["nyfed"]
    rows = [r for r in await p.latest() if r.get("percentRate") is not None]  # the feed also lists compounded averages, which have no rate
    v = View("Money Markets").source(p.provenance("Reference rates", p.info.url, rows[0]["effectiveDate"] if rows else None))
    v.add(table([col("type", "Rate"), col("percentRate", "%", "num"), col("volumeInBillions", "Volume USD bn", "num0"), col("percentPercentile1", "1st pct", "num"), col("percentPercentile99", "99th pct", "num"), col("targetRateFrom", "Target low", "num"), col("targetRateTo", "Target high", "num"), col("effectiveDate", "Date", "date")], rows))
    f = await ctx.market.frame(["SOFR", "EFFR"], 3)
    return v.add(chart([line(s, f.prices[s]) for s in f.prices], "Overnight rates, %"), chart([{**line("SOFR minus EFFR", (f.prices["SOFR"] - f.prices["EFFR"]) * 100), "kind": "histogram"}], "Repo pressure, basis points", 140)).source(*f.provenance)


@function("FXC", "Currency Matrix", "Rates & FX", "Cross rates and changes", aliases=("WCR", "FXMATRIX"))
async def fxc(ctx) -> View:
    wide = await ctx.providers["opendata"].fx_per_usd()
    ccy = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "CAD", "CNY", "INR", "MXN"]
    w = wide[ccy].dropna()
    now, prev, month = w.iloc[-1], w.iloc[-2], w.iloc[-22]
    z = np.array([[now[b] / now[a] for b in ccy] for a in ccy])
    d = lambda ref: np.array([[(now[b] / now[a]) / (ref[b] / ref[a]) - 1 if a != b else np.nan for b in ccy] for a in ccy]) * 100  # noqa: E731
    p = ctx.providers["opendata"]
    v = View("Currency Matrix").source(p.provenance("H.10", "https://github.com/datasets/exchange-rates", w.index[-1], note="Fed noon buying rates"))
    v.add(table([col("ccy", "1 unit of"), *(col(c, c, "sig") for c in ccy)], [{"ccy": a, **dict(zip(ccy, z[i], strict=True))} for i, a in enumerate(ccy)], f"Cross rates, {w.index[-1]:%d %b %Y}"), heatmap(ccy, ccy, d(prev), "One-day change of row currency against column, %", -1, 1, "num2"), heatmap(ccy, ccy, d(month), "One-month change, %", -5, 5, "num2"))
    hist, errs = await gather(ctx, FX_MAJORS)
    from .markets import COLUMNS, snapshot
    return v.add(table(COLUMNS, [snapshot(h) for h in hist], "Pairs", compact=True)).warn(*errs)


@function("CARRY", "Carry Calculator", "Rates & FX", "Forward points and carry from two interest rates", [Param("spot", "float", 1.1, "Spot", lo=1e-9), Param("base_rate", "float", 2, "Base currency rate %"), Param("quote_rate", "float", 4, "Quote currency rate %"), Param("days", "int", 90, "Days", lo=1, hi=3650), Param("vol", "float", 8, "Volatility %", lo=0.1, hi=200)], aliases=("FRD",))
async def carry(ctx, spot, base_rate, quote_rate, days, vol) -> View:
    t = days / 360
    fwd = spot * (1 + quote_rate / 100 * t) / (1 + base_rate / 100 * t)
    diff = (base_rate - quote_rate) / 100
    return View("Carry Calculator").add(kv([("Forward", fwd, "num4"), ("Points", fwd - spot, "num4"), ("Annual carry, long base", diff, "chgpct"), ("Carry to risk", diff / (vol / 100), "num2"), ("Break-even move", fwd / spot - 1, "chgpct"), ("±1σ move over period", vol / 100 * np.sqrt(days / 365), "pct")], "Covered interest parity, ACT/360", 3), text("Carry is earned only if spot moves less than the forward implies. Cross-currency basis is ignored."))


@function("COT", "Futures Positioning", "Rates & FX", "CFTC Commitments of Traders, net position and percentile", [Param("market", "str", "", "Market")], aliases=("CFTC",))
async def cot(ctx, market) -> View:
    from ..providers.official import COT_CODES

    p = ctx.providers["cftc"]
    if market:
        code = market.upper()
        if code not in COT_CODES:
            raise ApertureError(f"Market must be one of {', '.join(COT_CODES)}")
        df, prov = await p.positions(code)
        return View(f"Positioning: {COT_CODES[code][1]}").source(prov).add(chart([line("Non-commercial net", df["noncommercial"]), line("Commercial net", df["commercial"])], "Net contracts"), chart([{**line("Open interest", df["open_interest"]), "kind": "area"}], "Open interest", 140), chart([line("Net / open interest, %", 100 * df["noncommercial"] / df["open_interest"])], "Speculative net share", 140))
    v, rows = View("Futures Positioning"), []
    for code, (_, name) in COT_CODES.items():
        try:
            df, prov = await p.positions(code, 160)
        except (ApertureError, KeyError) as exc:
            v.warn(str(exc))
            if p.http.health.state == "DOWN":
                break
            continue
        share = df["noncommercial"] / df["open_interest"]
        rows.append({"code": code, "name": name, "net": df["noncommercial"].iloc[-1], "chg": df["noncommercial"].diff().iloc[-1], "share": share.iloc[-1], "pct": (share <= share.iloc[-1]).mean(), "oi": df["open_interest"].iloc[-1], "date": df.index[-1], "spark": df["noncommercial"].iloc[-52:].tolist()})
        v.source(prov)
    if not rows:
        raise ApertureError("; ".join(v.warnings))
    return v.add(table([col("code", "Market", link="COT {code}"), col("name", "Contract"), col("net", "Spec net", "int"), col("chg", "1W", "chg0"), col("share", "Net / OI", "chgpct"), col("pct", "3Y percentile", "pct0"), col("pct", "", "bar"), col("oi", "Open interest", "int"), col("spark", "1Y", "spark"), col("date", "Positions as of", "date")], rows))
