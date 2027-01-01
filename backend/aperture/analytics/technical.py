"""Technical indicators. Every value at time t uses only data up to t."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd


def sma(x: pd.Series, n: int) -> pd.Series:
    return x.rolling(n).mean()


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(x: pd.Series, n: int) -> pd.Series:
    """Wilder smoothing, seeded with a simple average of the first n values as in the 1978 definition."""
    values = x.to_numpy(float)
    out = np.full(len(values), np.nan)
    valid = np.flatnonzero(~np.isnan(values))
    if len(valid) < n:
        return pd.Series(out, x.index)
    start = valid[0] + n - 1
    out[start] = values[valid[0]:start + 1].mean()
    for i in range(start + 1, len(values)):
        out[i] = out[i - 1] + (values[i] - out[i - 1]) / n
    return pd.Series(out, x.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, down = wilder(d.clip(lower=0), n), wilder(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / down.replace(0, np.nan))
    return out.where(down != 0, np.where(up > 0, 100.0, 50.0)).where(up.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid, sd = sma(close, n), close.rolling(n).std(ddof=0)
    return pd.DataFrame({"upper": mid + k * sd, "mid": mid, "lower": mid - k * sd})


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift()
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up, down = df["high"].diff(), -df["low"].diff()
    plus = up.where((up > down) & (up > 0), 0.0).where(up.notna())
    minus = down.where((down > up) & (down > 0), 0.0).where(down.notna())
    tr = true_range(df).where(up.notna())
    base = wilder(tr, n)
    pdi, mdi = 100 * wilder(plus, n) / base, 100 * wilder(minus, n) / base
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return pd.DataFrame({"adx": wilder(dx, n), "+di": pdi, "-di": mdi})


def stochastic(df: pd.DataFrame, n: int = 14, d: int = 3) -> pd.DataFrame:
    lo, hi = df["low"].rolling(n).min(), df["high"].rolling(n).max()
    k = 100 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)
    return pd.DataFrame({"%K": k, "%D": k.rolling(d).mean()})


def rolling_vwap(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Volume-weighted average of daily typical prices over n bars (not an intraday session VWAP)."""
    typical = (df["high"] + df["low"] + df["close"]) / 3
    return (typical * df["volume"]).rolling(n).sum() / df["volume"].rolling(n).sum()


def obv(df: pd.DataFrame) -> pd.Series:
    return (np.sign(df["close"].diff()).fillna(0) * df["volume"]).cumsum()


def momentum(close: pd.Series, n: int = 20) -> pd.Series:
    return close / close.shift(n) - 1


def volume_profile(df: pd.DataFrame, bins: int = 24) -> pd.DataFrame:
    """Volume by price, spreading each bar's volume evenly over its high-low range."""
    lo, hi = df["low"].min(), df["high"].max()
    edges = np.linspace(lo, hi, bins + 1)
    total = np.zeros(bins)
    for low, high, vol in df[["low", "high", "volume"]].dropna().to_numpy():
        overlap = np.clip(np.minimum(edges[1:], high) - np.maximum(edges[:-1], low), 0, None)
        if overlap.sum() > 0:
            total += vol * overlap / overlap.sum()
        else:
            total[min(np.searchsorted(edges, low, "right") - 1, bins - 1)] += vol
    return pd.DataFrame({"price": (edges[1:] + edges[:-1]) / 2, "volume": total})


def pivots(df: pd.DataFrame, span: int = 10, merge: float = 0.015) -> list[dict]:
    """Support and resistance: swing highs and lows confirmed ``span`` bars later, merged when within ``merge``."""
    h, lo = (df["high"], df["low"]) if df["high"].notna().any() else (df["close"], df["close"])
    window = 2 * span + 1
    points = [*h[h == h.rolling(window, center=True).max()], *lo[lo == lo.rolling(window, center=True).min()]]
    levels: list[list[float]] = []
    for p in sorted(points):
        if levels and p / np.mean(levels[-1]) - 1 < merge:
            levels[-1].append(p)
        else:
            levels.append([p])
    last = df["close"].iloc[-1]
    out = [{"level": float(np.mean(g)), "touches": len(g), "side": "resistance" if np.mean(g) > last else "support",
            "distance": float(np.mean(g) / last - 1)} for g in levels]
    return sorted(out, key=lambda r: abs(r["distance"]))


@dataclass(frozen=True)
class Indicator:
    """A chartable study. ``fn`` maps an OHLCV frame and a period to one or more named lines."""

    code: str
    name: str
    fn: Callable[[pd.DataFrame, int], pd.DataFrame | pd.Series]
    default: int
    overlay: bool = True  # drawn on the price scale, otherwise in its own pane
    needs: tuple[str, ...] = ("close",)


INDICATORS: dict[str, Indicator] = {}


def register_indicator(ind: Indicator) -> Indicator:
    if ind.code in INDICATORS:
        raise ValueError(f"indicator {ind.code} already registered")
    INDICATORS[ind.code] = ind
    return ind


OHLC = ("open", "high", "low", "close")
for _i in (
    Indicator("SMA", "Simple moving average", lambda d, n: sma(d["close"], n), 50),
    Indicator("EMA", "Exponential moving average", lambda d, n: ema(d["close"], n), 20),
    Indicator("BB", "Bollinger Bands (2σ)", lambda d, n: bollinger(d["close"], n), 20),
    Indicator("VWAP", "Rolling VWAP", rolling_vwap, 20, needs=(*OHLC, "volume")),
    Indicator("RSI", "Relative strength index", lambda d, n: rsi(d["close"], n), 14, False),
    Indicator("MACD", "MACD (12, 26, 9)", lambda d, n: macd(d["close"]), 12, False),
    Indicator("ATR", "Average true range", atr, 14, False, OHLC),
    Indicator("ADX", "Average directional index", adx, 14, False, OHLC),
    Indicator("STOCH", "Stochastic oscillator", stochastic, 14, False, OHLC),
    Indicator("OBV", "On-balance volume", lambda d, n: obv(d), 1, False, ("close", "volume")),
    Indicator("MOM", "Momentum", lambda d, n: momentum(d["close"], n) * 100, 20, False),
    Indicator("VOL", "Realised volatility, annualised %", lambda d, n: np.log(d["close"].where(d["close"] > 0)).diff().rolling(n).std() * np.sqrt(252) * 100, 20, False),
    Indicator("DD", "Drawdown %", lambda d, n: (d["close"] / d["close"].cummax() - 1) * 100, 1, False),
):
    register_indicator(_i)
