"""Command-line grammar.

    [SECURITY] FUNCTION [arguments] [name=value ...]     AAPL FA   |  FA AAPL quarterly  |  CORR BTC ETH years=2

A security on its own opens its description. Text that is neither becomes a search.
"""

from __future__ import annotations

import shlex
from typing import Any

from ..core.errors import ApertureError, NotFound
from .base import ALIASES, FUNCTIONS, Function

SECTOR_KEYS = {"EQUITY", "CORP", "GOVT", "CMDTY", "CURNCY", "INDEX", "CRYPTO", "US"}
FUNCTION_FIRST = {"HELP", "SEARCH", "SAVE", "DATA", "SRCH"}  # these take free text, so the next word is never their function


def lookup(code: str) -> Function | None:
    code = code.upper()
    return FUNCTIONS.get(ALIASES.get(code, code))


def parse(line: str, resolve, context: str = "") -> dict[str, Any]:
    """Return {code, params}. ``resolve(symbol)`` raises NotFound for unknown securities; ``context`` is the loaded security."""
    line = line.strip()
    if len(line) > 2000:
        raise ApertureError("Command is too long")
    try:
        tokens = shlex.split(line)
    except ValueError:
        tokens = line.split()
    if not tokens:
        return {"code": "HOME", "params": {}}
    fn = lookup(tokens[0])
    # Securities before a function win over a function with the same letters, so "W GP" is Wayfair's chart, not a watchlist.
    if len(tokens) > 1 and not (fn and fn.code in FUNCTION_FIRST):
        for at in range(1, len(tokens)):
            second = lookup(tokens[at])
            lead = [t for t in tokens[:at] if t.upper() not in SECTOR_KEYS]
            if second and lead and second.params and (second.needs_symbol and len(lead) == 1 or second.params[0].kind == "symbols" and fn is None):
                if all(_known(t, resolve) for t in lead) and not (fn and fn.needs_symbol):
                    return {"code": second.code, "params": _bind(second, [*lead, *tokens[at + 1:]], context, resolve)}
                break
    if fn is None and len(tokens) == 2 and tokens[1] in FUNCTIONS and FUNCTIONS[tokens[1]].needs_symbol:
        resolve(tokens[0])  # "NOTREAL GP" names a security, so say that it is unknown instead of searching
    if fn is not None:
        return {"code": fn.code, "params": _bind(fn, tokens[1:], context, resolve)}
    core = [t for t in tokens if t.upper() not in SECTOR_KEYS]
    if len(core) == 1 and _known(core[0], resolve):
        return {"code": "DES", "params": {"symbol": resolve(core[0]).symbol}}
    return {"code": "SEARCH", "params": {"query": line}}


def _known(token: str, resolve) -> bool:
    try:
        resolve(token)
    except NotFound:
        return False
    return True


def _bind(fn: Function, args: list[str], context: str, resolve) -> dict[str, Any]:
    named: dict[str, Any] = {}
    free: list[str] = []
    names = {p.name.lower(): p for p in fn.params}
    for a in args:
        key, eq, value = a.partition("=")
        if eq and key.lower() in names:
            named[names[key.lower()].name] = value
        elif a.upper() not in SECTOR_KEYS or not (fn.params and fn.params[0].kind in ("symbol", "symbols")):
            free.append(a)
    for i, p in enumerate(fn.params):
        if p.name in named:
            continue
        later = [q for q in fn.params[i + 1:] if q.name not in named]
        if p.kind == "symbol":
            if free and (_known(free[0], resolve) or not context):
                named[p.name] = free.pop(0)
            elif context:
                named[p.name] = context
        elif p.kind == "symbols":
            take = []
            while free and _known(free[0], resolve):
                take.append(free.pop(0))
            if take:
                named[p.name] = ([context, *take] if len(take) == 1 and context and context.upper() != take[0].upper() and fn.code == "COMP" else take)
            elif free and p.default is None and not any(q.kind in ("str", "text", "choice") for q in fn.params):
                resolve(free[0])  # raises a helpful error naming the unknown security
        elif p.kind == "choice":
            hit = next((f for f in free if f.lower() in {c.lower() for c in p.choices if c}), None)
            if hit is not None:
                free.remove(hit)
                named[p.name] = hit
        elif p.kind in ("str", "text"):
            if p.rest or p.kind == "text":
                if free:
                    named[p.name], free = " ".join(free), []
            elif free and not _belongs_later(free[0], later):
                named[p.name] = free.pop(0)
        elif free:
            hit = next((f for f in free if _parses(p, f)), None)
            if hit is not None:
                free.remove(hit)
                named[p.name] = hit
    if free:
        raise ApertureError(f"{fn.code}: did not understand {' '.join(free)!r}. Usage: {usage(fn)}")
    return named


def _belongs_later(token: str, later: list) -> bool:
    """A word that is an option of a later choice, or a number when a later parameter is numeric, is left for that parameter."""
    if any(q.kind == "choice" and token.lower() in {c.lower() for c in q.choices if c} for q in later):
        return True
    return any(q.kind in ("int", "float") and _parses(q, token) for q in later)


def _parses(p, raw: str) -> bool:
    try:
        p.parse(raw)
    except ApertureError:
        return False
    return True


def usage(fn: Function) -> str:
    bits = []
    for p in fn.params:
        if p.kind == "symbol":
            bits.append("<SECURITY>")
        elif p.kind == "symbols":
            bits.append("<SECURITY> ...")
        elif p.kind == "choice":
            bits.append("[" + "|".join(c for c in p.choices if c) + "]")
        else:
            bits.append(f"[{p.name}={p.default if p.default not in (None, '') else '...'}]")
    return " ".join([fn.code, *bits])
