"""Extension loading. Extensions are Python and run with the user's own permissions, so nothing loads until the
user approves the exact file contents (SHA-256). A changed file must be approved again."""

from __future__ import annotations

import hashlib
import importlib.util
import logging
from pathlib import Path

from .functions import base

log = logging.getLogger(__name__)
API_VERSION = 1


class ExtensionAPI:
    """The supported surface. Credentials are deliberately absent; a provider reads only its own key."""

    version = API_VERSION

    def __init__(self, terminal, name: str):
        self._t, self.name = terminal, name

    def function(self, *args, **kwargs):
        return base.function(*args, **{**kwargs, "source": self.name})

    def indicator(self, ind):
        from .analytics.technical import register_indicator
        return register_indicator(ind)

    def model(self, spec):
        from .analytics.ml import register_model
        return register_model(spec)

    def provider(self, cls) -> None:
        if cls.info.id in self._t.providers.items:
            raise ValueError(f"provider {cls.info.id} already exists")
        for d in cls.datasets:
            if not d.licence:
                raise ValueError(f"dataset {d.id} must state its licence")
        self._t.providers.add(cls(self._t.settings, self._t.credentials, self._t.transport))

    def instruments(self, items) -> None:
        self._t.app.save_instruments(items, rank=2)


def discover(terminal) -> list[dict]:
    approved = terminal.app.get("settings", "extensions", {})
    out = []
    for path in sorted((terminal.settings.home / "extensions").glob("*.py")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        state = "approved" if approved.get(path.name) == digest else "changed: approve again" if path.name in approved else "not approved"
        out.append({"name": path.stem, "file": path.name, "sha256": digest, "state": state, "path": path})
    return out


def approve(terminal, file: str, allow: bool = True) -> str:
    match = next((e for e in discover(terminal) if e["file"] == file or e["name"] == file), None)
    if match is None:
        raise base.ApertureError(f"No extension {file!r} in {terminal.settings.home / 'extensions'}")
    approved = terminal.app.get("settings", "extensions", {})
    if allow:
        approved[match["file"]] = match["sha256"]
    else:
        approved.pop(match["file"], None)
    terminal.app.put("settings", "extensions", approved)
    return match["sha256"]


def load_extensions(terminal) -> None:
    terminal.extension_status = {}
    for e in discover(terminal):
        if e["state"] != "approved":
            terminal.extension_status[e["name"]] = e["state"]
            continue
        try:
            load_file(terminal, e["path"])
            terminal.extension_status[e["name"]] = "loaded"
        except Exception as exc:  # one broken extension must not stop the terminal
            log.exception("extension %s failed", e["name"])
            terminal.extension_status[e["name"]] = f"failed: {type(exc).__name__}: {exc}"


def load_file(terminal, path: Path) -> None:
    spec = importlib.util.spec_from_file_location(f"aperture_ext_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if getattr(module, "API_VERSION", None) != API_VERSION:
        raise ValueError(f"extension targets API {getattr(module, 'API_VERSION', None)}, this terminal provides {API_VERSION}")
    module.register(ExtensionAPI(terminal, path.stem))
