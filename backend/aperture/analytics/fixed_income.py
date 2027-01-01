"""Bond mathematics on a clean/dirty price basis, and yield-curve tools."""

from __future__ import annotations

from datetime import date

import numpy as np
from dateutil.relativedelta import relativedelta
from scipy import optimize

from ..core.errors import ApertureError


def coupon_schedule(settle: date, maturity: date, freq: int) -> tuple[date, list[date]]:
    """Previous coupon date and all remaining coupon dates, counted back from maturity."""
    if maturity <= settle:
        raise ApertureError("Maturity must be after settlement")
    step, dates, k = 12 // freq, [], 0
    while True:
        d = maturity - relativedelta(months=step * k)
        if d <= settle:
            return d, dates[::-1]
        dates.append(d)
        k += 1


def _days360(a: date, b: date) -> int:
    d1, d2 = min(a.day, 30), b.day
    if d2 == 31 and d1 == 30:
        d2 = 30
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + d2 - d1


def bond(settle: date, maturity: date, coupon: float, freq: int = 2, *, price: float | None = None, yld: float | None = None, basis: str = "ACT/ACT") -> dict:
    """Standard street convention. ``coupon`` and ``yld`` are percentages; prices are per 100 face."""
    if freq not in (1, 2, 4):
        raise ApertureError("Coupon frequency must be 1, 2 or 4")
    if (price is None) == (yld is None):
        raise ApertureError("Give either a price or a yield")
    prev, dates = coupon_schedule(settle, maturity, freq)
    if basis == "30/360":
        elapsed = _days360(prev, settle) / (360 / freq)
    elif basis == "ACT/ACT":
        elapsed = (settle - prev).days / (dates[0] - prev).days
    else:
        raise ApertureError("Day count must be ACT/ACT or 30/360")
    c = coupon / freq
    t = np.arange(len(dates)) + 1 - elapsed  # periods to each payment
    flows = np.full(len(dates), c)
    flows[-1] += 100
    accrued = c * elapsed

    def dirty(y: float) -> float:
        return float((flows * (1 + y / 100 / freq) ** -t).sum())

    if yld is None:
        lo, hi = -50.0, 1000.0
        target = price + accrued
        if not dirty(hi) < target < dirty(lo):
            raise ApertureError("No yield in a sensible range matches this price")
        yld = optimize.brentq(lambda y: dirty(y) - target, lo, hi, xtol=1e-12)
    full, base = dirty(yld), 1 + yld / 100 / freq
    pv = flows * base**-t
    macaulay = float((t * pv).sum() / full / freq)
    return {"price": full - accrued, "dirty": full, "accrued": accrued, "ytm": yld, "current_yield": coupon / (full - accrued) * 100,
            "macaulay": macaulay, "modified": macaulay / base, "convexity": float((t * (t + 1) * pv).sum() / full / base**2 / freq**2),
            "dv01": macaulay / base * full / 1e4, "dates": dates, "flows": flows, "pv": pv}


def bootstrap(tenors: np.ndarray, par: np.ndarray, freq: int = 2) -> dict[str, np.ndarray]:
    """Zero and forward rates from par yields on a semi-annual grid (monotone cubic interpolation of par yields)."""
    from scipy.interpolate import PchipInterpolator

    grid = np.arange(1, int(tenors.max() * freq) + 1) / freq
    y = PchipInterpolator(tenors, par)(np.clip(grid, tenors.min(), tenors.max())) / 100
    df = np.empty(len(grid))
    for i, rate in enumerate(y):
        df[i] = (1 - rate / freq * df[:i].sum()) / (1 + rate / freq)
    zero = freq * (df ** (-1 / (grid * freq)) - 1) * 100
    prev = np.r_[1.0, df[:-1]]
    return {"tenor": grid, "par": y * 100, "zero": zero, "forward": freq * (prev / df - 1) * 100, "discount": df}


def curve_metrics(c: dict[float, float]) -> dict[str, float]:
    """Slopes and butterfly in basis points."""
    g = lambda t: c.get(t, np.nan)  # noqa: E731
    return {"2s10s": (g(10) - g(2)) * 100, "3m10y": (g(10) - g(0.25)) * 100, "5s30s": (g(30) - g(5)) * 100,
            "2s5s10s fly": (2 * g(5) - g(2) - g(10)) * 100, "level": float(np.nanmean([g(2), g(5), g(10), g(30)]))}


def recession_probability(slope_bp: float) -> float:
    """Estrella-Mishkin (1996) probit of recession 12 months ahead on the 10Y-3M spread. Coefficients are the published ones."""
    from scipy.stats import norm

    return float(norm.cdf(-0.5333 - 0.6330 * slope_bp / 100))
