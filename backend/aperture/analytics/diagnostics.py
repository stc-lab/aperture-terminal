"""Rule-based market regime classification. Every label carries the numbers that produced it."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .technical import adx


def percentile(series: pd.Series, window: int = 756) -> float:
    s = series.dropna().iloc[-window:]
    return float((s <= s.iloc[-1]).mean() * 100) if len(s) > 60 else float("nan")


def asset_regime(df: pd.DataFrame, periods: float = 252) -> list[dict]:
    c = df["close"].dropna()
    r = np.log(c.where(c > 0)).diff()
    ma50, ma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    last = c.iloc[-1]
    out = []
    if np.isfinite(ma200):
        strength = float(adx(df)["adx"].iloc[-1]) if df["high"].notna().any() else float("nan")
        above, cross = last > ma200, ma50 > ma200
        trending = not strength < 20  # an unknown ADX does not veto a trend
        state = "BULLISH TREND" if above and cross and trending else "BEARISH TREND" if not above and not cross and trending else "RANGE-BOUND"
        out.append({"dimension": "Trend", "state": state, "value": last / ma200 - 1, "fmt": "pct",
                    "evidence": f"price {last / ma200 - 1:+.1%} vs 200d average; 50d average {'above' if cross else 'below'} 200d" + (f"; ADX {strength:.0f}" if np.isfinite(strength) else "")})
    vol = r.rolling(20).std() * np.sqrt(periods)
    p = percentile(vol)
    if np.isfinite(p):
        out.append({"dimension": "Volatility", "state": "HIGH" if p > 80 else "LOW" if p < 20 else "NORMAL", "value": float(vol.iloc[-1]), "fmt": "pct",
                    "evidence": f"20d realised {vol.iloc[-1]:.0%}, {p:.0f}th percentile of 3 years"})
    dd = c / c.cummax() - 1
    out.append({"dimension": "Drawdown", "state": "DEEP" if dd.iloc[-1] < -0.2 else "MODERATE" if dd.iloc[-1] < -0.1 else "SHALLOW", "value": float(dd.iloc[-1]), "fmt": "pct",
                "evidence": f"{dd.iloc[-1]:.1%} from the high of {c.cummax().iloc[-1]:,.2f} on {c.idxmax():%d %b %Y}"})
    if df["volume"].notna().any():
        dollar = df["volume"].where(df["volume"] > 0)
        illiq = (r.abs() / dollar).rolling(20).mean()  # Amihud (2002)
        q = percentile(illiq)
        if np.isfinite(q):
            out.append({"dimension": "Liquidity", "state": "STRAINED" if q > 80 else "AMPLE" if q < 20 else "NORMAL", "value": q, "fmt": "num0",
                        "evidence": f"Amihud price impact in the {q:.0f}th percentile of 3 years"})
    return out


def average_correlation(returns: pd.DataFrame, window: int = 60) -> pd.Series:
    """Mean pairwise correlation from the variance of the equal-weighted standardised portfolio."""
    z = (returns - returns.rolling(window).mean()) / returns.rolling(window).std()
    n = returns.shape[1]
    return ((z.mean(axis=1).rolling(window).var() * n - 1) / (n - 1)).clip(-1, 1).rename("avg_corr")


def divergences(price: pd.Series, *, above50: pd.Series | None = None, funding: pd.Series | None = None, vix: pd.Series | None = None, credit: pd.Series | None = None,
                sentiment: pd.Series | None = None, window: int = 20) -> list[dict]:
    """Research prompts, not signals. Each compares changes over the same window."""
    out = []
    move = float(price.iloc[-1] / price.iloc[-1 - window] - 1)
    if above50 is not None and len(above50.dropna()) > window:
        b = above50.dropna()
        chg = float(b.iloc[-1] - b.iloc[-1 - window])
        out.append({"check": "Price up, breadth falling", "active": move > 0.03 and chg < -10, "evidence": f"price {move:+.1%}, share above 50d average {chg:+.0f} pts over {window} bars"})
    if funding is not None and len(funding.dropna()) > 7:
        f = float(funding.dropna().iloc[-7:].mean())
        out.append({"check": "Price down, funding still positive", "active": move < -0.05 and f > 0.01, "evidence": f"price {move:+.1%}, 7-day funding {f:+.3f}%/day"})
    if vix is not None and credit is not None and len(vix.dropna()) > 252 and len(credit.dropna()) > window:
        vp, cc = percentile(vix), float(credit.dropna().diff(window).iloc[-1])
        out.append({"check": "Credit stress rising, equity volatility low", "active": vp < 35 and cc > 0.1, "evidence": f"VIX in {vp:.0f}th percentile, OFR credit component {cc:+.2f}"})
    r = np.log(price.where(price > 0)).diff()
    v5, v60 = r.iloc[-5:].std(), r.iloc[-60:].std()
    out.append({"check": "Volatility rising, price flat", "active": abs(move) < 0.03 and v5 > 1.5 * v60, "evidence": f"price {move:+.1%}, 5d volatility {v5 / v60:.1f}x the 60d level"})
    if sentiment is not None and len(sentiment) > window:
        s = float(sentiment.iloc[-1] - sentiment.iloc[-1 - window])
        out.append({"check": "Price and sentiment disagree", "active": (move > 0.05 and s < -10) or (move < -0.05 and s > 10), "evidence": f"price {move:+.1%}, sentiment {s:+.0f} pts"})
    return out
