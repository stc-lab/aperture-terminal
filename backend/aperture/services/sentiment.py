"""Loads the inputs each sentiment recipe asks for and caches the result."""

from __future__ import annotations

import asyncio
import time

import pandas as pd

from ..analytics import sentiment_index as si
from ..analytics.breadth import breadth
from ..core.errors import ApertureError, NotFound
from ..core.schemas import AssetClass
from .market import MarketService


class SentimentService:
    def __init__(self, market: MarketService):
        self.market = market
        self._cache: dict[str, tuple[float, dict]] = {}
        self._breadth: tuple[float, tuple] | None = None
        self._lock = asyncio.Lock()

    async def crypto_breadth(self, years: float = 5) -> tuple[pd.DataFrame, pd.DataFrame, list, list[str]]:
        """Breadth of the built-in crypto universe. Constituents are today's list, so older values carry survivorship bias."""
        async with self._lock:
            if self._breadth and time.monotonic() - self._breadth[0] < 1800:
                return self._breadth[1]
            sem = asyncio.Semaphore(5)

            async def one(inst):
                async with sem:
                    try:
                        return await self.market.history(inst)
                    except ApertureError as exc:
                        return exc

            got = await asyncio.gather(*(one(i) for i in self.market.app.instruments(AssetClass.CRYPTO)))
            hist = [h for h in got if not isinstance(h, Exception)]
            if len(hist) < 10:
                raise ApertureError("Crypto breadth needs at least 10 priced coins: " + str(next((e for e in got if isinstance(e, Exception)), "")))
            # Mixing venues would mix volume units, so only the dominant source is used.
            main = pd.Series([h.provenance.provider for h in hist]).mode()[0]
            hist = [h for h in hist if h.provenance.provider == main]
            prices = pd.concat({h.inst.symbol: h.close for h in hist}, axis=1).sort_index()
            volume = pd.concat({h.inst.symbol: h.df["volume"] for h in hist}, axis=1).sort_index()
            cut = prices.index[-1] - pd.Timedelta(days=365.25 * years)
            # A trailing row where most coins are missing is a partial publication day.
            while prices.iloc[-1].notna().mean() < 0.8:
                prices = prices.iloc[:-1]
            volume = volume.reindex(prices.index)
            result = (breadth(prices, volume)[prices.index >= cut], prices, [hist[0].provenance], [str(e) for e in got if isinstance(e, Exception)])
            self._breadth = (time.monotonic(), result)
            return result

    async def index(self, recipe_id: str) -> dict:
        recipe = si.RECIPES.get(recipe_id.upper())
        if recipe is None:
            raise NotFound(f"Sentiment index must be one of {', '.join(si.RECIPES)}")
        hit = self._cache.get(recipe.id)
        if hit and time.monotonic() - hit[0] < 1800:
            return hit[1]
        needs = {n for c in recipe.components for n in c.needs} | ({recipe.target} if recipe.target else set())
        data, prov, errors = {}, [], {}

        async def load(key: str):
            try:
                if key in ("@above50", "@up_volume"):
                    table, _, p, _ = await self.crypto_breadth()
                    data[key] = table[key[1:]]
                    prov.extend(p)
                elif key.startswith("@cot:"):
                    df, p = await self.market.providers["cftc"].positions(key[5:])
                    s = df["noncommercial"] / df["open_interest"]
                    s.index = s.index + pd.Timedelta(days=3)  # Tuesday positions are only public on Friday
                    data[key] = s.resample("D").ffill(limit=10)
                    prov.append(p)
                else:
                    h = await self.market.history(key)
                    if h.frequency == "daily":
                        data[key] = h.close
                        prov.append(h.provenance)
                    else:
                        errors[key] = f"{key}: only {h.frequency} data available"
            except ApertureError as exc:
                errors[key] = str(exc)

        await asyncio.gather(*(load(k) for k in needs))
        try:
            result = await asyncio.to_thread(si.compute, recipe, data)
        except ApertureError as exc:
            raise type(exc)(f"{exc} " + "; ".join(list(errors.values())[:2])) from exc
        result |= {"recipe": recipe, "provenance": prov, "errors": errors, "target": data.get(recipe.target)}
        self._cache[recipe.id] = (time.monotonic(), result)
        return result
