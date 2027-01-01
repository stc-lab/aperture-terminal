"""Model validation: no leakage, honest results on noise, reproducibility."""

import numpy as np
import pandas as pd
import pytest

from aperture.analytics import ml


def bars(n=1500, seed=0, ar=0.0):
    rng = np.random.default_rng(seed)
    r = np.zeros(n)
    for i in range(1, n):
        r[i] = ar * r[i - 1] + rng.normal(0, 0.02)
    c = 100 * np.exp(np.cumsum(r))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": rng.uniform(1, 2, n)}, pd.bdate_range("2018-01-01", periods=n))


def test_features_use_only_the_past():
    df = bars()
    full, part = ml.features(df), ml.features(df.iloc[:900])
    np.testing.assert_allclose(full.iloc[:900].to_numpy(float), part.to_numpy(float), equal_nan=True, rtol=1e-9)


def test_target_uses_only_the_future():
    df = bars()
    y = ml.target(df, "return", 5)
    assert y.iloc[100] == pytest.approx(np.log(df["close"].iloc[105] / df["close"].iloc[100]))
    assert y.iloc[-5:].isna().all()


def test_noise_is_not_reported_as_skill():
    wins = 0
    for seed in range(4):
        r = ml.compete(bars(1200, seed), "return", 5, ["linear"], 4)
        wins += sum(x["r2_oos"] > 0 and x["dm_p"] < 0.05 for x in r["rows"] if x["id"] != "baseline")
    assert wins <= 1


def test_a_real_signal_is_found():
    r = ml.compete(bars(2500, 1, ar=0.35), "return", 1, ["linear"], 4, cost_bp=0)
    row = next(x for x in r["rows"] if x["id"] == "linear")
    assert row["r2_oos"] > 0.05 and row["dm_p"] < 0.01


def test_runs_are_reproducible_and_data_is_identified():
    df = bars(1000)
    a, b = (ml.compete(df, "volatility", 5, ["linear", "forest"], 3) for _ in range(2))
    for x, y in zip(a["rows"], b["rows"], strict=True):
        assert [x[k] for k in ("rmse", "mae", "r2_oos", "dm_p")] == pytest.approx([y[k] for k in ("rmse", "mae", "r2_oos", "dm_p")], rel=1e-9, nan_ok=True)
    assert a["dataset_hash"] == b["dataset_hash"]
    changed = df.copy()
    changed.iloc[5, 3] *= 1.0001
    assert ml.compete(changed, "volatility", 5, ["linear"], 3)["dataset_hash"] != a["dataset_hash"]


def test_training_data_ends_before_the_test_data():
    r = ml.compete(bars(1000), "return", 10, ["linear"], 3)
    assert r["train"][1] < r["test"][0]


def test_anomaly_detectors_flag_a_planted_shock():
    rng = np.random.default_rng(2)
    x = pd.DataFrame(rng.normal(0, 0.01, (600, 6)), pd.bdate_range("2022-01-01", periods=600), list("ABCDEF"))
    x.iloc[400] = [0.12, -0.1, 0.11, -0.12, 0.1, 0.09]
    t = ml.anomalies(x)["table"]
    assert bool(t.loc[x.index[400], "both"])


def test_clusters_recover_groups():
    rng = np.random.default_rng(3)
    f = rng.normal(size=(500, 2))
    x = pd.DataFrame({f"{g}{i}": f[:, g] + rng.normal(0, 0.3, 500) for g in (0, 1) for i in range(4)})
    lab = ml.clusters(x)["labels"]
    assert lab.nunique() == 2 and lab.filter(like="0").iloc[0] != lab["10"]
