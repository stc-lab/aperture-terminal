# Model validation

Every table here came from a script in `research/` or `scripts/`, run on real data on 31 December 2026. Raw output is in `research/results/`. Results change as data grows; run them again with `python research/ml_vs_baselines.py` and so on.

## How models are tested

- **Walk-forward.** Models train on the past and are scored on the next block, repeatedly. The gap between them equals the forecast horizon, so no training label overlaps the test period.
- **Non-overlapping test points,** one per horizon, so the sample is not inflated.
- **A fair baseline:** RiskMetrics EWMA for volatility, the training mean for returns.
- **Significance:** the Diebold-Mariano test with the Harvey correction, plus Holm's correction in the experiment below because many tests are run.
- **Costs** of 10 basis points per trade in the strategy curve. Slippage, borrow and taxes are not modelled.
- **Reproducible:** fixed seeds, a hash of the training data, and every run logged in `EXPT`.

Automated tests check that features do not change when future data is added, that noise is not reported as skill, and that a planted signal is found.

## Do the models beat simple baselines?

**No.** Of 24 tests on four markets, 4 had lower error than the baseline and none was significant. 4 return models were significantly *worse*.

Improvement in squared error over the baseline, five days ahead, with the Holm-adjusted p-value in brackets:

| Market | Target | Ridge | Random forest | Gradient boosting |
|---|---|---|---|---|
| BTC | volatility | -3.2% (1.00) | +1.7% (1.00) | -5.5% (1.00) |
| BTC | return | -5.5% (0.56) | -11.2% (0.02) | -24.9% (0.00) |
| ETH | volatility | +1.8% (1.00) | +7.2% (1.00) | +6.8% (1.00) |
| ETH | return | -5.3% (1.00) | -8.2% (1.00) | -17.6% (0.13) |
| WTI | volatility | -79.0% (1.00) | -90.7% (0.77) | -77.9% (1.00) |
| WTI | return | -7.0% (1.00) | -6.8% (0.66) | -19.7% (0.00) |
| EURUSD | volatility | -2.3% (1.00) | -8.2% (1.00) | -9.6% (1.00) |
| EURUSD | return | -5.9% (1.00) | -12.5% (0.29) | -17.1% (0.03) |

The laboratory is useful for checking an idea honestly. Its forecasts should not be used to trade.

## Sentiment against momentum

Does the crypto sentiment index predict Bitcoin beyond 20-day momentum? Period: 2022-10-09 to 2026-12-30. Regression on both, Newey-West errors.

| Ahead | Separate windows | Correlation, sentiment | Correlation, momentum | p-value of sentiment given momentum |
|---|---|---|---|---|
| 5 days | 307 | +0.07 | +0.04 | 0.25 |
| 20 days | 76 | +0.12 | +0.14 | 0.69 |
| 60 days | 24 | +0.00 | -0.01 | 0.95 |

**No evidence that it does.** The index overlaps with momentum (correlation 0.70) by construction. Use it to describe conditions.

## Search by meaning against keywords

30 questions, worded differently from the text, over the 90 function descriptions in the terminal.

| Method | Right answer first | In the top five | Mean reciprocal rank | Per question |
|---|---|---|---|---|
| keyword | 27% | 47% | 0.36 | 1 ms |
| dense | 50% | 90% | 0.66 | 9 ms |
| hybrid | 37% | 83% | 0.52 | 7 ms |

The local model finds far more when the wording differs. Combining it with keywords was slightly worse here, but hybrid stays the default because filings are often searched by exact names and numbers, which this test does not measure. The set is small and written by the project itself.

## Performance

`scripts/benchmark.py` on 4 cores, 15.7 GB RAM, Linux, Python 3.12.3, with prices already stored. Times are for the whole step, one request after another. Memory is the server process after the step; the browser tab is extra.

| Step | Time | Memory |
|---|---|---|
| Start-up | 2.38 s | 202 MB |
| Overview workspace | 5.64 s | 259 MB |
| Quant | 7.89 s | 292 MB |
| ML laboratory | 8.53 s | 304 MB |
| Regime model | 0.48 s | 332 MB |
| Document search | 0.22 s | 468 MB |

Idle CPU was 1.3% of one core. The first load of crypto history downloads thousands of small files and takes longer, depending on your connection.

## Calculations checked against references

Black-Scholes and American option examples from Hull; put-call parity; Greeks and bond risk against finite differences; the widely published 14-day RSI example; closed-form two-asset portfolios; GARCH parameters recovered from simulated data; a planted event effect; and a statement reconciliation where Q4 must equal the year minus three quarters.

## Known limits

- Daily data only. Four markets is a small sample, and they are not independent.
- Default hyperparameters were set once and not tuned per market.
- Crypto universes contain survivors only.
