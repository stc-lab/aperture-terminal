"""Measure start-up time, latency and memory of the real server process on this computer.

    python scripts/benchmark.py            uses (and fills) the normal data folder; run it twice to see cached timings
"""

import json
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil

PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"
STEPS = [("Overview workspace", ["HOME", "WL", "MKT", "BTC GP"]), ("Quant", ["CORR", "BTC RISK", "BTC DIAG", "OPT"]), ("ML laboratory", ["BTC ML volatility"]), ("Regime model", ["BTC HMM"]), ("Document search", ["SRCH energy supply"])]


def post(path, body):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def main():
    started = time.perf_counter()
    p = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "aperture", "--no-browser", "--port", str(PORT)], stderr=subprocess.DEVNULL)
    proc, peak = psutil.Process(p.pid), 0.0
    mb = lambda: proc.memory_info().rss / 2**20  # noqa: E731
    try:
        while True:
            try:
                urllib.request.urlopen(BASE + "/api/meta", timeout=1).read()
                break
            except OSError:
                if p.poll() is not None:
                    sys.exit("server did not start")
                time.sleep(0.05)
        rows = [{"step": "Start-up", "seconds": round(time.perf_counter() - started, 2), "memory_mb": round(mb())}]
        for name, lines in STEPS:
            took, failed = [], []
            for line in lines:
                t = time.perf_counter()
                try:
                    c = post("/api/command", {"line": line})
                    post(f"/api/run/{c['code']}", {"params": c["params"]})
                except urllib.error.HTTPError as exc:
                    failed.append(f"{line}: {json.load(exc).get('error', '')[:100]}")
                took.append(time.perf_counter() - t)
            peak = max(peak, mb())
            rows.append({"step": name, "seconds": round(sum(took), 2), "slowest": round(max(took), 2), "memory_mb": round(mb()), **({"failed": failed} if failed else {})})
        idle = []
        proc.cpu_percent()
        time.sleep(3)
        idle.append(proc.cpu_percent())
        out = {"os": platform.system(), "python": platform.python_version(), "cores": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "idle_cpu_percent": idle[0], "peak_step_memory_mb": round(peak), "steps": rows}
        print(json.dumps(out, indent=1))
        Path(__file__).with_name("benchmark-result.json").write_text(json.dumps(out, indent=1) + "\n")
    finally:
        p.terminate()
        p.wait(10)


if __name__ == "__main__":
    main()
