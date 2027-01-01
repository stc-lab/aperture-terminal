#!/usr/bin/env python3
"""Set up and start Aperture Terminal on Windows, macOS or Linux.

    python start.py              set up if needed, then start
    python start.py --setup      set up only
    python start.py --no-browser --port 8800

Without Python, use start.bat (Windows), start.command (macOS) or start.sh (Linux) instead: they fetch it themselves.
Everything is installed inside this folder. Nothing global is changed and no administrator rights are needed.
"""

import hashlib
import os
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV, WEB, TOOLS = ROOT / ".venv", ROOT / "frontend", ROOT / ".tools"
WINDOWS = os.name == "nt"
PY = ENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
SPACE_MB = 1500
NODE = "22.24.0"
NODE_FILES = {  # from https://nodejs.org/dist/v22.24.0/SHASUMS256.txt
    "linux-x64.tar.gz": "041b90ba23e6cdf953295aa9eb437e4eba1e161eb492d52b63c1860ae428a463",
    "linux-arm64.tar.gz": "c43161714546e5d65752727747aa2cec49248b03429bc26d406a8c1b097cee85",
    "darwin-x64.tar.gz": "c31d8e8e0312aa534472f9bbc08745cc00df11ec32038a29a52c34a486478741",
    "darwin-arm64.tar.gz": "3c50870c74752340f1413be9b5005f1b1d71dbbe8e1a890a9425568614a75b5b",
    "win-x64.zip": "4263b6f719b291ceec663d4416100e745429f3981e76eb97d362409e635e3366",
}


def run(*cmd, cwd=ROOT, env=None):
    print("+", " ".join(map(str, cmd)), flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, check=True)


def works(*cmd):
    try:
        return subprocess.run([str(c) for c in cmd], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def newest(paths):
    return max((p.stat().st_mtime for p in paths if p.is_file()), default=0)


def environment():
    """The private Python environment. One that no longer runs, after a Python upgrade or a moved folder, is rebuilt."""
    wanted = hashlib.sha256((ROOT / "backend/pyproject.toml").read_bytes() + str(ROOT).encode()).hexdigest()
    stamp = ENV / "aperture-stamp"
    if stamp.exists() and stamp.read_text() == wanted and works(PY, "-c", "import aperture, pip"):
        return
    free = shutil.disk_usage(ROOT).free / 2**20
    if free < SPACE_MB:
        sys.exit(f"Set-up needs about {SPACE_MB:,} MB of free disk space here, and there are {free:,.0f} MB. Nothing was changed.")
    if sys.maxsize < 2**32:
        sys.exit("A 64-bit Python is needed. Use start.bat (Windows), start.command (macOS) or start.sh (Linux), which bring one.")
    if not works(PY, "-m", "pip", "--version"):
        if ENV.exists() and any(ENV.iterdir()) and not (ENV / "pyvenv.cfg").exists():
            sys.exit(f"{ENV} exists but is not a Python environment. Move it away and run this again.")
        print("Creating a private Python environment in .venv")
        venv.create(ENV, with_pip=True, clear=True)
    run(PY, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-e", ROOT / "backend")
    stamp.write_text(wanted)


def node():
    """A folder to put first on PATH: empty if this computer has a suitable Node.js, otherwise a private copy."""
    if os.environ.get("APERTURE_PRIVATE_TOOLS") != "1" and shutil.which("npm") and works("node", "-e", "const [a, b] = process.versions.node.split('.'); process.exit(a > 22 || (a == 22 && b >= 12) ? 0 : 1)"):
        return ""
    system = {"Windows": "win", "Darwin": "darwin", "Linux": "linux"}.get(platform.system(), "")
    chip = "x64" if WINDOWS or platform.machine().lower() in ("x86_64", "amd64") else "arm64" if platform.machine().lower() in ("arm64", "aarch64") else ""
    name = f"{system}-{chip}.{'zip' if WINDOWS else 'tar.gz'}"
    if name not in NODE_FILES:
        sys.exit("Node.js 22.12 or newer is needed once, to build the interface: https://nodejs.org/")
    folder = TOOLS / f"node-v{NODE}-{system}-{chip}"
    binaries = folder if WINDOWS else folder / "bin"
    if not (folder / "aperture-ok").exists():
        print("No suitable Node.js found. Fetching a private copy into .tools (about 50 MB, once).", flush=True)
        TOOLS.mkdir(exist_ok=True)
        file = TOOLS / f"node-v{NODE}-{name}"
        fetch(f"https://nodejs.org/dist/v{NODE}/{file.name}", file, NODE_FILES[name])
        if WINDOWS:
            with zipfile.ZipFile(file) as z:
                z.extractall(TOOLS)
        else:
            with tarfile.open(file) as t:
                t.extractall(TOOLS, filter="data")
        file.unlink()
        (folder / "aperture-ok").touch()
    return str(binaries)


def fetch(url, file, sha256):
    context = ssl.create_default_context()
    found = subprocess.run([str(PY), "-c", "import certifi; print(certifi.where())"], capture_output=True, text=True)
    if found.returncode == 0:  # some Python installers for macOS come without any certificates
        context.load_verify_locations(found.stdout.strip())
    try:
        with urllib.request.urlopen(url, timeout=60, context=context) as r, open(file, "wb") as out:
            shutil.copyfileobj(r, out, 1 << 20)
    except OSError as exc:
        file.unlink(missing_ok=True)
        sys.exit(f"Could not download {url}: {exc}. Check the internet connection and run this again.")
    if hashlib.sha256(file.read_bytes()).hexdigest() != sha256:
        file.unlink()
        sys.exit(f"{file.name} does not match its fingerprint, so it was deleted. Try again later.")


def interface():
    built = WEB / "dist/index.html"
    sources = [*(WEB / "src").rglob("*"), WEB / "package-lock.json", WEB / "index.html"]
    if built.exists() and newest(sources) <= built.stat().st_mtime:
        return
    path = os.pathsep.join(filter(None, [node(), os.environ.get("PATH", "")]))
    npm, env = shutil.which("npm", path=path), {**os.environ, "PATH": path}
    run(npm, "ci", "--no-audit", "--no-fund", cwd=WEB, env=env)
    run(npm, "run", "build", cwd=WEB, env=env)


def main():
    if sys.version_info < (3, 11):  # noqa: UP036 - an older Python hands over to the starter, which brings its own
        starter = [str(ROOT / "start.bat")] if WINDOWS else ["sh", str(ROOT / "start.sh")]
        sys.exit(subprocess.run(starter + sys.argv[1:]).returncode)
    args = [a for a in sys.argv[1:] if a != "--setup"]
    try:
        environment()
        interface()
        if "--setup" in sys.argv:
            return print("Ready.")
        sys.exit(subprocess.run([str(PY), "-m", "aperture", *args]).returncode)
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Set-up stopped: {' '.join(map(str, exc.cmd))} failed. Fix the message above and run this again.")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
