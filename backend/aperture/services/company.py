"""Company fundamentals, filings and the knowledge graph, all from regulatory sources."""

from __future__ import annotations

import asyncio

import pandas as pd

from ..core.errors import ApertureError, InsufficientData, NotFound
from ..core.schemas import AssetClass, Document, Instrument, Provenance, utcnow


class CompanyService:
    def __init__(self, terminal):
        self.t = terminal
        self._ciks: dict[str, str] | None = None

    @property
    def sec(self):
        return self.t.providers["sec"]

    async def cik(self, inst: Instrument) -> str:
        if inst.asset_class not in (AssetClass.EQUITY, AssetClass.ETF):
            raise ApertureError(f"{inst.symbol} is not a company; this function needs a US-listed equity")
        if "sec" in inst.refs:
            return inst.refs["sec"]
        if self._ciks is None:
            self._ciks = await self.sec.ticker_map()
        found = self._ciks.get(inst.symbol.replace(".", "-"))
        if not found:
            raise NotFound(f"{inst.symbol} is not in the SEC ticker list")
        return found

    async def facts(self, symbol: str) -> tuple[Instrument, pd.DataFrame, Provenance, list[str]]:
        inst = self.t.market.resolve(symbol)
        cik, warnings = await self.cik(inst), []
        key, store = f"facts:{inst.symbol}", self.t.store
        sync = await asyncio.to_thread(store.last_sync, key)
        if not sync or (utcnow().replace(tzinfo=None) - sync[1]).total_seconds() > 12 * 3600:
            try:
                rows = await self.sec.facts(cik, inst.symbol)
                await asyncio.to_thread(store.replace_facts, inst.symbol, rows)
                await asyncio.to_thread(store.mark_sync, key, "sec", str(len(rows)))
                sync = await asyncio.to_thread(store.last_sync, key)
            except NotFound:
                raise
            except ApertureError as exc:
                if not sync:
                    raise
                warnings.append(f"{exc}. Showing facts stored on {sync[1]:%d %b %Y}")
        df = await asyncio.to_thread(store.facts, inst.symbol)
        if df.empty:
            raise InsufficientData(f"No filed facts for {inst.symbol}")
        filed = pd.to_datetime(df["filed"], errors="coerce").max()
        url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=10-K"
        prov = self.sec.provenance(f"XBRL company facts, CIK {cik}", url, filed, fetched="https://data.sec.gov/api/xbrl/companyfacts/")
        return inst, df, prov, warnings

    async def index_filings(self, symbol: str, forms: set[str], limit: int) -> tuple[Instrument, list[str]]:
        """Download, chunk and index recent filings. Returns document ids, newest first."""
        inst = self.t.market.resolve(symbol)
        filings = await self.sec.filings(await self.cik(inst), forms, limit)
        if not filings:
            raise NotFound(f"No {', '.join(sorted(forms))} filings for {inst.symbol}")
        ids = []
        for f in filings:
            doc_id = f"sec:{f['accession']}"
            if not self.t.app.query("SELECT 1 FROM documents WHERE id=?", (doc_id,)):
                text = await self.sec.document(f["url"])
                await asyncio.to_thread(self.t.docs.add, Document(
                    id=doc_id, title=f"{inst.symbol} {f['form']} {f['period'] or f['filed']}", kind=f["form"], text=text, url=f["url"], entity=inst.symbol,
                    period=f["period"], published_at=pd.Timestamp(f["filed"], tz="UTC").to_pydatetime(), provider="sec", licence="Public filing"))
            ids.append(doc_id)
        return inst, ids

    def seed_graph(self, companies: list[Instrument]) -> None:
        """Classification and domicile edges from the instrument master. These are sourced facts, so status is 'verified'."""
        edges = []
        today = utcnow().date().isoformat()
        for i in companies:
            if not i.sector:
                continue
            base = {"src": i.symbol, "src_kind": "company", "source": "opendata.spx_members", "url": "https://github.com/datasets/s-and-p-500-companies", "as_of": today, "confidence": 1.0, "status": "verified"}
            edges += [{**base, "rel": "in_sector", "dst": i.sector, "dst_kind": "sector"}, {**base, "rel": "in_industry", "dst": i.industry, "dst_kind": "industry"},
                      {**base, "rel": "headquartered_in", "dst": i.meta.get("headquarters", ""), "dst_kind": "place"}]
        self.t.app.save_edges([e for e in edges if e["dst"]])

    async def enrich_graph(self, symbol: str) -> list[str]:
        """Add insiders (Form 4), auditor-independent subsidiaries (GLEIF) and co-mentions (news, unverified)."""
        inst = self.t.market.resolve(symbol)
        notes, edges = [], []
        if inst.asset_class == AssetClass.EQUITY:
            try:
                for r in await self.sec.insider(await self.cik(inst), 15):
                    edges.append({"src": r["owner"], "src_kind": "person", "rel": f"insider ({r['role']})" if r["role"] else "insider", "dst": inst.symbol, "dst_kind": "company", "source": "sec.form4",
                                  "url": r["url"], "as_of": r["date"], "confidence": 1.0, "status": "verified"})
            except ApertureError as exc:
                notes.append(str(exc))
            try:
                gleif = self.t.providers["gleif"]
                matches, _ = await gleif.search(inst.name)
                exact = [m for m in matches if m["name"].lower().rstrip(".") == inst.name.lower().rstrip(".") or m["name"].lower().startswith(inst.name.lower())]
                if exact:
                    for c in (await gleif.children(exact[0]["lei"]))[:40]:
                        edges.append({"src": inst.symbol, "src_kind": "company", "rel": "consolidates", "dst": c["name"], "dst_kind": "entity", "source": "gleif", "url": f"https://search.gleif.org/#/record/{c['lei']}",
                                      "as_of": utcnow().date().isoformat(), "confidence": 0.9, "status": "verified (issuer matched by name)"})
            except ApertureError as exc:
                notes.append(str(exc))
        counts: dict[str, int] = {}
        for n in self.t.app.news(inst.id, limit=400):
            for other in n.instruments:
                if other != inst.id:
                    counts[other] = counts.get(other, 0) + 1
        for other, c in counts.items():
            o = self.t.app.instrument(other)
            if o and c >= 2:
                edges.append({"src": inst.symbol, "src_kind": "company", "rel": "co-mentioned with", "dst": o.symbol, "dst_kind": o.asset_class, "source": "news", "url": "", "as_of": utcnow().date().isoformat(),
                              "confidence": round(min(0.6, 0.1 * c), 2), "status": "unverified association"})
        self.t.app.save_edges(edges)
        return notes
