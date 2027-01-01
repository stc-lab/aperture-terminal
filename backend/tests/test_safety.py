"""The program is a good guest: it stays within the computer's means and never loses or deletes data by itself."""

import asyncio
import shutil
import sqlite3
import subprocess
import sys

import duckdb
import fakeworld
import pytest

from aperture import machine
from aperture.config import Settings
from aperture.core.errors import ApertureError
from aperture.storage.safety import open_app, open_market
from aperture.terminal import Terminal


def reopen(home):
    store, a = open_market(home, 128, 1)
    app, b = open_app(home)
    return store, app, [*a, *b]


def keep(home, key="mine", value=1):
    store, app, notes = reopen(home)
    app.put("portfolios", key, value)
    store.close()
    app.close()
    return notes


def test_damaged_files_are_set_aside_and_your_data_comes_back(tmp_path):
    assert keep(tmp_path) == []
    copy = next((tmp_path / "backups").glob("app-*.sqlite"))
    copy.unlink()  # the first copy was made before anything was saved
    keep(tmp_path, "later", 2)
    junk = b"not a database " * 5000
    for name in ("market.duckdb", "app.sqlite"):
        for f in tmp_path.glob(name + "*"):
            f.unlink()
        (tmp_path / name).write_bytes(junk)
    store, app, notes = reopen(tmp_path)
    assert app.get("portfolios", "mine") == 1
    assert store.fact_entities() == []
    assert len(notes) == 2 and all("set aside" in n for n in notes) and "replaced by the copy of" in notes[1]
    assert [f.read_bytes() for f in sorted(tmp_path.glob("*.damaged-*"))] == [junk, junk]  # nothing is deleted
    store.close()
    app.close()


def test_only_the_last_three_copies_are_kept_and_other_files_stay(tmp_path):
    (tmp_path / "backups").mkdir()
    for day in range(1, 6):
        sqlite3.connect(tmp_path / f"backups/app-2020-01-0{day}.sqlite").close()
    (tmp_path / "backups/mine.txt").write_text("keep")
    keep(tmp_path)
    names = sorted(f.name for f in (tmp_path / "backups").iterdir())
    assert names[:2] == ["app-2020-01-04.sqlite", "app-2020-01-05.sqlite"] and len(names) == 4 and names[3] == "mine.txt"


def test_an_unknown_problem_leaves_the_files_alone(tmp_path, monkeypatch):
    keep(tmp_path)

    def newer(*_):
        raise duckdb.IOException("Trying to read a database file with version number 999")

    monkeypatch.setattr("aperture.storage.safety.MarketStore", newer)
    with pytest.raises(duckdb.IOException):
        open_market(tmp_path, 128, 1)
    assert (tmp_path / "market.duckdb").exists() and not list(tmp_path.glob("*.damaged-*"))


def test_a_second_program_on_the_same_data_is_refused_in_plain_words(tmp_path):
    store, app, _ = reopen(tmp_path)
    code = f"from pathlib import Path\nfrom aperture.storage.safety import open_market\nopen_market(Path({str(tmp_path)!r}), 128, 1)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode and "already running with this data folder" in r.stderr
    assert not list(tmp_path.glob("*.damaged-*"))
    store.close()
    app.close()


def test_a_kill_in_the_middle_of_writing_loses_nothing_saved(tmp_path):
    code = f"""
from pathlib import Path
import pandas as pd
from aperture.storage.safety import open_app, open_market
home = Path({str(tmp_path)!r})
m, _ = open_market(home, 128, 1); a, _ = open_app(home)
n = 0
while True:
    n += 1
    a.put("portfolios", "n", n)
    m.upsert_bars("X", "s", pd.DataFrame({{"close": range(n, n + 500)}}, index=pd.date_range("2020", periods=500)))
    print(n, flush=True)
"""
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        if int(line) >= 15:
            break
    p.kill()
    p.communicate()
    store, app, notes = reopen(tmp_path)
    assert notes == [] and app.get("portfolios", "n") >= 15 and len(store.bars("X", "s")) == 500
    store.close()
    app.close()


async def test_a_nearly_full_disk_stops_downloads_but_not_your_own_changes(terminal, monkeypatch):
    usage = shutil.disk_usage(terminal.settings.home)
    await terminal.market.history(terminal.market.resolve("BTC"))
    monkeypatch.setattr(machine.shutil, "disk_usage", lambda _: usage._replace(free=100 * 2**20))
    terminal.app.put("portfolios", "p", 1)
    assert terminal.app.get("portfolios", "p") == 1
    assert len((await terminal.market.history(terminal.market.resolve("BTC"))).df)  # stored prices still work
    with pytest.raises(ApertureError, match="100 MB free"):
        terminal.embedder.install()
    with pytest.raises(ApertureError, match="100 MB free"):
        await terminal.market.history(terminal.market.resolve("ETH"))


async def test_heavy_work_waits_its_turn_and_is_refused_when_memory_is_short():
    free, released = [4000.0], []
    gate = machine.Gate(3, lambda: released.append(1), lambda: (8000.0, free[0]))
    peak = 0

    async def job():
        nonlocal peak
        async with gate:
            peak = max(peak, gate.running)
            await asyncio.sleep(0.01)

    await asyncio.gather(*(job() for _ in range(9)))
    assert peak == 3 and gate.running == 0
    for busy in ("cpu", "memory"):
        peak, gate.others_cpu, free[0] = 0, 0.9 if busy == "cpu" else 0.0, 4000.0 if busy == "cpu" else 800.0
        await asyncio.gather(*(job() for _ in range(5)))
        assert peak == 1
    free[0] = 100.0
    with pytest.raises(ApertureError, match="only 100 MB of memory free"):
        await job()
    assert released == [1] and gate.running == 0


def test_a_container_limit_counts_as_the_computer(tmp_path, monkeypatch):
    monkeypatch.setattr(machine, "CGROUP", tmp_path)
    (tmp_path / "cpu.max").write_text("100000 100000\n")
    (tmp_path / "memory.max").write_text(str(1000 * 2**20))
    (tmp_path / "memory.current").write_text(str(700 * 2**20))
    (tmp_path / "memory.stat").write_text(f"anon 5\ninactive_file {100 * 2**20}\n")
    assert machine.cores() == 1 and machine.memory()[0] == 1000 and machine.memory()[1] <= 400
    for name in ("cpu.max", "memory.max"):
        (tmp_path / name).write_text("max 100000")
    assert machine.memory()[0] > 0 and machine.cores() >= 1


async def test_a_small_busy_computer_still_runs_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(machine, "memory", lambda: (2048.0, 700.0))
    monkeypatch.setattr(machine, "cores", lambda: 1)
    s = Settings(home=tmp_path)
    assert (s.cpu_workers, s.memory_budget_mb, s.duckdb_memory_mb) == (1, 512, 128)
    t = Terminal(s, fakeworld.transport())
    await t.start()
    try:
        assert len((await t.market.history(t.market.resolve("BTC"))).df) > 100
    finally:
        await t.close()
