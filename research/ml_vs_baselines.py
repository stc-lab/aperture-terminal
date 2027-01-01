"""Do the laboratory's models beat simple baselines out of sample? Purged walk-forward, real daily data.

Volatility is judged against RiskMetrics EWMA and returns against the training mean. Several tests are run, so the
Holm correction is applied to the Diebold-Mariano p-values.
"""

import asyncio

from aperture.analytics import ml
from common import experiment

MODELS = ["linear", "forest", "boost"]


@experiment
async def main(t):
    rows, data = [], []
    for symbol in ("BTC", "ETH", "WTI", "EURUSD"):
        h = await t.market.history(symbol)
        data.append({"symbol": symbol, "source": h.provenance.provider, "rows": len(h.df), "to": h.df.index[-1].date()})
        for task in ("volatility", "return"):
            r = await asyncio.to_thread(ml.compete, h.df, task, 5, MODELS, 5, 500, 10, None, 2500)
            for x in r["rows"]:
                if x["id"] != "baseline":
                    rows.append({"symbol": symbol, "task": task, "model": x["id"], "n_test": r["n_test"], "r2_vs_baseline": round(x["r2_oos"], 4), "dm_p": round(x["dm_p"], 4), "dataset": r["dataset_hash"]})
    worst = 0.0
    for i, r in enumerate(sorted(rows, key=lambda r: r["dm_p"])):
        worst = max(worst, min(1.0, r["dm_p"] * (len(rows) - i)))
        r["holm_p"] = round(worst, 4)
    better = [r for r in rows if r["r2_vs_baseline"] > 0]
    return {"data": data, "tests": len(rows), "better_than_baseline": len(better), "significant_after_holm": sum(r["holm_p"] < 0.05 for r in better), "significantly_worse": sum(r["holm_p"] < 0.05 for r in rows if r["r2_vs_baseline"] < 0), "rows": rows}
