"""Copy the public-domain sources that web pages may not read, for the site to carry.

    python -m aperture.browser.snapshot OUT_DIR [--companies N]

The ordinary connectors make the requests, at their ordinary pace, and what they fetch is recorded. Only works of the US
government and public filings are copied. A source that fails is left out and reported; nothing is filled in.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import httpx

from ..analytics.fundamentals import LINES
from ..config import Credentials, Settings
from ..core.errors import ApertureError
from ..core.schemas import utcnow
from ..providers.catalog import build_providers, seeds

CONCEPTS = {c for line in LINES for c in line.concepts}
FACTS = "https://data.sec.gov/api/xbrl/"
FIELDS = ("start", "end", "val", "form", "fy", "fp", "filed", "accn")
FED = "https://www.federalreserve.gov/feeds/press_all.xml"
SOURCES = ("https://home.treasury.gov/", "https://www.financialresearch.gov/", "https://www.federalreserve.gov/", FACTS)


def trim_facts(raw: bytes) -> bytes:
    """Keep the statement lines the terminal shows. A full file is about 4 MB per company."""
    doc = json.loads(raw)
    kept = {}
    for taxonomy, concepts in doc.get("facts", {}).items():
        kept[taxonomy] = {name: {"label": body.get("label"), "units": {u: [{k: r[k] for k in FIELDS if k in r} for r in rows] for u, rows in body.get("units", {}).items()}}
                          for name, body in concepts.items() if name in CONCEPTS or "StockSplitConversionRatio" in name}
    return json.dumps({"facts": kept}, separators=(",", ":")).encode()


class Recorder(httpx.AsyncBaseTransport):
    def __init__(self, out: Path, inner: httpx.AsyncBaseTransport | None = None):
        self.out, self.files, self.client = out, {}, httpx.AsyncClient(transport=inner, timeout=60)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        r = await self.client.get(request.url, headers={k: v for k, v in request.headers.items() if k != "host"})
        url = str(request.url)
        if r.status_code == 200 and url.startswith(SOURCES):
            name = hashlib.sha256(url.encode()).hexdigest()[:20] + ".gz"
            (self.out / name).write_bytes(gzip.compress(trim_facts(r.content) if url.startswith(FACTS) else r.content, mtime=0))
            self.files[url] = name
        headers = {k: v for k, v in r.headers.items() if k not in ("content-encoding", "content-length", "transfer-encoding")}
        return httpx.Response(r.status_code, headers=headers, content=r.content, request=request)


async def build(out: Path, companies: int | None = None, inner: httpx.AsyncBaseTransport | None = None) -> tuple[dict, list[str]]:
    recorder, failures = Recorder(out, inner), []
    with tempfile.TemporaryDirectory() as home:
        settings = Settings(home=Path(home), contact=os.environ.get("APERTURE_CONTACT", ""))
        p = build_providers(settings, Credentials(settings.home), recorder)

        async def attempt(label: str, job) -> None:
            try:
                await job
            except (ApertureError, KeyError, ValueError) as exc:
                failures.append(f"{label}: {exc or type(exc).__name__}")

        year = utcnow().year
        stress = next(i for i in seeds() if "ofr" in i.refs)
        jobs = [attempt(f"Treasury curve {y}{' real' if real else ''}", p["treasury"].curve(y, real)) for real, first in ((False, 1990), (True, 2003)) for y in range(first, year + 1)]
        jobs += [attempt("OFR stress index", p["ofr"].bars(stress)), attempt("Federal Reserve releases", p["rss"].http.text(FED))]
        try:
            members = [i for i in await p["opendata"].equity_universe() if i.refs.get("sec")]
        except (ApertureError, KeyError, ValueError) as exc:
            members, _ = [], failures.append(f"S&P 500 members: {exc}")
        jobs += [attempt(f"SEC facts {i.symbol}", p["sec"].facts(i.refs["sec"], i.symbol)) for i in members[:companies]]
        await asyncio.gather(*jobs)
        await p.close()
    await recorder.client.aclose()
    now = utcnow().isoformat()
    manifest = {"sources": {s: now for s in SOURCES if any(u.startswith(s) for u in recorder.files)}, "files": dict(sorted(recorder.files.items()))}
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest, failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--companies", type=int, default=None, help="limit the number of companies, for a quick local build")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest, failures = asyncio.run(build(args.out, args.companies))
    size = sum(f.stat().st_size for f in args.out.iterdir()) / 2**20
    print(f"Copied {len(manifest['files'])} files, {size:.1f} MB, from {len(manifest['sources'])} of {len(SOURCES)} sources")
    for f in failures:
        print("  not copied:", f, file=sys.stderr)


if __name__ == "__main__":
    main()
