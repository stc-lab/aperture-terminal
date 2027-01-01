"""Example extension: one chart study and one function. Copy it to the extensions folder, then run EXT to approve it."""

import pandas as pd
from aperture.analytics.technical import Indicator
from aperture.functions.base import Param, View, chart, col, line, table

API_VERSION = 1


def zscore(df: pd.DataFrame, n: int) -> pd.Series:
    """Distance of the close from its own average, in standard deviations. Uses past bars only."""
    c = df["close"]
    return ((c - c.rolling(n).mean()) / c.rolling(n).std()).rename("Z-score")


def register(api):
    api.indicator(Indicator("ZSCORE", "Price z-score", zscore, 50, overlay=False))

    @api.function("STRETCH", "Stretch Monitor", "Research", "How far each security is from its own average", [
        Param("symbols", "symbols", ["BTC", "ETH", "WTI"], "Securities"), Param("window", "int", 50, "Window", lo=10, hi=250)])
    async def stretch(ctx, symbols, window) -> View:
        rows, lines, view = [], [], View("Stretch Monitor")
        for s in symbols:
            h = await ctx.market.history(s)  # sourced, cached and quality-checked
            z = zscore(h.df, window).dropna()
            rows.append({"symbol": h.inst.symbol, "z": z.iloc[-1], "date": z.index[-1]})
            lines.append(line(h.inst.symbol, z.iloc[-500:]))
            view.source(h.provenance)
        return view.add(chart(lines, "Standard deviations from average"), table([col("symbol", "Ticker", link="{symbol} GP"), col("z", "Z-score", "chg2"), col("date", "As of", "date")], rows))
