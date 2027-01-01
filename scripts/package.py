"""Build a wheel that contains the interface, so users need Python only. Needs `pip install build` and Node.js."""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "backend/aperture/web"


def main():
    npm = shutil.which("npm") or sys.exit("Node.js is needed to build the interface")
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    shutil.copytree(ROOT / "frontend/dist", WEB, dirs_exist_ok=True)
    try:
        subprocess.run([sys.executable, "-m", "build", "--wheel", str(ROOT / "backend")], check=True)
    finally:
        shutil.rmtree(WEB)  # only the copy made above


if __name__ == "__main__":
    main()
