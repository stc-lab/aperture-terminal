"""Machine-learning laboratory."""

from __future__ import annotations

import asyncio
import json

import pandas as pd

from ..analytics import ml
from ..core.errors import ApertureError
from ..core.schemas import utcnow
from ..services.market import is_difference_series
from .base import Param, View, chart, col, function, jsonable, kv, line, plot, table, text


@function("ML", "Model Laboratory", "Machine learning", "Walk-forward competition between simple and complex models", [
    Param("symbol", "symbol", "BTC", "Security"), Param("task", "choice", "volatility", "Predict", ("volatility", "return", "direction")), Param("horizon", "int", 5, "Horizon, bars", lo=1, hi=60), Param("models", "str", "", "Models (blank = all)"), Param("folds", "int", 6, "Folds", lo=2, hi=20), Param("cost", "float", 10, "Cost bp", lo=0, hi=500), Param("extra", "symbols", None, "Extra feature series", advanced=True), Param("min_train", "int", 500, "First training rows", lo=200, hi=3000, advanced=True)], aliases=("LAB",))
async def ml_fn(ctx, symbol, task, horizon, models, folds, cost, extra, min_train) -> View:
    h = await ctx.market.history(symbol)
    if h.frequency != "daily" or is_difference_series(h.inst):
        raise ApertureError("The laboratory needs daily prices of a tradable series")
    if not h.persistable:
        raise ApertureError("This source's terms prohibit using its data to train models")
    side, prov = None, [h.provenance]
    if extra:
        hs = [await ctx.market.history(s) for s in extra[:5]]
        if any(not x.persistable for x in hs):
            raise ApertureError("An extra series comes from a source whose terms prohibit model training")
        side = pd.concat({x.inst.symbol: x.close for x in hs}, axis=1).sort_index()
        prov += [x.provenance for x in hs]
    chosen = [m for m in models.lower().replace(",", " ").split()] or None
    async with ctx.heavy:
        r = await asyncio.to_thread(ml.compete, h.df, task, horizon, chosen, folds, min_train, cost, side)
    config = {"symbol": h.inst.symbol, "task": task, "horizon": horizon, "models": chosen or list(ml.MODELS), "folds": folds, "cost_bp": cost, "extra": extra, "min_train": min_train, "seed": r["seed"], "params": {m: ml.MODELS[m].params for m in (chosen or ml.MODELS)}}
    key = ctx.app.write("INSERT INTO experiments(at, kind, config, dataset_hash, result) VALUES (?,?,?,?,?)", (utcnow().isoformat(), "ml", json.dumps(config), r["dataset_hash"], json.dumps(jsonable(r["rows"]))))
    v = View(f"{h.inst.symbol} Model Laboratory: {horizon}-bar {task}", symbol=h.inst.symbol).source(*prov).warn(*h.warnings)
    better = [x for x in r["rows"] if x["id"] != "baseline" and x["r2_oos"] > 0 and x["dm_p"] < 0.05]
    v.add(text(f"{', '.join(x['model'] for x in better)} beat{'s' if len(better) == 1 else ''} the naive baseline out of sample at the 5% level ({len(r['rows']) - 1} models were tried, so discount this accordingly)." if better else "No model beat the naive baseline out of sample at the 5% level. That is the usual result for liquid markets.", "Verdict", "good" if better else ""))
    base = [col("model", "Model"), col("family", "Family"), col("rmse", "RMSE", "num5"), col("mae", "MAE", "num5"), col("r2_oos", "OOS R² vs baseline", "chgpct"), col("dm_p", "DM p", "num2"), col("stability", "Fold instability", "num2"), col("seconds", "Seconds", "num1")]
    if task != "volatility":
        base[6:6] = [col("hit", "Hit rate", "pct"), col("hit_p", "p vs majority", "num2"), col("precision", "Precision", "pct"), col("recall", "Recall", "pct"), col("strategy", "Long/flat after cost", "chgpct"), col("strategy_dd", "Its drawdown", "chgpct")]
    v.add(table(base, r["rows"], f"{r['n_test']} non-overlapping out-of-sample predictions"))
    v.add(chart([line(k, s) for k, s in r["curves"].items()], "Volatility forecasts and outcome, annualised %" if task == "volatility" else "Growth of 1, long or flat, after costs"))
    v.add(plot([{"name": "Error increase when shuffled", "kind": "bar", "x": [k for k, _ in r["importance"][:12]], "y": [x for _, x in r["importance"][:12]]}], "Permutation importance on the last test block", height=180))
    if r["calibration"]:
        v.add(plot([{"name": "Perfect", "kind": "line", "x": [0, 1], "y": [0, 1]}, *({"name": n, "kind": "line", "x": [p[0] for p in pts], "y": [p[1] for p in pts]} for n, pts in r["calibration"].items() if len(pts) > 1)], "Calibration", "predicted probability", "observed"))
    v.add(kv([("First training window", f"{r['train'][0]:%d %b %Y} to {r['train'][1]:%d %b %Y}"), ("Test period", f"{r['test'][0]:%d %b %Y} to {r['test'][1]:%d %b %Y}"), ("Validation", f"{folds} expanding folds, {horizon}-bar purge"), ("Features", len(r["features"]), "int"), ("Seed", r["seed"], "int0"), ("Dataset hash", r["dataset_hash"]), ("Experiment", f"#{key}")], "Reproducibility", 3))
    return v.warn("Past out-of-sample accuracy does not promise future accuracy")


@function("EXPT", "Experiment Log", "Machine learning", "Every laboratory run with its configuration and dataset hash", aliases=("EXPERIMENTS",))
async def expt(ctx) -> View:
    rows = []
    for r in ctx.app.query("SELECT * FROM experiments ORDER BY id DESC LIMIT 100"):
        c, res = json.loads(r["config"]), json.loads(r["result"])
        best = max((x for x in res if x["id"] != "baseline"), key=lambda x: x["r2_oos"] if x["r2_oos"] is not None else -9, default=None)
        rows.append({"id": r["id"], "at": r["at"], "what": f"{c['symbol']} {c['task']} h={c['horizon']}", "best": best["model"] if best else "", "r2": best["r2_oos"] if best else None, "p": best["dm_p"] if best else None, "hash": r["dataset_hash"], "go": "rerun", "cmd": f"{c['symbol']} ML {c['task']} horizon={c['horizon']} folds={c['folds']}"})
    if not rows:
        return View("Experiment Log").add(text("No experiments yet. Try: BTC ML volatility"))
    return View("Experiment Log").add(table([col("id", "#", "int"), col("at", "Run", "datetime"), col("what", "Setup"), col("best", "Best model"), col("r2", "OOS R²", "chgpct"), col("p", "DM p", "num2"), col("hash", "Dataset"), col("go", "", link="{cmd}")], rows)).warn(f"{len(rows)} runs logged. The more configurations tried, the more likely one looks good by luck.")
