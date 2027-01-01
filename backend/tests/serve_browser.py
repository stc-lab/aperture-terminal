"""Serve the built browser edition under a sub-folder, as GitHub Pages does, plus the made-up world for its requests."""

import asyncio
import mimetypes
import os
import sys
import tempfile
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import fakeworld
import httpx

from aperture.browser import lite, snapshot
from aperture.core import http

SITE = Path(__file__).resolve().parents[2] / "frontend/dist-browser"

LITE = Path(tempfile.mkdtemp(prefix="aperture-lite-"))  # the nightly files of the light edition, made from the made-up world


async def nightly() -> None:
    os.environ.setdefault("APERTURE_CONTACT", "tests@example.org")
    http.RateLimiter.acquire = lambda self: asyncio.sleep(0)
    await snapshot.build(LITE, inner=fakeworld.transport())
    await lite.build(LITE, fakeworld.transport())


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urlsplit(self.path)
        if url.path == "/fake":
            r = fakeworld.respond(httpx.Request("GET", parse_qs(url.query)["url"][0], headers={"User-Agent": "Browser test"}))
            return self.reply(r.status_code, r.headers.get("content-type", "application/octet-stream"), r.content)
        root, rest = SITE, url.path.removeprefix("/terminal/")
        if rest.startswith("data/lite/"):
            root, rest = LITE.resolve(), rest.removeprefix("data/")
        file = (root / (rest + "index.html" if rest == "" or rest.endswith("/") else rest)).resolve()
        if not url.path.startswith("/terminal/") or root not in file.parents or not file.is_file():
            return self.reply(404, "text/plain", b"Not found")
        kind = {".mjs": "text/javascript", ".wasm": "application/wasm"}.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self.reply(200, kind, file.read_bytes())

    def reply(self, status: int, kind: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with suppress(ConnectionError):  # the page was closed while loading
            self.wfile.write(body)

    def log_message(self, *_):
        pass


asyncio.run(nightly())
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
