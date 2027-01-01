"""Browser edition: what the page may read, what the site copies, and how both are labelled."""

import asyncio
import gzip
import json

import fakeworld
import httpx
import pytest

from aperture.browser import snapshot
from aperture.browser.transport import CLOSED, BrowserTransport
from aperture.config import Credentials, Settings
from aperture.core.errors import ProviderUnavailable
from aperture.core.http import FetchRefused
from aperture.providers.catalog import build_providers


class Page:
    """Stands in for the browser: records requests and answers from the fake world."""

    def __init__(self, files=None):
        self.asked, self.files = [], files or {}

    async def fetch(self, url, headers, _seconds):
        self.asked.append((url, headers))
        r = fakeworld.respond(httpx.Request("GET", url))
        return r.status_code, {**r.headers, "content-encoding": "gzip"}, r.content

    async def copy(self, name):
        return self.files[name]


def providers(tmp_path, transport):
    return build_providers(Settings(home=tmp_path), Credentials(tmp_path), transport)


async def test_open_sources_are_read_directly_without_forbidden_headers(tmp_path):
    page = Page()
    p = providers(tmp_path, BrowserTransport(page.fetch, page.copy))
    await p["nyfed"].http.json("https://markets.newyorkfed.org/api/rates/secured/sofr/last/5.json")
    url, headers = page.asked[0]
    assert url.startswith("https://markets.newyorkfed.org/")
    assert not {k.lower() for k in headers} & {"user-agent", "host", "accept-encoding"}


async def test_closed_sources_explain_themselves_and_are_never_contacted(tmp_path):
    page = Page()
    p = providers(tmp_path, BrowserTransport(page.fetch, page.copy))
    with pytest.raises(ProviderUnavailable, match="does not let web pages read its yield curve.*installed version"):
        await p["treasury"].curve(2026)
    with pytest.raises(ProviderUnavailable, match="SEC does not let web pages read financial statements"):
        await p["sec"].facts("999001", "WDGT")
    assert page.asked == []
    assert p["ofr"].closed and not p["treasury"].closed and not p["sec"].closed  # part of each of these still works


async def test_unreadable_source_is_reported_without_guessing_the_reason(tmp_path):
    async def refuse(*_):
        raise FetchRefused("the network failed, or the source does not accept web pages")
    p = providers(tmp_path, BrowserTransport(refuse, Page().copy))
    with pytest.raises(ProviderUnavailable, match="network failed, or the source does not accept"):
        await p["nyfed"].http.json("https://markets.newyorkfed.org/x")


async def test_slow_source_times_out():
    async def hang(*_):
        await asyncio.sleep(10)
    request = httpx.Request("GET", "https://example.org/", extensions={"timeout": {"read": 0.01}})
    with pytest.raises(httpx.ReadTimeout):
        await BrowserTransport(hang, Page().copy).handle_async_request(request)


async def test_site_copy_is_used_and_labelled(tmp_path, monkeypatch):
    monkeypatch.setattr("aperture.core.http.RateLimiter.acquire", lambda self: asyncio.sleep(0))
    monkeypatch.setenv("APERTURE_CONTACT", "tests@example.org")
    out = tmp_path / "data"
    out.mkdir()
    manifest, failures = await snapshot.build(out, inner=fakeworld.transport())
    assert not [f for f in failures if "Treasury" in f or "OFR" in f or "WDGT" in f], failures
    assert manifest == json.loads((out / "manifest.json").read_text())
    assert all(u.startswith(snapshot.SOURCES) for u in manifest["files"]), "only public-domain sources may be copied"
    assert set(manifest["sources"]) <= set(CLOSED), "sources that browsers can read must be read directly"

    page = Page({f.name: f.read_bytes() for f in out.glob("*.gz")})
    transport = BrowserTransport(page.fetch, page.copy, manifest)
    p = providers(tmp_path, transport)
    curve = await p["treasury"].curve(2026)
    assert len(curve) and page.asked == []
    prov = p["treasury"].provenance("curve", "https://home.treasury.gov/x", curve.index[-1], note="Par yields")
    assert prov.note.startswith("Par yields. Read from this site's copy of the source, made ")
    assert prov.retrieved_at == transport.copied_at("https://home.treasury.gov/")
    direct = p["treasury"].provenance("auctions", "https://api.fiscaldata.treasury.gov/x")
    assert "copy" not in direct.note


async def test_trimmed_company_facts_keep_every_statement_line(tmp_path):
    raw = json.dumps(fakeworld.company_facts()).encode()
    trimmed = json.loads(snapshot.trim_facts(raw))
    before = {c for t in json.loads(raw)["facts"].values() for c in t}
    after = {c for t in trimmed["facts"].values() for c in t}
    assert after == {c for c in before if c in snapshot.CONCEPTS or "StockSplitConversionRatio" in c}
    page = Page({"f.gz": gzip.compress(snapshot.trim_facts(raw))})
    url = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000999001.json"
    manifest = {"files": {url: "f.gz"}, "sources": {snapshot.FACTS: "2026-01-01T00:00:00+00:00"}}
    p = providers(tmp_path, BrowserTransport(page.fetch, page.copy, manifest))
    copied = await p["sec"].facts("999001", "WDGT")
    q = providers(tmp_path, fakeworld.transport())
    original = [f for f in await q["sec"].facts("999001", "WDGT") if f.concept in after]
    assert copied == original


async def test_server_edition_never_mentions_copies(tmp_path):
    p = providers(tmp_path, fakeworld.transport())
    assert p["treasury"].provenance("curve", "https://home.treasury.gov/x").note == ""
    assert not p["ofr"].closed
