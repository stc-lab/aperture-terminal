"""Finished views for the light edition, which has no engine in the page.

    python -m aperture.browser.lite DATA_DIR

The ordinary functions run here, once a night, and their results are saved as small JSON files. The network layer refuses every
source whose licence does not allow republishing, so such data cannot end up in a file. A view that fails is left out and reported.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import sys
import tempfile
from pathlib import Path

import httpx

from ..api.server import jsonable, payload
from ..config import Settings
from ..core.errors import ApertureError
from ..core.http import FetchRefused
from ..core.schemas import utcnow
from ..functions.base import View, table
from ..functions.macro import WORLD
from ..functions.markets import COLUMNS, gather, snapshot
from ..terminal import Terminal

MAY_REPUBLISH = {"public-domain", "open", "attribution"}
BOARD = {
    "Currencies": ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD", "USDCNY", "USDINR", "USDMXN", "EURGBP"],
    "Commodities": ["BRENT", "WTI", "NATGAS", "GOLD"],
    "Shares and volatility": ["SPX", "CAPE", "VIX", "OFRFSI", "CFNG"],
    "Interest rates": ["US3M", "US2Y", "US10Y", "US30Y", "US10YR", "SOFR", "EFFR", "ECBDFR"],
    "US economy": ["USCPI", "USCORECPI", "USUNEMP", "USNFP", "USAHE"],
}
COUNTRIES = ["US", "GB", "DE", "FR", "IT", "ES", "NL", "CH", "SE", "PL", "TR", "JP", "CN", "IN", "KR", "ID", "AU", "CA", "MX", "BR", "ZA", "SA"]
PAGES = [("CRV", {}), ("MMKT", {}), ("AUCT", {}), ("COT", {}), *(("WMAP", {"show": k}) for k in WORLD), *(("ECO", {"country": c}) for c in COUNTRIES)]
DRAWN = {"table", "chart", "plot", "heatmap", "kv", "gauge", "text", "flow", "map", "treemap", "rank"}  # the rest needs the engine


class Republishable(httpx.AsyncBaseTransport):
    """Answers from the site's own copies where there is one, and otherwise asks only sources that may be republished."""

    def __init__(self, data: Path, copies: dict[str, str], inner: httpx.AsyncBaseTransport | None = None):
        self.data, self.copies, self.client, self.hosts = data, copies, httpx.AsyncClient(transport=inner, timeout=60), set()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url in self.copies:
            return httpx.Response(200, content=gzip.decompress((self.data / self.copies[url]).read_bytes()), request=request)
        if request.url.host not in self.hosts:
            raise FetchRefused("its licence does not allow republishing")
        r = await self.client.get(request.url, headers={k: v for k, v in request.headers.items() if k != "host"})
        headers = {k: v for k, v in r.headers.items() if k not in ("content-encoding", "content-length", "transfer-encoding")}
        return httpx.Response(r.status_code, headers=headers, content=r.content, request=request)


def share(bank) -> None:
    """Ask the World Bank once per indicator for every country, since each request takes several seconds."""
    single, shared = bank.panel, {}

    async def panel(indicator: str, countries: list[str], since: int = 1990):
        if not set(countries) <= set(COUNTRIES):
            return await single(indicator, countries, since)
        if (indicator, since) not in shared:
            shared[indicator, since] = asyncio.ensure_future(single(indicator, COUNTRIES, since))
        everyone = await shared[indicator, since]
        return everyone[[c for c in countries if c in everyone]]

    bank.panel = panel


def plain(view: dict) -> dict:
    """Drop what needs the engine: commands behind links, menus and forms."""
    blocks = [b for b in view["blocks"] if b["type"] in DRAWN]
    for b in blocks:
        if b["type"] == "table":
            named = any(c["key"] == "name" for c in b["columns"])  # then the code only takes up a narrow screen
            b["columns"] = [{k: v for k, v in c.items() if k != "link"} for c in b["columns"] if not (named and c["key"] in ("code", "symbol"))]
        b.pop("link", None)
    return view | {"blocks": blocks}


async def build(data: Path, inner: httpx.AsyncBaseTransport | None = None) -> tuple[dict, list[str]]:
    out, failures = data / "lite", []
    out.mkdir(exist_ok=True)
    copies = json.loads((data / "manifest.json").read_text(encoding="utf-8"))["files"]
    net = Republishable(data, copies, inner)

    def save(name: str, body: dict) -> None:
        (out / f"{name}.json").write_text(json.dumps(body, separators=(",", ":"), allow_nan=False), encoding="utf-8")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        term = Terminal(Settings(home=Path(home)), net)
        net.hosts = {h for p in term.providers.items.values() if p.info.redistribution in MAY_REPUBLISH for h in p.hosts}
        share(term.providers["worldbank"])
        await term.start()
        await asyncio.wait([next(t for t in term._tasks if t.get_name() == "universe")])

        async def make(name: str, code: str, params: dict) -> bool:
            try:
                view = plain(await payload(term, code, params))
            except (ApertureError, KeyError, ValueError, IndexError) as exc:
                failures.append(f"{name}: {exc or type(exc).__name__}")
                return False
            save(name, view)
            return True

        board, series, pages, companies = View("Markets"), [], [], []
        for group, symbols in BOARD.items():
            hist, errs = await gather(term, symbols)
            failures += errs
            if hist:
                board.add(table(COLUMNS, [snapshot(h) | {"unit": h.inst.unit} for h in hist], group))
            for h in hist:
                if await make(f"GP.{h.inst.symbol}", "GP", {"symbol": h.inst.id, "study": "SMA:200", "years": 5}):
                    series.append(h.inst.symbol)
        for code, params in PAGES:
            name = ".".join([code, *params.values()])
            if await make(name, code, params):
                pages.append(name)
        for inst in await term.providers["opendata"].equity_universe():
            if any(u.endswith(f"companyfacts/CIK{int(inst.refs.get('sec') or 0):010d}.json") for u in copies) and await make(f"FA.{inst.symbol}", "FA", {"symbol": inst.id}):
                await make(f"DVD.{inst.symbol}", "DVD", {"symbol": inst.id})
                companies.append(inst.symbol)
        if companies:
            screen = await payload(term, "EQS", {})
            rows = {r["symbol"]: r for b in screen["blocks"] if b["type"] == "table" for r in b["rows"]}
            companies = [rows.get(s) or {"symbol": s, "name": term.market.resolve(s).name, "sector": term.market.resolve(s).sector} for s in companies]
        index = jsonable({"generatedAt": utcnow(), "board": board.blocks, "series": series, "pages": pages, "companies": companies,
                          "sources": [{"id": p.info.id, "name": p.info.name, "licence": p.info.licence, "url": p.info.url, "attribution": p.info.attribution}
                                      for p in term.providers.items.values() if p.info.redistribution in MAY_REPUBLISH]})
        save("index", index)
        await term.close()
    await net.client.aclose()
    return index, failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data", type=Path)
    logging.disable(logging.WARNING)
    args = parser.parse_args()
    index, failures = asyncio.run(build(args.data))
    files = list((args.data / "lite").glob("*.json"))
    print(f"Light edition: {len(index['series'])} series, {len(index['pages'])} pages, {len(index['companies'])} companies, {sum(f.stat().st_size for f in files) / 2**20:.1f} MB")
    for f in failures:
        print("  left out:", f, file=sys.stderr)


if __name__ == "__main__":
    main()
