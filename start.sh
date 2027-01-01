#!/bin/sh
# Start Aperture Terminal on macOS or Linux. Nothing needs to be installed first: a missing Python is fetched
# from its official source into the .tools folder here, checked against a fixed fingerprint. No administrator rights.
set -eu
cd "$(dirname "$0")"

usable() { "$1" -c 'import sys, venv, ensurepip; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32))' >/dev/null 2>&1; }
if [ "${APERTURE_PRIVATE_TOOLS:-}" != 1 ]; then
  for p in python3.13 python3.12 python3.11 python3 python; do
    if usable "$p"; then exec "$p" start.py "$@"; fi
  done
fi

UV=0.11.32
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) name=uv-x86_64-unknown-linux-musl sum=1fd052f196108d87e61fc3d98fe06b4ec758c9a1eb1466a6fd1a436fe45885f2 ;;
  Linux-aarch64 | Linux-arm64) name=uv-aarch64-unknown-linux-musl sum=d70cdae687feb6aad9a09fe8d686df8c8efaf69a1007fa581379a2025adc10a5 ;;
  Darwin-x86_64) name=uv-x86_64-apple-darwin sum=77f5ca26c0de20e992a3677a174fe1121ee25c36f9b1434a863f75bf077a05eb ;;
  Darwin-arm64) name=uv-aarch64-apple-darwin sum=ed336d0ba49db8ef89b2b41fffa372ce63bd032f22a56f001c265891aec32829 ;;
  *) echo "Please install Python 3.11, 3.12 or 3.13 from https://www.python.org/downloads/ and run this again." >&2; exit 1 ;;
esac
tools="$PWD/.tools" uv="$PWD/.tools/uv-$UV/uv"
if [ ! -x "$uv" ]; then
  echo "No suitable Python found. Fetching a private copy into .tools (about 60 MB, once)."
  rm -rf "$tools/uv-$UV" "$tools/uv.part"
  mkdir -p "$tools/uv.part"
  url="https://github.com/astral-sh/uv/releases/download/$UV/$name.tar.gz" file="$tools/$name.tar.gz"
  if command -v curl >/dev/null; then curl -fsSL -o "$file" "$url"; else wget -qO "$file" "$url"; fi
  got=$( (sha256sum "$file" 2>/dev/null || shasum -a 256 "$file") | cut -c1-64)
  if [ "$got" != "$sum" ]; then rm -f "$file"; echo "The download does not match its fingerprint, so it was deleted. Try again later." >&2; exit 1; fi
  tar xzf "$file" -C "$tools/uv.part" --strip-components 1
  mv "$tools/uv.part" "$tools/uv-$UV"  # only once complete, so an interrupted start can simply be repeated
  rm -f "$file"
fi
export UV_PYTHON_INSTALL_DIR="$tools/python" UV_CACHE_DIR="$tools/cache" UV_PYTHON_INSTALL_BIN=0 UV_NO_CONFIG=1
exec "$uv" run --no-project --managed-python --python 3.13 start.py "$@"
