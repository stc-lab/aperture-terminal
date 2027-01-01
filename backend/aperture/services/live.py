"""Streaming quotes. Only securities that a client is looking at are subscribed upstream."""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections import Counter
from datetime import UTC, datetime

import websockets

from ..core.schemas import Freshness, Provenance, Quote, utcnow
from .market import MarketService

log = logging.getLogger(__name__)


def parse_coinbase(m: dict) -> tuple[str, dict] | None:
    if m.get("type") != "ticker" or "price" not in m:
        return None
    return m["product_id"], {"last": float(m["price"]), "bid": float(m["best_bid"]), "ask": float(m["best_ask"]), "high": float(m["high_24h"]),
                             "low": float(m["low_24h"]), "previous_close": float(m["open_24h"]), "volume": float(m["volume_24h"]),
                             "time": datetime.fromisoformat(m["time"].replace("Z", "+00:00"))}


def parse_kraken(m: dict) -> tuple[str, dict] | None:
    if m.get("channel") != "ticker" or not m.get("data"):
        return None
    d = m["data"][0]
    return d["symbol"], {"last": d["last"], "bid": d["bid"], "ask": d["ask"], "high": d["high"], "low": d["low"], "previous_close": d["last"] - d["change"],
                         "volume": d["volume"], "time": utcnow()}


FEEDS = {
    "coinbase": {"url": "wss://ws-feed.exchange.coinbase.com", "symbol": lambda i: i.refs.get("coinbase"), "parse": parse_coinbase,
                 "message": lambda op, s: {"type": op, "product_ids": s, "channels": ["ticker"]}},
    "kraken": {"url": "wss://ws.kraken.com/v2", "symbol": lambda i: f"{i.symbol}/USD" if "kraken" in i.refs else None, "parse": parse_kraken,
               "message": lambda op, s: {"method": op, "params": {"channel": "ticker", "symbol": s}}},
}


class LiveHub:
    """One upstream socket. Moves to the next exchange after repeated failures, with capped backoff."""

    def __init__(self, market: MarketService, feeds: dict | None = None):
        self.market, self.feeds = market, feeds or FEEDS
        self.wanted: Counter[str] = Counter()
        self.clients: set[asyncio.Queue] = set()
        self.status, self.feed_name, self.reconnects, self.last_error = "idle", next(iter(self.feeds)), 0, ""
        self._task: asyncio.Task | None = None
        self._changed = asyncio.Event()

    def subscribe(self, ids: list[str]) -> list[str]:
        ok = []
        for s in ids:
            inst = self.market.app.instrument(s)
            if inst and any(f["symbol"](inst) for f in self.feeds.values()):
                self.wanted[inst.id] += 1
                ok.append(inst.id)
        self._changed.set()
        if ok and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._run(), name="live-hub")
        return ok

    def unsubscribe(self, ids: list[str]) -> None:
        for i in ids:
            self.wanted[i] -= 1
            if self.wanted[i] <= 0:
                del self.wanted[i]
        self._changed.set()

    def publish(self, message: dict) -> None:
        for q in list(self.clients):
            if q.full():  # a slow client loses the oldest update rather than growing memory
                q.get_nowait()
            q.put_nowait(message)

    async def _run(self) -> None:
        names, failures = list(self.feeds), 0
        while self.wanted:
            self.feed_name = names[(failures // 3) % len(names)]
            feed = self.feeds[self.feed_name]
            self.status = "connecting"
            try:
                async with websockets.connect(feed["url"], open_timeout=10, ping_interval=20, max_size=2**20) as ws:
                    await self._session(ws, feed)
                    failures = 0
            except (OSError, websockets.WebSocketException, TimeoutError) as exc:
                failures += 1
                self.reconnects += 1
                self.last_error = f"{self.feed_name}: {type(exc).__name__}"
            self._set_status("reconnecting" if self.wanted else "idle")
            if self.wanted:
                await asyncio.sleep(min(60, 2 ** min(failures, 6)) * (0.5 + random.random() / 2))
        self._set_status("idle")

    def _set_status(self, status: str) -> None:
        self.status = status
        self.publish({"type": "status", "status": status, "feed": self.feed_name})

    async def _session(self, ws, feed: dict) -> None:
        active: dict[str, str] = {}  # upstream symbol -> instrument id
        reader = asyncio.create_task(ws.recv())
        try:
            while self.wanted:
                target = {s: i for i in self.wanted if (inst := self.market.app.instrument(i)) and (s := feed["symbol"](inst))}
                if add := [s for s in target if s not in active]:
                    await ws.send(json.dumps(feed["message"]("subscribe", add)))
                if drop := [s for s in active if s not in target]:
                    await ws.send(json.dumps(feed["message"]("unsubscribe", drop)))
                active = target
                self._changed.clear()
                changed = asyncio.create_task(self._changed.wait())
                while not changed.done():
                    done, _ = await asyncio.wait({reader, changed}, return_when=asyncio.FIRST_COMPLETED, timeout=45)
                    if not done:
                        raise TimeoutError("feed went silent")
                    if reader in done:
                        self._handle(json.loads(reader.result()), feed, active)
                        reader = asyncio.create_task(ws.recv())
        finally:
            reader.cancel()

    def _handle(self, message: dict, feed: dict, active: dict[str, str]) -> None:
        parsed = feed["parse"](message)
        if not parsed or parsed[0] not in active:
            return
        if self.status != "streaming":
            self._set_status("streaming")
        symbol, t = parsed
        when = t.pop("time").astimezone(UTC)
        q = Quote(instrument_id=active[symbol], **t, provenance=Provenance(provider=self.feed_name, dataset=f"{symbol} ticker stream", url=feed["url"],
                                                                         observed_at=when, freshness=Freshness.STREAMING))
        self.market.live_ticks[q.instrument_id] = q
        self.publish({"type": "tick", "id": q.instrument_id, "last": q.last, "bid": q.bid, "ask": q.ask, "prev": q.previous_close, "volume": q.volume,
                      "t": when.isoformat(), "source": self.feed_name})

    async def close(self) -> None:
        self.wanted.clear()
        self._changed.set()
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
