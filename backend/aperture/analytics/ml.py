"""Model competition under walk-forward validation.

Rules enforced here rather than left to the user:
* features at time t use data up to t; the label covers t+1..t+h;
* each training set ends h bars before the test block, so no label overlaps the test period (purging);
* test points are h bars apart, so test errors do not share label windows;
* scaling is fitted inside each training fold;
* every model is compared with a naive baseline on the same points, with a Diebold-Mariano test.
"""

from __future__ import annotations

import hashlib
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats as st

from ..core.errors import ApertureError, InsufficientData
from ..machine import threads

SEED = 7


def features(df: pd.DataFrame, extra: pd.DataFrame | None = None) -> pd.DataFrame:
    from .technical import rsi

    c = df["close"].where(df["close"] > 0)
    r = np.log(c).diff()
    f = pd.DataFrame({f"ret_{n}": np.log(c).diff(n) for n in (1, 5, 20, 60)})
    for n in (5, 20, 60):
        f[f"vol_{n}"] = r.rolling(n).std()
    f["vol_ratio"] = f["vol_5"] / f["vol_60"]
    f["ma_gap_50"], f["ma_gap_200"] = c / c.rolling(50).mean() - 1, c / c.rolling(200).mean() - 1
    f["rsi_14"], f["drawdown"] = rsi(c) / 100, c / c.rolling(252, min_periods=60).max() - 1
    f["skew_60"] = r.rolling(60).skew()
    if df["high"].notna().any():
        f["range_20"] = np.log(df["high"] / df["low"]).rolling(20).mean()
    if df["volume"].notna().any() and (df["volume"] > 0).mean() > 0.9:
        v = np.log(df["volume"].where(df["volume"] > 0))
        f["volume_z"] = (v - v.rolling(60).mean()) / v.rolling(60).std()
    if extra is not None:
        for name in extra:
            # Outside series are lagged one bar: their daily close may postdate this one.
            f[f"x_{name}_20"] = extra[name].reindex(f.index).ffill(limit=5).pct_change(20, fill_method=None).shift(1)
    return f.replace([np.inf, -np.inf], np.nan)


def target(df: pd.DataFrame, task: str, h: int) -> pd.Series:
    r = np.log(df["close"].where(df["close"] > 0)).diff()
    if task == "volatility":
        return np.sqrt((r**2).rolling(h).mean().shift(-h)).rename("y")
    fwd = r.rolling(h).sum().shift(-h).rename("y")
    return fwd if task == "return" else (fwd > 0).astype(float).where(fwd.notna())


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    family: str
    build: Callable[[str, dict], object]  # (task, params) -> estimator
    params: dict


MODELS: dict[str, ModelSpec] = {}


def register_model(spec: ModelSpec) -> ModelSpec:
    if spec.id in MODELS:
        raise ValueError(f"model {spec.id} already registered")
    MODELS[spec.id] = spec
    return spec


def _linear(task, p):
    from sklearn.linear_model import LogisticRegression, Ridge
    return LogisticRegression(C=p["C"], max_iter=500) if task == "direction" else Ridge(alpha=p["alpha"])


def _forest(task, p):
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    cls = RandomForestClassifier if task == "direction" else RandomForestRegressor
    return cls(n_estimators=p["trees"], max_depth=p["depth"], min_samples_leaf=p["leaf"], n_jobs=threads(), random_state=SEED)


def _boost(task, p):
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
    cls = HistGradientBoostingClassifier if task == "direction" else HistGradientBoostingRegressor
    return cls(learning_rate=p["rate"], max_iter=p["iters"], max_leaf_nodes=p["leaves"], min_samples_leaf=30, l2_regularization=1.0, random_state=SEED)


def _svm(task, p):
    from sklearn.svm import SVC, SVR
    return SVC(C=p["C"], probability=True, random_state=SEED) if task == "direction" else SVR(C=p["C"], epsilon=p["epsilon"])


def _mlp(task, p):
    from sklearn.neural_network import MLPClassifier, MLPRegressor
    cls = MLPClassifier if task == "direction" else MLPRegressor
    return cls(hidden_layer_sizes=(p["width"], p["width"] // 2), alpha=p["alpha"], early_stopping=False, max_iter=150, learning_rate_init=0.002, random_state=SEED)


for _s in (ModelSpec("linear", "Ridge / logistic", "linear", _linear, {"alpha": 50.0, "C": 0.05}),
           ModelSpec("forest", "Random forest", "tree ensemble", _forest, {"trees": 150, "depth": 5, "leaf": 25}),
           ModelSpec("boost", "Gradient boosting", "tree ensemble", _boost, {"rate": 0.04, "iters": 100, "leaves": 8}),
           ModelSpec("svm", "Support vector machine", "kernel", _svm, {"C": 0.5, "epsilon": 0.1}),
           ModelSpec("mlp", "Neural network (MLP)", "neural", _mlp, {"width": 24, "alpha": 1.0})):
    register_model(_s)


def dm_test(e_model: np.ndarray, e_base: np.ndarray) -> float:
    """Diebold-Mariano on squared errors with the Harvey correction. Two-sided p-value."""
    d = e_base**2 - e_model**2
    n = len(d)
    if n < 10 or d.std() == 0:
        return float("nan")
    return float(2 * st.t.sf(abs(d.mean() / (d.std(ddof=1) / np.sqrt(n)) * np.sqrt((n - 1) / n)), n - 1))


def compete(df: pd.DataFrame, task: str = "return", horizon: int = 5, models: list[str] | None = None, folds: int = 6, min_train: int = 500,
            cost_bp: float = 10, extra: pd.DataFrame | None = None, max_rows: int = 4000) -> dict:
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if task not in ("return", "direction", "volatility"):
        raise ApertureError("Task must be return, direction or volatility")
    chosen = models or list(MODELS)
    if unknown := [m for m in chosen if m not in MODELS]:
        raise ApertureError(f"Unknown model {unknown[0]}; choose from {', '.join(MODELS)}")
    df = df.iloc[-max_rows:]
    X = features(df, extra)
    X = X.loc[:, X.notna().mean() > 0.6]
    y = target(df, task, horizon)
    data = X.join(y).dropna()
    if len(data) < min_train + 120:
        raise InsufficientData(f"Walk-forward validation needs at least {min_train + 120} usable rows; have {len(data)}")
    cols = list(X.columns)
    Xv, yv, idx = data[cols].to_numpy(), data["y"].to_numpy(), data.index
    # Volatility is modelled in logs because it is positive and roughly lognormal.
    fit_y = np.log(np.maximum(yv, 1e-6)) if task == "volatility" else yv
    edges = np.linspace(min_train, len(data), folds + 1).astype(int)
    preds: dict[str, list] = {m: [] for m in ["baseline", *chosen]}
    seconds = dict.fromkeys(chosen, 0.0)
    where: list[int] = []
    for a, b in zip(edges, edges[1:], strict=False):
        train = slice(0, a - horizon)
        test = np.arange(a, b, horizon)
        where += list(test)
        if task == "volatility":  # RiskMetrics EWMA, a strong and very cheap benchmark
            r = np.log(df["close"].where(df["close"] > 0)).diff()
            preds["baseline"] += list(np.sqrt((r**2).ewm(alpha=0.06).mean()).reindex(idx).to_numpy()[test])
        else:
            preds["baseline"] += [float(yv[train].mean())] * len(test)
        for m in chosen:
            started = time.perf_counter()
            est = make_pipeline(StandardScaler(), MODELS[m].build(task, MODELS[m].params))
            ys = fit_y[train]
            mu, sd = (0.0, 1.0) if task == "direction" else (ys.mean(), ys.std() or 1.0)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                est.fit(Xv[train], ys if task == "direction" else (ys - mu) / sd)
                p = est.predict_proba(Xv[test])[:, 1] if task == "direction" else est.predict(Xv[test]) * sd + mu
            preds[m] += list(np.exp(p) if task == "volatility" else p)
            seconds[m] += time.perf_counter() - started
    actual, when = yv[where], idx[where]
    base = np.array(preds["baseline"])
    fwd = np.expm1(target(df, "return", horizon).reindex(when).to_numpy())
    rows, curves = [], {}
    for m, values in preds.items():
        p = np.array(values)
        err = actual - p
        row = {"id": m, "model": MODELS[m].name if m in MODELS else ("EWMA (λ=0.94)" if task == "volatility" else "Training mean"),
               "family": MODELS[m].family if m in MODELS else "baseline", "rmse": float(np.sqrt((err**2).mean())), "mae": float(np.abs(err).mean()),
               "r2_oos": float(1 - (err**2).sum() / ((actual - base) ** 2).sum()), "dm_p": dm_test(err, actual - base) if m != "baseline" else float("nan"),
               "seconds": seconds.get(m, 0.0)}
        if task != "volatility":
            up = p > (0.5 if task == "direction" else 0)
            truth = actual > (0.5 if task == "direction" else 0)
            row["hit"] = float((up == truth).mean())
            row["hit_p"] = float(st.binomtest(int((up == truth).sum()), len(up), max(truth.mean(), 1 - truth.mean())).pvalue)
            row["precision"] = float(truth[up].mean()) if up.any() else float("nan")
            row["recall"] = float(up[truth].mean()) if truth.any() else float("nan")
            pos = np.where(up, 1.0, 0.0)  # long or flat
            net = pos * np.nan_to_num(fwd) - np.abs(np.diff(np.r_[0, pos])) * cost_bp / 1e4
            wealth = np.cumprod(1 + net)
            row["strategy"], row["strategy_dd"] = float(wealth[-1] - 1), float((wealth / np.maximum(np.maximum.accumulate(wealth), 1) - 1).min())
            curves[row["model"]] = pd.Series(wealth, when)
        else:
            curves[row["model"]] = pd.Series(p * np.sqrt(252) * 100, when)
        block = np.array_split(err**2, folds)
        row["stability"] = float(np.std([np.sqrt(e.mean()) for e in block]) / row["rmse"]) if row["rmse"] else float("nan")
        rows.append(row)
    if task == "volatility":
        curves["Realised"] = pd.Series(actual * np.sqrt(252) * 100, when)
    else:
        curves["Buy and hold"] = pd.Series(np.cumprod(1 + np.nan_to_num(fwd)), when)
    return {"rows": rows, "curves": curves, "features": cols, "importance": _importance(Xv, fit_y, cols, edges[-2] - horizon, task),
            "calibration": _calibration(preds, actual) if task == "direction" else None, "n_test": len(actual), "n_train_first": int(edges[0] - horizon),
            "train": (idx[0], idx[edges[0] - horizon - 1]), "test": (when[0], when[-1]), "folds": folds, "horizon": horizon,
            "dataset_hash": hashlib.sha256(np.round(Xv, 10).tobytes() + np.round(yv, 10).tobytes()).hexdigest()[:16], "seed": SEED}


def _importance(X, y, cols, split: int, task: str) -> list[tuple[str, float]]:
    """Permutation importance of the forest on the final, unseen block."""
    from sklearn.inspection import permutation_importance

    est = _forest(task, {"trees": 80, "depth": 5, "leaf": 25}).fit(X[:split], y[:split])
    res = permutation_importance(est, X[split:], y[split:], n_repeats=5, random_state=SEED, n_jobs=threads())
    return sorted(zip(cols, res.importances_mean.tolist(), strict=True), key=lambda t: -t[1])


def _calibration(preds: dict, actual: np.ndarray) -> dict[str, list[tuple[float, float, int]]]:
    out = {}
    for m, p in preds.items():
        if m == "baseline":
            continue
        p = np.array(p)
        bins = np.clip((p * 10).astype(int), 0, 9)
        out[MODELS[m].name] = [(float(p[bins == b].mean()), float(actual[bins == b].mean()), int((bins == b).sum())) for b in range(10) if (bins == b).sum() >= 5]
    return out


def anomalies(returns: pd.DataFrame, contamination: float = 0.02) -> dict:
    """Unusual days by two independent detectors: an isolation forest and an autoencoder's reconstruction error."""
    from sklearn.ensemble import IsolationForest
    from sklearn.neural_network import MLPRegressor

    vol = returns.rolling(60, min_periods=30).std().shift(1)
    z = (returns / vol).replace([np.inf, -np.inf], np.nan).dropna()  # scale by *prior* volatility
    if len(z) < 200:
        raise InsufficientData("Anomaly detection needs at least 200 common days")
    x = z.clip(-10, 10).to_numpy()
    forest = -IsolationForest(n_estimators=200, contamination=contamination, random_state=SEED, n_jobs=threads()).fit(x).score_samples(x)
    k = max(1, x.shape[1] // 3)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ae = MLPRegressor(hidden_layer_sizes=(max(4, x.shape[1]), k, max(4, x.shape[1])), activation="tanh", max_iter=300, alpha=0.01, random_state=SEED).fit(x, x)
    rebuilt = ae.predict(x).reshape(x.shape)
    table = pd.DataFrame({"forest": forest, "autoencoder": np.sqrt(((x - rebuilt) ** 2).mean(axis=1))}, z.index)
    cut = table.quantile(1 - contamination)
    table["both"] = (table["forest"] >= cut["forest"]) & (table["autoencoder"] >= cut["autoencoder"])
    table["driver"] = z.abs().idxmax(axis=1)
    table["z"] = [z.loc[i, d] for i, d in table["driver"].items()]
    return {"table": table, "cut": cut}


def clusters(returns: pd.DataFrame, k: int | None = None) -> dict:
    """Hierarchical clustering on correlation distance; k is chosen by silhouette unless given."""
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    from sklearn.metrics import silhouette_score

    corr = returns.corr().clip(-1, 1)
    dist = np.sqrt((1 - corr) / 2).to_numpy().copy()
    np.fill_diagonal(dist, 0)
    tree = linkage(squareform(dist, checks=False), "average")
    n, best = len(corr), None
    for c in [k] if k else range(2, min(9, n)):
        labels = fcluster(tree, c, "maxclust")
        if 1 < len(set(labels)) < n:
            s = silhouette_score(dist, labels, metric="precomputed")
            if best is None or s > best[0]:
                best = (float(s), labels)
    if best is None:
        raise InsufficientData("Clustering needs at least three distinct securities")
    return {"labels": pd.Series(best[1], corr.columns), "silhouette": best[0], "corr": corr}
