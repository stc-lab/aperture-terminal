"""Connectivity, storage, quality and recovery."""

import asyncio
import json
from types import SimpleNamespace

import fakeworld
import httpx
import numpy as np
import pandas as pd
import pytest
from conftest import no_waiting

from aperture.config import Credentials, Settings
from aperture.core import quality
from aperture.core.errors import ApertureError, ProviderError, ProviderUnavailable
from aperture.core.http import HttpClient, RateLimiter
from aperture.storage.market import MarketStore
from aperture.terminal import Terminal


def client(handler, **kw):
    return HttpClient("test", ("api.example",), per_second=1e6, burst=1000, transport=httpx.MockTransport(handler), **kw)


async def test_retries_then_succeeds(no_sleep):
    seen = []

    def handler(r):
        seen.append(1)
        return httpx.Response(503 if len(seen) < 3 else 200, json={"ok": 1})
    c = client(handler)
    assert await c.json("https://api.example/x") == {"ok": 1}
    assert len(seen) == 3 and c.health.state == "OK"


async def test_retry_after_is_respected(no_sleep):
    replies = iter([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200, json={})])
    await client(lambda r: next(replies)).json("https://api.example/x")
    assert 7 in no_sleep


async def test_client_errors_are_not_retried(no_sleep):
    seen = []
    c = client(lambda r: (seen.append(1), httpx.Response(401))[1])
    with pytest.raises(ProviderUnavailable, match="401"):
        await c.get("https://api.example/x")
    assert len(seen) == 1


async def test_circuit_opens_and_stops_calling(no_sleep):
    seen = []
    c = client(lambda r: (seen.append(1), httpx.Response(500))[1], retries=0)
    for _ in range(10):
        with pytest.raises(ProviderUnavailable):
            await c.get("https://api.example/x")
    assert c.health.state == "DOWN" and len(seen) < 10


async def test_only_listed_hosts_can_be_contacted():
    c = client(lambda r: httpx.Response(302, headers={"location": "https://evil.example/steal"}))
    for url in ("https://evil.example/", "http://api.example/", "https://api.example.evil.example/", "file:///etc/passwd"):
        with pytest.raises(ProviderError, match="refusing"):
            await c.get(url)
    with pytest.raises(ProviderError, match="refusing"):
        await c.get("https://api.example/redirects")


async def test_errors_never_contain_the_query_string():
    c = client(lambda r: httpx.Response(403), retries=0)
    with pytest.raises(ProviderUnavailable) as e:
        await c.get("https://api.example/x", {"apikey": "SECRET-VALUE"})
    assert "SECRET" not in str(e.value) and "SECRET" not in c.health.last_error


async def test_rate_limiter_spaces_calls():
    lim, loop = RateLimiter(50, 1), asyncio.get_running_loop()
    start = loop.time()
    await asyncio.gather(*(lim.acquire() for _ in range(11)))
    assert loop.time() - start >= 0.19


# -- quality -----------------------------------------------------------------------------------------------
def test_quality_reports_problems_without_repairing_them():
    idx = pd.date_range("2026-01-01", periods=100)
    df = pd.DataFrame({"open": np.nan, "high": np.nan, "low": np.nan, "close": 100 + np.random.default_rng(0).normal(0, 1, 100), "volume": np.nan}, idx)
    df.iloc[50, 3] = 1000
    dirty = pd.concat([df, df.iloc[[10]]])
    cleaned, dup = quality.clean_frame(dirty)
    assert dup == 1 and cleaned["close"].iloc[50] == 1000  # the outlier is flagged, not removed
    report = quality.inspect(cleaned, "daily", duplicates=dup)
    assert len(report.outliers) >= 1 and report.issues


# -- storage -----------------------------------------------------------------------------------------------
def frame(values, start="2026-01-01"):
    return pd.DataFrame({"close": np.asarray(values, float)}, pd.date_range(start, periods=len(values))).reindex(columns=["open", "high", "low", "close", "volume"])


def test_revisions_are_kept(tmp_path):
    s = MarketStore(tmp_path / "m.duckdb")
    s.upsert_bars("x", "src", frame([1, 2, 3]))
    s.upsert_bars("x", "src", frame([1, 2.5, 3, 4]))
    assert s.bars("x", "src")["close"].tolist() == [1, 2.5, 3, 4]
    rev = s.revisions("x")
    assert len(rev) == 1 and rev[0][2:4] == (2.0, 2.5)
    s.close()


def test_store_survives_restart_and_exports_parquet(tmp_path):
    s = MarketStore(tmp_path / "m.duckdb")
    s.upsert_bars("x", "src", frame(range(10)))
    s.export_parquet("x", tmp_path / "x.parquet")
    s.close()
    s = MarketStore(tmp_path / "m.duckdb")
    assert len(s.bars("x", "src")) == 10 and (tmp_path / "x.parquet").stat().st_size > 0
    s.close()


# -- market service ----------------------------------------------------------------------------------------
async def test_vertical_slice(terminal):
    """Search, resolve, fetch, validate, store and describe, then answer again from local storage."""
    assert terminal.app.search_instruments("bitcoin")[0].symbol == "BTC"
    h = await terminal.market.history("BTC")
    assert h.provenance.provider and h.provenance.licence and h.provenance.observed_at and h.quality.rows == len(h.df)
    assert terminal.store.sources(h.inst.id)
    before = sum(p.http.health.ok for p in terminal.providers.items.values())
    again = await terminal.market.history("BTC")
    assert sum(p.http.health.ok for p in terminal.providers.items.values()) == before
    pd.testing.assert_frame_equal(h.df, again.df, check_freq=False)


async def test_next_source_takes_over_and_is_named(settings, no_sleep):
    t = Terminal(settings, fakeworld.transport({"s3-ap-northeast-1.amazonaws.com"}))
    h = await t.market.history("BTC")
    assert h.provenance.provider in ("coinbase", "kraken") and "binance" not in h.provenance.provider
    await t.close()


async def test_old_data_is_served_as_stale_when_everything_fails(settings, no_sleep):
    t = Terminal(settings, fakeworld.transport())
    await t.market.history("WTI")
    t.store._db.execute("UPDATE sync SET synced_at = synced_at - INTERVAL 30 DAY")
    await t.close()
    t = Terminal(settings, fakeworld.transport({"*"}))
    h = await t.market.history("WTI")
    assert len(h.df) > 100 and any("cannot connect" in w for w in h.warnings)
    with pytest.raises(ProviderError, match="No history"):
        await t.market.history("ETH")
    await t.close()


async def test_simultaneous_requests_download_once(settings):
    calls = []
    inner = fakeworld.transport()

    def handler(r):
        if "vix" in r.url.path:
            calls.append(1)
        return inner.handler(r)
    t = Terminal(settings, httpx.MockTransport(handler))
    await asyncio.gather(*(t.market.history("VIX") for _ in range(8)))
    assert len(calls) == 1
    await t.close()


async def test_rates_and_mixed_calendars_align_on_shared_dates(terminal):
    f = await terminal.market.frame(["BTC", "VIX", "EURUSD"], 2)
    assert f.returns.notna().all().all() and f.returns.index.is_monotonic_increasing
    assert f.returns.index.dayofweek.max() <= 4


async def test_real_time_only_licences_are_never_written_to_disk(settings):
    creds = Credentials(settings.home)
    creds.set("fred", "0" * 32)
    t = Terminal(settings, fakeworld.transport())
    assert t.providers["fred"].info.persist is False
    await t.close()


# -- secrets -----------------------------------------------------------------------------------------------
def test_credentials_are_private_and_redacted(tmp_path, caplog):
    import logging
    import os
    import stat

    from aperture.config import RedactingFilter

    c = Credentials(tmp_path)
    c.set("tiingo", "abcdef1234567890")
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "credentials.json").stat().st_mode) == 0o600
    assert json.loads((tmp_path / "credentials.json").read_text()) and Credentials(tmp_path).get("tiingo") == "abcdef1234567890"
    rec = logging.LogRecord("x", 20, "", 1, "url?token=%s", ("abcdef1234567890",), None)
    RedactingFilter(c).filter(rec)
    assert "abcdef" not in rec.getMessage()


def test_every_dataset_states_its_licence(settings):
    from aperture.functions import load_all
    from aperture.functions.base import FUNCTIONS
    from aperture.providers.catalog import build_providers

    load_all()
    items = build_providers(settings, Credentials(settings.home)).items
    for p in items.values():
        assert p.info.licence and p.info.redistribution and p.info.url, p.id
        assert p.datasets, p.id
        for d in p.datasets:
            assert d.licence and d.name and d.asset_classes, d.id
            for code in d.used_by:
                assert code == "Q" or code in FUNCTIONS, f"{d.id} names unknown function {code}"


def test_home_can_be_moved(tmp_path, monkeypatch):
    monkeypatch.setenv("APERTURE_HOME", str(tmp_path / "elsewhere"))
    assert Settings().home == tmp_path / "elsewhere"


async def test_news_loads_on_a_computer_that_has_just_started(terminal, monkeypatch):
    monkeypatch.setattr("aperture.services.news.time", SimpleNamespace(monotonic=lambda: 5.0))
    terminal.news._last = type(terminal.news)(terminal.app, terminal.providers)._last
    assert await terminal.news.refresh() > 0
    assert await terminal.news.refresh() == 0  # and is not fetched again at once


async def test_blocked_publishers_do_not_pause_the_others(settings, no_sleep):
    t = Terminal(settings, fakeworld.transport({"www.ecb.europa.eu", "www.bankofengland.co.uk", "www.eia.gov", "feeds.content.dowjones.io", "www.ft.com", "www.coindesk.com"}))
    no_waiting(t)
    for _ in range(4):
        items, status = await t.providers["rss"].fetch()
        assert items and status["Federal Reserve"] == "OK" and status["ECB"] != "OK"
    await t.close()


async def test_a_source_that_stopped_updating_gives_way_to_a_current_one(terminal):
    dead = terminal.providers["dbnomics"]
    real = dead.bars

    async def frozen(inst, start):
        r = await real(inst, start)
        r.df = r.df[r.df.index < r.df.index[-1] - pd.Timedelta(days=700)]
        return r
    dead.bars = frozen
    h = await terminal.market.history("USUNEMP")
    assert h.provenance.provider == "bls" and not h.quality.stale_days
    terminal.providers.disabled.add("bls")
    h = await terminal.market.history("USUNEMP")
    assert h.provenance.provider == "dbnomics" and h.quality.stale_days > 600


async def test_a_command_typed_before_the_listings_load_waits_for_them(tmp_path):
    app = Terminal(Settings(home=tmp_path), transport=fakeworld.transport())
    provider, gate = app.providers["opendata"], asyncio.Event()
    fetch = provider.equity_universe

    async def slow():
        await gate.wait()
        return await fetch()

    provider.equity_universe = slow
    await app.start()
    try:
        assert (await app.command("BTC GP"))["params"]["symbol"] == "BTC"  # known names never wait
        asked = [asyncio.create_task(app.command(line)) for line in ("WDGT INS", "WDGT")]
        await asyncio.sleep(0.2)
        assert not any(a.done() for a in asked)
        gate.set()
        assert [a["code"] for a in await asyncio.gather(*asked)] == ["INS", "DES"]
        with pytest.raises(ApertureError, match="Unknown security"):
            await app.command("NOTREAL GP")
    finally:
        await app.close()
