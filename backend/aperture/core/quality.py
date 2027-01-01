"""Data-quality checks. They report; they never repair, fill or drop important values silently."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# Expected spacing between observations, in days, before a series is considered stale.
STALE_AFTER = {"realtime": 1, "daily": 6, "weekly": 21, "monthly": 75, "quarterly": 200, "annual": 800}


@dataclass
class QualityReport:
    rows: int = 0
    first: pd.Timestamp | None = None
    last: pd.Timestamp | None = None
    duplicates: int = 0
    missing: int = 0
    gaps: int = 0
    outliers: list[pd.Timestamp] = field(default_factory=list)
    invalid_bars: int = 0
    future: int = 0
    stale_days: float | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.rows:
            return "EMPTY"
        if self.invalid_bars or self.future:
            return "SUSPECT"
        return "CHECK" if self.issues else "GOOD"


def clean_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Sort by time and keep the last of any duplicated timestamps. Returns (frame, duplicates)."""
    df = df.sort_index(kind="stable")
    dup = int(df.index.duplicated(keep="last").sum())
    return (df[~df.index.duplicated(keep="last")] if dup else df), dup


def inspect(df: pd.DataFrame, frequency: str = "daily", now: pd.Timestamp | None = None,
            duplicates: int = 0, trades_weekends: bool = False) -> QualityReport:
    report = QualityReport(duplicates=duplicates)
    if df.empty:
        report.issues.append("no observations")
        return report
    now = now or pd.Timestamp.now("UTC").tz_localize(None)
    close = df["close"]
    report.rows, report.first, report.last = len(df), df.index[0], df.index[-1]
    report.missing = int(close.isna().sum())
    report.future = int((df.index > now + pd.Timedelta(days=1)).sum())
    if {"open", "high", "low"} <= set(df.columns):
        o, h, lo = df["open"], df["high"], df["low"]
        eps = close.abs() * 1e-9
        bad = (h + eps < pd.concat([o, close, lo], axis=1).max(axis=1)) | (
            lo - eps > pd.concat([o, close, h], axis=1).min(axis=1))
        report.invalid_bars = int((bad & h.notna() & lo.notna()).sum())
    if frequency == "daily" and len(df) > 5:
        limit = 1.5 if trades_weekends else 5.5
        spacing = np.diff(df.index.values).astype("timedelta64[h]").astype(float) / 24
        report.gaps = int((spacing > limit).sum())
    valid = close.dropna()
    if len(valid) > 60 and (valid > 0).all():
        # Robust z-score on log returns against a rolling window, so volatility regimes are respected.
        r = np.log(valid).diff().dropna()
        med = r.rolling(60, min_periods=30).median().bfill()  # the first window also judges the start
        mad = (r - med).abs().rolling(60, min_periods=30).median().bfill() * 1.4826
        z = (r - med).abs() / mad.replace(0, np.nan)
        report.outliers = list(z[z > 12].index[-20:])
    limit = STALE_AFTER.get(frequency, 6)
    age = (now - report.last).total_seconds() / 86400
    if age > limit:
        report.stale_days = round(age, 1)
        report.issues.append(f"stale: last observation is {age:.0f} days old")
    for count, label in ((report.duplicates, "duplicate timestamps (last kept)"), (report.missing, "missing values"),
                         (report.gaps, "unexpected gaps"), (report.invalid_bars, "bars violating low<=open/close<=high"),
                         (report.future, "timestamps in the future"),
                         (len(report.outliers), "extreme returns flagged for review")):
        if count:
            report.issues.append(f"{count} {label}")
    return report


def compare_sources(a: pd.Series, b: pd.Series, tolerance: float = 0.01) -> dict[str, float | int]:
    """Agreement between two sources on their common dates. Neither is altered."""
    joined = pd.concat([a, b], axis=1, join="inner").dropna()
    if joined.empty:
        return {"overlap": 0, "median_abs_diff": float("nan"), "max_abs_diff": float("nan"), "breaches": 0}
    diff = (joined.iloc[:, 0] / joined.iloc[:, 1] - 1).abs()
    return {"overlap": len(joined), "median_abs_diff": float(diff.median()), "max_abs_diff": float(diff.max()),
            "breaches": int((diff > tolerance).sum())}
