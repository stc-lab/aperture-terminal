"""Calculations against published examples, closed forms or an independent implementation."""

from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy import stats as st

from aperture.analytics import events, fixed_income, options, risk, statistics, technical
from aperture.analytics import sentiment_index as si


# -- options -----------------------------------------------------------------------------------------------
def test_black_scholes_matches_hull_example():
    """Hull, Options, Futures and Other Derivatives, example 15.6: S=42 K=40 r=10% σ=20% T=0.5."""
    c, p = (options.bsm(42, 40, 0.5, 0.10, 0.20, kind=k)["price"] for k in "CP")
    assert c == pytest.approx(4.76, abs=0.005) and p == pytest.approx(0.81, abs=0.005)


def test_put_call_parity_and_greeks_match_finite_differences():
    s, k, t, r, v, q = 100, 95, 0.75, 0.03, 0.27, 0.015
    f = lambda s=s, t=t, r=r, v=v, kind="C": options.bsm(s, k, t, r, v, q, kind)  # noqa: E731
    assert f()["price"] - f(kind="P")["price"] == pytest.approx(s * np.exp(-q * t) - k * np.exp(-r * t), abs=1e-10)
    for kind in "CP":
        g = f(kind=kind)
        up, dn = f(s=s + 0.01, kind=kind)["price"], f(s=s - 0.01, kind=kind)["price"]
        assert g["delta"] == pytest.approx((up - dn) / 0.02, abs=1e-6)
        assert g["gamma"] == pytest.approx((up - 2 * g["price"] + dn) / 1e-4, abs=1e-4)
        assert g["vega"] == pytest.approx((f(v=v + 0.0001, kind=kind)["price"] - f(v=v - 0.0001, kind=kind)["price"]) / 0.02, abs=1e-6)
        assert g["rho"] == pytest.approx((f(r=r + 0.0001, kind=kind)["price"] - f(r=r - 0.0001, kind=kind)["price"]) / 0.02, abs=1e-6)
        assert g["theta"] == pytest.approx((f(t=t - 1e-5, kind=kind)["price"] - f(t=t + 1e-5, kind=kind)["price"]) / 2e-5 / 365, abs=1e-6)


def test_implied_volatility_inverts_the_price():
    for vol in (0.05, 0.2, 1.5):
        price = options.bsm(100, 110, 0.4, 0.02, vol, kind="P")["price"]
        assert options.implied_vol(price, 100, 110, 0.4, 0.02, kind="P") == pytest.approx(vol, abs=1e-6)
    with pytest.raises(Exception, match="(?i)price|bound|intrinsic"):
        options.implied_vol(200, 100, 110, 0.4, 0.02)


def test_american_options():
    """Hull's American put (S=K=50, r=10%, σ=40%, five months) is worth about 4.28; a call without dividends is never exercised early."""
    assert options.american(50, 50, 5 / 12, 0.10, 0.40, kind="P") == pytest.approx(4.28, abs=0.02)
    assert options.american(100, 100, 1, 0.05, 0.2) == pytest.approx(options.bsm(100, 100, 1, 0.05, 0.2)["price"], abs=0.02)


# -- bonds -------------------------------------------------------------------------------------------------
def test_bond_prices():
    settle, maturity = date(2025, 2, 15), date(2035, 2, 15)
    assert fixed_income.bond(settle, maturity, 5, yld=5)["price"] == pytest.approx(100, abs=1e-9)
    # 20 semi-annual periods at 3%: 2.5 × annuity + 100 × discount
    v = 1.03**-20
    assert fixed_income.bond(settle, maturity, 5, yld=6)["price"] == pytest.approx(2.5 * (1 - v) / 0.03 + 100 * v, abs=1e-9)
    assert fixed_income.bond(settle, maturity, 5, price=92.5)["ytm"] == pytest.approx(6.0088, abs=0.001)


def test_bond_risk_measures():
    settle, maturity = date(2025, 5, 1), date(2032, 11, 15)
    b = fixed_income.bond(settle, maturity, 4.25, yld=4.6)
    up, dn = (fixed_income.bond(settle, maturity, 4.25, yld=4.6 + d)["dirty"] for d in (0.01, -0.01))
    assert b["dv01"] == pytest.approx((dn - up) / 2, rel=1e-4)
    assert b["modified"] == pytest.approx((dn - up) / 0.0002 / b["dirty"], rel=1e-4)
    assert b["convexity"] == pytest.approx((up + dn - 2 * b["dirty"]) / 1e-8 / b["dirty"], rel=1e-3)
    assert 0 < b["accrued"] < 4.25 / 2
    zero = fixed_income.bond(date(2025, 2, 15), date(2030, 2, 15), 0, yld=4)
    assert zero["macaulay"] == pytest.approx(5, abs=1e-9)


def test_bootstrap_reprices_par_bonds():
    tenors, par = np.array([0.5, 1, 2, 5, 10, 30]), np.array([4.0, 4.1, 4.2, 4.5, 4.8, 5.0])
    c = fixed_income.bootstrap(tenors, par)
    df = (1 + c["zero"] / 200) ** (-2 * c["tenor"])
    for t in (2, 10, 30):
        n = c["tenor"] <= t + 1e-9
        coupon = c["par"][n][-1]
        assert coupon / 2 * df[n].sum() + 100 * df[n][-1] == pytest.approx(100, abs=1e-6)
    flat = fixed_income.bootstrap(tenors, np.full(6, 4.0))
    assert np.allclose(flat["zero"], 4) and np.allclose(flat["forward"], 4)


def test_recession_probability_matches_the_published_coefficients():
    assert fixed_income.recession_probability(0) == pytest.approx(st.norm.cdf(-0.5333), abs=1e-3)
    assert fixed_income.recession_probability(-100) > 0.4 > fixed_income.recession_probability(100)


# -- technical studies -------------------------------------------------------------------------------------
RSI_CLOSES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64]


def test_rsi_matches_the_widely_published_worked_example():
    r = technical.rsi(pd.Series(RSI_CLOSES), 14)
    assert r.iloc[:14].isna().all()
    assert r.iloc[14:20].tolist() == pytest.approx([70.46, 66.25, 66.48, 69.35, 66.29, 57.92], abs=0.1)


def test_studies_against_direct_definitions():
    rng = np.random.default_rng(0)
    c = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 300))))
    df = pd.DataFrame({"open": c.shift().fillna(100), "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1000.0})
    bb = technical.bollinger(c)
    assert bb.iloc[-1, :].max() == pytest.approx(c.iloc[-20:].mean() + 2 * c.iloc[-20:].std(ddof=0))
    ema = c.iloc[:12].mean()
    for x in c.iloc[12:]:
        ema += (x - ema) * 2 / 13
    assert technical.ema(c, 12).iloc[-1] == pytest.approx(ema, rel=1e-6)
    assert technical.rolling_vwap(df, 10).iloc[-1] == pytest.approx(((df.high + df.low + df.close) / 3).iloc[-10:].mean())
    adx = technical.adx(df)
    assert ((adx.dropna() >= 0) & (adx.dropna() <= 100)).all().all()


@pytest.mark.parametrize("code", list(technical.INDICATORS))
def test_no_indicator_uses_future_bars(code):
    """Values computed on a shorter history must equal those computed on the full one."""
    rng = np.random.default_rng(1)
    idx = pd.date_range("2024-01-01", periods=400)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 400)))
    df = pd.DataFrame({"open": c * 0.999, "high": c * 1.01, "low": c * 0.98, "close": c, "volume": rng.uniform(1, 9, 400)}, idx)
    ind = technical.INDICATORS[code]
    full, part = ind.fn(df, ind.default), ind.fn(df.iloc[:300], ind.default)
    np.testing.assert_allclose(np.asarray(full.iloc[:300], float), np.asarray(part, float), rtol=1e-9, equal_nan=True)


# -- statistics --------------------------------------------------------------------------------------------
def test_ols_and_correlation_interval():
    rng = np.random.default_rng(2)
    x = pd.DataFrame({"a": rng.normal(size=2000), "b": rng.normal(size=2000)})
    y = 0.5 + 2 * x["a"] - x["b"] + rng.normal(size=2000)
    fit = statistics.ols(y, x)
    assert [fit["params"][k] for k in ("const", "a", "b")] == pytest.approx([0.5, 2, -1], abs=0.08)
    lo, hi = statistics.correlation_ci(0.5, 103)  # Fisher: tanh(0.5493 ± 1.96/10)
    assert (lo, hi) == pytest.approx((np.tanh(np.arctanh(0.5) - 0.196), np.tanh(np.arctanh(0.5) + 0.196)), abs=1e-4)


def test_structure_is_found_where_planted_and_not_elsewhere():
    rng = np.random.default_rng(3)
    x = np.concatenate([rng.normal(0, 1, 300), rng.normal(0, 4, 300)])
    cps = statistics.change_points(x)
    assert len(cps) == 1 and abs(cps[0] - 300) < 15
    assert statistics.change_points(rng.normal(0, 1, 600)) == []
    walk = pd.Series(np.cumsum(rng.normal(size=800)))
    pair = walk * 1.5 + rng.normal(size=800)
    assert statistics.cointegration(np.exp(pair / 50), np.exp(walk / 50))["p_yx"] < 0.01
    a = pd.Series(rng.normal(size=1000))
    lagged = a.shift(2).fillna(0) + rng.normal(0, 0.3, 1000)
    assert statistics.lead_lag(a, lagged).idxmax() == 2


def test_garch_recovers_parameters_and_forecast_reverts():
    rng = np.random.default_rng(4)
    n, w, a, b = 6000, 0.02, 0.08, 0.90
    r, h = np.zeros(n), np.full(n, w / (1 - a - b))
    for i in range(1, n):
        h[i] = w + a * r[i - 1] ** 2 + b * h[i - 1]
        r[i] = np.sqrt(h[i]) * rng.standard_normal()
    g = statistics.garch(pd.Series(r / 100, pd.date_range("2005-01-01", periods=n)), 200, 252)
    assert g["long_run"] == pytest.approx(np.sqrt(252), rel=0.15)
    assert abs(np.asarray(g["forecast"])[-1] - g["long_run"]) < abs(np.asarray(g["forecast"])[0] - g["long_run"]) + 1e-9


# -- risk --------------------------------------------------------------------------------------------------
def test_drawdown_var_and_kupiec():
    r = pd.Series([0.10, -0.5, 0.2, 0.0])
    assert risk.drawdown(r).tolist() == pytest.approx([0, -0.5, -0.4, -0.4])
    assert risk.drawdown(pd.Series([-0.2, 0.0])).iloc[0] == pytest.approx(-0.2)  # a loss on the first day counts
    x = pd.Series(np.random.default_rng(5).normal(0, 0.01, 200_000))
    v = risk.value_at_risk(x, 0.95)
    assert [v["historical"], v["gaussian"], v["cornish_fisher"]] == pytest.approx([0.01645] * 3, rel=0.02)
    assert v["cvar"] == pytest.approx(0.02063, rel=0.02)
    assert risk.kupiec(x.iloc[:5000])["p"] > 0.01


def test_portfolio_solutions():
    cov = np.array([[0.04, 0.006], [0.006, 0.09]])
    w1 = (0.09 - 0.006) / (0.04 + 0.09 - 0.012)  # closed form for two assets
    assert risk.min_variance(cov) == pytest.approx([w1, 1 - w1], abs=1e-4)
    mu = np.array([0.08, 0.12])
    raw = np.linalg.solve(cov, mu)
    assert risk.max_sharpe(mu, cov) == pytest.approx(raw / raw.sum(), abs=1e-3)
    big = np.diag([0.01, 0.04, 0.16]) + 0.002
    rc = risk.risk_contribution(risk.risk_parity(big), big)
    assert rc == pytest.approx([1 / 3] * 3, abs=1e-4)
    assert (risk.min_variance(big, 0.4) <= 0.4 + 1e-6).all()


def test_monte_carlo_is_reproducible():
    r = pd.Series(np.random.default_rng(6).normal(0.001, 0.01, 500))
    a, b = risk.monte_carlo(r, 50, 500), risk.monte_carlo(r, 50, 500)
    assert np.array_equal(a["terminal"], b["terminal"])
    assert np.log(np.median(a["terminal"])) == pytest.approx(50 * np.log1p(r).mean(), abs=0.02)


def test_event_study_finds_a_planted_effect_only():
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2015-01-01", periods=2500)
    m = pd.Series(rng.normal(0, 0.01, 2500), idx)
    r = 1.3 * m + rng.normal(0, 0.01, 2500)
    dates = list(idx[200:2400:80])
    calm = events.event_study(r, m, dates)
    shocked = r.copy()
    shocked[dates] += 0.03
    hit = events.event_study(shocked, m, dates)
    assert calm["patell_p"] > 0.01
    assert hit["patell_p"] < 1e-4 and hit["caar"][-1] - calm["caar"][-1] == pytest.approx(0.03, abs=0.006)  # earlier shocks sit in later estimation windows
    assert np.mean([e["beta"] for e in hit["events"]]) == pytest.approx(1.3, abs=0.1)


# -- sentiment ---------------------------------------------------------------------------------------------
def test_sentiment_score_has_no_look_ahead():
    rng = np.random.default_rng(8)
    raw = pd.Series(rng.normal(size=1500), pd.bdate_range("2018-01-01", periods=1500))
    full, part = si.percentile_score(raw, 1), si.percentile_score(raw.iloc[:1000], 1)
    pd.testing.assert_series_equal(full.iloc[:1000], part)
    assert full.dropna().between(0, 100).all()
    flipped = si.percentile_score(raw, -1)
    assert (full + flipped).dropna().sub(100).abs().max() < 1  # sign reverses the reading


def test_sentiment_reports_missing_inputs_instead_of_inventing_them():
    from aperture.core.errors import ApertureError

    with pytest.raises(ApertureError, match="cannot be computed"):
        si.compute(si.RECIPES["US"], {})
    assert all(abs(sum(c.weight for c in r.components) - 1) < 1e-9 for r in si.RECIPES.values())


def test_income_flow_adds_up_and_refuses_what_it_cannot_draw():
    from aperture.analytics.fundamentals import income_flow

    def check(**lines):
        nodes, links = income_flow(pd.Series({k.replace("_", " "): v for k, v in lines.items()}))
        for n in nodes:
            for side in ("from", "to"):
                moved = sum(x["value"] for x in links if x[side] == n["id"])
                assert moved == 0 or moved == pytest.approx(n["value"], rel=0.02), n
        return {n["id"]: n["value"] for n in nodes}

    full = {"Revenue": 100, "Cost of revenue": 40, "Gross profit": 60, "R&D": 10, "SG&A": 15, "Operating income": 30, "Income tax": 5, "Net income": 22}
    got = check(**full)
    assert got["otherop"] == 5 and got["rest"] == 3
    assert check(**full | {"Net income": 33})["extra"] == 8  # investment gains arrive from outside
    assert check(Revenue=100, **{"Net income": 20, "Income tax": 5}) == {"rev": 100, "net": 20, "tax": 5, "rest": 75}  # banks file no operating income
    assert "rd" not in check(**full | {"R&D": 40})  # overlapping lines are not split
    for bad in ({"Net income": -5}, {"Operating income": -1}, {"Revenue": np.nan}, {"Operating income": 120}):
        assert income_flow(pd.Series(full | bad)) is None


def test_the_world_map_knows_the_countries_it_can_draw():
    import json
    from pathlib import Path

    from aperture.functions.macro import DRAWN, WORLD
    from aperture.providers.official import WB_INDICATORS

    shapes = json.loads((Path(__file__).parents[2] / "frontend/src/blocks/world.json").read_text())
    assert {c for c in shapes if not c.startswith("-")} == DRAWN
    assert all(code in WB_INDICATORS for code, *_ in WORLD.values())
