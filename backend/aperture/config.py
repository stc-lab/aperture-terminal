"""Runtime configuration. Everything has a working default; nothing requires an account or a key."""

from __future__ import annotations

import json
import logging
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_data_dir

from . import machine

log = logging.getLogger(__name__)
IN_BROWSER = machine.IN_BROWSER  # the browser edition; see aperture/browser
HERE = "in this browser" if IN_BROWSER else "on this computer"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        log.warning("%s is not an integer; using %s", name, default)
        return default


@dataclass
class Settings:
    home: Path = field(
        default_factory=lambda: Path(os.environ.get("APERTURE_HOME") or user_data_dir("aperture-terminal", False))
    )
    host: str = field(default_factory=lambda: os.environ.get("APERTURE_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("APERTURE_PORT", 8750))
    # Optional contact string sent only to services that ask automated clients to identify
    # themselves (SEC EDGAR). It is never sent to any other provider.
    contact: str = field(default_factory=lambda: os.environ.get("APERTURE_CONTACT", ""))
    duckdb_memory_mb: int = field(default_factory=lambda: _env_int("APERTURE_DUCKDB_MB", machine.limits()["duckdb"]))
    memory_budget_mb: int = field(default_factory=lambda: _env_int("APERTURE_MEMORY_MB", machine.limits()["memory"]))
    cpu_workers: int = field(default_factory=lambda: _env_int("APERTURE_WORKERS", machine.limits()["workers"]))
    offline: bool = field(default_factory=lambda: os.environ.get("APERTURE_OFFLINE", "") in ("1", "true"))

    def __post_init__(self) -> None:
        self.home = Path(self.home)
        for sub in ("", "models", "extensions", "imports"):
            (self.home / sub).mkdir(parents=True, exist_ok=True)


class Credentials:
    """User-supplied API keys.

    Environment variables (``APERTURE_KEY_<ID>``) win over the local file, which is written with
    owner-only permissions. Values are never returned by the API nor written to logs.
    """

    def __init__(self, home: Path):
        self._path = home / "credentials.json"
        self._values: dict[str, str] = {}
        if self._path.exists():
            try:
                self._values = json.loads(self._path.read_text())
            except (OSError, ValueError) as exc:
                log.error("credentials file unreadable (%s); ignoring it", type(exc).__name__)

    @staticmethod
    def _env(key_id: str) -> str:
        return "APERTURE_KEY_" + key_id.upper()

    def get(self, key_id: str) -> str | None:
        return os.environ.get(self._env(key_id)) or self._values.get(key_id) or None

    def set(self, key_id: str, value: str) -> None:
        if not re.fullmatch(r"[a-z0-9_]{2,32}", key_id):
            raise ValueError("invalid credential name")
        value = value.strip()
        if value:
            self._values[key_id] = value
        else:
            self._values.pop(key_id, None)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w") as fh:
            json.dump(self._values, fh)
        tmp.replace(self._path)

    def secrets(self) -> list[str]:
        env = [v for k, v in os.environ.items() if k.startswith("APERTURE_KEY_") and v]
        return [*self._values.values(), *env]


class RedactingFilter(logging.Filter):
    """Strips key material from every log record, whether we know the value or only its shape."""

    PATTERN = re.compile(r"(?i)((?:api[_-]?key|apikey|token|secret|authorization)[\"']?\s*[=:]\s*[\"']?)([^\s&\"']+)")

    def __init__(self, credentials: Credentials):
        super().__init__()
        self._credentials = credentials

    def scrub(self, text: str) -> str:
        for secret in self._credentials.secrets():
            if len(secret) >= 6:
                text = text.replace(secret, "***")
        return self.PATTERN.sub(r"\1***", text)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.scrub(record.getMessage())
        record.args = ()
        return True


def configure_logging(credentials: Credentials, level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter(credentials))
    logging.basicConfig(level=level, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
