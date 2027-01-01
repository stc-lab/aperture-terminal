"""Market-model event study (MacKinlay 1997)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

from ..core.errors import InsufficientData


def event_study(r: pd.Series, bench: pd.Series | None, dates: list[pd.Timestamp], window: tuple[int, int] = (-5, 10), estimation: int = 120, gap: int = 10) -> dict:
    """Average cumulative abnormal return around ``dates``.

    The estimation window ends ``gap`` bars before the event window, so parameters never see the event. A date with
    no bar maps to the next one. Overlapping events are dropped, because their returns are not independent.
    """
    data = (pd.concat([r.rename("r"), bench.rename("m")], axis=1) if bench is not None else r.rename("r").to_frame().assign(m=0.0)).dropna()
    a, b = window
    paths, used, skipped, last = [], [], [], -(10**9)
    for d in sorted(dates):
        i = int(data.index.searchsorted(pd.Timestamp(d)))
        lo = i + a - gap - estimation
        if lo < 0 or i + b >= len(data):
            skipped.append((d, "not enough history around the date"))
            continue
        if i + a <= last:
            skipped.append((d, "overlaps the previous event window"))
            continue
        est = data.iloc[lo:i + a - gap]
        if bench is not None:
            beta, alpha = np.polyfit(est["m"], est["r"], 1)
        else:
            beta, alpha = 0.0, est["r"].mean()  # constant-mean model
        resid = est["r"] - alpha - beta * est["m"]
        win = data.iloc[i + a:i + b + 1]
        paths.append(((win["r"] - alpha - beta * win["m"]).to_numpy(), float(resid.std(ddof=2)), beta))
        used.append(data.index[i])
        last = i + b
    if not paths:
        raise InsufficientData("No event had enough surrounding data")
    ar = np.array([p[0] for p in paths])
    car = ar.cumsum(axis=1)
    n, length = len(ar), ar.shape[1]
    total = car[:, -1]
    scaled = total / (np.array([p[1] for p in paths]) * np.sqrt(length))
    z = scaled.mean() * np.sqrt(n)
    return {"offsets": np.arange(a, b + 1), "caar": car.mean(axis=0), "aar": ar.mean(axis=0), "se": car.std(axis=0, ddof=1) / np.sqrt(n) if n > 1 else np.full(length, np.nan),
            "events": [{"date": u, "car": float(t), "beta": float(p[2])} for u, t, p in zip(used, total, paths, strict=True)], "skipped": skipped, "n": n,
            "patell_z": float(z), "patell_p": float(2 * st.norm.sf(abs(z))),
            "t_p": float(st.ttest_1samp(total, 0).pvalue) if n > 2 else np.nan, "sign_p": float(st.binomtest(int((total > 0).sum()), n).pvalue)}
