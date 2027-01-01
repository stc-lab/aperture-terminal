# Quantitative methodology

Formulas, settings and limits. Code is in `backend/aperture/analytics`, reference tests in `backend/tests/test_calculations.py`.

## Returns and risk

- Returns are close to close. Statistics use log returns; wealth and drawdown use compounded simple returns. Annualisation uses 252 days, or 365 for crypto. Securities with different calendars are aligned on shared dates before returns are taken, so weekends do not create false zeros.
- **VaR and CVaR** (one day, 95%) are shown by three methods, historical, normal and Cornish-Fisher, so their disagreement is visible. Rolling historical VaR is backtested with the Kupiec (1995) coverage test.
- **Beta and factor models** use OLS with Newey-West errors. Factors are Fama-French five plus momentum.
- **Correlation intervals** use the Fisher transform. They assume independent observations and are too narrow for trending data.
- **Regime changes** use binary segmentation on mean and variance with a BIC penalty, or a two-state Markov-switching model (Hamilton 1989).
- **Volatility** comes as rolling realised, a volatility cone and GARCH(1,1). **ARIMA** order is chosen by AIC on a small grid; (0, 1, 0) means a random walk, that is, no usable structure.
- **Pairs** use Engle-Granger in both directions, because the answer depends on which asset is the regressor.
- **Event studies** use the market model (MacKinlay 1997), or a constant mean when you give no benchmark, with a 120-day estimation window ending ten days before the event window, and the Patell test. Overlapping events weaken the test.

## Portfolios

Covariance is Ledoit-Wolf shrunk. Minimum variance and maximum Sharpe are long-only with an optional cap per holding; risk parity uses Spinu's (2013) convex form. Maximum Sharpe uses past means as expected returns, which is a weak assumption, so compare it with the other two. Monte Carlo resamples ten-day blocks of history with a fixed seed. It cannot produce events unlike the sample. Stress tests replay past drawdowns and apply stated market shocks through each portfolio's regression sensitivities. They extend a straight line far beyond ordinary moves, so treat them as rough.

## Bonds and curves

Street convention on clean and dirty prices with ACT/ACT or 30/360 day counts. Zero rates are bootstrapped from Treasury par yields on a semi-annual grid with monotone cubic interpolation. The recession figure is the Estrella-Mishkin (1996) probit on the 10-year minus 3-month spread with its published coefficients. It is old, US only, and has given false alarms.

## Options

European prices and Greeks use Black-Scholes-Merton, American ones a 500-step Cox-Ross-Rubinstein tree. Theta is per day; vega and rho are per one point. Surfaces use out-of-the-money options and never extrapolate, so gaps stay empty. Max pain is shown as a description of open interest and predicts nothing by itself.

## Company figures

- Figures come from filed XBRL facts. The latest filed value is shown, and restatements are listed. Point-in-time views use only what was filed by a date.
- Q4 and most quarterly cash flows are not filed on their own. They are derived by subtracting year-to-date figures and labelled *derived*. EPS is never derived that way.
- Ratios with missing inputs stay missing. Multiples of negative earnings are not shown.
- ROIC is operating income after tax over average debt plus equity minus cash. The Piotroski (2000) score reports how many of nine tests could be run.
- Reverse DCF finds the ten-year growth in free cash flow that justifies today's enterprise value. It answers "what is priced in", not "what is it worth".
- XBRL tags differ between companies, so a line may be blank for some.

## Sentiment indices

The same method is used for every market, and the components are listed in the [data dictionary](DATA_DICTIONARY.md#sentiment-components):

1. Each component is a daily series with a sign: a high value means greed or fear.
2. It becomes a 0-100 score by its rank within its own previous three years, with at least one year needed.
3. The index is the weighted mean of the scores available that day. At least 40% of the weight must be present, and *completeness* is always shown. Missing components are never estimated.

Bands are extreme fear below 20, fear below 40, neutral to 60, greed to 80, extreme greed above. *Agreement* is 1 when components say the same thing and 0 when they are at opposite extremes. *Effective components* corrects for components that move together.

Weights are judgement, not fitted. A score is relative to the last three years, so 80 in a calm period is not 80 in a wild one. The index describes conditions; our test found [no added power to predict Bitcoin](MODEL_VALIDATION.md#sentiment-against-momentum).

## Breadth and divergence

Crypto breadth is the share of a fixed, listed universe above its moving averages, at new highs or lows, and rising. The universe is today's survivors, so older breadth looks better than it was. Divergence checks state their rule and evidence. They are prompts for research.

## Language

Tone counts words from a short list written for this project, with rules for negation and phrases such as "losses narrowed". The score is (positive − negative) / (positive + negative + 1). It measures wording, not truth. Filing comparisons rank words by log-odds with an informative prior (Monroe et al. 2008), which is stable for rare words; new sentences are those with no close match by embedding similarity. Guidance is found by pattern and quoted as written.

## Data treatment

Nothing is filled, smoothed or dropped silently. Duplicated timestamps keep the last value and are counted. Outliers are flagged at 12 robust standard deviations and kept. Slower series are carried forward only for as long as their release schedule explains, and Tuesday futures positions are dated Friday, when they become public.
