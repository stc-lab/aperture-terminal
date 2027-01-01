"""Document search, knowledge graph and entity lookup."""

from __future__ import annotations

import asyncio
import hashlib

from ..config import HERE
from ..core.errors import NotFound
from ..core.schemas import AssetClass, Document, utcnow
from .base import FUNCTIONS, Param, View, col, function, kv, menu, table, text

UPLOAD = {"type": "upload", "title": f"Add your own PDF, HTML or text file. It stays {HERE}.", "accept": ".pdf,.htm,.html,.txt,.md", "endpoint": "/api/documents", "fields": [{"name": "entity", "label": "Company (optional)"}]}


@function("SEARCH", "Search", "Research", "Securities, functions, datasets, news and documents in one place", [Param("query", "str", "", "Search", rest=True)], aliases=("FIND", "SECF"))
async def search(ctx, query) -> View:
    if not query:
        return View("Search").add(text("Type any words: a company, a currency, a dataset or a question."))
    q = query.lower()
    v = View(f"Search: {query}")
    inst = ctx.app.search_instruments(query, 25)
    if inst:
        v.add(table([col("symbol", "Ticker", link="{symbol} DES"), col("name", "Name"), col("asset_class", "Class"), col("exchange", "Exchange"), col("sector", "Sector")], [i.model_dump(include={"symbol", "name", "asset_class", "exchange", "sector"}) for i in inst], "Securities"))
    fns = [f for f in FUNCTIONS.values() if q in f.title.lower() or q in f.summary.lower() or q == f.code.lower()][:10]
    if fns:
        v.add(menu([(f.code, f"{f.code}  {f.title}", f.summary) for f in fns], "Functions"))
    data = [d for p in ctx.providers.items.values() for d in p.datasets if q in f"{d.name} {d.description}".lower()][:8]
    if data:
        v.add(table([col("name", "Dataset", link="DATA {id}"), col("provider", "Provider"), col("description", "Description", wrap=True)], [d.model_dump(include={"id", "name", "provider", "description"}) for d in data], "Datasets"))
    news = ctx.app.news(text=query, limit=10)
    if news:
        v.add(table([col("published_at", "Time", "datetime"), col("publisher", "Publisher"), col("headline", "Headline", url="url", wrap=True)], [n.model_dump() for n in news], "News"))
    hits = await asyncio.to_thread(ctx.docs.search, query, "", "", 5)
    if hits:
        v.add(_hits(hits, "Documents"))
    if not v.blocks:
        v.add(text(f"Nothing found for {query!r}. US listings load on first start (see HLTH). Economic series can be searched with DBN."))
    return v


def _hits(hits: list[dict], title: str) -> dict:
    return table([col("title", "Document", url="url"), col("section", "Section", wrap=True), col("text", "Passage", wrap=True), col("keyword", "Keyword rank", "int"), col("dense", "Meaning rank", "int"), col("similarity", "Similarity", "num2")], [{**h, "text": h["text"][:420] + ("…" if len(h["text"]) > 420 else "")} for h in hits], title)


@function("SRCH", "Semantic Document Search", "Research", "Find passages by meaning and by exact words together", [Param("query", "str", "", "Question or phrase", rest=True), Param("entity", "str", "", "Only company", advanced=True), Param("kind", "choice", "", "Only type", ("", "10-K", "10-Q", "8-K", "note", "upload"), advanced=True), Param("mode", "choice", "hybrid", "Mode", ("hybrid", "keyword", "dense"), advanced=True)], aliases=("SEMANTIC", "DOCS"))
async def srch(ctx, query, entity, kind, mode) -> View:
    count = ctx.app.query("SELECT count(DISTINCT doc_id) d, count(*) c, count(vector) e FROM chunks")[0]
    v = View("Semantic Document Search" + (f": {query}" if query else ""))
    if not query:
        docs = [dict(r) for r in ctx.app.query("SELECT id, title, kind, entity, period, url, provider FROM documents ORDER BY added_at DESC LIMIT 100")]
        for d in docs:
            d["x"] = "✕"
        v.add(kv([("Documents", count["d"], "int"), ("Passages", count["c"], "int"), ("With embeddings", count["e"], "int"), ("Local model", "INSTALLED" if ctx.embedder.installed else "NOT INSTALLED", "badge")], "Index", 4))
        v.add(table([col("title", "Document", url="url"), col("kind", "Type"), col("entity", "Company"), col("period", "Period"), col("provider", "Source"), col("x", "", link="DOCDEL {id}")], docs, "Indexed documents") if docs else text("The index is empty. Add filings with AAPL IDX, or your own text with NOTE."))
        v.add(UPLOAD)
        return v.add(menu([("MODEL INSTALL", "Install the embedding model", "One 79 MB download; runs on your own machine only"), ("AAPL IDX", "Index a company's filings", "Any US filer works")]))
    hits = await asyncio.to_thread(ctx.docs.search, query, entity, kind, 25, mode)
    if not ctx.embedder.installed and mode != "keyword":
        v.warn("Embedding model not installed: showing keyword results only. Run MODEL INSTALL for search by meaning.")
    elif count["e"] < count["c"]:
        v.warn(f"{count['c'] - count['e']} passages have no embedding yet. Run MODEL INSTALL to add them.")
    return v.add(_hits(hits, f"{len(hits)} passages from {count['d']} documents") if hits else text("No passage matches."))


@function("IDX", "Index Filings", "Research", "Download a company's latest 10-K and 10-Qs into document search", [Param("symbol", "symbol", "AAPL", "Company"), Param("count", "int", 4, "Filings", lo=1, hi=20)], mutates=True, asset_classes=(AssetClass.EQUITY,))
async def idx(ctx, symbol, count) -> View:
    inst, ids = await ctx.company.index_filings(symbol, {"10-K", "10-Q", "20-F"}, count)
    return View(f"{inst.symbol} Indexed", symbol=inst.symbol).add(text(f"{len(ids)} filings are searchable."), menu([(f"SRCH entity={inst.symbol} risk factors", "Search them", ""), (f"{inst.symbol} LANG", "Compare language", ""), (f"{inst.symbol} THEME", "Theme tracker", "")], "Next"))


@function("NOTE", "Add a Research Note", "Research", "Store your own text in the document index", [Param("title", "str", "", "Title"), Param("entity", "str", "", "Company"), Param("body", "text", "", "Text", rest=True)], mutates=True)
async def note(ctx, title, entity, body) -> View:
    if not title or not body:
        return View("Add a Research Note").add(text("Fill in a title and text above, then run."), UPLOAD)
    doc = Document(id="note:" + hashlib.sha256(f"{title}\0{body}".encode()).hexdigest()[:16], title=title, kind="note", text=body, entity=entity.upper(), provider="user", licence="Yours", published_at=utcnow())
    n = await asyncio.to_thread(ctx.docs.add, doc)
    return View("Note Saved").add(text(f"{title!r} was stored as {n} passage{'s' if n != 1 else ''}."), menu([("SRCH", "Open the index", "")]))


@function("DOCDEL", "Remove a Document", "Research", "Delete a document from the index", [Param("id", "str", "", "Document id")], mutates=True)
async def docdel(ctx, id) -> View:
    if not ctx.app.query("SELECT 1 FROM documents WHERE id=?", (id,)):
        raise NotFound(f"No document {id!r}")
    ctx.app.delete_document(id)
    return await srch(ctx, "", "", "", "hybrid")


@function("SIMD", "Similar Documents", "Research", "Documents closest in meaning to one you choose", [Param("id", "str", "", "Document id")])
async def simd(ctx, id) -> View:
    docs = [dict(r) for r in ctx.app.query("SELECT id, title, kind, entity FROM documents ORDER BY added_at DESC LIMIT 200")]
    if not id:
        return View("Similar Documents").add(table([col("title", "Choose a document", link="SIMD {id}"), col("kind", "Type"), col("entity", "Company")], docs))
    rows = await asyncio.to_thread(ctx.docs.similar_documents, id)
    return View("Similar Documents").add(table([col("title", "Document", link="SIMD {id}"), col("entity", "Company"), col("period", "Period"), col("similarity", "Similarity", "num2"), col("similarity", "", "bar")], rows, f"Closest to {next((d['title'] for d in docs if d['id'] == id), id)}")).warn("Similar wording does not mean similar economics")


@function("GRAPH", "Knowledge Graph", "Research", "Sourced relationships around a company, person, sector or place", [Param("entity", "str", "AAPL", "Entity"), Param("enrich", "choice", "no", "Fetch insiders and subsidiaries", ("no", "yes"))], aliases=("SPLC", "KG"))
async def graph(ctx, entity, enrich) -> View:
    v = View(f"Knowledge Graph: {entity}")
    if enrich == "yes":
        v.warn(*await ctx.company.enrich_graph(entity))
    name = entity.upper() if ctx.app.instrument(entity) else entity
    one = ctx.app.query("SELECT * FROM edges WHERE src=? OR dst=? COLLATE NOCASE ORDER BY confidence DESC LIMIT 80", (name, name))
    if not one:
        raise NotFound(f"No relationships stored for {entity!r}. For a company, try GRAPH {entity} yes")
    peers = []
    industry = next((e["dst"] for e in one if e["rel"] == "in_industry"), None)
    if industry:
        peers = ctx.app.query("SELECT * FROM edges WHERE rel='in_industry' AND dst=? AND src<>? LIMIT 25", (industry, name))
    edges = [dict(e) for e in [*one, *peers]]
    kinds = {e["src"]: e["src_kind"] for e in edges} | {e["dst"]: e["dst_kind"] for e in edges}
    v.add({"type": "graph", "title": "Solid lines are sourced facts; dashed lines are unverified associations", "centre": name, "nodes": [{"id": k, "kind": t} for k, t in kinds.items()], "edges": [{"src": e["src"], "dst": e["dst"], "rel": e["rel"], "verified": e["status"].startswith("verified")} for e in edges]})
    return v.add(table([col("src", "From", link="GRAPH '{src}'"), col("rel", "Relationship"), col("dst", "To", link="GRAPH '{dst}'"), col("status", "Status"), col("confidence", "Confidence", "pct0"), col("source", "Source", url="url"), col("as_of", "As of", "date")], edges, f"{len(edges)} relationships")).warn("Supplier and customer links are not included: no free structured source was found, and text mentions alone are not evidence")


@function("LEI", "Legal Entity Search", "Research", "Official legal entity identifiers from GLEIF", [Param("name", "str", "", "Entity name", rest=True)], aliases=("GLEIF",))
async def lei(ctx, name) -> View:
    if not name:
        return View("Legal Entity Search").add(text("Type part of a legal name."))
    rows, prov = await ctx.providers["gleif"].search(name)
    for r in rows:
        r["url"] = f"https://search.gleif.org/#/record/{r['lei']}"
    return View(f"Legal Entities: {name}").source(prov).add(table([col("lei", "LEI", url="url"), col("name", "Legal name"), col("jurisdiction", "Jurisdiction"), col("city", "City"), col("country", "Country"), col("status", "Status", "badge")], rows))


@function("SAVE", "Saved Commands", "Research", "Keep a command, such as a screen or research set-up, under a name", [Param("name", "str", "", "Name"), Param("command", "str", "", "Command", rest=True)], aliases=("BOOKMARK",), mutates=True)
async def save(ctx, name, command) -> View:
    if name.lower() == "del" and command:
        ctx.app.delete("saved", command)
    elif name and command:
        ctx.app.put("saved", name[:40], command)
    items = ctx.app.all("saved")
    v = View("Saved Commands")
    return v.add(menu([(c, n, c) for n, c in items.items()], "Yours") if items else text("Nothing saved. Example: SAVE quality 'EQS min_roic=15 min_f=7'"), table([col("n", "Name"), col("x", "", link="SAVE del '{n}'")], [{"n": n, "x": "✕"} for n in items]) if items else {})
