"""Serve the real application on made-up data, for browser tests. Uses a throwaway folder."""

import sys
import tempfile
from pathlib import Path

import fakeworld
import uvicorn

from aperture.api.server import create_app
from aperture.config import Settings
from aperture.terminal import Terminal


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    start = Terminal.start

    async def patched(self):
        self.live.feeds = {}  # browser tests never contact a real exchange
        for p in self.providers.items.values():
            p.http._limiter.per_second, p.http._limiter.burst, p.http._limiter._tokens = 1e6, 10**6, 1e6
        await start(self)
    Terminal.start = patched
    with tempfile.TemporaryDirectory() as home:
        uvicorn.run(create_app(Settings(home=Path(home), port=port, contact="tests@example.org"), fakeworld.transport()), host="127.0.0.1", port=port, log_level="warning")


main()
