"""HTTP and WebSocket surface. Local only: no login, so cross-site requests are rejected outright."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pandas as pd
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__, report
from ..config import Settings
from ..core import quality
from ..core.errors import ApertureError
from ..core.schemas import AssetClass, Document, Instrument, utcnow
from ..functions.base import CATEGORIES, FUNCTIONS, jsonable
from ..functions.command import usage
from ..terminal import Terminal

log = logging.getLogger(__name__)
PACKAGED = Path(__file__).resolve().parents[1] / "web"  # present in built wheels
DIST = PACKAGED if PACKAGED.exists() else Path(__file__).resolve().parents[3] / "frontend" / "dist"
LOCAL = {"127.0.0.1", "localhost", "::1", "testserver"}
MAX_UPLOAD = 25 * 2**20


class CommandIn(BaseModel):
    line: str = Field(max_length=2000)
    context: str = Field("", max_length=120)


class RunIn(BaseModel):
    params: dict[str, Any] = {}


class SectionIn(BaseModel):
    code: str
    line: str = Field(max_length=2000)
    params: dict[str, Any] = {}


class ReportIn(BaseModel):
    title: str = Field("Research report", max_length=200)
    notes: str = Field("", max_length=20_000)
    sections: list[SectionIn] = Field(max_length=20)


class KeyIn(BaseModel):
    id: str = Field(max_length=32)
    value: str = Field(max_length=300)


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    layout: dict[str, Any]


def _local(value: str) -> bool:
    return (urlsplit(value if "//" in value else "//" + value).hostname or "") in LOCAL


def trusted(headers) -> bool:
    """The Host check stops DNS rebinding; the Origin check stops other websites from calling this API."""
    origin = headers.get("origin")
    if not _local(headers.get("host", "")):
        return False
    return origin is None or (origin != "null" and _local(origin))


async def payload(term: Terminal, code: str, params: dict) -> dict:
    """Run one function and describe the result, its inputs and its sources as plain JSON."""
    fn = FUNCTIONS[code]
    bound = fn.bind(params)
    view = await fn.handler(term, **bound)
    sources = []
    for p in view.provenance:
        info = term.providers.items[p.provider].info if p.provider in term.providers.items else None
        sources.append({**p.model_dump(), "name": info.name if info else p.provider, "attribution": info.attribution if info else ""})
    return jsonable({"code": code, "title": view.title, "params": bound, "symbol": view.symbol, "blocks": view.blocks, "warnings": view.warnings, "live": view.live,
                     "refresh": view.refresh, "generatedAt": utcnow(), "provenance": sources})


def create_app(settings: Settings | None = None, transport=None, static: bool = True, terminal: Terminal | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.terminal = terminal or Terminal(settings, transport)
        await app.state.terminal.start()
        yield
        await app.state.terminal.close()

    app = FastAPI(title="Aperture Terminal", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if not trusted(request.headers):
            return JSONResponse({"error": "Requests from other sites are not allowed"}, 403)
        # A missing Origin is fine for reads; writes from a browser always carry one or this same-origin hint.
        if request.method != "GET" and request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            return JSONResponse({"error": "Requests from other sites are not allowed"}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        return response

    @app.exception_handler(ApertureError)
    async def known(_: Request, exc: ApertureError):
        return JSONResponse({"error": str(exc)}, exc.status)

    @app.exception_handler(Exception)
    async def unknown(_: Request, exc: Exception):
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse({"error": f"Internal error ({type(exc).__name__}). Details are in the terminal's log."}, 500)

    def t(request: Request) -> Terminal:
        return request.app.state.terminal

    @app.get("/api/meta")
    async def meta():
        return {"version": __version__, "categories": CATEGORIES, "functions": [
            {"code": f.code, "title": f.title, "category": f.category, "summary": f.summary, "usage": usage(f), "aliases": f.aliases, "needsSymbol": f.needs_symbol, "mutates": f.mutates, "assetClasses": f.asset_classes, "source": f.source,
             "params": [{"name": p.name, "kind": p.kind, "default": jsonable(p.default), "label": p.label or p.name, "choices": p.choices, "advanced": p.advanced} for p in f.params]} for f in FUNCTIONS.values()]}

    @app.post("/api/command")
    async def command(body: CommandIn, request: Request):
        return await t(request).command(body.line, body.context)

    @app.post("/api/run/{code}")
    async def run(code: str, body: RunIn, request: Request):
        fn = FUNCTIONS.get(code)
        if fn is None:
            return JSONResponse({"error": f"Unknown function {code}"}, 404)
        return JSONResponse(await payload(t(request), code, body.params))

    @app.post("/api/report")
    async def make_report(body: ReportIn, request: Request):
        sections = []
        for item in body.sections:
            fn = FUNCTIONS.get(item.code)
            if fn is None or fn.mutates:
                continue
            try:
                sections.append({**await payload(t(request), item.code, item.params), "line": item.line})
            except ApertureError as exc:
                sections.append({"title": fn.title, "line": item.line, "error": str(exc)})
        if not sections:
            raise ApertureError("Nothing to report: open a view first")
        html = await asyncio.to_thread(report.render, body.title, sections, body.notes)
        return Response(html, media_type="text/html", headers={"Content-Disposition": 'attachment; filename="aperture-report.html"'})

    @app.get("/api/suggest")
    async def suggest(q: str, request: Request):
        q = q.strip()[:80]
        if not q:
            return []
        words = q.split()
        last = words[-1].upper()
        fns = [f for f in FUNCTIONS.values() if f.code.startswith(last) or (len(last) > 2 and (last in f.title.upper() or any(a.startswith(last) for a in f.aliases)))]
        fns.sort(key=lambda f: (f.code != last, not f.code.startswith(last), len(f.code)))
        head = " ".join(words[:-1])
        insts = await asyncio.to_thread(t(request).app.search_instruments, q if len(words) < 3 else last, 8)
        if not insts and len(words) > 1:
            insts = await asyncio.to_thread(t(request).app.search_instruments, last, 5)
        out = [{"kind": "security", "text": i.symbol, "detail": i.name, "tag": i.asset_class, "command": i.symbol} for i in insts]
        fs = [{"kind": "function", "text": f.code, "detail": f.title, "tag": f.category, "command": f"{head} {f.code}".strip()} for f in fns[:7]]
        exact = any(i.symbol.upper() == q.upper() for i in insts)
        return (out + fs if exact or not fs else fs[:4] + out + fs[4:])[:14]

    @app.post("/api/keys")
    async def keys(body: KeyIn, request: Request):
        known_ids = {p.info.key_id for p in t(request).providers.items.values() if p.info.key_id}
        if body.id not in known_ids:
            return JSONResponse({"error": "Unknown key"}, 404)
        t(request).credentials.set(body.id, body.value)
        return {"configured": bool(body.value.strip())}  # the value itself is never sent back

    @app.get("/api/workspaces")
    async def workspaces(request: Request):
        return t(request).app.all("workspace")

    @app.post("/api/workspaces")
    async def save_workspace(body: WorkspaceIn, request: Request):
        if len(str(body.layout)) > 50_000:
            return JSONResponse({"error": "Workspace is too large"}, 413)
        t(request).app.put("workspace", body.name, body.layout)
        return {"ok": True}

    @app.delete("/api/workspaces/{name}")
    async def delete_workspace(name: str, request: Request):
        t(request).app.delete("workspace", name)
        return {"ok": True}

    async def upload_body(request: Request) -> bytes:
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > MAX_UPLOAD:
                raise ApertureError("File is larger than 25 MB")
        return bytes(data)

    @app.post("/api/import")
    async def import_csv(request: Request, symbol: str, name: str = ""):
        term, symbol = t(request), symbol.strip().upper()
        if not symbol or len(symbol) > 15 or not all(c.isalnum() or c in ".-_" for c in symbol):
            raise ApertureError("Symbol must be 1-15 letters, digits, dots or dashes")
        raw = await upload_body(request)
        try:
            df = await asyncio.to_thread(read_prices, raw.decode("utf-8-sig"))
        except UnicodeDecodeError as exc:
            raise ApertureError("File is not UTF-8 text") from exc
        old = term.app.instrument(symbol)
        inst = old or Instrument(id=f"import:{symbol}", symbol=symbol, name=name or symbol, asset_class=AssetClass.IMPORTED, currency="")
        if old is None:
            term.app.save_instruments([inst], rank=2)
        df, dup = quality.clean_frame(df)
        await asyncio.to_thread(term.store.upsert_bars, inst.id, "user_import", df)
        await asyncio.to_thread(term.store.mark_sync, f"hist:{inst.id}:user_import", "user_import", f"{infer_frequency(df)}|{dup}|historical|Imported CSV||Imported by you; licence is your responsibility")
        return {"symbol": symbol, "rows": len(df), "command": f"{symbol} GP"}

    @app.post("/api/documents")
    async def upload_document(request: Request, filename: str, entity: str = ""):
        raw = await upload_body(request)
        suffix = Path(filename).suffix.lower()
        text_ = await asyncio.to_thread(read_document, raw, suffix)
        import hashlib

        doc = Document(id="upload:" + hashlib.sha256(raw).hexdigest()[:16], title=Path(filename).name[:120], kind="upload", text=text_, entity=entity.upper()[:20], provider="user", licence="Yours", published_at=utcnow())
        return {"id": doc.id, "chunks": await asyncio.to_thread(t(request).docs.add, doc)}

    @app.get("/api/export/{symbol:path}")
    async def export(symbol: str, request: Request):
        h = await t(request).market.history(symbol)
        p = t(request).providers.items.get(h.provenance.provider)
        if p is not None and not p.info.persist:
            raise ApertureError(f"{p.info.name} terms do not allow storing this data")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([f"# {h.inst.symbol} from {h.provenance.provider}. Licence: {h.provenance.licence}. Check the terms before sharing."])
        h.df.to_csv(buf, date_format="%Y-%m-%d")
        safe = "".join(c if c.isalnum() else "_" for c in h.inst.symbol)
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        if not trusted(socket.headers):
            await socket.close(4403)
            return
        await socket.accept()
        term: Terminal = socket.app.state.terminal
        queue: asyncio.Queue = asyncio.Queue(500)
        term.live.clients.add(queue)
        mine: list[str] = []

        async def send():
            await socket.send_json({"type": "status", "status": term.live.status, "feed": term.live.feed_name})
            while True:
                await socket.send_json(jsonable(await queue.get()))

        sender = asyncio.create_task(send())
        try:
            while True:
                msg = await socket.receive_json()
                wanted = msg.get("subscribe") if isinstance(msg, dict) else None
                if isinstance(wanted, list):
                    new = term.live.subscribe([str(s) for s in wanted[:60]])  # subscribe first so shared streams never drop
                    term.live.unsubscribe(mine)
                    mine = new
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            sender.cancel()
            term.live.clients.discard(queue)
            term.live.unsubscribe(mine)

    if static and DIST.exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def index(path: str):
            if path.startswith("api/"):
                return JSONResponse({"error": "Not found"}, 404)
            return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
    return app


def infer_frequency(df: pd.DataFrame) -> str:
    gap = df.index.to_series().diff().dt.days.median()
    return "daily" if not gap or gap < 5 else "weekly" if gap < 20 else "monthly" if gap < 60 else "quarterly" if gap < 200 else "annual"


def read_prices(text_: str) -> pd.DataFrame:
    """Accept common CSV layouts. Ambiguous or non-numeric input is an error, never a guess."""
    lines = [ln for ln in text_.splitlines() if not ln.startswith("#")]
    df = pd.read_csv(io.StringIO("\n".join(lines)), sep=None, engine="python")
    names = {str(c).strip().strip("<>").lower(): c for c in df.columns}
    date_col = next((names[k] for k in ("date", "time", "datetime", "timestamp", "ts", "dtyyyymmdd") if k in names), None)
    close = next((names[k] for k in ("close", "adj close", "price", "value", "last") if k in names), None)
    if date_col is None or close is None:
        raise ApertureError(f"Need a date column and a close column; found {', '.join(names)}")
    raw = df[date_col].astype(str)
    fmt = "%Y%m%d" if raw.str.fullmatch(r"\d{8}").all() else "ISO8601"
    try:
        idx = pd.to_datetime(raw, format=fmt, utc=True).dt.tz_localize(None)
    except ValueError as exc:
        raise ApertureError("Dates must look like 2025-01-31 (day/month order is ambiguous otherwise)") from exc
    out = pd.DataFrame({k: pd.to_numeric(df[names[s]], errors="coerce") for k, s in (("open", "open"), ("high", "high"), ("low", "low"), ("volume", "vol" if "vol" in names else "volume")) if s in names})
    out["close"] = pd.to_numeric(df[close], errors="coerce")
    bad = int(out["close"].isna().sum())
    if bad > 0.05 * len(out):
        raise ApertureError(f"{bad} of {len(out)} closing values are not numbers")
    out.index = pd.DatetimeIndex(idx, name="ts")
    out = out.dropna(subset=["close"])
    if len(out) < 2:
        raise ApertureError("The file has fewer than two usable rows")
    return out


def read_document(raw: bytes, suffix: str) -> str:
    from ..providers.sec import html_to_text

    if suffix == ".pdf":
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            reader = PdfReader(io.BytesIO(raw))
            if len(reader.pages) > 1000:
                raise ApertureError("PDF has more than 1,000 pages")
            return "\n".join(p.extract_text() or "" for p in reader.pages)
        except PyPdfError as exc:
            raise ApertureError("PDF could not be read") from exc
    if suffix in (".txt", ".md", ".html", ".htm"):
        body = raw.decode("utf-8", "replace")
        return html_to_text(body) if suffix.startswith(".htm") else body
    raise ApertureError("Supported files: PDF, HTML, TXT and MD")
