"""Terminal functions: one decorated coroutine defines a command, its form, its help entry and its panel.

A function returns a ``View`` made of typed blocks; the interface knows how to draw each block type. Adding a
function therefore needs no frontend work. See docs/EXTENDING.md.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from ..core.errors import ApertureError
from ..core.schemas import Provenance

KINDS = {"symbol", "symbols", "int", "float", "str", "text", "choice", "date"}


@dataclass(frozen=True)
class Param:
    name: str
    kind: str = "str"
    default: Any = None
    label: str = ""
    choices: tuple[str, ...] = ()
    lo: float | None = None
    hi: float | None = None
    advanced: bool = False
    rest: bool = False  # on the command line, takes every remaining word

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown parameter kind {self.kind}")

    def parse(self, raw: Any) -> Any:
        if raw is None or raw == "" or raw == []:
            return self.default
        label = self.label or self.name
        try:
            if self.kind in ("int", "float"):
                value = float(str(raw).replace(",", "").rstrip("%"))
                if not np.isfinite(value):
                    raise ValueError
                if self.kind == "int":
                    value = int(value)
                if (self.lo is not None and value < self.lo) or (self.hi is not None and value > self.hi):
                    raise ApertureError(f"{label} must be between {self.lo:g} and {self.hi:g}")
                return value
            if self.kind == "date":
                return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        except ValueError as exc:
            raise ApertureError(f"{label}: {raw!r} is not a valid {self.kind}") from exc
        if self.kind == "symbols":
            items = raw if isinstance(raw, list) else re.split(r"[\s,]+", str(raw))
            return [str(s).strip().upper() if ":" not in str(s) else str(s).strip() for s in items if str(s).strip()]
        text = str(raw).strip()
        if len(text) > (20000 if self.kind == "text" else 300):
            raise ApertureError(f"{label} is too long")
        if self.kind == "choice":
            match = next((c for c in self.choices if c.lower() == text.lower()), None)
            if match is None:
                raise ApertureError(f"{label} must be one of {', '.join(c for c in self.choices if c)}")
            return match
        return text


@dataclass
class View:
    title: str
    blocks: list[dict] = field(default_factory=list)
    provenance: list[Provenance] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    symbol: str = ""  # security to load into the panel
    live: list[str] = field(default_factory=list)  # instrument ids to stream
    refresh: int = 0  # seconds; 0 means on demand only

    def add(self, *blocks: dict) -> View:
        self.blocks.extend(b for b in blocks if b)
        return self

    def source(self, *items: Provenance | None) -> View:
        seen = {(p.provider, p.dataset) for p in self.provenance}
        for p in items:
            if p is not None and (p.provider, p.dataset) not in seen:
                self.provenance.append(p)
                seen.add((p.provider, p.dataset))
        return self

    def warn(self, *items: str) -> View:
        self.warnings += [w for w in dict.fromkeys(items) if w and w not in self.warnings]
        return self


# -- block constructors ---------------------------------------------------------------------------------
def col(key: str, label: str | None = None, fmt: str = "text", **extra: Any) -> dict:
    """``fmt``: text num num0 num4 pct pct0 chg chgpct big int date datetime bp bar badge. ``link``: command template such as "{symbol} GP"."""
    return {"key": key, "label": key if label is None else label, "fmt": fmt, **extra}


def table(columns: list[dict], rows: list[dict] | pd.DataFrame, title: str = "", **extra: Any) -> dict:
    if isinstance(rows, pd.DataFrame):
        rows = rows.to_dict("records")
    return {"type": "table", "title": title, "columns": columns, "rows": rows, **extra}


def kv(items: list[tuple], title: str = "", cols: int = 3) -> dict:
    """Items are (label, value) or (label, value, fmt)."""
    return {"type": "kv", "title": title, "cols": cols, "items": [{"k": i[0], "v": i[1], "fmt": i[2] if len(i) > 2 else "text"} for i in items]}


def points(s: pd.Series, limit: int = 4000) -> list[list]:
    """[epoch seconds, value]; long series are thinned to keep payloads small, always keeping the last point."""
    s = s.dropna()
    if len(s) > limit:
        s = pd.concat([s.iloc[:-1].iloc[:: len(s) // limit + 1], s.iloc[-1:]])
    t = pd.DatetimeIndex(s.index).as_unit("s").asi8
    return [[int(a), float(b)] for a, b in zip(t, s.to_numpy(float), strict=True)]


def line(name: str, s: pd.Series, **extra: Any) -> dict:
    return {"name": name, "kind": "line", "data": points(s), **extra}


def chart(series: list[dict], title: str = "", height: int = 260, **extra: Any) -> dict:
    """Time-axis chart. Series kinds: line, area, histogram, candles; ``axis`` is right or left."""
    return {"type": "chart", "title": title, "height": height, "series": series, **extra}


def plot(series: list[dict], title: str = "", x: str = "", y: str = "", height: int = 240, **extra: Any) -> dict:
    """Numeric or categorical x. Series: {name, kind: line|scatter|bar|band, x, y, [y2], [labels]}."""
    return {"type": "plot", "title": title, "xlabel": x, "ylabel": y, "height": height, "series": series, **extra}


def heatmap(x: list, y: list, z: Any, title: str = "", lo: float | None = None, hi: float | None = None, fmt: str = "num", diverging: bool = True, **extra: Any) -> dict:
    return {"type": "heatmap", "title": title, "x": list(map(str, x)), "y": list(map(str, y)), "z": np.asarray(z, float).tolist(), "lo": lo, "hi": hi, "fmt": fmt, "diverging": diverging, **extra}


def text(body: str, title: str = "", tone: str = "") -> dict:
    return {"type": "text", "title": title, "body": body, "tone": tone}


def gauge(value: float, label: str, title: str = "", bands: list | None = None) -> dict:
    return {"type": "gauge", "title": title, "value": value, "label": label, "bands": bands or [20, 40, 60, 80]}


def treemap(items: list[dict], title: str, size: str, value: str, hi: float, fmt: str = "chgpct", **extra: Any) -> dict:
    """Tiles {id, label, [sub], [group], size, value}. ``hi`` is the change that gets the full colour."""
    return {"type": "treemap", "title": title, "sizename": size, "valuename": value, "hi": hi, "fmt": fmt, "items": items, **extra}


def rank(items: list[tuple[str, str, float]], title: str, fmt: str = "chgpct", **extra: Any) -> dict:
    """Bars either side of zero: (id, label, value), largest first."""
    return {"type": "rank", "title": title, "fmt": fmt, "items": [{"id": i, "label": n, "v": v} for i, n, v in sorted(items, key=lambda x: -x[2])], **extra}


def world_map(values: list[dict], title: str, lo: float, hi: float, fmt: str = "num1", diverging: bool = False, **extra: Any) -> dict:
    """One figure per country: {c: ISO code, v, y: date}. Values beyond ``lo`` and ``hi`` get the end colours."""
    return {"type": "map", "title": title, "lo": lo, "hi": hi, "fmt": fmt, "diverging": diverging, "values": values, **extra}


def menu(items: list[tuple[str, str, str]], title: str = "") -> dict:
    """Numbered choices: (command, label, description). Typing the number runs the command."""
    return {"type": "menu", "title": title, "items": [{"command": c, "label": n, "desc": d} for c, n, d in items]}


def news_block(items: list[dict], title: str = "") -> dict:
    return {"type": "news", "title": title, "items": items}


# -- registry ---------------------------------------------------------------------------------------------
Handler = Callable[..., Awaitable[View]]


@dataclass(frozen=True)
class Function:
    code: str
    title: str
    category: str
    summary: str
    params: tuple[Param, ...]
    handler: Handler
    aliases: tuple[str, ...] = ()
    needs_symbol: bool = False
    mutates: bool = False
    asset_classes: tuple[str, ...] = ()  # which securities the function suits; empty means any
    source: str = "core"

    def bind(self, raw: dict[str, Any]) -> dict[str, Any]:
        unknown = set(raw) - {p.name for p in self.params}
        if unknown:
            raise ApertureError(f"{self.code} has no parameter {sorted(unknown)[0]!r}")
        return {p.name: p.parse(raw.get(p.name)) for p in self.params}


FUNCTIONS: dict[str, Function] = {}
ALIASES: dict[str, str] = {}
CATEGORIES = ["Markets", "Security", "Company", "Crypto", "Rates & FX", "Macro", "Alternative", "News", "Sentiment", "Quant", "Machine learning", "Portfolio", "Research", "System"]


def function(code: str, title: str, category: str, summary: str, params: list[Param] | None = None, aliases: tuple[str, ...] = (), mutates: bool = False,
             asset_classes: tuple[str, ...] = (), source: str = "core") -> Callable[[Handler], Handler]:
    def wrap(fn: Handler) -> Handler:
        if not re.fullmatch(r"[A-Z][A-Z0-9]{0,9}", code):
            raise ValueError(f"function code {code!r} must be 1-10 capital letters or digits")
        for name in (code, *aliases):
            if name in FUNCTIONS or name in ALIASES:
                raise ValueError(f"function code {name} is already registered")
        if category not in CATEGORIES:
            CATEGORIES.append(category)
        ps = tuple(params or ())
        FUNCTIONS[code] = Function(code, title, category, summary, ps, fn, aliases, bool(ps) and ps[0].kind == "symbol", mutates, asset_classes, source)
        ALIASES.update(dict.fromkeys(aliases, code))
        return fn
    return wrap


def jsonable(x: Any) -> Any:
    """Convert numpy, pandas and dates to JSON. NaN and infinities become null: missing is not zero."""
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple | set | np.ndarray | pd.Series | pd.Index):
        return [jsonable(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float):
        return x if np.isfinite(x) else None
    if x is None or x is pd.NaT or x is pd.NA:
        return None
    if isinstance(x, datetime | date):
        return x.isoformat()
    if hasattr(x, "model_dump"):
        return jsonable(x.model_dump())
    if isinstance(x, bool | int | str):
        return x
    raise TypeError(f"{type(x).__name__} cannot be sent to the interface")
