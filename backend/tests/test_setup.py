"""The program sets itself up: limits for the computer, a free port, private tools and a repairable environment."""

import hashlib
import importlib.util
import re
import socket
import sys
from pathlib import Path

import pytest

from aperture import __main__ as cli
from aperture.config import Settings
from aperture.machine import suited

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def starter(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("starter", ROOT / "start.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ENV", tmp_path / "env")
    monkeypatch.setattr(module, "TOOLS", tmp_path / "tools")
    monkeypatch.setattr(module, "PY", Path(sys.executable))
    return module


def test_limits_follow_the_computer_and_settings_win(monkeypatch):
    assert suited(4, 16384, 12000) == {"workers": 2, "threads": 2, "memory": 4096, "duckdb": 512}
    assert suited(1, 1024, 500) == {"workers": 1, "threads": 1, "memory": 512, "duckdb": 128}
    assert suited(4, 16384, 2000) == {"workers": 2, "threads": 2, "memory": 1000, "duckdb": 250}  # most of it is in use
    assert suited(64, 1 << 20, 1 << 19) == {"workers": 4, "threads": 2, "memory": 4096, "duckdb": 1024}
    monkeypatch.setenv("APERTURE_WORKERS", "3")
    assert Settings().cpu_workers == 3


@pytest.fixture
def busy(tmp_path, monkeypatch):
    """A port held by another program, and a stand-in for the server that records where it would have started."""
    started = []
    monkeypatch.setenv("APERTURE_HOME", str(tmp_path))
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: started.append(kw["port"]))
    monkeypatch.setattr("aperture.api.server.create_app", lambda settings, terminal: terminal.store.close() or terminal.app.close())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setenv("APERTURE_PORT", str(s.getsockname()[1]))
        yield s.getsockname()[1], started


def test_a_busy_port_is_avoided_unless_it_was_asked_for(busy, monkeypatch, capsys):
    port, started = busy
    assert not cli.free(port)
    monkeypatch.setattr(cli, "running", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["aperture", "--no-browser"])
    cli.main()
    assert len(started) == 1 and port < started[0] < port + 20
    assert f"Port {port} is used by another program" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["aperture", "--no-browser", "--port", str(port)])
    with pytest.raises(SystemExit):
        cli.main()
    assert len(started) == 1


def test_a_second_start_does_not_open_a_second_engine(busy, monkeypatch, capsys):
    port, started = busy
    monkeypatch.setattr(cli, "running", lambda port: True)
    monkeypatch.setattr(sys, "argv", ["aperture", "--no-browser"])
    cli.main()
    assert started == [] and "already running" in capsys.readouterr().out


def test_a_download_with_the_wrong_fingerprint_is_deleted(starter, tmp_path):
    source, target = tmp_path / "source", tmp_path / "copy"
    source.write_bytes(b"made up")
    starter.fetch(source.as_uri(), target, hashlib.sha256(b"made up").hexdigest())
    assert target.read_bytes() == b"made up"
    with pytest.raises(SystemExit, match="fingerprint"):
        starter.fetch(source.as_uri(), target, "0" * 64)
    assert not target.exists()


def test_a_folder_that_is_not_an_environment_is_never_cleared(starter, monkeypatch):
    starter.ENV.mkdir()
    (starter.ENV / "keep.txt").write_text("mine")
    monkeypatch.setattr(starter, "works", lambda *cmd: False)
    with pytest.raises(SystemExit, match="not a Python environment"):
        starter.environment()
    assert (starter.ENV / "keep.txt").read_text() == "mine"


def test_both_starters_fetch_the_same_version():
    unix, windows = (ROOT / "start.sh").read_text(), (ROOT / "scripts/start.ps1").read_text()
    assert re.search(r"^UV=(.+)$", unix, re.M)[1] == re.search(r"\$version = '(.+)'", windows)[1]
    assert len(re.findall(r"sum=[0-9a-f]{64} ", unix)) == 4 and re.search(r"\$sum = '[0-9a-f]{64}'", windows)
