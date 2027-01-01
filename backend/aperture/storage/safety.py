"""Opening the data files safely. A damaged file is set aside, never deleted, and your own data comes back from a daily copy."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import duckdb

from .. import machine
from ..core.errors import ApertureError
from .app import AppStore
from .market import MarketStore

log = logging.getLogger(__name__)
COPIES = 3
DAMAGED = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def _set_aside(path: Path) -> str:
    """Rename a file and its journals, and say what it is called now."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for part in (path, *(path.with_name(path.name + s) for s in (".wal", "-wal", "-shm"))):
        if part.exists():
            part.rename(part.with_name(f"{part.name}.damaged-{stamp}"))
    return f"{path.name}.damaged-{stamp}"


def open_market(home: Path, memory_mb: int, threads: int) -> tuple[MarketStore, list[str]]:
    path = home / "market.duckdb"
    try:
        return MarketStore(path, memory_mb, threads), []
    except duckdb.Error as exc:
        said = str(exc).lower()
        if "lock" in said or "used by another process" in said:
            raise ApertureError("Aperture is already running with this data folder. Use that window, or close it first.") from exc
        # Anything else, such as a file written by a newer version, is left exactly as it is.
        if not any(w in said for w in ("not a valid duckdb database", "corrupt", "checksum", "replaying wal")):
            raise
    name = _set_aside(path)
    note = f"The price database was damaged and has been set aside as {name}. Prices are downloaded again when needed; imported CSV files must be imported again."
    log.warning(note)
    return MarketStore(path, memory_mb, threads), [note]


def _sound(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(path)) as db:
            return db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
    except sqlite3.DatabaseError as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 0xFF in DAMAGED:
            return False
        raise


def open_app(home: Path) -> tuple[AppStore, list[str]]:
    """Call this after ``open_market``, whose lock proves that no other copy of the program is using the folder."""
    path, folder, notes = home / "app.sqlite", home / "backups", []
    if path.exists() and not _sound(path):
        name = _set_aside(path)
        good = next((c for c in sorted(folder.glob("app-*.sqlite"), reverse=True) if _sound(c)), None)
        if good:
            with closing(sqlite3.connect(good)) as src, closing(sqlite3.connect(path)) as dst:
                src.backup(dst)
        notes.append(f"The file with your portfolios, notes and settings was damaged and has been set aside as {name}. " + (f"It was replaced by the copy of {good.stem[4:]}." if good else "There was no earlier copy, so this starts empty."))
        log.warning(notes[0])
    store = AppStore(path)
    if not machine.IN_BROWSER:
        try:
            _copy(store, path, folder)
        except (OSError, sqlite3.Error, ApertureError) as exc:
            notes.append(f"Today's safety copy of your data could not be made: {exc}")
            log.warning(notes[-1])
    return store, notes


def _copy(store: AppStore, path: Path, folder: Path) -> None:
    today = folder / f"app-{datetime.now():%Y-%m-%d}.sqlite"
    if today.exists():
        return
    machine.need_space(path.parent, 2 * path.stat().st_size / 2**20, "no safety copy was made")
    folder.mkdir(mode=0o700, exist_ok=True)
    part = today.with_suffix(".part")
    part.unlink(missing_ok=True)
    store.copy_to(part)
    part.replace(today)
    for old in sorted(folder.glob("app-*.sqlite"))[:-COPIES]:
        old.unlink()
