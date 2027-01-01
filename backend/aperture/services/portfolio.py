"""Manual portfolios. Positions are user data; valuation uses the same market service as everything else."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..core.errors import ApertureError, InsufficientData
from ..core.schemas import AssetClass
from ..storage.app import AppStore
from .market import Frame, MarketService


@dataclass
class Valued:
    rows: list[dict]
    weights: pd.Series
    total: float
    frame: Frame
    returns: pd.Series  # current weights held constant, not the account's actual path


class PortfolioService:
    def __init__(self, app: AppStore, market: MarketService):
        self.app, self.market = app, market

    def names(self) -> list[str]:
        return list(self.app.all("portfolio"))

    def positions(self, name: str) -> list[dict]:
        return self.app.get("portfolio", name.upper(), [])

    def add(self, name: str, symbol: str, quantity: float, cost: float | None) -> None:
        inst = self.market.resolve(symbol)
        if inst.asset_class in (AssetClass.MACRO, AssetClass.RATE) or (inst.asset_class == AssetClass.INDEX):
            raise ApertureError(f"{inst.symbol} is not an investable instrument")
        if quantity == 0:
            raise ApertureError("Quantity must not be zero")
        rows = self.positions(name)
        if len(rows) >= 60:
            raise ApertureError("A portfolio holds at most 60 positions")
        old = next((r for r in rows if r["symbol"] == inst.symbol), None)
        if old:
            total = old["quantity"] + quantity
            if total == 0:
                rows.remove(old)
            else:
                same_side = old["quantity"] * quantity > 0
                if same_side and cost is not None and old["cost"] is not None:
                    old["cost"] = (old["cost"] * old["quantity"] + cost * quantity) / total
                elif same_side and (cost is None) != (old["cost"] is None):
                    old["cost"] = None  # average cost is unknown once either leg is unknown
                elif old["quantity"] * total < 0:
                    old["cost"] = cost  # the position changed side
                old["quantity"] = total
        else:
            rows.append({"symbol": inst.symbol, "quantity": quantity, "cost": cost})
        self.app.put("portfolio", name.upper(), rows)

    def remove(self, name: str, symbol: str) -> None:
        rows = self.positions(name)
        kept = [r for r in rows if r["symbol"].upper() != symbol.upper()]
        if len(kept) == len(rows):
            raise ApertureError(f"{symbol} is not in {name}")
        self.app.put("portfolio", name.upper(), kept)

    async def _to_usd(self, currency: str) -> float:
        if currency in ("USD", ""):
            return 1.0
        return float((await self.market.history(f"{currency}USD")).close.iloc[-1])

    async def value(self, name: str, years: float = 3) -> Valued:
        positions = self.positions(name)
        if not positions:
            raise InsufficientData(f"Portfolio {name.upper()} is empty. Add a position with: PORT {name.upper()} add BTC 0.5 60000")
        frame = await self.market.frame([p["symbol"] for p in positions], years)
        rows, values = [], {}
        for p in positions:
            h = frame.histories.get(p["symbol"])
            if h is None:
                rows.append({**p, "name": "No price available", "last": None, "value": None})
                continue
            fx = await self._to_usd(h.inst.currency) if h.inst.asset_class != AssetClass.FX else await self._to_usd(p["symbol"][3:])
            q = await self.market.quote(h.inst)
            v = p["quantity"] * q.last * fx
            values[p["symbol"]] = v
            prev = q.previous_close
            rows.append({**p, "name": h.inst.name, "asset_class": h.inst.asset_class, "sector": h.inst.sector or h.inst.asset_class, "last": q.last, "value": v,
                         "day": (q.last / prev - 1) if prev else None, "pnl": (q.last - p["cost"]) * p["quantity"] * fx if p["cost"] is not None else None,
                         "pnl_pct": (q.last / p["cost"] - 1) * np.sign(p["quantity"]) if p["cost"] else None, "as_of": q.provenance.observed_at, "freshness": q.provenance.freshness})
        gross, net = sum(abs(v) for v in values.values()), sum(values.values())
        if not values:
            raise InsufficientData("None of the positions could be priced")
        base = net if net > 0.05 * gross else gross  # a near-zero net value would make weights meaningless
        w = pd.Series(values) / base
        for r in rows:
            r["weight"] = float(w[r["symbol"]]) if r["symbol"] in w else None
        r = frame.returns[w.index] @ w
        return Valued(sorted(rows, key=lambda x: -abs(x["value"] or 0)), w, net, frame, r.rename("Portfolio"))
