"""Self-contained HTML research reports: every figure keeps its command, parameters, source and licence.

A report lists the exact commands that produced it, so anyone with the same data can run it again. Charts are plain
SVG, there are no scripts or remote files, and all text is escaped.
"""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import UTC, datetime
from html import escape

import numpy as np

from . import __version__

COLOURS = ("#1f6fc0", "#c4500f", "#00836a", "#9a6700", "#b8326c", "#16801f", "#6f5bd0", "#b83c3a")
CSS = """body{font:14px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1b1f24}h2{margin-top:2.5rem;border-top:1px solid #c9d0d8;padding-top:1rem}
table{border-collapse:collapse;font-size:12px;margin:.5rem 0}th,td{padding:2px 10px 2px 0;text-align:left;border-bottom:1px solid #e3e7ec;vertical-align:top}.n{text-align:right;font-variant-numeric:tabular-nums}
code,pre{font:12px/1.5 ui-monospace,monospace;background:#f3f5f7;padding:1px 4px;overflow-wrap:anywhere}pre{padding:8px;white-space:pre-wrap}.note{color:#5b6570;font-size:12px}svg{width:100%;height:auto}.key{display:inline-block;margin-right:1rem;font-size:12px}.key i{display:inline-block;width:12px;height:3px;margin-right:5px;vertical-align:middle}"""
MAX_ROWS = 60


def fmt(v, kind: str = "text") -> str:
    if v is None or v == "" or (isinstance(v, float) and not np.isfinite(v)):
        return "–"
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        s = str(v)
        return s[:4] if kind == "year" else s[:10] if kind == "date" else s[:16].replace("T", " ") if kind == "datetime" else s
    if kind.startswith(("pct", "chgpct")):
        d = int(kind[-1]) if kind[-1].isdigit() else 2
        return f"{v * 100:{'+' if kind.startswith('chg') else ''},.{d}f}%"
    if kind == "int":
        return f"{v:,.0f}"
    if kind == "bp":
        return f"{v:.1f} bp"
    if kind == "big":
        for n, s in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
            if abs(v) >= n:
                return f"{v / n:,.2f}{s}"
    if kind[-1:].isdigit():
        return f"{v:{'+' if kind.startswith('chg') else ''},.{kind[-1]}f}"
    return f"{v:,.4g}" if abs(v) < 1000 else f"{v:,.2f}"


def _axis(lo: float, hi: float, n: int = 4) -> list[float]:
    return [lo + (hi - lo) * i / n for i in range(n + 1)] if hi > lo else [lo]


def svg(series: list[dict], dates: bool, title: str) -> str:
    """Lines, areas, points and bars. ``series`` items are {name, x, y, kind}; x must be numeric."""
    clean = []
    for s in series:
        xy = [(a, b) for a, b in zip(s["x"], s["y"], strict=False) if a is not None and b is not None and np.isfinite(a) and np.isfinite(b)]
        if len(xy) > 700:
            xy = xy[:: len(xy) // 700 + 1] + xy[-1:]
        if xy:
            clean.append((s["name"], s.get("kind", "line"), xy))
    if not clean:
        return ""
    xs, ys = [p[0] for _, _, a in clean for p in a], [p[1] for _, _, a in clean for p in a]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if any(k in ("bar", "histogram") for _, k, _ in clean):
        y0, y1 = min(y0, 0), max(y1, 0)
    pad = (y1 - y0) * 0.05 or abs(y1) * 0.05 or 1
    y0, y1 = y0 - pad, y1 + pad
    w, h, left, foot = 900, 260, 62, 22
    px = lambda x: left + (x - x0) / ((x1 - x0) or 1) * (w - left - 8)  # noqa: E731
    py = lambda y: 8 + (y1 - y) / (y1 - y0) * (h - foot - 8)  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title or "chart", True)}">']
    for y in _axis(y0, y1):
        out.append(f'<line x1="{left}" x2="{w - 8}" y1="{py(y):.1f}" y2="{py(y):.1f}" stroke="#e3e7ec"/><text x="{left - 6}" y="{py(y) + 4:.1f}" text-anchor="end" font-size="11" fill="#5b6570">{fmt(float(y))}</text>')
    for i, x in enumerate(_axis(x0, x1, 5)):
        label = datetime.fromtimestamp(x, UTC).strftime("%b %Y") if dates else fmt(float(x))
        out.append(f'<text x="{px(x):.1f}" y="{h - 5}" text-anchor="{"start" if i == 0 else "end" if i == 5 else "middle"}" font-size="11" fill="#5b6570">{label}</text>')
    for i, (_, kind, a) in enumerate(clean):
        c = COLOURS[i % len(COLOURS)]
        if kind == "scatter":
            out += [f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="2.5" fill="{c}"/>' for x, y in a]
        elif kind in ("bar", "histogram"):
            bw = max(1, (w - left) / len(a) * 0.7)
            out += [f'<rect x="{px(x) - bw / 2:.1f}" y="{min(py(y), py(0)):.1f}" width="{bw:.1f}" height="{abs(py(y) - py(0)):.1f}" fill="{c}"/>' for x, y in a]
        else:
            out.append(f'<polyline fill="none" stroke="{c}" stroke-width="1.6" points="{" ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in a)}"/>')
    legend = "".join(f'<span class="key"><i style="background:{COLOURS[i % len(COLOURS)]}"></i>{escape(n)}</span>' for i, (n, _, _) in enumerate(clean)) if len(clean) > 1 else ""
    return "".join(out) + f"</svg>{legend}"


def _table(b: dict) -> str:
    cols = [c for c in b["columns"] if c["fmt"] != "bar" and c["label"]]
    numeric = lambda c: "n" if c["fmt"] not in ("text", "badge", "date", "datetime", "year", "country") else ""  # noqa: E731
    head = "".join(f'<th class="{numeric(c)}">{escape(str(c["label"]))}</th>' for c in cols)
    body = "".join("<tr>" + "".join(f'<td class="{numeric(c)}">{escape(fmt(r.get(c["key"]), c["fmt"]))}</td>' for c in cols) + "</tr>" for r in b["rows"][:MAX_ROWS])
    more = f'<p class="note">First {MAX_ROWS} of {len(b["rows"])} rows.</p>' if len(b["rows"]) > MAX_ROWS else ""
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{more}"


def block(b: dict) -> str:
    title = f"<h3>{escape(str(b['title']))}</h3>" if b.get("title") else ""
    kind = b["type"]
    if kind == "table":
        return title + _table(b)
    if kind == "kv":
        return title + "<table>" + "".join(f"<tr><th>{escape(str(i['k']))}</th><td class='n'>{escape(fmt(i['v'], i['fmt']))}</td></tr>" for i in b["items"]) + "</table>"
    if kind == "text":
        return title + "".join(f"<p>{escape(p)}</p>" for p in str(b.get("text", "")).split("\n") if p)
    if kind == "chart":
        rows = [{"name": s["name"], "kind": s["kind"], "x": [p[0] for p in s["data"]], "y": [p[4] if s["kind"] == "candles" else p[1] for p in s["data"]]} for s in b["series"]]
        return title + svg(rows, True, b.get("title", ""))
    if kind == "plot":
        rows, names = [], []
        for s in b["series"]:
            x = s["x"]
            if x and not isinstance(x[0], (int, float)):
                names = names or [str(v) for v in x]
                x = [names.index(str(v)) if str(v) in names else None for v in x]
            rows.append({**s, "x": x})
        note = f'<p class="note">Horizontal axis: {escape(", ".join(f"{i} = {n}" for i, n in enumerate(names)))}</p>' if names else f'<p class="note">{escape(b.get("xlabel", ""))} against {escape(b.get("ylabel", ""))}</p>'
        return title + svg(rows, False, b.get("title", "")) + note
    if kind == "heatmap" and len(b["x"]) <= 16:
        cols = [{"key": "_", "label": " ", "fmt": "text"}, *({"key": str(i), "label": x, "fmt": b["fmt"]} for i, x in enumerate(b["x"]))]
        return title + _table({"columns": cols, "rows": [{"_": y, **{str(i): v for i, v in enumerate(z)}} for y, z in zip(b["y"], b["z"], strict=True)]})
    if kind == "gauge":
        return title + f"<p>{escape(str(b.get('label', '')))} <strong>{escape(fmt(b.get('value'), 'num1'))}</strong></p>"
    if kind in ("treemap", "map", "rank"):
        names = {"treemap": ("label", "value"), "map": ("c", "v"), "rank": ("label", "v")}[kind]
        size = [{"key": "size", "label": b["sizename"], "fmt": "big"}] if kind == "treemap" else []
        return title + _table({"columns": [{"key": names[0], "label": "Name", "fmt": "text"}, *size, {"key": names[1], "label": b.get("valuename", "Value"), "fmt": b["fmt"]}], "rows": b["items"] if "items" in b else b["values"]})
    if kind == "flow":
        return title + _table({"columns": [{"key": "label", "label": "Line", "fmt": "text"}, {"key": "value", "label": "Amount", "fmt": "big"}], "rows": b["nodes"]})
    if kind in ("menu", "keys", "upload", "quote"):
        return ""
    return title + '<p class="note">This view is interactive and is not drawn in reports. Run the command to see it.</p>'


def render(title: str, sections: list[dict], notes: str = "") -> str:
    """``sections`` are view payloads as returned by the API, plus ``line``, the command that made each one."""
    now = datetime.now(UTC)
    digest = hashlib.sha256(json.dumps([s.get("blocks", []) for s in sections], sort_keys=True, default=str).encode()).hexdigest()
    out = [f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><title>{escape(title)}</title><style>{CSS}</style></head><body><h1>{escape(title)}</h1>']
    out.append(f'<p class="note">Built {now:%Y-%m-%d %H:%M} UTC with Aperture Terminal {__version__}. For research; not investment advice.</p>')
    if notes:
        out.append("".join(f"<p>{escape(p)}</p>" for p in notes.split("\n") if p.strip()))
    for s in sections:
        out.append(f"<h2>{escape(s['title'])}</h2><p class='note'>Command: <code>{escape(s['line'])}</code></p>")
        if s.get("error"):
            out.append(f"<p>Not available: {escape(s['error'])}</p>")
            continue
        out += [block(b) for b in s["blocks"]]
        out += [f'<p class="note">Note: {escape(w)}</p>' for w in s["warnings"]]
        if s["provenance"]:
            out.append("<table><thead><tr><th>Source</th><th>Dataset</th><th>Data to</th><th>Retrieved</th><th>Freshness</th><th>Licence</th></tr></thead><tbody>" + "".join(
                f"<tr><td>{escape(p['name'])}</td><td>{escape(p['dataset'])}</td><td>{escape(fmt(p['observed_at'], 'date'))}</td><td>{escape(fmt(p['retrieved_at'], 'datetime'))}</td><td>{escape(str(p['freshness']))}</td><td>{escape(p['licence'])}</td></tr>" for p in s["provenance"]) + "</tbody></table>")
    out.append("<h2>Reproduce</h2><p>Run these commands in order. Results match when the underlying data has not been revised.</p><pre>" + escape("\n".join(s["line"] for s in sections)) + f"</pre><p class='note'>Python {platform.python_version()}, content SHA-256 {digest}. Source licences may restrict sharing; check the tables above first.</p></body></html>")
    return "".join(out)
