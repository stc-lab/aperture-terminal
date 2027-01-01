"""News collection: fetch on demand, tag, store, group duplicates."""

from __future__ import annotations

import asyncio
import logging
import time

from ..core.errors import ApertureError
from ..core.schemas import Instrument, NewsItem, utcnow
from ..nlp.entities import Tagger, cluster, short_name
from ..providers.base import ProviderSet
from ..storage.app import AppStore

log = logging.getLogger(__name__)
PATIENCE = 8.0  # seconds a panel waits for the global index before showing what is stored


class NewsService:
    def __init__(self, app: AppStore, providers: ProviderSet):
        self.app, self.providers, self.tagger = app, providers, Tagger(app)
        self._last, self._searched = float("-inf"), {}  # monotonic time starts near zero after a reboot
        self._lock = asyncio.Lock()
        self._pending: set[asyncio.Task] = set()
        self.feed_status: dict[str, str] = {}

    async def refresh(self, max_age: float = 300) -> int:
        async with self._lock:
            if time.monotonic() - self._last < max_age or "rss" in self.providers.disabled:
                return 0
            self._last = time.monotonic()
            items, self.feed_status = await self.providers["rss"].fetch()
            now = utcnow()
            tagged = await asyncio.to_thread(lambda: [self.tagger.tag(n) for n in items if n.published_at <= now])
            await asyncio.to_thread(self.app.prune_news)
            return await asyncio.to_thread(self.app.save_news, tagged)

    async def about(self, inst: Instrument) -> list[str]:
        """Search the global index for one security. Returns warnings; stories go to the store."""
        if time.monotonic() - self._searched.get(inst.id, -1e9) < 900 or "gdelt" in self.providers.disabled:
            return []
        self._searched[inst.id] = time.monotonic()
        search = asyncio.create_task(self._search(inst))
        done, _ = await asyncio.wait({search}, timeout=PATIENCE)
        if done:
            return search.result()
        self._pending.add(search)  # keep it alive; its stories are stored when it ends
        search.add_done_callback(self._pending.discard)
        return ["gdelt: slow to answer. Its stories will appear when you refresh."]

    async def _search(self, inst: Instrument) -> list[str]:
        name = short_name(inst.name)
        try:
            items = await self.providers["gdelt"].articles(f'"{name}"' if len(name) > 4 else f'"{name}" "{inst.symbol}"')
        except ApertureError as exc:
            return [str(exc)]
        kept = []
        for n in items:
            n = self.tagger.tag(n)
            if name.lower() in n.headline.lower() and inst.id not in n.instruments:
                n.instruments.append(inst.id)
            kept.append(n)
        await asyncio.to_thread(self.app.save_news, kept)
        return []

    def grouped(self, items: list[NewsItem], limit: int = 60) -> list[dict]:
        """One row per event, newest first, listing every outlet that covered it."""
        out = []
        symbols: dict[str, str] = {}
        for group in cluster(items):
            lead = max(group, key=lambda n: (n.source_type in ("official", "regulatory"), -n.published_at.timestamp()))
            for i in lead.instruments:
                if i not in symbols:
                    inst = self.app.instrument(i)
                    symbols[i] = inst.symbol if inst else i
            tones = [n.sentiment for n in group if n.sentiment is not None]
            out.append({"headline": lead.headline, "url": lead.url, "publisher": lead.publisher, "time": max(n.published_at for n in group), "summary": lead.summary, "kind": lead.source_type,
                        "tone": sum(tones) / len(tones) if tones else None, "symbols": [symbols[i] for i in lead.instruments], "topics": [t for t in lead.topics if not t.startswith("event:")],
                        "events": [t[6:] for t in lead.topics if t.startswith("event:")],
                        "others": [{"publisher": n.publisher, "headline": n.headline, "url": n.url, "time": n.published_at} for n in group if n is not lead]})
        return sorted(out, key=lambda r: r["time"], reverse=True)[:limit]
