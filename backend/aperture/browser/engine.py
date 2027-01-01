"""Entry point inside the page. Imported only by Pyodide, from ``frontend/src/engine/worker.ts``.

The unchanged FastAPI application is called in memory, so the interface speaks one protocol in both editions.
"""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import types
import zipfile
from pathlib import Path
from urllib.parse import unquote

import js
import pyodide_js
from pyodide.ffi import JsException, create_proxy, to_js

from .transport import BrowserTransport

SAVED = ("app.sqlite", "app.sqlite-wal", "market.duckdb", "market.duckdb.wal")
WRITES = ("/api/keys", "/api/workspaces", "/api/import", "/api/documents")
MAX_BACKUP = 1024 * 2**20


# -- stand-ins for what a page does not have -------------------------------------------------------------------
async def _inline(func, /, *args, **kwargs):
    await asyncio.sleep(0)  # let queued messages through before a long calculation
    return func(*args, **kwargs)


class _Process:
    def __init__(self, *_):
        pass

    def memory_info(self):
        return types.SimpleNamespace(rss=pyodide_js._module.HEAP8.length)


class WebSocketException(Exception):
    pass


class Connection:
    """The part of ``websockets.connect`` that the live hub uses, on the browser's own WebSocket."""

    def __init__(self, url: str, open_timeout: float = 10, **_):
        self.url, self.timeout = url, open_timeout
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.opened = asyncio.Event()

    async def __aenter__(self):
        self.ws = js.WebSocket.new(self.url)
        self.proxies = {"open": create_proxy(lambda _: self.opened.set()), "message": create_proxy(lambda e: self.inbox.put_nowait(e.data)),
                        "close": create_proxy(lambda _: (self.inbox.put_nowait(None), self.opened.set()))}
        for name, proxy in self.proxies.items():
            self.ws.addEventListener(name, proxy)
        try:
            await asyncio.wait_for(self.opened.wait(), self.timeout)
            if self.ws.readyState != 1:
                raise WebSocketException("could not connect")
        except BaseException:
            await self.__aexit__()
            raise
        return self

    async def __aexit__(self, *_):
        for name, proxy in self.proxies.items():
            self.ws.removeEventListener(name, proxy)
            proxy.destroy()
        self.proxies = {}
        self.ws.close()

    async def send(self, text: str) -> None:
        if self.ws.readyState != 1:
            raise WebSocketException("closed")
        self.ws.send(text)

    async def recv(self) -> str:
        message = await self.inbox.get()
        if message is None:
            raise WebSocketException("closed")
        return message


class _NotYet:
    """Import hook: the packages that load after the first screen count as missing until all of them are installed.

    Importing one while its files are still being unpacked fails in ways that cannot be told from a real fault."""

    names = {"statsmodels", "sklearn", "arch", "patsy", "joblib", "threadpoolctl"}

    def find_spec(self, name: str, path=None, target=None):
        if name.partition(".")[0] in self.names:
            raise ModuleNotFoundError(f"{name} is still loading", name=name)


def _shim() -> None:
    asyncio.to_thread = _inline  # WebAssembly pages have one thread
    psutil = types.ModuleType("psutil")
    psutil.Process, psutil.virtual_memory = _Process, lambda: None
    sockets = types.ModuleType("websockets")
    sockets.connect, sockets.WebSocketException = Connection, WebSocketException
    sys.modules.update(psutil=psutil, websockets=sockets)


async def _fetch(url: str, headers: dict[str, str], _timeout: float) -> tuple[int, dict[str, str], bytes]:
    from ..core.http import FetchRefused

    abort = js.AbortController.new()
    # No cookies, no referrer, and no redirects: a redirect could leave the provider's allow-list unseen.
    options = to_js({"headers": headers, "credentials": "omit", "referrerPolicy": "no-referrer", "redirect": "error", "signal": abort.signal},
                    dict_converter=js.Object.fromEntries)
    try:
        response = await js.fetch(url, options)
        body = (await response.arrayBuffer()).to_bytes()
    except JsException as exc:
        raise FetchRefused("the network failed, or the source does not accept web pages") from exc
    except asyncio.CancelledError:
        abort.abort()
        raise
    return response.status, {k: v for k, v in response.headers.entries()}, body


class Engine:
    def __init__(self, home: str, base: str, manifest: str, load_more, on_message, memory_mb: int = 1500):
        from ..api.server import create_app
        from ..config import Settings

        self.base, self.load_more, self.on_message = base, load_more, on_message
        self.not_yet = _NotYet()
        if load_more:  # nothing to wait for when everything was installed beforehand
            sys.meta_path.insert(0, self.not_yet)
        self.home = Path(home)
        settings = Settings(home=self.home, duckdb_memory_mb=128 if memory_mb < 1000 else 256, memory_budget_mb=memory_mb, cpu_workers=1)
        self.app = create_app(settings, BrowserTransport(_fetch, self._copy, json.loads(manifest)), static=False)
        self.context = self.app.router.lifespan_context(self.app)
        self.running: dict[int, asyncio.Task] = {}
        self.inbox: asyncio.Queue | None = None
        self.socket: asyncio.Task | None = None

    async def start(self) -> None:
        await self.context.__aenter__()

    async def _copy(self, name: str) -> bytes:
        status, _, body = await _fetch(self.base + "data/" + name, {}, 60)
        if status != 200:
            raise OSError(f"HTTP {status}")
        return body

    # -- requests ---------------------------------------------------------------------------------------------
    async def request(self, id: int, method: str, path: str, body) -> object:
        """Answer one request. ``changed`` tells the page to save before showing the result."""
        raw = body.to_bytes() if body else b""
        self.running[id] = task = asyncio.ensure_future(self._answer(method, path, raw))
        try:
            status, kind, content = await task
        except asyncio.CancelledError:
            status, kind, content = 499, "application/json", b'{"error": "Cancelled"}'
        finally:
            del self.running[id]
        return to_js({"status": status, "type": kind, "body": content, "changed": status < 400 and self._changes(method, path)}, dict_converter=js.Object.fromEntries)

    def cancel(self, id: int) -> None:
        if task := self.running.get(id):
            task.cancel()

    @staticmethod
    def _changes(method: str, path: str) -> bool:
        from ..functions.base import FUNCTIONS

        if path.startswith("/api/run/"):
            fn = FUNCTIONS.get(path.split("/")[3].split("?")[0])
            return bool(fn and fn.mutates)
        return method != "GET" and path.startswith(WRITES)

    async def _answer(self, method: str, path: str, body: bytes) -> tuple[int, str, bytes]:
        try:
            return await self._call(method, path, body)
        except ModuleNotFoundError:  # a statistics package that is still on its way; the imports come before any change
            await self.load_more()
            if self.not_yet in sys.meta_path:
                sys.meta_path.remove(self.not_yet)
            return await self._call(method, path, body)
        except Exception as exc:  # the application has already logged it
            return 500, "application/json", json.dumps({"error": f"Internal error ({type(exc).__name__}). Details are in the browser's console."}).encode()

    def _scope(self, kind: str, path: str, **more) -> dict:
        raw, _, query = path.partition("?")
        return {"type": kind, "asgi": {"version": "3.0"}, "http_version": "1.1", "path": unquote(raw), "raw_path": raw.encode(), "root_path": "", "query_string": query.encode(),
                "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")], "client": ("127.0.0.1", 0), "server": ("localhost", 80), **more}

    async def _call(self, method: str, path: str, body: bytes) -> tuple[int, str, bytes]:
        sent, status, kind, out = False, 500, "", []

        async def receive():
            nonlocal sent
            if sent:
                await asyncio.Event().wait()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message):
            nonlocal status, kind
            if message["type"] == "http.response.start":
                status, kind = message["status"], dict(message["headers"]).get(b"content-type", b"").decode()
            elif message["type"] == "http.response.body":
                out.append(message.get("body", b""))

        await self.app(self._scope("http", path, method=method, scheme="http"), receive, send)
        return status, kind, b"".join(out)

    # -- live prices ------------------------------------------------------------------------------------------
    def open_socket(self) -> None:
        self.close_socket()
        self.inbox = asyncio.Queue()
        self.inbox.put_nowait({"type": "websocket.connect"})

        async def send(message):
            if message["type"] == "websocket.send":
                self.on_message(message["text"])

        self.socket = asyncio.ensure_future(self.app(self._scope("websocket", "/ws", scheme="ws", subprotocols=[]), self.inbox.get, send))

    def socket_send(self, text: str) -> None:
        if self.inbox:
            self.inbox.put_nowait({"type": "websocket.receive", "text": text})

    def close_socket(self) -> None:
        if self.inbox:
            self.inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})
        self.inbox = None

    # -- your data --------------------------------------------------------------------------------------------
    def backup(self) -> object:
        """Everything except API keys, as one zip file."""
        self.app.state.terminal.app.query("PRAGMA wal_checkpoint(TRUNCATE)")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name in SAVED:
                if (self.home / name).exists():
                    z.write(self.home / name, name)
        return to_js(buf.getvalue())

    async def restore(self, body) -> None:
        """Replace stored data with a backup. The file is checked completely before anything is touched."""
        with tempfile.TemporaryDirectory() as tmp:
            check_backup(body.to_bytes(), Path(tmp))
            await self.context.__aexit__(None, None, None)
            for name in SAVED:
                (self.home / name).unlink(missing_ok=True)
                if (Path(tmp) / name).exists():
                    shutil.copyfile(Path(tmp) / name, self.home / name)

    async def erase(self) -> None:
        await self.context.__aexit__(None, None, None)
        for item in self.home.iterdir():
            shutil.rmtree(item) if item.is_dir() else item.unlink()


def check_backup(raw: bytes, into: Path) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            if "app.sqlite" not in names or set(names) - set(SAVED):
                raise ValueError("This is not an Aperture backup")
            if sum(i.file_size for i in z.infolist()) > MAX_BACKUP:
                raise ValueError("The backup is too large for a browser")
            for name in names:  # only the known names above, so no path can escape
                (into / name).write_bytes(z.read(name))
        db = sqlite3.connect(into / "app.sqlite")
        try:
            ok = db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
        finally:
            db.close()
    except (zipfile.BadZipFile, sqlite3.DatabaseError) as exc:
        raise ValueError("The backup is damaged") from exc
    if not ok or "instruments" not in tables:
        raise ValueError("The backup is damaged")


_shim()
