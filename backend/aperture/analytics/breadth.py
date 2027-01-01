"""Participation measures over a fixed universe of closing prices (columns are securities)."""

from __future__ import annotations

import pandas as pd


def breadth(prices: pd.DataFrame, volume: pd.DataFrame | None = None, year: int = 365) -> pd.DataFrame:
    """Daily breadth table. Percentages use only securities with enough history on that day."""
    chg = prices.diff()
    adv, dec = (chg > 0).sum(axis=1), (chg < 0).sum(axis=1)
    out = pd.DataFrame({"adv": adv, "dec": dec, "ad_line": (adv - dec).cumsum(), "ad_ratio": adv / dec.replace(0, float("nan"))})
    for n in (20, 50, 100, 200):
        ma = prices.rolling(n).mean()
        valid = ma.notna() & prices.notna()
        out[f"above{n}"] = 100 * ((prices > ma) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, float("nan"))
    high, low = prices.rolling(year, min_periods=year).max(), prices.rolling(year, min_periods=year).min()
    out["new_highs"], out["new_lows"] = ((prices >= high) & high.notna()).sum(axis=1), ((prices <= low) & low.notna()).sum(axis=1)
    if volume is not None:
        up = volume.where(chg > 0).sum(axis=1)
        traded = up + volume.where(chg < 0).sum(axis=1)
        out["up_volume"] = 100 * up / traded.replace(0, float("nan"))
    out["count"] = prices.notna().sum(axis=1)
    return out
