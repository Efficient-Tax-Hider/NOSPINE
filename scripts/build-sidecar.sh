#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
uv sync --extra build
uv run pyinstaller --noconfirm --clean --onefile --noconsole --name nospine-sidecar \
  --paths backend --collect-all keyring backend/nospine_api/sidecar.py
mkdir -p src-tauri/binaries
target="$(uv run python -c "import platform; system=platform.system().lower(); machine=platform.machine().lower(); arch={'amd64':'x86_64','x86_64':'x86_64','arm64':'aarch64','aarch64':'aarch64'}.get(machine); suffix={'windows':'-pc-windows-msvc','darwin':'-apple-darwin','linux':'-unknown-linux-gnu'}.get(system); print((arch + suffix) if arch and suffix else '')")"
test -n "$target" || { echo "Could not determine a supported host target triple" >&2; exit 1; }
suffix=""
case "$target" in *windows*) suffix=".exe" ;; esac
cp "dist/nospine-sidecar${suffix}" "src-tauri/binaries/nospine-sidecar-${target}${suffix}"
