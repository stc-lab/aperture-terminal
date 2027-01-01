"""Command line entry point: ``python -m aperture``."""

from __future__ import annotations

import argparse
import http.client
import json
import socket
import sys
import threading
import urllib.request
import webbrowser


def running(port: int) -> bool:
    """Whether this port is already served by Aperture itself."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/api/openapi.json", timeout=2) as r:
            return json.load(r)["info"]["title"] == "Aperture Terminal"
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return False


def free(port: int) -> bool:
    with socket.socket() as s:
        if sys.platform != "win32":  # as the server does, so a port just released counts as free
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(prog="aperture", description="Aperture Terminal")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    parser.add_argument("--port", type=int, help="port to listen on (default 8750)")
    parser.add_argument("--data-folder", action="store_true", help="print where your data is kept and exit")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # show messages at once when written to a file

    from . import machine
    from .config import Settings
    from .core.errors import ApertureError

    machine.limit_libraries()

    settings = Settings()
    if args.data_folder:
        return print(settings.home)

    import uvicorn

    from .api.server import create_app
    from .terminal import Terminal

    if args.port:
        settings.port = args.port
    if settings.host not in ("127.0.0.1", "localhost", "::1"):
        print("Refusing to start: Aperture has no login, so it only listens on this computer.", file=sys.stderr)
        raise SystemExit(2)
    if not free(settings.port):
        if running(settings.port):  # two engines cannot share one data folder
            url = f"http://127.0.0.1:{settings.port}"
            print(f"Aperture Terminal is already running at {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return
        other = None if args.port else next((p for p in range(settings.port + 1, settings.port + 20) if free(p)), None)
        if other is None:
            print(f"Port {settings.port} is used by another program. Choose another with --port.", file=sys.stderr)
            raise SystemExit(2)
        print(f"Port {settings.port} is used by another program, so {other} is used instead.")
        settings.port = other
    try:
        terminal = Terminal(settings)
    except ApertureError as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from None
    url = f"http://127.0.0.1:{settings.port}"
    print(f"Aperture Terminal is starting at {url}  (Ctrl+C stops it)")
    if not args.no_browser:
        threading.Timer(2.0, webbrowser.open, [url]).start()
    if (left := machine.disk_free_mb(settings.home)) is not None and left < 2 * machine.DISK_RESERVE_MB:
        print(f"The disk has only {left:,.0f} MB free. Stored data can be read, but new data may not be kept.")
    uvicorn.run(create_app(settings, terminal=terminal), host=settings.host, port=settings.port, log_level="warning", timeout_graceful_shutdown=5, ws_max_size=65536)


if __name__ == "__main__":
    main()
