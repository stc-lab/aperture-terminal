"""Option pricing: Black-Scholes-Merton, Black-76, American binomial, implied volatility and surfaces."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize
from scipy.stats import norm

from ..core.errors import ApertureError


def bsm(s: float, k: float, t: float, r: float, vol: float, q: float = 0.0, kind: str = "C") -> dict[str, float]:
    """European option with continuous yield. Rates and vol are decimals; theta is per day, vega and rho per 1 point."""
    if min(s, k) <= 0 or t < 0 or vol < 0:
        raise ApertureError("Spot and strike must be positive; time and volatility non-negative")
    sign = 1 if kind == "C" else -1
    df, dq = np.exp(-r * t), np.exp(-q * t)
    if t == 0 or vol == 0:
        value = max(sign * (s * dq - k * df), 0.0)
        return {"price": value, "delta": sign * dq if value > 0 else 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0, "prob_itm": float(value > 0)}
    root = vol * np.sqrt(t)
    d1 = (np.log(s / k) + (r - q + vol**2 / 2) * t) / root
    d2 = d1 - root
    pdf = norm.pdf(d1)
    theta = -s * dq * pdf * vol / (2 * np.sqrt(t)) - sign * r * k * df * norm.cdf(sign * d2) + sign * q * s * dq * norm.cdf(sign * d1)
    out = {"price": sign * (s * dq * norm.cdf(sign * d1) - k * df * norm.cdf(sign * d2)), "delta": sign * dq * norm.cdf(sign * d1),
           "gamma": dq * pdf / (s * root), "theta": theta / 365, "vega": s * dq * pdf * np.sqrt(t) / 100,
           "rho": sign * k * t * df * norm.cdf(sign * d2) / 100, "prob_itm": norm.cdf(sign * d2)}
    return {a: float(b) for a, b in out.items()}


def implied_vol(price: float, s: float, k: float, t: float, r: float, q: float = 0.0, kind: str = "C") -> float:
    sign = 1 if kind == "C" else -1
    low = max(sign * (s * np.exp(-q * t) - k * np.exp(-r * t)), 0.0)
    high = s * np.exp(-q * t) if kind == "C" else k * np.exp(-r * t)
    if not low < price < high:
        raise ApertureError(f"Price is outside the no-arbitrage range {low:.4f} to {high:.4f}")
    return float(optimize.brentq(lambda v: bsm(s, k, t, r, v, q, kind)["price"] - price, 1e-6, 20, xtol=1e-10))


def american(s: float, k: float, t: float, r: float, vol: float, q: float = 0.0, kind: str = "C", steps: int = 500) -> float:
    """Cox-Ross-Rubinstein tree with early exercise."""
    if t <= 0 or vol <= 0:
        return max((s - k) if kind == "C" else (k - s), 0.0)
    dt = t / steps
    u = np.exp(vol * np.sqrt(dt))
    p = (np.exp((r - q) * dt) - 1 / u) / (u - 1 / u)
    if not 0 < p < 1:
        raise ApertureError("Tree is unstable for these inputs; raise volatility or shorten maturity")
    sign, disc = (1 if kind == "C" else -1), np.exp(-r * dt)
    v = np.maximum(sign * (s * u ** (2.0 * np.arange(steps + 1) - steps) - k), 0)
    for i in range(steps - 1, -1, -1):
        v = disc * (p * v[1:] + (1 - p) * v[:-1])
        v = np.maximum(v, sign * (s * u ** (2.0 * np.arange(i + 1) - i) - k))
    return float(v[0])


def chain_summary(chain: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Per-expiry ATM vol, skew, put/call and max pain. ``chain`` needs expiry, strike, type, iv, oi, volume, underlying."""
    rows = []
    for expiry, g in chain.groupby("expiry"):
        t = (expiry - now).total_seconds() / 86400 / 365
        g = g[(g["iv"] > 0) & g["underlying"].notna()]
        if t <= 0 or len(g) < 6:
            continue
        fwd = float(g["underlying"].median())
        calls, puts = g[g["type"] == "C"].set_index("strike").sort_index(), g[g["type"] == "P"].set_index("strike").sort_index()
        smile = pd.concat([puts["iv"][puts.index <= fwd], calls["iv"][calls.index > fwd]]).sort_index()
        if len(smile) < 4:
            continue
        atm = float(np.interp(fwd, smile.index, smile))
        delta = pd.Series({k: bsm(fwd, k, t, 0, v / 100)["delta"] for k, v in smile.items()})
        order = delta.sort_values()
        at = lambda d, o=order, sm=smile: float(np.interp(d, o, sm.loc[o.index])) if o.iloc[0] <= d <= o.iloc[-1] else np.nan  # noqa: E731
        strikes = np.sort(g["strike"].unique())
        pain = [(calls["oi"] * np.clip(s - calls.index, 0, None)).sum() + (puts["oi"] * np.clip(puts.index - s, 0, None)).sum() for s in strikes]
        rows.append({"expiry": expiry, "days": t * 365, "forward": fwd, "atm": atm, "rr25": at(0.25) - at(0.75), "fly25": (at(0.25) + at(0.75)) / 2 - atm,
                     "move": atm / 100 * np.sqrt(t) * 100, "oi": float(g["oi"].sum()), "volume": float(g["volume"].sum()),
                     "pc_oi": float(puts["oi"].sum() / calls["oi"].sum()) if calls["oi"].sum() else np.nan, "max_pain": float(strikes[int(np.argmin(pain))])})
    return pd.DataFrame(rows)


def surface(chain: pd.DataFrame, now: pd.Timestamp, moneyness: np.ndarray) -> tuple[list[str], np.ndarray]:
    """Implied vol on a fixed moneyness grid from out-of-the-money options. No extrapolation: gaps stay NaN."""
    labels, rows = [], []
    for expiry, g in chain.groupby("expiry"):
        g = g[(g["iv"] > 0) & g["underlying"].notna()]
        if (expiry - now).days < 2 or g.empty:
            continue
        fwd = g["underlying"].median()
        otm = g[((g["type"] == "P") & (g["strike"] <= fwd)) | ((g["type"] == "C") & (g["strike"] > fwd))].sort_values("strike")
        if len(otm) >= 6:
            rows.append(np.interp(moneyness, otm["strike"] / fwd, otm["iv"], left=np.nan, right=np.nan))
            labels.append(f"{expiry:%d %b %y}")
    if not rows:
        raise ApertureError("Not enough quoted options to draw a surface")
    return labels, np.array(rows)
