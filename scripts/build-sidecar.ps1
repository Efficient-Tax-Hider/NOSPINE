$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    uv sync --extra build
    uv run pyinstaller --noconfirm --clean --onefile --noconsole --name nospine-sidecar `
        --paths backend --collect-all keyring backend/nospine_api/sidecar.py
    New-Item -ItemType Directory -Force -Path "src-tauri/binaries" | Out-Null
    $triple = (uv run python -c "import platform; system=platform.system().lower(); machine=platform.machine().lower(); arch={'amd64':'x86_64','x86_64':'x86_64','arm64':'aarch64','aarch64':'aarch64'}.get(machine); suffix={'windows':'-pc-windows-msvc','darwin':'-apple-darwin','linux':'-unknown-linux-gnu'}.get(system); print((arch + suffix) if arch and suffix else '')").Trim()
    if (-not $triple) { throw "Could not determine a supported host target triple." }
    $extension = if ($triple -match "windows") { ".exe" } else { "" }
    Copy-Item "dist/nospine-sidecar$extension" "src-tauri/binaries/nospine-sidecar-$triple$extension" -Force
} finally {
    Pop-Location
}
