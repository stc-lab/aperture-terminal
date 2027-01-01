"""Every function runs on the fake world, survives a total outage, and returns drawable, sourced blocks."""

import json
from datetime import UTC, datetime

import fakeworld
import httpx
import pytest

from aperture.config import Settings
from aperture.core.errors import ApertureError
from aperture.functions import load_all
from aperture.functions.base import FUNCTIONS, jsonable
from aperture.functions.command import parse
from aperture.terminal import Terminal

load_all()
OPTIONAL = {("MMKT", "targetRateFrom"), ("MMKT", "targetRateTo"), ("SEARCH", "similarity"), ("SRCH", "similarity"), ("ALRT", "error"), ("SEARCH", "dense"), ("SRCH", "dense")}  # legitimately blank here
BLOCKS = {"table", "chart", "plot", "heatmap", "kv", "text", "gauge", "menu", "news", "quote", "surface", "graph", "keys", "upload", "treemap", "map", "flow", "rank"}
COMMANDS = {
    "FA": "WDGT FA", "VAL": "WDGT VAL", "EARN": "WDGT EARN consensus=1.5", "FIL": "WDGT FIL", "INS": "WDGT INS", "DVD": "WDGT DVD", "SI": "WDGT SI", "LANG": "WDGT LANG", "THEME": "WDGT THEME count=3", "IDX": "WDGT IDX 2", "FACT": "WDGT FACT", "GUID": "WDGT GUID 2",
    "HOLD": "HOLD 999001", "EQLOAD": "EQLOAD Industrials 1", "COMP": "COMP BTC ETH", "PAIR": "PAIR ETH BTC", "PORT": "PORT MAIN add BTC 1 50", "PRISK": "PRISK", "OPT": "OPT symbols=BTC,ETH,WTI", "MC": "MC BTC 20 paths=300", "GRAPH": "GRAPH WDGT", "DOCDEL": None,
    "ML": "BTC ML volatility models=linear folds=3 min_train=300", "NOTE": "NOTE Title WDGT Some text about widgets", "MODEL": "MODEL", "EVT": "WDGT EVT", "RISK": "ETH RISK bench=BTC", "GP": "GP BTC " + "RSI,MACD,BB:20,SMA:5,ATR,OBV 1", "FNG": "FNG CRYPTO", "LEI": "LEI widgets",
    "RSCH": "RSCH widgets", "SEARCH": "SEARCH widgets", "SRCH": "SRCH widgets", "HELP": "HELP GP", "ALRT": "ALRT add BTC price above 1", "SAVE": "SAVE a BTC GP", "CN": "WDGT CN", "SEAG": "BTC SEAG", "HMM": "BTC HMM", "EXT": "EXT"}


@pytest.fixture(scope="module")
async def world(tmp_path_factory):
    from conftest import no_waiting

    t = Terminal(Settings(home=tmp_path_factory.mktemp("fn"), contact="tests@example.org"), fakeworld.transport())
    no_waiting(t)
    await t.sync_universe()
    p = t.portfolio
    p.add("MAIN", "ETH", 2, 40)
    p.add("MAIN", "WTI", 5, None)
    yield t
    await t.close()


async def run(t, line, context="BTC"):
    c = parse(line, t.market.resolve, context)
    fn = FUNCTIONS[c["code"]]
    return c["code"], await fn.handler(t, **fn.bind(c["params"]))


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize("code", [c for c in FUNCTIONS if COMMANDS.get(c, c)])
async def test_function(world, code):
    got, view = await run(world, COMMANDS.get(code, code))
    assert got == code
    body = json.dumps(jsonable(view.blocks), allow_nan=False)
    assert view.title and view.blocks and len(body) < 3_000_000
    for b in view.blocks:
        assert b["type"] in BLOCKS
        if b["type"] == "table":
            assert all(isinstance(r, dict) for r in b["rows"])
            for c in b["columns"]:
                assert not b["rows"] or any(c["key"] in r for r in b["rows"]) or not c["label"] or (code, c["key"]) in OPTIONAL, f"{code}: column {c['key']} is never filled"
        if b["type"] == "chart":
            for s in b["series"]:
                times = [p[0] for p in s["data"]]
                assert times == sorted(set(times)), f"{code}: {s['name']} is not strictly increasing in time"
        if b["type"] == "menu":
            for i in b["items"]:
                if "AAPL" not in i["command"]:  # a real company, absent from the fake world
                    parse(i["command"], world.market.resolve, "BTC")
    for p in view.provenance:
        assert p.provider and p.licence, code


@pytest.mark.asyncio(loop_scope="module")
async def test_everything_fails_cleanly_when_the_network_is_gone(tmp_path_factory, monkeypatch):
    async def quick(*_):
        return None
    monkeypatch.setattr("aperture.core.http.asyncio.sleep", quick)
    t = Terminal(Settings(home=tmp_path_factory.mktemp("dark")), fakeworld.transport({"*"}))
    await t.sync_universe()
    failed = []
    for code in FUNCTIONS:
        if COMMANDS.get(code, code) is None:
            continue
        try:
            await run(t, COMMANDS.get(code, code))
        except ApertureError as exc:
            failed.append(code)
            assert str(exc) and "Traceback" not in str(exc)
    assert {"GP", "CRV", "N"} <= set(failed) and "OVME" not in failed and "YAS" not in failed
    assert t.boot_notes
    await t.close()


@pytest.mark.asyncio(loop_scope="module")
async def test_financials_reconcile_with_the_filed_figures(world):
    from aperture.analytics import fundamentals as fa

    _, facts, _, _ = await world.company.facts("WDGT")
    q = fa.statement(facts, "quarterly")
    for end in q["table"].columns[1:]:
        assert q["table"].loc["Revenue", end] == pytest.approx(fakeworld.revenue(end))
    full_years = [y for y in {d.year for d in fakeworld.QUARTERS} if sum(d.year == y for d in fakeworld.QUARTERS) == 4]
    assert any(line == "Revenue" and end.month == 12 for line, end in q["derived"])  # Q4 is never filed on its own
    a = fa.statement(facts, "annual")["table"]
    for y in full_years:
        assert a.loc["Revenue", pd_end(y)] == pytest.approx(sum(fakeworld.revenue(d) for d in fakeworld.QUARTERS if d.year == y))
    r = fa.ratios(fa.statement(facts, "annual"))
    assert r.loc["Operating margin"].dropna().iloc[-1] == pytest.approx(0.2)
    assert r.loc["Free cash flow"].iloc[-1] == pytest.approx(a.loc["Revenue"].iloc[-1] * 0.17)
    early = fa.statement(facts, "annual", as_of=f"{full_years[-1]}-06-30")["table"] if len(full_years) > 1 else a
    assert early.columns.max() <= a.columns.max()


def pd_end(y):
    import pandas as pd
    return pd.Timestamp(y, 12, 31)


@pytest.mark.asyncio(loop_scope="module")
async def test_13f_and_form4_parse(world):
    df, f = await world.company.sec.holdings_13f("999001")
    assert df["value"].tolist() == [3_000_000, 1_000_000]
    rows = await world.company.sec.insider("999001")
    assert rows[0]["code"] == "P" and rows[0]["price"] == 50.5 and rows[0]["role"] == "Director"


@pytest.mark.asyncio(loop_scope="module")
async def test_portfolio_arithmetic(world):
    world.portfolio.add("CALC", "BTC", 2, 10)
    world.portfolio.add("CALC", "BTC", 2, 30)  # average cost 20
    x = await world.portfolio.value("CALC")
    row = x.rows[0]
    assert row["quantity"] == 4 and row["cost"] == 20
    assert row["pnl"] == pytest.approx(4 * (row["last"] - 20)) and x.weights.sum() == pytest.approx(1)


@pytest.mark.asyncio(loop_scope="module")
async def test_alert_fires_once_per_crossing(world):
    for k in world.alerts.rules():
        world.app.delete("alert", k)
    world.alerts.add("BTC", "price", "above", 0.0001, 12)
    assert len(await world.alerts.evaluate()) == 1
    assert await world.alerts.evaluate() == []


# -- command grammar ---------------------------------------------------------------------------------------
@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize("line,context,code,params", [
    ("BTC GP", "", "GP", {"symbol": "BTC"}), ("GP BTC", "", "GP", {"symbol": "BTC"}), ("GP", "ETH", "GP", {"symbol": "ETH"}), ("GP 5", "ETH", "GP", {"symbol": "ETH", "years": "5"}), ("btc gp rsi 1", "", "GP", {"symbol": "btc", "study": "rsi", "years": "1"}),
    ("BTC", "", "DES", {"symbol": "BTC"}), ("BTC ETH CORR 1", "", "CORR", {"symbols": ["BTC", "ETH"], "years": "1"}), ("COMP ETH", "BTC", "COMP", {"symbols": ["BTC", "ETH"]}), ("WDGT US Equity FA", "", "FA", {"symbol": "WDGT"}), ("", "", "HOME", {}),
    ("PORT MAIN add BTC 0.5 60000", "", "PORT", {"name": "MAIN", "action": "add", "symbol": "BTC", "quantity": "0.5", "cost": "60000"}), ("PORT add BTC 1", "", "PORT", {"action": "add", "symbol": "BTC", "quantity": "1"}),
    ("ALRT add BTC vol above 80", "", "ALRT", {"action": "add", "symbol": "BTC", "metric": "vol", "op": "above", "level": "80"}), ("FNG CRYPTO", "", "FNG", {"market": "CRYPTO"}), ("SAVE x BTC GP", "", "SAVE", {"name": "x", "command": "BTC GP"}),
    ("HELP GP", "", "HELP", {"topic": "GP"}), ("HOLD Berkshire Hathaway", "", "HOLD", {"manager": "Berkshire Hathaway"}), ("what is a widget", "", "SEARCH", {"query": "what is a widget"}), ("it's broken", "", "SEARCH", {"query": "it's broken"})])
async def test_grammar(world, line, context, code, params):
    got = parse(line, world.market.resolve, context)
    assert (got["code"], got["params"]) == (code, params)


@pytest.mark.asyncio(loop_scope="module")
async def test_bad_input_is_explained(world):
    with pytest.raises(ApertureError, match="did not understand"):
        parse("FNG NONSENSE", world.market.resolve)
    with pytest.raises(ApertureError, match="Unknown security"):
        parse("NOTREAL GP", world.market.resolve)
    with pytest.raises(ApertureError, match="between"):
        await run(world, "GP BTC years=9999")
    with pytest.raises(ApertureError, match="Unknown security"):
        await run(world, "GP NOTREAL", "")


async def test_missing_sec_contact_is_explained_and_never_reads_as_no_trades(world):
    world.providers["sec"].set_contact("")
    try:
        for command in ("INS", "GUID"):
            f = FUNCTIONS[command]
            with pytest.raises(ApertureError, match="SET contact"):
                await f.handler(world, **f.bind({"symbol": "WDGT"}))
        f = FUNCTIONS["SET"]
        with pytest.raises(ApertureError):
            await f.handler(world, **f.bind({"action": "contact", "target": "x\r\nCookie: a@b.example"}))
        view = await f.handler(world, **f.bind({"action": "contact", "target": "desk@example.org"}))
        assert "desk@example.org" not in str(view.blocks)
        f = FUNCTIONS["INS"]
        assert (await f.handler(world, **f.bind({"symbol": "WDGT"}))).blocks[1]["rows"]
    finally:
        world.providers["sec"].set_contact("tests@example.org")


async def test_the_curve_works_before_the_first_trading_day_of_a_year(tmp_path, monkeypatch):
    """The Treasury has no file for a new year until it has traded once."""
    from aperture.functions import rates
    from aperture.providers import official

    world, year = fakeworld.transport(), fakeworld.NOW.year

    async def answer(request):
        if f"/{year}/all" in request.url.path:
            return httpx.Response(404, request=request)
        return await world.handle_async_request(request)

    for module in (official, rates):
        monkeypatch.setattr(module, "utcnow", lambda: datetime(year, 1, 1, 12, tzinfo=UTC))
    t = Terminal(Settings(home=tmp_path), httpx.MockTransport(answer))
    await t.start()
    try:
        view = await FUNCTIONS["CRV"].handler(t, compare=None)
        assert view.blocks and not any("Real curve" in w for w in view.warnings)
    finally:
        await t.close()
