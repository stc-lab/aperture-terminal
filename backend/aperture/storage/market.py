"""Columnar store for prices, observations and filed facts (DuckDB, one local file)."""

from __future__ import annotations

import threading
from pathlib import Path

import duckdb
import pandas as pd

from .. import machine
from ..core.schemas import Fact, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
  instrument_id VARCHAR, source VARCHAR, ts TIMESTAMP,
  open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume DOUBLE,
  retrieved_at TIMESTAMP, PRIMARY KEY (instrument_id, source, ts));
CREATE TABLE IF NOT EXISTS revisions (
  instrument_id VARCHAR, source VARCHAR, ts TIMESTAMP,
  old_value DOUBLE, new_value DOUBLE, seen_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS facts (
  entity VARCHAR, concept VARCHAR, label VARCHAR, unit VARCHAR, "start" VARCHAR, "end" VARCHAR,
  value DOUBLE, form VARCHAR, fiscal_year INTEGER, fiscal_period VARCHAR, filed VARCHAR, accession VARCHAR);
CREATE INDEX IF NOT EXISTS facts_entity ON facts(entity);
CREATE TABLE IF NOT EXISTS sync (key VARCHAR PRIMARY KEY, source VARCHAR, synced_at TIMESTAMP, detail VARCHAR);
"""
COLUMNS = ["open", "high", "low", "close", "volume"]


class MarketStore:
    """A single connection guarded by a lock: DuckDB is one-writer and queries here are short."""

    def __init__(self, path: Path | str, memory_mb: int = 512, threads: int = 2):
        self._folder = Path(path).parent
        spill = min(1024, int((machine.disk_free_mb(self._folder) or 1024) / 4))  # DuckDB would otherwise use up to 90% of the disk
        self._db = duckdb.connect(str(path), config={"memory_limit": f"{memory_mb}MB", "threads": threads, "max_temp_directory_size": f"{spill}MB"})
        self._lock = threading.RLock()
        self._db.execute(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def upsert_bars(self, instrument_id: str, source: str, df: pd.DataFrame) -> int:
        """Insert or update bars. A changed historical close is recorded as a revision, not lost."""
        if df.empty:
            return 0
        machine.need_space(self._folder, 20, "new prices cannot be kept")
        frame = df.reindex(columns=COLUMNS).astype("float64")
        frame.insert(0, "ts", pd.DatetimeIndex(df.index).as_unit("us"))
        now = utcnow().replace(tzinfo=None)
        with self._lock:
            self._db.register("incoming", frame)
            try:
                self._db.execute("BEGIN")
                # The newest stored bar may legitimately still be forming, so it is not a revision.
                self._db.execute(
                    """INSERT INTO revisions
                       SELECT b.instrument_id, b.source, b.ts, b.close, i.close, ? FROM bars b JOIN incoming i USING (ts)
                       WHERE b.instrument_id = ? AND b.source = ? AND i.close IS NOT NULL AND b.close IS NOT NULL
                         AND abs(b.close - i.close) > 1e-9 * greatest(abs(b.close), 1e-12)
                         AND b.ts < (SELECT max(ts) FROM bars WHERE instrument_id = ? AND source = ?)""",
                    [now, instrument_id, source, instrument_id, source])
                self._db.execute(
                    """INSERT OR REPLACE INTO bars
                       SELECT ?, ?, ts, open, high, low, close, volume, ? FROM incoming""",
                    [instrument_id, source, now])
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            finally:
                self._db.unregister("incoming")
        return len(frame)

    def bars(self, instrument_id: str, source: str, start: pd.Timestamp | None = None) -> pd.DataFrame:
        sql = "SELECT ts, open, high, low, close, volume FROM bars WHERE instrument_id = ? AND source = ?"
        args: list = [instrument_id, source]
        if start is not None:
            sql += " AND ts >= ?"
            args.append(pd.Timestamp(start).to_pydatetime())
        with self._lock:
            df = self._db.execute(sql + " ORDER BY ts", args).df()
        return df.set_index("ts")

    def sources(self, instrument_id: str) -> list[tuple]:
        with self._lock:
            return self._db.execute(
                """SELECT source, count(*), min(ts), max(ts), max(retrieved_at) FROM bars
                   WHERE instrument_id = ? GROUP BY source""", [instrument_id]).fetchall()

    def revisions(self, instrument_id: str, limit: int = 50) -> list[tuple]:
        with self._lock:
            return self._db.execute(
                "SELECT source, ts, old_value, new_value, seen_at FROM revisions WHERE instrument_id = ? "
                "ORDER BY seen_at DESC, ts DESC LIMIT ?", [instrument_id, limit]).fetchall()

    def replace_facts(self, entity: str, facts: list[Fact]) -> None:
        machine.need_space(self._folder, 20, "new filings cannot be kept")
        frame = pd.DataFrame([f.model_dump() for f in facts])
        with self._lock:
            self._db.register("incoming", frame)
            try:
                self._db.execute("BEGIN")
                self._db.execute("DELETE FROM facts WHERE entity = ?", [entity])
                self._db.execute(
                    """INSERT INTO facts SELECT entity, concept, label, unit, "start", "end", value, form,
                       fiscal_year, fiscal_period, filed, accession FROM incoming""")
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            finally:
                self._db.unregister("incoming")

    def facts(self, entity: str) -> pd.DataFrame:
        with self._lock:
            return self._db.execute("SELECT * FROM facts WHERE entity = ?", [entity]).df()

    def fact_entities(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT DISTINCT entity FROM facts ORDER BY 1").fetchall()]

    def mark_sync(self, key: str, source: str, detail: str = "") -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO sync VALUES (?, ?, ?, ?)",
                             [key, source, utcnow().replace(tzinfo=None), detail])

    def last_sync(self, key: str) -> tuple | None:
        with self._lock:
            return self._db.execute("SELECT source, synced_at, detail FROM sync WHERE key = ?", [key]).fetchone()

    def syncs(self) -> list[tuple]:
        with self._lock:
            return self._db.execute("SELECT key, source, synced_at, detail FROM sync ORDER BY synced_at DESC").fetchall()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {t: self._db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608 - fixed names
                    for t in ("bars", "facts", "revisions")}

    def export_parquet(self, instrument_id: str, path: Path) -> None:
        with self._lock:
            rel = self._db.sql("SELECT * FROM bars WHERE instrument_id = $id ORDER BY source, ts", params={"id": instrument_id})
            rel.write_parquet(str(path))
