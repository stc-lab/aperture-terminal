"""HTTP, WebSocket, streaming reconnection and extensions."""

import asyncio
import json
import time
from pathlib import Path

import fakeworld
import pytest
import websockets
from fastapi.testclient import TestClient

from aperture.api.server import create_app, read_prices
from aperture.core.errors import ApertureError
from aperture.extensions import approve, load_extensions
from aperture.services.live import LiveHub, parse_coinbase

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/extensions"


@pytest.fixture
def web(settings):
    with TestClient(create_app(settings, fakeworld.transport(), static=False), base_url="http://127.0.0.1:8750") as c:
        yield c


def test_other_sites_cannot_use_the_api(web):
    assert web.get("/api/meta").status_code == 200
    assert web.get("/api/meta", headers={"host": "evil.example"}).status_code == 403  # DNS rebinding
    assert web.get("/api/meta", headers={"origin": "https://evil.example"}).status_code == 403
    assert web.get("/api/meta", headers={"origin": "null"}).status_code == 403
    assert web.post("/api/run/HOME", json={}, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    r = web.get("/api/meta")
    assert "access-control-allow-origin" not in r.headers and "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_run_and_errors(web):
    ok = web.post("/api/run/OVME", json={"params": {"spot": 100}}).json()
    assert ok["blocks"] and ok["params"]["spot"] == 100
    bad = web.post("/api/run/OVME", json={"params": {"spot": "abc"}})
    assert bad.status_code >= 400 and "Spot" in bad.json()["error"]
    assert web.post("/api/run/OVME", json={"params": {"nope": 1}}).status_code >= 400
    assert web.post("/api/run/NOPE", json={}).status_code == 404


def test_report_is_self_contained_escaped_and_sourced(web):
    r = web.post("/api/report", json={"title": "<script>x</script>", "sections": [{"code": "GP", "line": "BTC GP", "params": {"symbol": "BTC"}}, {"code": "CRV", "line": "CRV"}, {"code": "GP", "line": "GP NOPE", "params": {"symbol": "NOPE"}}, {"code": "SAVE", "line": "SAVE a b"}]})
    html = r.text
    assert r.status_code == 200 and "<script" not in html and "src=" not in html
    assert "BTC GP" in html and "<svg" in html and "CC-BY-NC-SA" in html and "Not available" in html and "SAVE a b" not in html


def test_keys_are_write_only(web, settings):
    assert web.post("/api/keys", json={"id": "tiingo", "value": "KEY-abcdef-123456"}).json() == {"configured": True}
    assert web.post("/api/keys", json={"id": "unknown", "value": "x"}).status_code == 404
    for code in ("SET", "HLTH", "DATA"):
        assert "KEY-abcdef" not in web.post(f"/api/run/{code}", json={}).text
    assert "KEY-abcdef" in (settings.home / "credentials.json").read_text()


def test_csv_import_then_use(web):
    rows = "\n".join(f"2025-{m:02d}-{d:02d},{100 + m + d / 10}" for m in range(1, 13) for d in range(1, 29))
    r = web.post("/api/import", params={"symbol": "ukx", "name": "My index"}, content="Date,Close\n" + rows)
    assert r.json()["rows"] == 336
    v = web.post("/api/run/GP", json={"params": {"symbol": "UKX"}}).json()
    assert v["provenance"][0]["provider"] == "user_import"
    assert "101.1" in web.get("/api/export/UKX").text
    assert web.post("/api/import", params={"symbol": "../x"}, content="a").status_code >= 400


def test_ambiguous_csv_is_rejected():
    with pytest.raises(ApertureError, match="ambiguous"):
        read_prices("Date,Close\n03/04/2025,1\n04/04/2025,2\n")
    with pytest.raises(ApertureError, match="close column"):
        read_prices("Date,Foo\n2025-01-01,1\n2025-01-02,1\n")
    with pytest.raises(ApertureError, match="not numbers"):
        read_prices("Date,Close\n2025-01-01,x\n2025-01-02,1\n")
    assert len(read_prices("<DTYYYYMMDD>,<OPEN>,<HIGH>,<LOW>,<CLOSE>,<VOL>\n20250102,1,2,0.5,1.5,10\n20250103,1,2,0.5,1.6,11\n")) == 2


def test_document_upload(web):
    r = web.post("/api/documents", params={"filename": "memo.txt"}, content="Lithium prices may recover. " * 20)
    assert r.json()["chunks"] >= 1
    assert "Lithium" in web.post("/api/run/SRCH", json={"params": {"query": "lithium"}}).text
    assert web.post("/api/documents", params={"filename": "x.exe"}, content=b"MZ").status_code >= 400
    assert web.post("/api/documents", params={"filename": "x.pdf"}, content=b"not a pdf").status_code >= 400


def test_workspaces_round_trip(web):
    web.post("/api/workspaces", json={"name": "Mine", "layout": {"a": 1}})
    assert web.get("/api/workspaces").json() == {"Mine": {"a": 1}}
    web.delete("/api/workspaces/Mine")
    assert web.get("/api/workspaces").json() == {}


def test_browser_socket_checks_origin(web):
    with web.websocket_connect("/ws", headers={"origin": "http://127.0.0.1:8750"}) as ws:
        assert ws.receive_json()["type"] == "status"
    with pytest.raises(Exception), web.websocket_connect("/ws", headers={"origin": "https://evil.example"}) as ws:  # noqa: B017
        ws.receive_json()


# -- streaming ---------------------------------------------------------------------------------------------
def tick(product, price):
    return json.dumps({"type": "ticker", "product_id": product, "price": str(price), "best_bid": str(price - 1), "best_ask": str(price + 1), "high_24h": "120", "low_24h": "90", "open_24h": "100", "volume_24h": "5", "time": "2026-01-05T10:00:00.000000Z"})


async def test_stream_reconnects_and_resubscribes(terminal, monkeypatch):
    sessions = []

    async def exchange(ws):
        sub = json.loads(await ws.recv())
        sessions.append(sub["product_ids"])
        await ws.send(tick(sub["product_ids"][0], 100 + len(sessions)))
        if len(sessions) == 1:
            await ws.close()  # the exchange drops us once
        else:
            await ws.wait_closed()

    monkeypatch.setattr("aperture.services.live.random.random", lambda: 0)
    async with websockets.serve(exchange, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        feeds = {"coinbase": {"url": f"ws://127.0.0.1:{port}", "symbol": lambda i: i.refs.get("coinbase"), "parse": parse_coinbase, "message": lambda op, s: {"type": op, "product_ids": s}}}
        hub, q = LiveHub(terminal.market, feeds), asyncio.Queue(50)
        hub.clients.add(q)
        assert hub.subscribe(["BTC", "WTI"]) == ["crypto:BTC"]
        seen, start = [], time.monotonic()
        while [m["last"] for m in seen if m["type"] == "tick"] != [101, 102] and time.monotonic() - start < 10:
            seen.append(await asyncio.wait_for(q.get(), 10))
        assert [m["last"] for m in seen if m["type"] == "tick"] == [101, 102] and len(sessions) == 2
        assert hub.reconnects >= 1 or "reconnecting" in [m.get("status") for m in seen]
        await hub.close()


async def test_a_slow_browser_does_not_grow_memory(terminal):
    q = asyncio.Queue(5)
    terminal.live.clients.add(q)
    for i in range(100):
        terminal.live.publish({"n": i})
    assert q.qsize() == 5 and q.get_nowait()["n"] == 95


# -- extensions --------------------------------------------------------------------------------------------
EXT = '''API_VERSION = 1
from aperture.functions.base import View, text
def register(api):
    @api.function("{code}", "Test", "Research", "A test extension")
    async def f(ctx):
        return View("Test").add(text("hello"))
'''


async def test_extension_needs_approval_of_its_exact_contents(terminal):
    from aperture.functions.base import FUNCTIONS

    f = terminal.settings.home / "extensions" / "demo.py"
    f.write_text(EXT.format(code="XTESTA"))
    load_extensions(terminal)
    assert "XTESTA" not in FUNCTIONS
    approve(terminal, "demo")
    f.write_text(EXT.format(code="XTESTB"))  # changed after approval
    load_extensions(terminal)
    assert "XTESTB" not in FUNCTIONS and "changed" in terminal.extension_status["demo"]
    approve(terminal, "demo")
    load_extensions(terminal)
    assert terminal.extension_status["demo"] == "loaded" and FUNCTIONS.pop("XTESTB").source == "demo"


async def test_a_broken_extension_is_contained(terminal):
    (terminal.settings.home / "extensions" / "bad.py").write_text("raise RuntimeError('boom')")
    approve(terminal, "bad")
    load_extensions(terminal)
    assert terminal.extension_status["bad"].startswith("failed")


async def test_the_shipped_examples_work(terminal):
    from aperture.analytics.technical import INDICATORS
    from aperture.extensions import load_file
    from aperture.functions.base import FUNCTIONS

    try:
        for f in ("zscore.py", "boe_rate.py"):
            load_file(terminal, EXAMPLES / f)
        view = await FUNCTIONS["STRETCH"].handler(terminal, **FUNCTIONS["STRETCH"].bind({"symbols": ["BTC", "WTI"]}))
        assert len(view.blocks[1]["rows"]) == 2 and view.provenance
        h = await terminal.market.history("BOERATE")
        assert h.close.iloc[-1] == 4.0 and "Open Government" in h.provenance.licence
    finally:
        FUNCTIONS.pop("STRETCH", None)
        INDICATORS.pop("ZSCORE", None)
