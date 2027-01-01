"""Help, catalogue, health, settings, model and extension management."""

from __future__ import annotations

import asyncio
import re
import time

import psutil

from .. import machine
from ..config import IN_BROWSER
from ..core.errors import ApertureError
from ..extensions import approve, discover
from .base import ALIASES, CATEGORIES, FUNCTIONS, Param, View, col, function, kv, menu, table, text
from .command import lookup, usage

KEY_STORAGE = "Your API keys: optional, " + ("stored unencrypted in this browser's data for this site. Use free keys only, never one that can trade or spend" if IN_BROWSER else "stored only on this computer with owner-only permissions")


@function("HELP", "Help", "System", "Explain a function or list an area", [Param("topic", "str", "", "Function or area", rest=True)], aliases=("H", "?"))
async def help_(ctx, topic) -> View:
    fn = lookup(topic) if topic else None
    if fn:
        names = [a for a, c in ALIASES.items() if c == fn.code]
        used = [d for p in ctx.providers.items.values() for d in p.datasets if fn.code in d.used_by]
        v = View(f"Help: {fn.code}  {fn.title}").add(text(fn.summary), kv([("Usage", usage(fn)), ("Also", ", ".join(names) or None), ("Area", fn.category), ("Provided by", fn.source)], "", 2))
        if fn.params:
            v.add(table([col("n", "Parameter"), col("l", "Meaning"), col("k", "Type"), col("d", "Default"), col("c", "Choices", wrap=True)], [{"n": p.name, "l": p.label, "k": p.kind, "d": p.default, "c": ", ".join(c for c in p.choices if c) or (f"{p.lo:g} to {p.hi:g}" if p.lo is not None and p.hi is not None else "")} for p in fn.params], "Parameters"))
        if used:
            v.add(table([col("name", "Dataset", link="DATA {id}"), col("provider", "Provider"), col("licence", "Licence", wrap=True)], [d.model_dump() for d in used], "Data used"))
        return v.add(menu([(fn.code, f"Open {fn.code}", "")]))
    area = next((c for c in CATEGORIES if topic and c.lower().startswith(topic.lower())), None)
    if topic and not area:
        raise ApertureError(f"No function or area called {topic!r}. HELP lists them all.")
    v = View("Help" + (f": {area}" if area else ""))
    if not area:
        v.add(text("Commands read SECURITY FUNCTION OPTIONS, for example BTC GP or CORR BTC ETH years=1. The order of security and function does not matter. A panel remembers its security, so GP alone charts the one that is loaded. Options can be given by name."),
              table([col("k", "Key"), col("w", "Action")], [{"k": k, "w": w} for k, w in (("Ctrl+K or /", "Focus the command line"), ("Alt+1 to Alt+4", "Switch panel"), ("Esc", "Close suggestions, then go back"), ("Alt+Left / Alt+Right", "Back and forward"), ("Up / Down", "Command history or suggestions"), ("A number, Enter", "Choose a numbered item"), ("Ctrl+Enter", "Open in the next panel"), ("Alt+M", "Maximise the panel"), ("F2 to F9", "Market keys"))], "Keyboard"))
    for c in [area] if area else CATEGORIES:
        fns = [f for f in FUNCTIONS.values() if f.category == c]
        if fns:
            v.add(menu([(f.code if area and not f.needs_symbol else f"HELP {f.code}" if not area else f.code, f"{f.code}  {f.title}", f.summary) for f in fns], c))
    return v


@function("DATA", "Data Catalogue", "System", "Every dataset: provider, coverage, licence, freshness and use", [Param("query", "str", "", "Filter", rest=True)], aliases=("CATALOGUE", "CATALOG", "DEX"))
async def data(ctx, query) -> View:
    syncs = {}
    for key, source, at, _ in ctx.store.syncs():
        syncs.setdefault(source, (at, key))
    rows = []
    for p in ctx.providers.items.values():
        for d in p.datasets:
            if query and query.lower() not in f"{d.id} {d.name} {d.description} {' '.join(d.asset_classes)} {p.info.name}".lower():
                continue
            ok = p.http.health.last_ok
            at = syncs.get(p.id, (None,))[0]
            rows.append({**d.model_dump(), "classes": ", ".join(d.asset_classes), "used": " ".join(d.used_by), "pname": p.info.name, "state": "OFF" if p.id in ctx.providers.disabled else "NOT IN BROWSER" if p.closed else "NEEDS KEY" if not p.configured else p.http.health.state, "ok": ok or at, "terms": p.info.terms_url, "redistribution": p.info.redistribution, "attribution": p.info.attribution, "limits": p.info.limits, "notes": p.info.notes})
    if not rows:
        raise ApertureError(f"No dataset matches {query!r}")
    v = View("Data Catalogue" + (f": {query}" if query else ""))
    if len(rows) == 1 or any(r["id"] == query for r in rows):
        r = next((r for r in rows if r["id"] == query), rows[0])
        return v.add(kv([("Dataset", r["name"]), ("Provider", r["pname"]), ("Status", r["state"], "badge"), ("Last success", r["ok"], "datetime"), ("Coverage", r["coverage"]), ("Frequency", r["frequency"]), ("Latency", r["latency"]), ("Units", r["units"]), ("Licence", r["licence"]), ("Redistribution", r["redistribution"]), ("Attribution", r["attribution"]), ("Restrictions", r["restrictions"]), ("Provider limits", r["limits"]), ("Key required", "Yes" if r["requires_key"] else "No"), ("Used by", r["used"])], r["id"], 2), text(r["description"] + (" " + r["notes"] if r["notes"] else "")), table([col("n", "Links", url="u")], [{"n": n, "u": u} for n, u in (("Source", r["source_url"]), ("Terms", r["terms"])) if u]))
    return v.add(table([col("name", "Dataset", link="DATA {id}"), col("pname", "Provider"), col("classes", "Classes"), col("coverage", "Coverage"), col("frequency", "Frequency"), col("latency", "Latency"), col("licence", "Licence", wrap=True), col("redistribution", "Redistribution"), col("state", "Status", "badge"), col("ok", "Last success", "datetime")], rows, f"{len(rows)} datasets"))


def _machine(ctx) -> list[tuple]:
    if machine.IN_BROWSER:
        return []
    disk, at_once = machine.disk_free_mb(ctx.settings.home), ctx.heavy.limit
    return [("Disk space free", f"{disk / 1024:,.1f} GB" if disk is not None else None), ("Processor cores", machine.cores(), "int"),
            ("Heavy calculations at once", f"{at_once} of {ctx.heavy.workers}" + (" while this computer is busy" if at_once < ctx.heavy.workers else ""))]


@function("HLTH", "System Health", "System", "Provider status, streaming, memory, storage and extensions", aliases=("STATUS", "SYS"))
async def hlth(ctx) -> View:
    rows = []
    for p in ctx.providers.items.values():
        h = p.http.health
        rows.append({"id": p.id, "name": p.info.name, "state": "OFF" if p.id in ctx.providers.disabled else "NOT IN BROWSER" if p.closed else "NEEDS KEY" if not p.configured else h.state, "ok": h.ok, "failed": h.failed, "ms": h.latency_ms, "last": h.last_ok, "error": h.last_error})
    size = lambda n: (ctx.settings.home / n).stat().st_size if (ctx.settings.home / n).exists() else 0  # noqa: E731
    stats = await asyncio.to_thread(ctx.store.stats)
    vm = psutil.virtual_memory()
    v = View("System Health", refresh=15).warn(*ctx.boot_notes)
    v.add(kv([("Terminal memory", f"{ctx.memory_mb():,.0f} MB of {ctx.settings.memory_budget_mb:,} budget"), ("System memory free", f"{vm.available / 2**30:.1f} of {vm.total / 2**30:.1f} GB" if vm else "hidden from web pages"), ("Stream", ctx.live.status.upper(), "badge"), ("Stream venue", ctx.live.feed_name), ("Reconnects", ctx.live.reconnects, "int"), ("Embedding model", "LOADED" if ctx.embedder.loaded else "ON DISK" if ctx.embedder.installed else "NOT INSTALLED", "badge"),
              ("Prices stored", stats["bars"], "int"), ("Filed facts stored", stats["facts"], "int"), ("Database size", f"{(size('market.duckdb') + size('app.sqlite')) / 2**20:,.1f} MB"), *_machine(ctx), ("Uptime", f"{(time.time() - ctx.started) / 3600:.1f} h"), ("Securities known", ctx.app.query("SELECT count(*) c FROM instruments")[0]["c"], "int"), ("Data folder", str(ctx.settings.home.name))], "", 3))
    v.add(table([col("name", "Provider", link="DATA {name}"), col("state", "Status", "badge"), col("ok", "OK", "int"), col("failed", "Failed", "int"), col("ms", "Latency ms", "num0"), col("last", "Last success", "datetime"), col("error", "Last error", wrap=True)], rows, "Providers this session"))
    ext = getattr(ctx, "extension_status", {})
    if ext:
        v.add(table([col("n", "Extension"), col("s", "Status")], [{"n": n, "s": s} for n, s in ext.items()], "Extensions"))
    return v


@function("SET", "Settings", "System", "Switch providers on or off, choose preferred sources, manage keys", [Param("action", "choice", "view", "Action", ("view", "enable", "disable", "prefer", "release", "contact")), Param("target", "str", "", "Provider or asset class"), Param("value", "str", "", "Preferred provider")], aliases=("SETTINGS",), mutates=True)
async def set_(ctx, action, target, value) -> View:
    ps = ctx.providers
    v = View("Settings")
    if action in ("enable", "disable"):
        if target not in ps.items:
            raise ApertureError(f"Unknown provider {target!r}")
        (ps.disabled.discard if action == "enable" else ps.disabled.add)(target)
        ctx.app.put("settings", "disabled", sorted(ps.disabled))
    elif action == "prefer":
        if value and value not in ps.items:
            raise ApertureError(f"Unknown provider {value!r}")
        prefs = ctx.app.get("settings", "sources", {})
        prefs.pop(target, None)
        if value:
            prefs[target] = value
        ctx.app.put("settings", "sources", prefs)
    elif action == "contact":
        if target and not re.fullmatch(r"[^\s@()<>]{1,64}@[A-Za-z0-9.-]{3,190}", target):
            raise ApertureError("Enter an email address, or SET contact alone to remove it")
        ctx.app.put("settings", "contact", target)
        ps["sec"].set_contact(target)
    elif action == "release":
        before = ctx.memory_mb()
        ctx.release_memory()
        v.warn(f"Caches dropped: {before:,.0f} MB before, {ctx.memory_mb():,.0f} MB after")
    keyed = [{"id": p.info.key_id, "name": p.info.name, "configured": p.configured, "signup": p.info.key_signup, "limits": p.info.limits, "notes": p.info.notes} for p in ps.items.values() if p.info.key_id]
    v.add({"type": "keys", "title": KEY_STORAGE, "items": keyed})
    v.add(table([col("name", "Provider"), col("id", "Id"), col("state", "Status", "badge"), col("t", "", link="SET {cmd} {id}"), col("licence", "Licence", wrap=True), col("limits", "Limits", wrap=True)], [{"name": p.info.name, "id": p.id, "state": "OFF" if p.id in ps.disabled else "ON", "t": "switch on" if p.id in ps.disabled else "switch off", "cmd": "enable" if p.id in ps.disabled else "disable", "licence": p.info.licence, "limits": p.info.limits} for p in ps.items.values()], "Providers"))
    prefs = ctx.app.get("settings", "sources", {})
    if not IN_BROWSER:  # a page cannot reach the documents this is for
        v.add(text("SEC contact: " + ("set" if ctx.settings.contact else "not set, so filing documents, insider trades and 13F holdings are unavailable") + ". The SEC asks automated tools for an address it can reach you at. SET contact you@example.org stores it on this computer and sends it to sec.gov only."))
    return v.add(text("Preferred sources: " + (", ".join(f"{k} from {x}" for k, x in prefs.items()) or "none, using the built-in order") + "\nExample: SET prefer crypto kraken. Free memory with SET release."))


@function("MODEL", "Embedding Model", "System", "Install, load or remove the local language model", [Param("action", "choice", "view", "Action", ("view", "install", "unload"))], mutates=True)
async def model(ctx, action) -> View:
    from ..nlp.embeddings import MODEL_ID, MODEL_URL

    v = View("Embedding Model")
    if action == "install":
        await asyncio.to_thread(ctx.embedder.install)
        async with ctx.heavy:
            n = await asyncio.to_thread(ctx.docs.embed_missing)
        v.add(text(f"Model ready. {n} passages embedded."))
    elif action == "unload":
        ctx.embedder.unload_if_idle(force=True)
    return v.add(kv([("Model", MODEL_ID), ("Licence", "Apache-2.0"), ("Status", "LOADED" if ctx.embedder.loaded else "ON DISK" if ctx.embedder.installed else "NOT INSTALLED", "badge"), ("Source", MODEL_URL.split("/")[2])], "", 2), text("The model turns text into numbers on your own machine. No text leaves it. It unloads after ten idle minutes."), menu([("MODEL install", "Install or update embeddings", "79 MB, checked against a fixed fingerprint"), ("MODEL unload", "Unload from memory", "")]))


@function("EXT", "Extensions", "System", "Review and approve extension files", [Param("action", "choice", "view", "Action", ("view", "approve", "revoke")), Param("name", "str", "", "Extension")], aliases=("EXTENSIONS",), mutates=True)
async def ext(ctx, action, name) -> View:
    v = View("Extensions")
    if action != "view":
        approve(ctx, name, action == "approve")
        v.warn("Restart the terminal for the change to take effect")
    rows = [{**e, "path": None, "sha": e["sha256"][:16], "status": getattr(ctx, "extension_status", {}).get(e["name"], ""), "t": "revoke" if e["state"] == "approved" else "approve"} for e in discover(ctx)]
    v.add(table([col("name", "Extension"), col("state", "Approval", "badge"), col("status", "Status"), col("sha", "SHA-256"), col("t", "", link="EXT {t} {name}")], rows) if rows else text("No extension files found."))
    return v.add(text("Extensions are Python programs that run with your permissions. Read the file before approving it. Approval covers that exact file; any change needs approval again. Copy files into the extensions folder inside the data folder."))


@function("IMPORT", "Import Data", "System", "Bring in your own price history as CSV", aliases=("CSV",))
async def import_(ctx) -> View:
    rows = [{"symbol": i.symbol, "name": i.name, "rows": sum(s[1] for s in ctx.store.sources(i.id))} for i in ctx.app.instruments("imported")]
    v = View("Import Data").add({"type": "upload", "title": "Choose a CSV with a date column and a close column; open, high, low and volume are optional", "accept": ".csv", "endpoint": "/api/import", "fields": [{"name": "symbol", "label": "Symbol, e.g. UKX"}, {"name": "name", "label": "Name"}]})
    return v.add(table([col("symbol", "Ticker", link="{symbol} GP"), col("name", "Name"), col("rows", "Rows", "int")], rows, "Imported") if rows else text("Imported series work in every function, including sentiment recipes that need an index you are licensed to use."))
