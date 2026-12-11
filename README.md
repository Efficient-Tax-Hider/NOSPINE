# NOSPINE Desktop

Local-first publishing workspace for Windows, macOS, and Linux. The desktop shell is Tauri v2, the UI is React/TypeScript, and a packaged FastAPI sidecar owns the local SQLite database and integrations. There is no NOSPINE-hosted API or database. Network calls go directly from the user's computer to the selected provider.

> **Scope and safety:** this repository is a runnable foundation, not a claim that every commercial publishing workflow is production-certified. External providers, print vendors, and distribution platforms require their own accounts and credentials. Plugin repositories are untrusted code: inspect them before installing dependencies or running a command. TTS, translation, and image generation need a configured local engine or the user's own provider key.

## Development

### Requirements

- Node.js 20+
- Rust stable and the platform prerequisites listed in the [Tauri v2 prerequisites](https://v2.tauri.app/start/prerequisites/)
- Python 3.11+ with `uv` for running the sidecar from source
- Optional local tools: `pandoc`, `typst`, `epubcheck`, `ffmpeg`, `uv`, and Ollama

```powershell
cd nospine-desktop
uv sync --extra dev
uv run uvicorn nospine_api.main:app --host 127.0.0.1 --port 8765
```

In another terminal:

```powershell
npm install
npm run tauri dev
```

For frontend-only work, `npm run dev` starts Vite. Set `VITE_API_URL=http://127.0.0.1:8765` if the sidecar is on a different local port.

## Build installers

The GitHub Actions workflow builds on native Windows, macOS, and Linux runners and publishes Tauri bundles to GitHub Releases. Push a version tag such as `v0.1.0` to trigger a release. The workflow builds the Python API as a PyInstaller sidecar before invoking Tauri.

```powershell
# Windows
uv sync --extra build
npm ci
npm run build:icons
npm run build:sidecar
npm run tauri build
```

On macOS/Linux, replace `npm run build:sidecar` with `npm run build:sidecar:unix`.

Rust target setup and code signing/notarization are platform-specific. Unsigned macOS builds may require the user to approve the app in macOS privacy settings.

## Local data and privacy

- Database and app data: `~/.nospine/nospine.db` (platform-appropriate home directory)
- Model downloads: `~/.nospine/models/`
- Plugins: `~/.nospine/plugins/`
- Sidecar log: `~/.nospine/nospine.log`
- Provider secrets: OS keychain via Python `keyring`; secrets are never persisted in SQLite
- The API binds to loopback only. No telemetry or NOSPINE backend is configured.
- The local API requires the desktop client's custom request header and only allows the app's local origins, preventing ordinary cross-site browser form requests.

## Current feature foundation

- Hardware summary (CPU/RAM/disk, NVIDIA via `nvidia-smi`, Apple Silicon detection), Hugging Face model search/download with resume and SHA-256, and Ollama discovery/pull.
- A persistent task-to-model routing matrix for editing, translation, cover-art, and narration choices.
- GitHub plugin clone/archive installation (public repositories, or private archives with a keychain-stored GitHub token), isolated `uv` environments, README-derived adapter hints, and explicit trust-gated command execution without a shell.
- OS keychain-backed provider credentials and an OpenAPI connection importer/request runner.
- SQLite projects, text/document import, character/term bible extraction, paragraph diffs, EPUB 3/PDF export, cover math/ISBN-13 SVG, glossary-aware translation adapter, local TTS/ffmpeg adapter, distribution package creation, and sales CSV import.
- React desktop shell exposing the modules and local hardware/model status.

Run local checks:

```powershell
uv run pytest
npm run build
```

`epubcheck` is optional at runtime. If installed, the export endpoint runs it against generated EPUBs; otherwise the EPUB remains a standards-shaped EPUB 3 archive and the response clearly reports that validation was skipped.
