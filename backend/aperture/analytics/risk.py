"""Return-based risk measures and portfolio construction."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize
from scipy import stats as st

from ..core.errors import InsufficientData


def drawdown(r: pd.Series) -> pd.Series:
    wealth = (1 + r).cumprod()
    return wealth / np.maximum(wealth.cummax(), 1.0) - 1


def value_at_risk(r: pd.Series, level: float = 0.95) -> dict[str, float]:
    """One-period VaR and CVaR as positive losses, by three methods so that model risk is visible."""
    r = r.dropna()
    q = r.quantile(1 - level)
    tail = r[r <= q]
    mu, sd, z = r.mean(), r.std(), st.norm.ppf(1 - level)
    s, k = st.skew(r), st.kurtosis(r)
    cf = z + (z**2 - 1) * s / 6 + (z**3 - 3 * z) * k / 24 - (2 * z**3 - 5 * z) * s**2 / 36
    return {"historical": -q, "cvar": -tail.mean(), "gaussian": -(mu + z * sd), "cornish_fisher": -(mu + cf * sd),
            "gaussian_cvar": -(mu - sd * st.norm.pdf(z) / (1 - level))}


def kupiec(r: pd.Series, level: float = 0.95, window: int = 250) -> dict[str, float]:
    """Backtest of rolling historical VaR: does the breach rate match the stated level? (Kupiec 1995)"""
    r = r.dropna()
    if len(r) < window + 100:
        raise InsufficientData("VaR backtest needs at least 350 observations")
    var = r.rolling(window).quantile(1 - level).shift()
    valid = var.notna()
    n, x, p = int(valid.sum()), int((r[valid] < var[valid]).sum()), 1 - level
    ll = lambda q: (n - x) * np.log(max(1 - q, 1e-12)) + x * np.log(max(q, 1e-12))  # noqa: E731
    lr = max(0.0, -2 * (ll(p) - ll(x / n)))
    return {"n": n, "breaches": x, "expected": n * p, "rate": x / n, "p": float(st.chi2.sf(lr, 1))}


def metrics(r: pd.Series, periods: float, rf: float = 0.0, bench: pd.Series | None = None) -> dict[str, float]:
    r = r.dropna()
    if len(r) < 20:
        raise InsufficientData("Risk metrics need at least 20 returns")
    excess = r - rf / periods
    downside = np.sqrt((np.minimum(excess, 0) ** 2).mean())
    dd = drawdown(r)
    total = float((1 + r).prod())
    years = len(r) / periods
    cagr = total ** (1 / years) - 1 if total > 0 else -1.0
    out = {"return_ann": cagr, "vol_ann": r.std() * np.sqrt(periods), "sharpe": excess.mean() / r.std() * np.sqrt(periods) if r.std() else np.nan,
           "sortino": excess.mean() / downside * np.sqrt(periods) if downside else np.nan, "max_dd": dd.min(), "current_dd": dd.iloc[-1],
           "calmar": cagr / -dd.min() if dd.min() < 0 else np.nan, "hit": (r > 0).mean(), "best": r.max(), "worst": r.min(), "total": total - 1}
    # Lo (2002): the standard error of a Sharpe ratio is large at ordinary sample sizes.
    sr = out["sharpe"] / np.sqrt(periods)
    out["sharpe_se"] = float(np.sqrt((1 + sr**2 / 2) / len(r)) * np.sqrt(periods))
    v = value_at_risk(r)
    out |= {"var95": v["historical"], "cvar95": v["cvar"]}
    if bench is not None:
        d = pd.concat([r, bench], axis=1).dropna()
        cov = np.cov(d.iloc[:, 0], d.iloc[:, 1])
        beta = cov[0, 1] / cov[1, 1]
        active = d.iloc[:, 0] - d.iloc[:, 1]
        out |= {"beta": beta, "alpha_ann": (d.iloc[:, 0].mean() - rf / periods - beta * (d.iloc[:, 1].mean() - rf / periods)) * periods,
                "corr": np.corrcoef(d.T)[0, 1], "tracking": active.std() * np.sqrt(periods), "info": active.mean() / active.std() * np.sqrt(periods)}
    return {k: float(v) for k, v in out.items()}


def shrunk_cov(returns: pd.DataFrame) -> pd.DataFrame:
    """Ledoit-Wolf shrinkage; sample covariances are unstable inputs to an optimiser."""
    from sklearn.covariance import LedoitWolf

    return pd.DataFrame(LedoitWolf().fit(returns).covariance_, returns.columns, returns.columns)


def _solve(objective, n: int, cap: float, extra=()) -> np.ndarray:
    res = optimize.minimize(objective, np.full(n, 1 / n), method="SLSQP", bounds=[(0, cap)] * n,
                            constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}, *extra], options={"maxiter": 500, "ftol": 1e-12})
    if not res.success:
        raise InsufficientData(f"Optimiser did not converge: {res.message}")
    w = np.clip(res.x, 0, None)
    return w / w.sum()


def min_variance(cov: np.ndarray, cap: float = 1.0) -> np.ndarray:
    scale = 1 / np.trace(cov) * len(cov)
    return _solve(lambda w: w @ cov @ w * scale, len(cov), max(cap, 1 / len(cov)))


def max_sharpe(mu: np.ndarray, cov: np.ndarray, rf: float = 0.0, cap: float = 1.0) -> np.ndarray:
    return _solve(lambda w: -(w @ mu - rf) / np.sqrt(w @ cov @ w), len(mu), max(cap, 1 / len(mu)))


def risk_parity(cov: np.ndarray) -> np.ndarray:
    """Equal risk contribution, from the convex formulation of Spinu (2013)."""
    n = len(cov)
    c = cov / np.mean(np.diag(cov))
    res = optimize.minimize(lambda x: 0.5 * x @ c @ x - np.log(x).sum() / n, 1 / np.sqrt(np.diag(c)), jac=lambda x: c @ x - 1 / (n * x),
                            method="L-BFGS-B", bounds=[(1e-9, None)] * n, options={"maxiter": 2000, "ftol": 1e-15, "gtol": 1e-10})
    return res.x / res.x.sum()


def risk_contribution(w: np.ndarray, cov: np.ndarray) -> np.ndarray:
    return w * (cov @ w) / (w @ cov @ w)


def frontier(mu: np.ndarray, cov: np.ndarray, points: int = 25, cap: float = 1.0) -> pd.DataFrame:
    wmin = min_variance(cov, cap)
    rows = []
    for target in np.linspace(wmin @ mu, mu.max() if cap >= 1 else np.sort(mu)[::-1][: int(np.ceil(1 / cap))].mean(), points):
        try:
            w = _solve(lambda w: w @ cov @ w / np.trace(cov) * len(cov), len(mu), cap, [{"type": "ineq", "fun": lambda w, t=target: w @ mu - t}])
        except InsufficientData:
            continue
        rows.append({"ret": w @ mu, "vol": np.sqrt(w @ cov @ w)})
    return pd.DataFrame(rows)


def monte_carlo(r: pd.Series, horizon: int = 252, paths: int = 5000, block: int = 10, seed: int = 7) -> dict:
    """Block-bootstrapped wealth paths. Assumes the future resembles the sampled past, which is a strong assumption."""
    x, rng = r.dropna().to_numpy(), np.random.default_rng(seed)
    starts = rng.integers(0, len(x), (paths, int(np.ceil(horizon / block))))
    idx = ((starts[..., None] + np.arange(block)) % len(x)).reshape(paths, -1)[:, :horizon]
    wealth = np.cumprod(1 + x[idx], axis=1)
    peak = np.maximum(np.maximum.accumulate(wealth, axis=1), 1)
    return {"quantiles": np.quantile(wealth, [0.05, 0.25, 0.5, 0.75, 0.95], axis=0), "terminal": wealth[:, -1], "p_loss": float((wealth[:, -1] < 1).mean()),
            "max_dd": (wealth / peak - 1).min(axis=1)}
