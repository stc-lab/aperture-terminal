"""Composition root: builds every service once and owns startup, background work and shutdown."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import suppress

import psutil

from . import machine
from .config import Credentials, Settings, configure_logging
from .core.errors import ApertureError, NotFound
from .core.schemas import utcnow
from .nlp.documents import DocumentIndex
from .nlp.embeddings import Embedder
from .providers.catalog import build_providers, seeds
from .services.alerts import AlertService
from .services.company import CompanyService
from .services.live import LiveHub
from .services.market import MarketService
from .services.news import NewsService
from .services.portfolio import PortfolioService
from .services.sentiment import SentimentService
from .storage.safety import open_app, open_market

log = logging.getLogger(__name__)
CATALOG_VERSION = 1


class Terminal:
    def __init__(self, settings: Settings | None = None, transport=None):
        self.settings = settings or Settings()
        self.credentials = Credentials(self.settings.home)
        configure_logging(self.credentials)
        self.store, notes = open_market(self.settings.home, self.settings.duckdb_memory_mb, machine.threads())
        try:
            self.app, more = open_app(self.settings.home)
        except BaseException:
            self.store.close()
            raise
        self.settings.contact = self.settings.contact or self.app.get("settings", "contact", "")
        self.transport = transport  # tests replace the network with this
        self.providers = build_providers(self.settings, self.credentials, transport)
        self.app.save_instruments(seeds(), rank=1)
        self.providers.disabled |= set(self.app.get("settings", "disabled", []))
        self.market = MarketService(self.store, self.app, self.providers)
        self.live = LiveHub(self.market)
        self.news = NewsService(self.app, self.providers)
        self.embedder = Embedder(self.settings.home / "models", self.settings.offline)
        self.docs = DocumentIndex(self.app, self.embedder)
        self.sentiment = SentimentService(self.market)
        self.portfolio = PortfolioService(self.app, self.market)
        self.company = CompanyService(self)
        self.alerts = AlertService(self.app, self)
        self.heavy = machine.Gate(self.settings.cpu_workers, self.release_memory)  # admits model fitting and other heavy work
        self.started = time.time()
        self.boot_notes: list[str] = [*notes, *more]
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        from . import functions
        from .extensions import load_extensions

        functions.load_all()
        load_extensions(self)
        self._tasks = [asyncio.create_task(self.sync_universe(), name="universe"), asyncio.create_task(self.alerts.loop(), name="alerts"), asyncio.create_task(self._housekeeping(), name="housekeeping")]

    async def sync_universe(self, force: bool = False) -> None:
        """Load the US listed universe weekly. The terminal works without it; only equity lookup is limited."""
        sync = await asyncio.to_thread(self.store.last_sync, "universe")
        if sync and not force and (utcnow().replace(tzinfo=None) - sync[1]).days < 7:
            return
        try:
            machine.need_space(self.settings.home, 50, "the US listings were not loaded")
            items = await self.providers["opendata"].equity_universe()
        except (ApertureError, KeyError, ValueError, IndexError) as exc:
            self.boot_notes.append(f"US listings not loaded: {exc}")
            log.warning("equity universe unavailable: %s", exc)
            return
        await asyncio.to_thread(self.app.replace_equity_universe, items)
        await asyncio.to_thread(self.company.seed_graph, items)
        await asyncio.to_thread(self.news.tagger.reload)
        await asyncio.to_thread(self.store.mark_sync, "universe", "opendata", str(len(items)))
        log.info("loaded %d US listings", len(items))

    async def command(self, line: str, context: str = "") -> dict:
        """Read a command line. On the first start, a name not yet known waits for the US listings before it is called unknown."""
        from .functions.command import parse

        missed = False

        def resolve(symbol: str):
            nonlocal missed
            try:
                return self.market.resolve(symbol)
            except NotFound:
                missed = True
                raise

        loading = next((x for x in self._tasks if x.get_name() == "universe" and not x.done()), None)
        try:
            found = parse(line, resolve, context)
        except ApertureError:
            if not (missed and loading):
                raise
        else:
            if not (missed and loading):
                return found
        await asyncio.wait([loading], timeout=30)
        return parse(line, resolve, context)

    def memory_mb(self) -> float:
        return psutil.Process(os.getpid()).memory_info().rss / 2**20

    async def _housekeeping(self) -> None:
        released = 0.0
        while True:
            await asyncio.sleep(15)
            self.embedder.unload_if_idle()
            self.heavy.others_cpu = self.others_cpu()
            used, free = self.memory_mb(), self.heavy.free_mb()
            short = free is not None and free < 2 * machine.NEED_MB
            if (used > self.settings.memory_budget_mb or short) and time.monotonic() - released > 120:
                log.warning("dropping caches: %.0f MB in use, %s MB free on this computer", used, "unknown" if free is None else round(free))
                self.release_memory()
                released = time.monotonic()
            self.heavy._freed.set()  # the limit may have risen

    def others_cpu(self) -> float:
        """Share of the processor that other programs used since the last call."""
        if machine.IN_BROWSER:
            return 0.0
        self._process = getattr(self, "_process", None) or psutil.Process(os.getpid())
        return max(0.0, psutil.cpu_percent() - self._process.cpu_percent() / (psutil.cpu_count() or 1)) / 100

    def release_memory(self) -> None:
        import gc

        self.embedder.unload_if_idle(force=True)
        self.sentiment._cache.clear()
        self.sentiment._breadth = None
        self.market._memory.clear()
        self.providers["opendata"]._cache.clear()
        gc.collect()

    async def close(self) -> None:
        for t in self._tasks:
            t.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.live.close()
        await self.providers.close()
        self.store.close()
        self.app.close()
