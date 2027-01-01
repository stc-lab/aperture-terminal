"""Shared set-up for the experiments: real data through the terminal's own engine, results saved as JSON."""

import asyncio
import json
import platform
import sys
import time
from pathlib import Path

from aperture import __version__
from aperture.terminal import Terminal


def experiment(fn):
    async def go():
        t, start = Terminal(), time.time()
        try:
            out = await fn(t)
        finally:
            await t.close()
        out = {"experiment": Path(sys.argv[0]).stem, "version": __version__, "python": platform.python_version(), "seconds": round(time.time() - start, 1), **out}
        path = Path(__file__).parent / "results" / f"{out['experiment']}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(out, indent=1, default=str) + "\n")
        print(json.dumps(out, indent=1, default=str))
    asyncio.run(go())
