"""Document index: section-aware chunking, hybrid retrieval and language comparison."""

from __future__ import annotations

import re
from collections import Counter

import numpy as np

from ..core.errors import InsufficientData
from ..core.schemas import Document
from ..storage.app import AppStore, fts_query
from .embeddings import MODEL_ID, Embedder
from .sentiment import TOKEN, score, sentences

HEADING = re.compile(r"^((?i:item\s+\d+[a-c]?\.?.{0,90}|part\s+[iv]+\b.{0,40})|[A-Z][A-Z0-9 ,&'/\-]{8,80})$")
ITEM = re.compile(r"^item\s+\d+[a-c]?\b", re.I)
STOP = set("""the a an and or of to in for on with by as is are was were be been at from that this it its our we us which such any other may not has have had will can these those
their they he she you your than more also into under over between during each all no if but do does did would could should there been being about after before both through
company corporation inc net million billion fiscal year years quarter ended including related certain including based use used per item form report part see note notes table contents""".split())
THEMES = {  # transparent keyword groups; matches are counted per 1,000 words
    "Demand": "demand orders backlog bookings consumer consumers", "Pricing": "price prices pricing discount discounts promotional",
    "Competition": "competition competitive competitors competitor", "Margins": "margin margins profitability", "Costs": "cost costs expense expenses inflation inflationary wages",
    "Inventory": "inventory inventories stock destocking", "Debt": "debt borrowings notes leverage indebtedness covenant covenants", "Capex": "capital expenditures expenditure capacity construction",
    "Hiring": "employees headcount hiring workforce layoffs severance", "Customers": "customer customers retention churn subscribers", "Product": "product products launch innovation research development",
    "Guidance": "outlook guidance forecast expect expects anticipate", "AI": "ai artificial intelligence generative gpu", "Regulation": "regulation regulatory regulations compliance antitrust",
    "Tariffs": "tariff tariffs trade sanctions export", "Cyber": "cybersecurity breach ransomware security"}


def chunk(text: str, target: int = 900) -> list[tuple[str, str]]:
    """Split on paragraph boundaries into about ``target`` characters, remembering the current section heading."""
    out: list[tuple[str, str]] = []
    section, buf = "", ""

    def flush():
        nonlocal buf
        if len(buf.strip()) >= 40:
            out.append((section, buf.strip()))
        buf = ""

    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        if len(para) < 100 and HEADING.match(para) and not para.endswith("."):
            flush()
            section = para[:90]
            continue
        while len(para) > target * 1.5:
            cut = para.rfind(". ", 0, target) + 1 or target
            buf += " " + para[:cut]
            flush()
            para = para[cut:].strip()
        if len(buf) + len(para) > target:
            flush()
        buf += " " + para
    rest = buf.strip()
    flush()
    if not out and rest:  # a short note is still a document
        out.append((section, rest))
    return out[:3000]


class DocumentIndex:
    def __init__(self, app: AppStore, embedder: Embedder):
        self.app, self.embedder = app, embedder

    def add(self, doc: Document) -> int:
        chunks = chunk(doc.text)
        if not chunks:
            raise InsufficientData("No readable text found in this document")
        vectors = self.embedder.encode([t for _, t in chunks]) if self.embedder.installed else None
        self.app.save_document(doc, chunks, vectors, MODEL_ID)
        return len(chunks)

    def embed_missing(self, limit: int = 4000) -> int:
        rows = self.app.query("SELECT id, text FROM chunks WHERE vector IS NULL LIMIT ?", (limit,))
        if rows:
            for r, v in zip(rows, self.embedder.encode([r["text"] for r in rows]), strict=True):
                self.app.write("UPDATE chunks SET vector=?, model=? WHERE id=?", (v.astype(np.float16).tobytes(), MODEL_ID, r["id"]))
        return len(rows)

    def search(self, query: str, entity: str = "", kind: str = "", limit: int = 20, mode: str = "hybrid") -> list[dict]:
        """Reciprocal-rank fusion of BM25 and cosine similarity. ``mode`` can isolate either for evaluation."""
        where, args = "", []
        if entity:
            where, args = where + " AND d.entity=?", [*args, entity.upper()]
        if kind:
            where, args = where + " AND d.kind=?", [*args, kind]
        pool, ranks, parts = 80, {}, {}
        if mode in ("hybrid", "keyword"):
            terms = [t for t in re.findall(r"[\w.\-]+", query) if t.lower() not in STOP]
            match = " OR ".join(fts_query(t) for t in terms if fts_query(t))
            if match:
                rows = self.app.query(f"""SELECT c.id FROM chunks_fts f JOIN chunks c ON c.id=f.rowid JOIN documents d ON d.id=c.doc_id
                    WHERE chunks_fts MATCH ? {where} ORDER BY bm25(chunks_fts) LIMIT ?""", (match, *args, pool))
                for k, r in enumerate(rows):
                    ranks[r["id"]] = ranks.get(r["id"], 0) + 1 / (60 + k)
                    parts.setdefault(r["id"], {})["keyword"] = k + 1
        if mode in ("hybrid", "dense") and self.embedder.installed:
            q = self.embedder.encode([query])[0]
            best: list[tuple[float, int]] = []
            last = 0
            while True:  # scan in blocks so memory stays bounded however large the index grows
                rows = self.app.query(f"""SELECT c.id, c.vector FROM chunks c JOIN documents d ON d.id=c.doc_id
                    WHERE c.vector IS NOT NULL AND c.model=? AND c.id>? {where} ORDER BY c.id LIMIT 8192""", (MODEL_ID, last, *args))
                if not rows:
                    break
                last = rows[-1]["id"]
                sims = np.frombuffer(b"".join(r["vector"] for r in rows), np.float16).reshape(len(rows), -1).astype(np.float32) @ q
                top = np.argsort(-sims)[:pool]
                best = sorted([*best, *((float(sims[j]), rows[j]["id"]) for j in top)], reverse=True)[:pool]
            for k, (sim, cid) in enumerate(best):
                ranks[cid] = ranks.get(cid, 0) + 1 / (60 + k)
                parts.setdefault(cid, {}).update(dense=k + 1, similarity=sim)
        out = []
        for cid in sorted(ranks, key=lambda c: -ranks[c])[:limit]:
            r = self.app.query("""SELECT c.text, c.section, d.id doc_id, d.title, d.kind, d.url, d.entity, d.period, d.published_at
                FROM chunks c JOIN documents d ON d.id=c.doc_id WHERE c.id=?""", (cid,))[0]
            out.append({**dict(r), **parts[cid], "chunk_id": cid, "score": ranks[cid]})
        return out

    def text(self, doc_id: str) -> str:
        return "\n".join(r["text"] for r in self.app.query("SELECT text FROM chunks WHERE doc_id=? ORDER BY seq", (doc_id,)))

    def similar_documents(self, doc_id: str, limit: int = 10) -> list[dict]:
        rows = self.app.query("SELECT doc_id, vector FROM chunks WHERE vector IS NOT NULL AND model=? LIMIT 60000", (MODEL_ID,))
        groups: dict[str, list] = {}
        for r in rows:
            groups.setdefault(r["doc_id"], []).append(np.frombuffer(r["vector"], np.float16).astype(np.float32))
        if doc_id not in groups:
            raise InsufficientData("Document has no embeddings yet")
        centre = {k: (m := np.mean(v, axis=0)) / np.linalg.norm(m) for k, v in groups.items()}
        ranked = sorted(((float(centre[doc_id] @ v), k) for k, v in centre.items() if k != doc_id), reverse=True)[:limit]
        return [{"similarity": s, **dict(self.app.query("SELECT id, title, kind, entity, period FROM documents WHERE id=?", (k,))[0])} for s, k in ranked]


def theme_rates(text: str) -> dict[str, float]:
    tokens = Counter(TOKEN.findall(text.lower()))
    total = max(sum(tokens.values()), 1)
    return {name: 1000 * sum(tokens[w] for w in words.split()) / total for name, words in THEMES.items()}


def compare_language(old: str, new: str, embedder: Embedder | None = None, top: int = 12) -> dict:
    """What changed between two texts: vocabulary, themes, tone, and sentences with no close match in the older text."""
    a, b = (Counter(t for t in TOKEN.findall(x.lower()) if t not in STOP and len(t) > 3) for x in (old, new))
    na, nb = max(sum(a.values()), 1), max(sum(b.values()), 1)
    vocab = {w for w in a | b if a[w] + b[w] >= 5}
    # Log-odds with an informative prior (Monroe et al. 2008): stable for rare words.
    prior, scale = a + b, 500 / (na + nb)
    ranked = []
    for w in vocab:
        pr = prior[w] * scale + 0.01
        la = np.log((a[w] + pr) / (na + 500 - a[w] - pr))
        lb = np.log((b[w] + pr) / (nb + 500 - b[w] - pr))
        ranked.append(((lb - la) / np.sqrt(1 / (a[w] + pr) + 1 / (b[w] + pr)), w, a[w], b[w]))
    ranked.sort()
    fresh: list[dict] = []
    if embedder is not None and embedder.installed:
        so, sn = sentences(old)[:1500], sentences(new)[:1500]
        if so and sn:
            eo, en = embedder.encode(so), embedder.encode(sn)
            for j in range(0, len(sn), 256):
                sims = en[j:j + 256] @ eo.T
                fresh += [{"text": sn[j + i], "nearest": float(sims[i].max())} for i in range(len(sims)) if sims[i].max() < 0.6]
            fresh.sort(key=lambda r: r["nearest"])
    return {"rising": [(w, x, y, float(z)) for z, w, x, y in reversed(ranked[-top:]) if z > 1.0],
            "fading": [(w, x, y, float(z)) for z, w, x, y in ranked[:top] if z < -1.0],
            "themes": (theme_rates(old), theme_rates(new)), "tone": (score(old), score(new)), "new_sentences": fresh[:top], "words": (na, nb)}


ITEM_LINE = ITEM
