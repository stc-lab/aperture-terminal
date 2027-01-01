"""Market sentiment indices built from documented components.

Method, identical for every market; only the components differ:
1. Each component is a raw daily series with a sign (+1: high means greed, -1: high means fear).
2. Raw values become a 0-100 score by percentile rank within the trailing three years (minimum one year).
   Ranks need no distributional assumption and use past data only.
3. The index is the weighted mean of the scores available that day. Missing components reduce *completeness*;
   they are never replaced by a guess.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..core.errors import InsufficientData

WINDOW, MINIMUM = 756, 252
BANDS = ((20, "EXTREME FEAR"), (40, "FEAR"), (60, "NEUTRAL"), (80, "GREED"), (101, "EXTREME GREED"))
Series = dict[str, pd.Series]


@dataclass(frozen=True)
class Component:
    name: str
    needs: tuple[str, ...]
    fn: Callable[[Series], pd.Series]
    sign: int
    weight: float
    formula: str


@dataclass(frozen=True)
class Recipe:
    id: str
    name: str
    components: tuple[Component, ...]
    target: str = ""  # used only to show what historically followed; never an input to the score
    note: str = ""


def label(score: float) -> str:
    return next(name for limit, name in BANDS if score < limit)


def percentile_score(raw: pd.Series, sign: int, window: int = WINDOW, minimum: int = MINIMUM) -> pd.Series:
    s = raw.replace([np.inf, -np.inf], np.nan).dropna()
    rank = s.rolling(window, min_periods=min(minimum, window)).rank(pct=True) * 100
    return rank if sign > 0 else 100 - rank


_ret = lambda x: np.log(x.where(x > 0)).diff()  # noqa: E731
_vol = lambda x, n: _ret(x).rolling(n).std() * np.sqrt(252)  # noqa: E731


def _mom(key: str, n: int) -> Callable[[Series], pd.Series]:
    return lambda d: d[key] / d[key].rolling(n).mean() - 1


def _volratio(key: str) -> Callable[[Series], pd.Series]:
    return lambda d: _vol(d[key], 20) / _vol(d[key], 90)


def _avg_mom(*keys: str, n: int = 60) -> Callable[[Series], pd.Series]:
    return lambda d: pd.concat([(d[k] / d[k].rolling(n).mean() - 1) / _vol(d[k], n) for k in keys], axis=1).mean(axis=1, skipna=False)


def _equity(index: str) -> tuple[Component, ...]:
    return (Component("Momentum", (index,), _mom(index, 125), 1, 0.35, f"{index} / 125-day average - 1"),
            Component("Volatility", (index,), _volratio(index), -1, 0.30, "20-day / 90-day realised volatility"),
            Component("Strength", (index,), lambda d: d[index] / d[index].rolling(252).max(), 1, 0.20, "Price / 52-week high"),
            Component("Safe haven", (index, "US10Y"), lambda d: d[index].pct_change(20) + d["US10Y"].reindex(d[index].index).ffill(limit=5).diff(20) * 0.085, 1, 0.15,
                      "20-day index return minus approximate 10Y Treasury return (duration 8.5)"))


RECIPES: dict[str, Recipe] = {r.id: r for r in (
    Recipe("CRYPTO", "Cryptocurrency", (
        Component("Momentum", ("BTC",), _mom("BTC", 90), 1, 0.25, "BTC / 90-day average - 1"),
        Component("Volatility", ("BTC",), _volratio("BTC"), -1, 0.15, "BTC 20-day / 90-day realised volatility"),
        Component("Breadth", ("@above50",), lambda d: d["@above50"], 1, 0.20, "% of the tracked crypto universe above its 50-day average"),
        Component("Funding", ("BTC.FUND",), lambda d: d["BTC.FUND"].rolling(7).mean(), 1, 0.15, "7-day mean of BTC perpetual funding"),
        Component("Risk rotation", ("ETH", "BTC"), lambda d: (d["ETH"] / d["BTC"]).pct_change(30), 1, 0.10, "30-day change in ETH/BTC"),
        Component("Volume flow", ("@up_volume",), lambda d: d["@up_volume"].rolling(10).mean(), 1, 0.15, "10-day mean share of volume in rising coins")), "BTC"),
    Recipe("US", "US equities", (
        Component("Implied volatility", ("VIX",), lambda d: d["VIX"], -1, 0.30, "VIX level"),
        Component("Volatility trend", ("VIX",), _mom("VIX", 50), -1, 0.20, "VIX / 50-day average - 1"),
        Component("Volatility of volatility", ("VIX",), lambda d: _vol(d["VIX"], 20), -1, 0.10, "20-day realised volatility of VIX"),
        Component("Credit stress", ("FSICREDIT",), lambda d: d["FSICREDIT"], -1, 0.20, "Credit contribution to the OFR Financial Stress Index"),
        Component("Positioning", ("@cot:ES",), lambda d: d["@cot:ES"], 1, 0.20, "Net non-commercial E-mini S&P 500 position / open interest, dated at publication")),
        note="A free, redistributable daily S&P 500 series does not exist, so this index reads volatility, credit and positioning rather than price momentum or put/call ratios."),
    Recipe("UK", "UK equities", _equity("UKX"), "UKX", "Needs a FTSE 100 history. No free licensed source was found; import your own CSV as UKX."),
    Recipe("EU", "European equities", _equity("SX5E"), "SX5E", "Needs a Euro Stoxx 50 history; import your own CSV as SX5E."),
    Recipe("ASIA", "Asian equities", _equity("NKY"), "NKY", "Needs a Nikkei 225 history; import your own CSV as NKY."),
    Recipe("BONDS", "US government bonds", (
        Component("Demand", ("US10Y",), lambda d: d["US10Y"].diff(60), -1, 0.35, "60-day change in the 10-year yield"),
        Component("Rate volatility", ("US10Y",), lambda d: d["US10Y"].diff().rolling(20).std(), -1, 0.30, "20-day standard deviation of daily 10-year yield changes"),
        Component("Long-end premium", ("US30Y", "US5Y"), lambda d: d["US30Y"] - d["US5Y"], -1, 0.15, "30-year minus 5-year yield"),
        Component("Positioning", ("@cot:ZN",), lambda d: d["@cot:ZN"], 1, 0.20, "Net non-commercial 10-year note futures / open interest")),
        note="High means strong demand for duration, which often coincides with fear elsewhere."),
    Recipe("CREDIT", "Corporate credit", (
        Component("Credit stress", ("FSICREDIT",), lambda d: d["FSICREDIT"], -1, 0.45, "Credit contribution to the OFR Financial Stress Index"),
        Component("Stress trend", ("FSICREDIT",), lambda d: d["FSICREDIT"].diff(20), -1, 0.30, "20-day change in the credit contribution"),
        Component("Funding stress", ("FSIFUNDING",), lambda d: d["FSIFUNDING"], -1, 0.25, "Funding contribution to the OFR Financial Stress Index")),
        note="Option-adjusted spreads (ICE BofA) are copyrighted; view them with your own key as FRED:BAMLH0A0HYM2."),
    Recipe("CMDTY", "Commodities", (
        Component("Energy momentum", ("WTI", "BRENT", "NATGAS"), _avg_mom("WTI", "BRENT", "NATGAS"), 1, 0.45, "Mean of price / 60-day average - 1, each scaled by its volatility"),
        Component("Volatility", ("WTI",), _volratio("WTI"), -1, 0.25, "WTI 20-day / 90-day realised volatility"),
        Component("Positioning", ("@cot:WTI",), lambda d: d["@cot:WTI"], 1, 0.15, "Net non-commercial WTI futures / open interest"),
        Component("Commodity currencies", ("AUDUSD", "USDCAD"), lambda d: (d["AUDUSD"] / d["USDCAD"]).pct_change(60), 1, 0.15, "60-day change of AUDUSD / USDCAD")), "WTI",
        "Energy-weighted: free daily metals and grain prices were not found."),
    Recipe("FX", "Foreign exchange risk appetite", (
        Component("Carry appetite", ("AUDUSD", "USDJPY"), lambda d: (d["AUDUSD"] * d["USDJPY"]).pct_change(60), 1, 0.30, "60-day change in AUD/JPY"),
        Component("Haven demand", ("USDCHF", "EURUSD"), lambda d: (d["USDCHF"] * d["EURUSD"]).pct_change(60), 1, 0.20, "60-day change in EUR/CHF"),
        Component("Emerging FX", ("USDMXN", "USDBRL", "USDZAR"), lambda d: -pd.concat([np.log(d[k]).diff(60) for k in ("USDMXN", "USDBRL", "USDZAR")], axis=1).mean(axis=1, skipna=False), 1, 0.25, "Mean 60-day return of MXN, BRL and ZAR against USD"),
        Component("FX volatility", ("EURUSD", "GBPUSD", "USDJPY"), lambda d: pd.concat([_vol(d[k], 20) for k in ("EURUSD", "GBPUSD", "USDJPY")], axis=1).mean(axis=1, skipna=False), -1, 0.25, "Mean 20-day realised volatility of EUR, GBP and JPY"))),
    Recipe("MACRO", "Global macro conditions", (
        Component("Financial stress", ("OFRFSI",), lambda d: d["OFRFSI"], -1, 0.35, "OFR Financial Stress Index level"),
        Component("Equity volatility", ("VIX",), lambda d: d["VIX"], -1, 0.25, "VIX level"),
        Component("Yield curve", ("US10Y", "US3M"), lambda d: d["US10Y"] - d["US3M"], 1, 0.20, "10-year minus 3-month Treasury yield"),
        Component("Energy shock", ("BRENT",), lambda d: d["BRENT"].pct_change(120).abs(), -1, 0.20, "Absolute 120-day change in Brent"))),
)}


def compute(recipe: Recipe, data: Series) -> dict:
    scores, raws, missing = {}, {}, {}
    for c in recipe.components:
        gone = [n for n in c.needs if n not in data or data[n].dropna().empty]
        if gone:
            missing[c.name] = "no data for " + ", ".join(gone)
            continue
        raw = c.fn({n: data[n].dropna() for n in c.needs}).dropna()
        s = percentile_score(raw, c.sign).dropna()
        if s.empty:
            missing[c.name] = "less than one year of history"
        else:
            raws[c.name], scores[c.name] = raw, s
    if not scores:
        raise InsufficientData(f"{recipe.name} sentiment cannot be computed: " + "; ".join(f"{k} ({v})" for k, v in missing.items()) + f". {recipe.note}")
    table = pd.concat(scores, axis=1).sort_index()
    # A component may lag, but only for as long as its publication schedule plausibly explains.
    table = table.ffill(limit=10)
    weights = pd.Series({c.name: c.weight for c in recipe.components if c.name in table})
    present = table.notna().mul(weights, axis=1)
    completeness = present.sum(axis=1) / sum(c.weight for c in recipe.components)
    index = table.mul(weights, axis=1).sum(axis=1) / present.sum(axis=1).replace(0, np.nan)
    index = index[completeness >= 0.4].dropna()
    if index.empty:
        raise InsufficientData(f"{recipe.name}: under 40% of component weight is available. " + "; ".join(f"{k}: {v}" for k, v in missing.items()))
    last = table.loc[index.index[-1]].dropna()
    w = weights[last.index] / weights[last.index].sum()
    spread = float(np.sqrt((w * (last - (w * last).sum()) ** 2).sum()))
    corr = table.dropna().corr()
    k = len(corr)
    rho = float((corr.to_numpy().sum() - k) / (k * (k - 1))) if k > 1 else 0.0
    return {"index": index, "scores": table, "raw": raws, "weights": weights, "missing": missing, "completeness": float(completeness.loc[index.index[-1]]),
            # Agreement is 1 when every component says the same, 0 when they sit at opposite extremes.
            "agreement": max(0.0, 1 - spread / 50), "corr": corr, "effective": k / (1 + (k - 1) * max(rho, 0))}


def what_followed(index: pd.Series, target: pd.Series, horizon: int = 20) -> list[dict]:
    """Forward returns of the target by score band. In-sample description with overlapping windows, not a signal test."""
    target = target.dropna()
    fwd = (target.shift(-horizon) / target - 1).reindex(index.index)
    rows = []
    lo = 0
    for hi, name in BANDS:
        r = fwd[(index >= lo) & (index < hi)].dropna()
        rows.append({"band": name, "days": len(r), "mean": float(r.mean()) if len(r) else np.nan, "median": float(r.median()) if len(r) else np.nan,
                     "hit": float((r > 0).mean()) if len(r) else np.nan, "independent": len(r) // horizon})
        lo = hi
    return rows
