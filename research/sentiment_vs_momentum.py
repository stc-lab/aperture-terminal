"""Does the crypto sentiment index say anything about later Bitcoin returns that plain momentum does not?

The index is itself built partly from momentum and volatility, so the fair question is incremental: a regression of
the next h days' return on both, with Newey-West errors because the return windows overlap.
"""

import numpy as np
import pandas as pd
from aperture.analytics.statistics import ols
from common import experiment


@experiment
async def main(t):
    x = await t.sentiment.index("CRYPTO")
    score, price = x["index"].dropna(), x["target"].dropna()
    rows = []
    mom = price.pct_change(20)
    for h in (5, 20, 60):
        fwd = np.log(price.shift(-h) / price)
        d = pd.concat({"y": fwd, "sentiment": score, "momentum": mom}, axis=1).dropna()
        z = (d - d.mean()) / d.std()
        fit = ols(z["y"], z[["sentiment", "momentum"]], h)
        q = d.groupby(pd.qcut(d["sentiment"], 5, labels=False))["y"].mean()
        rows.append({"horizon_days": h, "n": len(d), "independent_windows": len(d) // h, "corr_sentiment": round(d["y"].corr(d["sentiment"]), 3), "corr_momentum": round(d["y"].corr(d["momentum"]), 3),
                     "beta_sentiment": round(float(fit["params"]["sentiment"]), 3), "p_sentiment": round(float(fit["p"]["sentiment"]), 3), "p_momentum": round(float(fit["p"]["momentum"]), 3),
                     "mean_forward_return_by_sentiment_fifth": [round(float(v), 4) for v in q]})
    return {"components_missing": list(x["errors"].values()), "overlap_with_momentum": round(score.corr(mom.reindex(score.index)), 3), "from": score.index[0].date(), "to": score.index[-1].date(), "rows": rows}
