"""Alert rules, evaluated on a slow timer. An alert fires on a crossing, then waits out a cooldown."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta

import numpy as np

from ..core.errors import ApertureError
from ..core.schemas import AssetClass, utcnow
from ..storage.app import AppStore

log = logging.getLogger(__name__)
METRICS = {"price": "last price", "change": "daily change, %", "volume_z": "volume versus its 60-day mean, standard deviations", "vol": "20-day realised volatility, annualised %",
           "rsi": "14-day RSI", "drawdown": "drawdown from high, %", "stale": "age of latest data, days", "news": "stories in the last 24 hours", "sentiment": "sentiment index score (use the index id, e.g. CRYPTO)"}


class AlertService:
    def __init__(self, app: AppStore, terminal):
        self.app, self.t = app, terminal

    def rules(self) -> dict[str, dict]:
        return self.app.all("alert")

    def add(self, symbol: str, metric: str, op: str, level: float, cooldown_h: float = 12) -> str:
        if metric not in METRICS:
            raise ApertureError(f"Metric must be one of {', '.join(METRICS)}")
        if op not in ("above", "below"):
            raise ApertureError("Condition must be above or below")
        if len(self.rules()) >= 200:
            raise ApertureError("At most 200 alerts")
        if metric != "sentiment":
            symbol = self.t.market.resolve(symbol).symbol
        key = uuid.uuid4().hex[:6]
        self.app.put("alert", key, {"symbol": symbol, "metric": metric, "op": op, "level": level, "cooldown_h": cooldown_h, "enabled": True, "state": None, "last_fired": None, "last_value": None})
        return key

    async def measure(self, symbol: str, metric: str) -> float:
        if metric == "sentiment":
            return float((await self.t.sentiment.index(symbol.upper()))["index"].iloc[-1])
        inst = self.t.market.resolve(symbol)
        if metric == "price":
            return (await self.t.market.quote(inst)).last
        if metric == "change":
            q = await self.t.market.quote(inst)
            if not q.previous_close:
                raise ApertureError("no previous close")
            return (q.last / q.previous_close - 1) * 100
        if metric == "news":
            since = utcnow() - timedelta(hours=24)
            return float(sum(n.published_at > since for n in self.app.news(inst.id)))
        h = await self.t.market.history(inst)
        c = h.close.dropna()
        if metric == "stale":
            return (utcnow().replace(tzinfo=None) - c.index[-1]).total_seconds() / 86400
        if metric == "volume_z":
            v = h.df["volume"].dropna()
            if len(v) < 61:
                raise ApertureError("no volume history")
            return float((v.iloc[-1] - v.iloc[-61:-1].mean()) / v.iloc[-61:-1].std())
        if metric == "vol":
            return float(np.log(c).diff().iloc[-20:].std() * np.sqrt(365 if inst.asset_class == AssetClass.CRYPTO else 252) * 100)
        if metric == "drawdown":
            return float((c.iloc[-1] / c.max() - 1) * 100)
        from ..analytics.technical import rsi
        return float(rsi(c).iloc[-1])

    async def evaluate(self) -> list[dict]:
        fired, now = [], utcnow()
        for key, r in self.rules().items():
            if not r["enabled"]:
                continue
            try:
                value = await self.measure(r["symbol"], r["metric"])
            except (ApertureError, ValueError) as exc:
                self._save(key, error=str(exc)[:200])
                continue
            hit = value > r["level"] if r["op"] == "above" else value < r["level"]
            cooled = not r["last_fired"] or now - datetime.fromisoformat(r["last_fired"]) > timedelta(hours=r["cooldown_h"])
            changes = {"state": hit, "last_value": value, "error": None}
            if hit and not r["state"] and cooled:  # edge-triggered: a condition that stays true does not repeat
                message = f"{r['symbol']} {METRICS[r['metric']].split(',')[0].split(' (')[0]} is {value:,.4g}, {r['op']} your level of {r['level']:,.4g}"
                self.app.write("INSERT INTO alert_events(alert_id, at, message, value) VALUES (?,?,?,?)", (key, now.isoformat(), message, value))
                changes["last_fired"] = now.isoformat()
                fired.append({"type": "alert", "id": key, "message": message, "at": now.isoformat()})
            self._save(key, **changes)
        return fired

    def _save(self, key: str, **changes) -> None:
        current = self.app.get("alert", key)  # re-read: the rule may have been edited or deleted meanwhile
        if current is not None:
            self.app.put("alert", key, {**current, **changes})

    async def loop(self, interval: float = 60) -> None:
        while True:
            await asyncio.sleep(interval)
            if not self.rules():
                continue
            try:
                for event in await self.evaluate():
                    self.t.live.publish(event)
            except Exception:
                log.exception("alert evaluation failed")
