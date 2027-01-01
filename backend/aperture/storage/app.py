"""Transactional store for user state, instruments, news, documents and the knowledge graph (SQLite)."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np

from ..core.schemas import Document, Instrument, NewsItem, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (ns TEXT, key TEXT, value TEXT, updated_at TEXT, PRIMARY KEY (ns, key));
CREATE TABLE IF NOT EXISTS instruments (
  id TEXT PRIMARY KEY, symbol TEXT, name TEXT, asset_class TEXT, sector TEXT, rank INTEGER, body TEXT);
CREATE INDEX IF NOT EXISTS instruments_symbol ON instruments(symbol);
CREATE TABLE IF NOT EXISTS aliases (alias TEXT PRIMARY KEY, id TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS instruments_fts USING fts5(id UNINDEXED, symbol, name, tokenize='unicode61');
CREATE TABLE IF NOT EXISTS news (
  url TEXT PRIMARY KEY, headline TEXT, publisher TEXT, published_at TEXT, sentiment REAL, cluster TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS news_time ON news(published_at);
CREATE TABLE IF NOT EXISTS news_links (url TEXT, instrument TEXT, PRIMARY KEY (url, instrument));
CREATE INDEX IF NOT EXISTS news_links_i ON news_links(instrument);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, title TEXT, kind TEXT, url TEXT, entity TEXT, period TEXT, published_at TEXT,
  provider TEXT, licence TEXT, added_at TEXT);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY, doc_id TEXT, seq INTEGER, section TEXT, text TEXT, vector BLOB, model TEXT);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id',
  tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
CREATE TABLE IF NOT EXISTS edges (
  src TEXT, rel TEXT, dst TEXT, src_kind TEXT, dst_kind TEXT, source TEXT, url TEXT, as_of TEXT,
  confidence REAL, status TEXT, PRIMARY KEY (src, rel, dst, source));
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst);
CREATE TABLE IF NOT EXISTS alert_events (
  id INTEGER PRIMARY KEY, alert_id TEXT, at TEXT, message TEXT, value REAL, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS experiments (
  id INTEGER PRIMARY KEY, at TEXT, kind TEXT, config TEXT, dataset_hash TEXT, result TEXT);
"""


def fts_query(text: str, prefix: bool = False) -> str:
    """Turn free text into a safe FTS5 query: every term quoted, so operators are inert."""
    terms = re.findall(r"[\w.\-]+", text)[:24]
    return " ".join(f'"{t}"' + ("*" if prefix else "") for t in terms)


class AppStore:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def copy_to(self, path: Path) -> None:
        """A complete, consistent copy, safe to make while the store is in use."""
        with self._lock, closing(sqlite3.connect(path)) as out:
            self._db.backup(out)

    def query(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, tuple(args)).fetchall()

    def write(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, tuple(args)).lastrowid or 0

    # -- key/value user state (watchlists, portfolios, workspaces, alerts, screens) --------------------
    def get(self, ns: str, key: str, default: Any = None) -> Any:
        rows = self.query("SELECT value FROM kv WHERE ns=? AND key=?", (ns, key))
        return json.loads(rows[0]["value"]) if rows else default

    def put(self, ns: str, key: str, value: Any) -> None:
        self.write("INSERT OR REPLACE INTO kv VALUES (?,?,?,?)", (ns, key, json.dumps(value), utcnow().isoformat()))

    def delete(self, ns: str, key: str) -> None:
        self.write("DELETE FROM kv WHERE ns=? AND key=?", (ns, key))

    def all(self, ns: str) -> dict[str, Any]:
        return {r["key"]: json.loads(r["value"]) for r in self.query("SELECT * FROM kv WHERE ns=? ORDER BY key", (ns,))}

    # -- instruments --------------------------------------------------------------------------------
    def save_instruments(self, items: Iterable[Instrument], rank: int = 5) -> None:
        with self._lock, self._db:
            for i in items:
                self._db.execute("DELETE FROM instruments_fts WHERE id=?", (i.id,))
                self._db.execute("INSERT OR REPLACE INTO instruments VALUES (?,?,?,?,?,?,?)",
                                 (i.id, i.symbol, i.name, i.asset_class, i.sector, rank, i.model_dump_json()))
                self._db.execute("INSERT INTO instruments_fts VALUES (?,?,?)", (i.id, i.symbol, i.name))
                for alias in {i.symbol, *i.aliases}:
                    # Curated instruments (lower rank) own a contested alias.
                    row = self._db.execute(
                        "SELECT i.rank FROM aliases a JOIN instruments i ON i.id=a.id WHERE a.alias=? AND a.id<>?",
                        (alias.upper(), i.id)).fetchone()
                    if row is None or row["rank"] > rank:
                        self._db.execute("INSERT OR REPLACE INTO aliases VALUES (?,?)", (alias.upper(), i.id))

    def replace_equity_universe(self, items: list[Instrument]) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM instruments_fts WHERE id LIKE 'equity:US:%' OR id LIKE 'etf:US:%'")
            self._db.execute("DELETE FROM aliases WHERE id LIKE 'equity:US:%' OR id LIKE 'etf:US:%'")
            self._db.execute("DELETE FROM instruments WHERE id LIKE 'equity:US:%' OR id LIKE 'etf:US:%'")
            for i in items:
                self._db.execute("INSERT OR REPLACE INTO instruments VALUES (?,?,?,?,?,?,?)",
                                 (i.id, i.symbol, i.name, i.asset_class, i.sector, 3 if i.sector else 5,
                                  i.model_dump_json()))
                self._db.execute("INSERT INTO instruments_fts VALUES (?,?,?)", (i.id, i.symbol, i.name))
                for alias in {i.symbol, *i.aliases}:
                    self._db.execute("INSERT OR IGNORE INTO aliases VALUES (?,?)", (alias.upper(), i.id))

    def instrument(self, key: str) -> Instrument | None:
        rows = self.query("SELECT body FROM instruments WHERE id=?", (key,)) or self.query(
            "SELECT i.body FROM aliases a JOIN instruments i ON i.id=a.id WHERE a.alias=?", (key.upper(),))
        return Instrument.model_validate_json(rows[0]["body"]) if rows else None

    def instruments(self, asset_class: str | None = None, sector: str | None = None) -> list[Instrument]:
        sql, args = "SELECT body FROM instruments WHERE 1=1", []
        if asset_class:
            sql, args = sql + " AND asset_class=?", [*args, asset_class]
        if sector:
            sql, args = sql + " AND sector=?", [*args, sector]
        return [Instrument.model_validate_json(r["body"]) for r in self.query(sql + " ORDER BY rank, symbol", args)]

    def search_instruments(self, text: str, limit: int = 12) -> list[Instrument]:
        q = fts_query(text, prefix=True)
        if not q:
            return []
        rows = self.query(
            """SELECT i.body FROM instruments_fts f JOIN instruments i ON i.id=f.id
               WHERE instruments_fts MATCH ?
               ORDER BY (i.symbol = ?) DESC, i.rank, (i.symbol LIKE ?) DESC, bm25(instruments_fts), length(i.symbol)
               LIMIT ?""", (q, text.upper(), text.upper() + "%", limit))
        return [Instrument.model_validate_json(r["body"]) for r in rows]

    # -- news ---------------------------------------------------------------------------------------
    def save_news(self, items: Iterable[NewsItem]) -> int:
        added = 0
        with self._lock, self._db:
            for n in items:
                cur = self._db.execute(
                    "INSERT OR IGNORE INTO news VALUES (?,?,?,?,?,?,?)",
                    (n.url, n.headline, n.publisher, n.published_at.isoformat(), n.sentiment, None, n.model_dump_json()))
                added += cur.rowcount
                self._db.executemany("INSERT OR IGNORE INTO news_links VALUES (?,?)", [(n.url, i) for i in n.instruments])
        return added

    def news(self, instrument: str | None = None, text: str = "", limit: int = 200) -> list[NewsItem]:
        sql, args = "SELECT n.body FROM news n", []
        if instrument:
            sql += " JOIN news_links l ON l.url=n.url AND l.instrument=?"
            args.append(instrument)
        if text:
            sql += " WHERE n.headline LIKE ?"
            args.append(f"%{text}%")
        rows = self.query(sql + " ORDER BY n.published_at DESC LIMIT ?", (*args, limit))
        return [NewsItem.model_validate_json(r["body"]) for r in rows]

    def prune_news(self, keep_days: int = 120) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM news WHERE published_at < datetime('now', ?)", (f"-{keep_days} days",))
            self._db.execute("DELETE FROM news_links WHERE url NOT IN (SELECT url FROM news)")

    # -- documents ----------------------------------------------------------------------------------
    def save_document(self, doc: Document, chunks: list[tuple[str, str]], vectors: np.ndarray | None, model: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM chunks WHERE doc_id=?", (doc.id,))
            self._db.execute(
                "INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?,?,?,?)",
                (doc.id, doc.title, doc.kind, doc.url, doc.entity, doc.period,
                 doc.published_at.isoformat() if doc.published_at else None, doc.provider, doc.licence,
                 utcnow().isoformat()))
            self._db.executemany(
                "INSERT INTO chunks(doc_id, seq, section, text, vector, model) VALUES (?,?,?,?,?,?)",
                [(doc.id, k, section, text,
                  vectors[k].astype(np.float16).tobytes() if vectors is not None else None,
                  model if vectors is not None else None) for k, (section, text) in enumerate(chunks)])

    def delete_document(self, doc_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            self._db.execute("DELETE FROM documents WHERE id=?", (doc_id,))

    # -- graph --------------------------------------------------------------------------------------
    def save_edges(self, edges: Iterable[dict[str, Any]]) -> None:
        with self._lock, self._db:
            self._db.executemany(
                """INSERT OR REPLACE INTO edges VALUES
                   (:src,:rel,:dst,:src_kind,:dst_kind,:source,:url,:as_of,:confidence,:status)""", list(edges))
