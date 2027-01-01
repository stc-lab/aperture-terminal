"""Light edition: the nightly views hold only republishable data, need no engine, and report what is missing."""

import asyncio
import json

import fakeworld
import httpx
import pytest

from aperture.browser import lite, snapshot
from aperture.core.http import FetchRefused


@pytest.fixture
async def data(tmp_path, monkeypatch):
    monkeypatch.setattr("aperture.core.http.RateLimiter.acquire", lambda self: asyncio.sleep(0))
    monkeypatch.setenv("APERTURE_CONTACT", "tests@example.org")
    await snapshot.build(tmp_path, inner=fakeworld.transport())
    return tmp_path


async def test_nightly_views_are_complete_and_republishable(data):
    asked = []

    def world(request):
        asked.append(request.url.host)
        return fakeworld.respond(request)

    index, failures = await lite.build(data, httpx.MockTransport(world))
    files = {f.stem: json.loads(f.read_text()) for f in (data / "lite").glob("*.json")}
    assert index["companies"] and {"CRV", "MMKT", "ECO.US", "ECO.GB"} <= set(index["pages"]), failures
    for name in [*index["pages"], *(f"GP.{s}" for s in index["series"]), *(f"FA.{c['symbol']}" for c in index["companies"])]:
        assert files[name]["blocks"], name
    assert not set(asked) & {"api.exchange.coinbase.com", "api.kraken.com", "www.okx.com", "www.deribit.com", "cdn.finra.org", "s3-ap-northeast-1.amazonaws.com"}
    allowed = {s["id"] for s in index["sources"]}
    assert not allowed & {"coinbase", "kraken", "binance_archive", "deribit", "finra", "tiingo", "fred"}
    for name, v in files.items():
        if name != "index":
            assert v["provenance"] and {p["provider"] for p in v["provenance"]} <= allowed, name
            assert {b["type"] for b in v["blocks"]} <= lite.DRAWN
            assert not any("link" in c for b in v["blocks"] if b["type"] == "table" for c in b["columns"]), f"{name} has a command the page cannot run"
    symbols = {r["symbol"] for b in index["board"] for r in b["rows"]}
    assert symbols >= set(index["series"]) and not symbols & {"BTC", "ETH"}


async def test_a_source_that_fails_is_left_out_and_reported(data):
    index, failures = await lite.build(data, fakeworld.transport(broken={"markets.newyorkfed.org"}))
    assert "MMKT" not in index["pages"] and "SOFR" not in index["series"]
    assert not (data / "lite/MMKT.json").exists()
    assert any("MMKT" in f for f in failures) and any("SOFR" in f for f in failures)
    assert "CRV" in index["pages"]


async def test_other_sources_are_refused(tmp_path):
    net = lite.Republishable(tmp_path, {}, fakeworld.transport())
    net.hosts = {"api.worldbank.org"}
    with pytest.raises(FetchRefused, match="licence"):
        await net.handle_async_request(httpx.Request("GET", "https://api.kraken.com/0/public/Ticker?pair=XBTUSD"))
