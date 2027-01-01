"""Descriptive, inferential and time-series statistics. Heavy libraries are imported on use."""

from __future__ import annotations

import inspect
import warnings

import numpy as np
import pandas as pd
from scipy import stats as st

from ..core.errors import InsufficientData


def as_tuple(test) -> dict:
    """statsmodels 0.15 warns unless told to keep returning tuples; 0.14, used in the browser edition, has no such option."""
    return {"result_object": False} if "result_object" in inspect.signature(test).parameters else {}


def describe(r: pd.Series, periods: float) -> dict[str, float]:
    r = r.dropna()
    jb, jb_p = st.jarque_bera(r)
    se = r.std() / np.sqrt(len(r))
    return {"n": len(r), "mean_ann": r.mean() * periods, "vol_ann": r.std() * np.sqrt(periods), "skew": st.skew(r), "ex_kurt": st.kurtosis(r),
            "min": r.min(), "p5": r.quantile(0.05), "median": r.median(), "p95": r.quantile(0.95), "max": r.max(), "jb": jb, "jb_p": jb_p,
            "t_mean": r.mean() / se if se else np.nan, "p_mean": 2 * st.t.sf(abs(r.mean() / se), len(r) - 1) if se else np.nan}


def correlation_ci(rho: float, n: int, level: float = 0.95) -> tuple[float, float]:
    """Fisher z interval. Assumes independent observations, so it is too narrow for autocorrelated data."""
    if n < 5 or abs(rho) >= 1:
        return (np.nan, np.nan)
    z, half = np.arctanh(rho), st.norm.ppf(0.5 + level / 2) / np.sqrt(n - 3)
    return float(np.tanh(z - half)), float(np.tanh(z + half))


def ols(y: pd.Series, x: pd.DataFrame, hac_lags: int | None = None) -> dict:
    """OLS with an intercept and Newey-West standard errors, which tolerate autocorrelation and heteroskedasticity."""
    import statsmodels.api as sm

    data = pd.concat([y.rename("_y"), x], axis=1).dropna()
    if len(data) < x.shape[1] + 20:
        raise InsufficientData(f"Regression needs more data: {len(data)} rows for {x.shape[1]} regressors")
    lags = hac_lags if hac_lags is not None else int(4 * (len(data) / 100) ** (2 / 9))
    fit = sm.OLS(data["_y"], sm.add_constant(data.drop(columns="_y"))).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return {"params": fit.params, "se": fit.bse, "t": fit.tvalues, "p": fit.pvalues, "r2": float(fit.rsquared), "r2_adj": float(fit.rsquared_adj),
            "n": int(fit.nobs), "resid": fit.resid, "lags": lags}


def rolling_beta(y: pd.Series, x: pd.Series, window: int = 60) -> pd.Series:
    return y.rolling(window).cov(x) / x.rolling(window).var()


def bootstrap_ci(r: np.ndarray, fn, n: int = 1000, block: int = 10, level: float = 0.95, seed: int = 7) -> tuple[float, float]:
    """Circular block bootstrap, which preserves short-range dependence."""
    rng, size = np.random.default_rng(seed), len(r)
    starts = rng.integers(0, size, (n, int(np.ceil(size / block))))
    idx = ((starts[..., None] + np.arange(block)) % size).reshape(n, -1)[:, :size]
    draws = np.array([fn(r[i]) for i in idx])
    lo, hi = np.nanquantile(draws, [(1 - level) / 2, (1 + level) / 2])
    return float(lo), float(hi)


def pca(returns: pd.DataFrame, k: int = 5) -> dict:
    z = (returns - returns.mean()) / returns.std()
    vals, vecs = np.linalg.eigh(np.corrcoef(z.to_numpy().T))
    order = np.argsort(vals)[::-1]
    vals, vecs = vals[order], vecs[:, order]
    vecs *= np.where(vecs.sum(0) < 0, -1, 1)  # fix the arbitrary sign
    k = min(k, len(vals))
    names = [f"PC{i + 1}" for i in range(k)]
    return {"explained": vals[:k] / vals.sum(), "loadings": pd.DataFrame(vecs[:, :k], returns.columns, names),
            "scores": pd.DataFrame(z.to_numpy() @ vecs[:, :k], returns.index, names)}


def change_points(x: np.ndarray, max_points: int = 6, min_size: int = 30, penalty: float | None = None) -> list[int]:
    """Binary segmentation for shifts in mean and variance (Gaussian likelihood, BIC penalty)."""
    x = np.asarray(x, float)
    n = len(x)
    c1, c2 = np.r_[0, x.cumsum()], np.r_[0, (x**2).cumsum()]
    floor = x.var() * 1e-6 + 1e-300

    def cost(a, b):
        m = b - a
        var = (c2[b] - c2[a]) / m - ((c1[b] - c1[a]) / m) ** 2
        return m * np.log(np.maximum(var, floor))

    # Raw daily returns are fat-tailed, so the penalty is stricter than the textbook 3 log n.
    penalty = 6 * np.log(n) if penalty is None else penalty
    found: list[int] = []
    while len(found) < max_points:
        bounds, best = [0, *sorted(found), n], (penalty, None)
        for a, b in zip(bounds, bounds[1:], strict=False):
            if b - a < 2 * min_size:
                continue
            t = np.arange(a + min_size, b - min_size + 1)
            gain = cost(a, b) - cost(a, t) - cost(t, b)
            j = int(np.argmax(gain))
            if gain[j] > best[0]:
                best = (float(gain[j]), int(t[j]))
        if best[1] is None:
            break
        found.append(best[1])
    return sorted(found)


def lead_lag(x: pd.Series, y: pd.Series, max_lag: int = 10) -> pd.Series:
    """corr(x[t], y[t+k]). A peak at k > 0 means x moved first in this sample."""
    return pd.Series({k: x.corr(y.shift(-k)) for k in range(-max_lag, max_lag + 1)})


def stationarity(x: pd.Series) -> dict:
    from statsmodels.tsa.stattools import adfuller, kpss

    x = x.dropna()
    adf = adfuller(x, autolag="AIC", **as_tuple(adfuller))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # KPSS warns whenever p is outside its table
        kp = kpss(x, regression="c", nlags="auto")
    a, k = adf[1] < 0.05, kp[1] < 0.05
    verdict = "stationary" if a and not k else "unit root" if k and not a else "inconclusive: the two tests disagree"
    return {"adf": adf[0], "adf_p": adf[1], "kpss": kp[0], "kpss_p": kp[1], "verdict": verdict}


def autocorrelation(r: pd.Series, lags: int = 20) -> dict:
    from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch
    from statsmodels.tsa.stattools import acf

    r = r.dropna()
    return {"acf": acf(r, nlags=lags)[1:], "band": 1.96 / np.sqrt(len(r)), "lb_p": float(acorr_ljungbox(r, [10])["lb_pvalue"].iloc[0]),
            "arch_p": float(het_arch(r, nlags=10, **as_tuple(het_arch))[1])}


def garch(r: pd.Series, horizon: int = 21, periods: float = 252) -> dict:
    from arch import arch_model

    res = arch_model(r.dropna() * 100, vol="GARCH", p=1, q=1, dist="t", mean="Constant").fit(disp="off", show_warning=False)
    p = res.params
    persistence = float(p["alpha[1]"] + p["beta[1]"])
    path = np.sqrt(res.forecast(horizon=horizon, reindex=False).variance.iloc[-1].to_numpy() * periods)
    long_run = float(np.sqrt(p["omega"] / (1 - persistence) * periods)) if persistence < 0.9999 else np.nan
    return {"params": p, "p": res.pvalues, "persistence": persistence, "half_life": float(np.log(0.5) / np.log(persistence)) if 0 < persistence < 1 else np.nan,
            "conditional": res.conditional_volatility * np.sqrt(periods), "forecast": path, "long_run": long_run, "converged": res.convergence_flag == 0}


def arima(x: pd.Series, order: tuple[int, int, int] | None = None, horizon: int = 20) -> dict:
    """ARIMA by AIC over a small grid, fitted to the series given."""
    from statsmodels.tsa.arima.model import ARIMA

    x = x.dropna().astype(float).reset_index(drop=True)
    grid = [order] if order else [(p, 1, q) for p in range(3) for q in range(3)]
    best = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for o in grid:
            try:
                fit = ARIMA(x, order=o).fit()
            except (ValueError, np.linalg.LinAlgError):
                continue
            if best is None or fit.aic < best[1].aic:
                best = (o, fit)
    if best is None:
        raise InsufficientData("No ARIMA specification could be estimated")
    fc = best[1].get_forecast(horizon)
    return {"order": best[0], "aic": float(best[1].aic), "mean": fc.predicted_mean.to_numpy(), "ci": np.asarray(fc.conf_int(alpha=0.05)), "params": best[1].params}


def cointegration(y: pd.Series, x: pd.Series) -> dict:
    """Engle-Granger, tested in both directions because the result depends on the choice of regressor."""
    from statsmodels.tsa.stattools import coint

    d = pd.concat([y, x], axis=1).dropna()
    a, b = np.log(d.iloc[:, 0]), np.log(d.iloc[:, 1])
    beta, alpha = np.polyfit(b, a, 1)
    spread = a - alpha - beta * b
    lagged = pd.concat([spread.diff(), spread.shift()], axis=1).dropna()
    speed = np.polyfit(lagged.iloc[:, 1], lagged.iloc[:, 0], 1)[0]
    return {"p_yx": float(coint(a, b)[1]), "p_xy": float(coint(b, a)[1]), "hedge": float(beta), "spread": spread,
            "z": (spread - spread.mean()) / spread.std(), "half_life": float(-np.log(2) / speed) if speed < 0 else np.inf}


def var_model(returns: pd.DataFrame, max_lag: int = 5, horizon: int = 10) -> dict:
    from statsmodels.tsa.api import VAR

    data = returns.reset_index(drop=True)
    fit = VAR(data).fit(maxlags=max_lag, ic="bic")
    lag = max(fit.k_ar, 1)
    if fit.k_ar == 0:
        fit = VAR(data).fit(1)
    cols = list(returns.columns)
    granger = {(cause, effect): float(fit.test_causality(effect, [cause], kind="f").pvalue) for cause in cols for effect in cols if cause != effect}
    return {"lag": lag, "granger": granger, "irf": fit.irf(horizon).orth_irfs, "columns": cols}


def markov_regimes(r: pd.Series, k: int = 2) -> dict:
    """Markov-switching mean and variance (Hamilton 1989). States are ordered from calm to volatile."""
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    x = (r.dropna() * 100)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = MarkovRegression(x.to_numpy(), k_regimes=k, trend="c", switching_variance=True).fit(disp=False, search_reps=8, maxiter=200)
    names = fit.model.param_names
    var = np.array([fit.params[names.index(f"sigma2[{i}]")] for i in range(k)])
    mean = np.array([fit.params[names.index(f"const[{i}]")] for i in range(k)])
    order = np.argsort(var)
    trans = fit.regime_transition[:, :, 0][np.ix_(order, order)]
    return {"filtered": pd.DataFrame(fit.filtered_marginal_probabilities[:, order], x.index), "smoothed": pd.DataFrame(fit.smoothed_marginal_probabilities[:, order], x.index),
            "mean": mean[order] / 100, "vol": np.sqrt(var[order]) / 100, "stay": np.diag(trans), "duration": 1 / np.clip(1 - np.diag(trans), 1e-9, None)}
