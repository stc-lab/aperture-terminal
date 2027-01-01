"""Build the browser edition: a folder of static files that any web host can serve. Needs Node.js.

    python scripts/build_browser.py                   everything, into frontend/dist-browser
    python scripts/build_browser.py --companies 5     a quick build with few company copies
    python scripts/build_browser.py --no-data         no copied data at all

The Python runtime comes from the Pyodide release and a few packages from PyPI, each checked against a fixed
fingerprint. Nothing is loaded from a third party when the page runs.
"""

import argparse
import email
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE, OUT = ROOT / ".browser-cache", ROOT / "frontend/dist-browser"
VERSION = "314.0.8"
RUNTIME = (f"https://github.com/pyodide/pyodide/releases/download/{VERSION}/pyodide-{VERSION}.tar.bz2", "ce4ac9b450c22b1cee278ddda7c12ee5b83acb1f967d0675fff189be6739e574")
CORE = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip")
FIRST = ["numpy", "pandas", "scipy", "duckdb", "pydantic", "httpx", "platformdirs", "python-dateutil", "tzdata", "fastapi", "starlette", "defusedxml", "pypdf"]
LATER = ["statsmodels", "scikit-learn", "arch"]  # fetched after the first screen is up
PYPI = {
    "arch": ("8.0.0", "https://files.pythonhosted.org/packages/d6/40/7b7ac152c35c32da2a00ba3523ea84c358478b12ee7b3b2b6892e5b9d81b/arch-8.0.0-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl",
             "8c1f1d8abefab2f69f7fdbef08cc18c8377667d3b8d197a1f301d97f0e686cd2", ["numpy", "scipy", "pandas", "statsmodels"]),
    # Newer than the runtime's own copies, which have published security advisories. Some later anyio releases need a
    # Python module that browsers lack, so run e2e/engine-check.mjs after changing these.
    "starlette": ("1.11.2", "https://files.pythonhosted.org/packages/4f/c5/fe416a5a1e7666ad242bfe3fc875a3e0bc41636d0dbe55392ea6cabdda36/starlette-1.11.2-py3-none-any.whl",
                  "90b90d0111f9dee1411d613b4a57efb31e6cd8c3f506efddd5f7b15dd32e1aa1", ["anyio"]),
    "anyio": ("4.15.0", "https://files.pythonhosted.org/packages/21/a6/2b21ce5ebe4d8938a247c9b0dbb7271566ae559b01795c83ea4bb2660ed7/anyio-4.15.0-py3-none-any.whl",
              "7ecd9937369ffce8bba0b5ccb9b3a9507b101b0ed50256aecfbab27e6c2acb99", ["idna", "typing-extensions"]),
    "idna": ("3.22", "https://files.pythonhosted.org/packages/30/a7/caf58945e4b58d65a2e1600a58874c054186ed409c4ea39de423a0862dcb/idna-3.22-py3-none-any.whl",
             "31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4", []),
    "typing-extensions": ("4.16.0", "https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl",
                          "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8", []),
    "defusedxml": ("0.7.1", "https://files.pythonhosted.org/packages/07/6c/aa3f2f849e01cb6a001cd8554a88d4c77c5c1a31c95bdf1cf9301e6d9ef4/defusedxml-0.7.1-py2.py3-none-any.whl",
                   "a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61", []),
    "pypdf": ("7.4.2", "https://files.pythonhosted.org/packages/22/9e/d1dfa9f3fe72390050fff365c34137aab93f9d46771046fdd33ba0281ada/pypdf-7.4.2-py3-none-any.whl",
              "50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7", []),
}


def digest(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def download(url: str, sha256: str) -> Path:
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        print("Downloading", path.name)
        part = path.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as r, part.open("wb") as fh:  # noqa: S310 - fixed https addresses above
            shutil.copyfileobj(r, fh, 1 << 20)
        part.replace(path)
    if digest(path) != sha256:
        path.unlink()
        sys.exit(f"{path.name} does not match its fingerprint; nothing was built")
    return path


def key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def closure(names: list[str], packages: dict) -> list[str]:
    seen: list[str] = []

    def visit(name):
        if key(name) not in seen:
            seen.append(key(name))
            for d in packages[key(name)]["depends"]:
                visit(d)
    for n in names:
        visit(n)
    return seen


def portable(wheel: Path, target: Path) -> None:
    """arch ships compiled loops for desktop systems and the same loops in Python. Keep the Python ones."""
    with zipfile.ZipFile(wheel) as src, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if not item.filename.endswith((".so", ".pyx", ".c")) and "/tests/" not in item.filename:
                dst.writestr(item, src.read(item))


def precompile(files: list[Path]) -> list[str]:
    return [shutil.which("node"), str(ROOT / "scripts/precompile.mjs"), str(CACHE / f"pyodide-{VERSION}"), *map(str, files)]


def compiled(files: list[Path], store: Path) -> None:
    """Swap wheels for precompiled ones, remembered between builds. Split across processes, as it takes minutes otherwise."""
    todo = [f for f in files if not (store / f.name).exists()]
    if todo:
        print("Compiling", len(todo), "packages")
        store.mkdir(exist_ok=True)
        todo.sort(key=lambda f: -f.stat().st_size)
        jobs = min(os.cpu_count() or 1, 4)
        running = [subprocess.Popen(precompile(todo[i::jobs])) for i in range(min(jobs, len(todo)))]
        if any([p.wait() for p in running]):
            sys.exit("Compiling the packages failed")
        for f in todo:
            shutil.copyfile(f, store / f.name)
    for f in files:
        if f not in todo:
            shutil.copyfile(store / f.name, f)


def runtime(engine: Path) -> dict:
    archive = download(*RUNTIME)
    unpacked = CACHE / f"pyodide-{VERSION}"
    if not (unpacked / "done").exists():
        print("Unpacking the Python runtime")
        unpacked.mkdir(exist_ok=True)
        with tarfile.open(archive) as tar:
            for m in tar:
                name = Path(m.name).name
                if m.isfile() and (name in CORE or name == "pyodide-lock.json" or name.endswith(".whl")) and "tests" not in name:
                    with tar.extractfile(m) as src, (unpacked / name).open("wb") as dst:
                        shutil.copyfileobj(src, dst)
        (unpacked / "done").touch()
    for name in CORE:
        shutil.copyfile(unpacked / name, engine / name)
    lock = json.loads((unpacked / "pyodide-lock.json").read_text(encoding="utf-8"))
    packages = {key(k): v for k, v in lock["packages"].items()}
    for name, (version, url, sha256, depends) in PYPI.items():
        wheel = download(url, sha256)
        file = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
        if name == "arch":
            portable(wheel, engine / file)
        else:
            shutil.copyfile(wheel, engine / file)
        packages[name] = {"name": name, "version": version, "file_name": file, "install_dir": "site", "sha256": digest(engine / file), "package_type": "package",
                          "imports": [name.replace("-", "_")], "depends": depends, "unvendored_tests": False}
    wanted = closure(FIRST + LATER, packages)
    notices = ["Software served with this page. Each package's licence text is inside its .whl file, which is a zip archive.", "",
               f"Pyodide {VERSION} - MPL-2.0 - https://github.com/pyodide/pyodide (source code)"]
    for name in wanted:
        file = packages[name]["file_name"]
        if not (engine / file).exists():
            shutil.copyfile(unpacked / file, engine / file)
        if digest(engine / file) != packages[name]["sha256"]:
            sys.exit(f"{file} does not match its fingerprint")
        with zipfile.ZipFile(engine / file) as z:
            meta = email.message_from_bytes(z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))))
        licence = meta["License-Expression"] or next((c.split(" :: ")[-1] for c in meta.get_all("Classifier", []) if c.startswith("License ::")), "") or (meta["License"] or "see package").splitlines()[0]
        notices.append(f"{meta['Name']} {meta['Version']} - {licence}")
    recipe = hashlib.sha256((ROOT / "scripts/precompile.mjs").read_bytes() + json.dumps(PYPI).encode()).hexdigest()[:8]
    compiled([engine / packages[n]["file_name"] for n in wanted], CACHE / f"compiled-{VERSION}-{recipe}")
    for n in wanted:
        packages[n]["sha256"] = digest(engine / packages[n]["file_name"])
    lock["packages"] = {n: packages[n] for n in wanted}  # the loader looks names up in this normalised form
    (engine / "pyodide-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    (engine / "THIRD_PARTY.txt").write_text("\n".join(notices) + "\n", encoding="utf-8")
    return packages


def source(engine: Path, packages: dict) -> None:
    """The terminal's own Python code, named by content so an old copy is never reused."""
    package, target = ROOT / "backend/aperture", engine / "aperture.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(package.rglob("*")):
            rel = f.relative_to(package)
            if f.is_file() and "__pycache__" not in rel.parts and rel.parts[0] != "web":
                z.writestr(zipfile.ZipInfo(f"aperture/{rel.as_posix()}"), f.read_bytes(), zipfile.ZIP_DEFLATED)
    subprocess.run(precompile([target]), check=True)
    name = f"aperture-{digest(target)[:12]}.zip"
    target.replace(engine / name)
    first = closure(FIRST, packages)
    (engine / "engine.json").write_text(json.dumps({"code": name, "first": FIRST, "later": LATER, "firstFiles": [packages[n]["file_name"] for n in first],
                                                   "laterFiles": [packages[n]["file_name"] for n in closure(LATER, packages) if n not in first]}), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--companies", type=int, default=None)
    parser.add_argument("--no-data", action="store_true")
    args = parser.parse_args()
    npm = shutil.which("npm") or sys.exit("Node.js is needed to build the interface")
    CACHE.mkdir(exist_ok=True)
    if not (ROOT / "frontend/node_modules").exists():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True)
    subprocess.run([npm, "run", "build:browser"], cwd=ROOT / "frontend", check=True)  # empties dist-browser first
    engine, data = OUT / "engine", OUT / "data"
    engine.mkdir()
    data.mkdir()
    source(engine, runtime(engine))
    (OUT / ".nojekyll").touch()
    if args.no_data:
        (data / "manifest.json").write_text('{"sources": {}, "files": {}}', encoding="utf-8")
    else:
        limit = [] if args.companies is None else ["--companies", str(args.companies)]
        subprocess.run([sys.executable, "-m", "aperture.browser.snapshot", str(data), *limit], cwd=ROOT / "backend", check=True)
        subprocess.run([sys.executable, "-m", "aperture.browser.lite", str(data)], cwd=ROOT / "backend", check=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 2**20
    print(f"Built {OUT.relative_to(ROOT)}, {size:.0f} MB")


if __name__ == "__main__":
    main()
