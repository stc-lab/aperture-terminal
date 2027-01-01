"""Serve the built browser edition under a sub-folder, as GitHub Pages does, plus the made-up world for its requests."""

import mimetypes
import sys
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import fakeworld
import httpx

SITE = Path(__file__).resolve().parents[2] / "frontend/dist-browser"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urlsplit(self.path)
        if url.path == "/fake":
            r = fakeworld.respond(httpx.Request("GET", parse_qs(url.query)["url"][0], headers={"User-Agent": "Browser test"}))
            return self.reply(r.status_code, r.headers.get("content-type", "application/octet-stream"), r.content)
        file = (SITE / (url.path.removeprefix("/terminal/") or "index.html")).resolve()
        if not url.path.startswith("/terminal/") or SITE not in file.parents or not file.is_file():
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


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
