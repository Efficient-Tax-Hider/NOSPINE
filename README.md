# NOSPINE Desktop

Build, edit, typeset, and package publication-ready books entirely on your own hardware without paying subscription retainers or surrendering a single percentage point of your royalties.

Local-first architecture powered by a Tauri/Electron desktop shell and a Python FastAPI sidecar guarantees that your unpublished manuscripts never leave your machine unless you explicitly configure an external API connector.

Automatic hardware profiling inspects your GPU VRAM, system RAM, and CPU threads on startup to recommend, download, and configure optimal open-weights models directly from Hugging Face.

Modular six-stage publishing pipelines let you run structural developmental editing, line-by-line prose refinement, continuity checks, typesetting, cover generation, and retailer metadata packaging in one unified workspace.

Every stage supports independent model routing, allowing you to assign specific tasks to specialized local engines (such as Qwen, Llama, or ComfyUI workflows) or your own Bring-Your-Own-Key (BYOK) endpoints.

Open-source GitHub plugin integration enables you to pull community-built tools, custom prompt chains, and formatting scripts directly into a sandboxed local environment with zero central server dependencies.

Replace bloated, proprietary publishing intermediaries with a transparent, deterministic toolchain that costs zero dollars to operate and remains permanently under your control.

Installation takes less than a minute: download the standalone binary from GitHub Releases, let the bundled `uv` runtime spin up the FastAPI backend automatically, and open your project folder.

Built-in layout engines convert raw Markdown and DOCX drafts into validated EPUB3 files and print-ready PDFs complete with custom typography, bleed margins, and automated front and back matter.

Run full-manuscript diagnostics—including character-bible verification, timeline tracking, and pacing analysis—using local context-window chunking and SQLite state persistence.

Automate print-wrap jacket and digital cover creation locally by pairing integrated image-generation pipelines with crisp vector typography overlays and dynamic spine-width calculators.

No telemetry, no mandatory user accounts, no cloud sync fees, and no artificial token caps—just pure local compute dedicated to moving your book from rough draft to global distribution.

Seamlessly export distribution-ready asset bundles formatted out of the box for direct upload to any global retailer or print-on-demand aggregator while keeping 100% of your net proceeds.

Keep complete ownership of your creative IP, proprietary style guides, and local database snapshots without ever feeding your work into corporate cloud training sets.

Independent authors deserve independent infrastructure—fork the repository, inspect every line of source code, and eliminate middlemen from your publishing workflow.

Advanced key management stores any optional external API tokens strictly inside your native OS Keychain (Windows Credential Manager, macOS Keychain, or Linux Secret Service), never in plain-text config files.

Native cross-platform builds ensure identical deterministic performance across Windows, macOS, and Linux workstations without requiring Docker containers or complex manual environment setups.

Dedicated project workspaces isolate manuscripts, revision histories, custom dictionaries, and generated assets per book so you can manage an entire backlist effortlessly.

Augment your editing passes with deterministic regex rules, custom glossary enforcement, and automated style-sheet linting before running a single LLM inference token.

Live preview panes render real-time EPUB pagination and print-spread proofs side by side with your manuscript editor so layout adjustments happen instantaneously.

Sandbox isolation restricts third-party GitHub extensions to scoped workspace directories and explicit permission manifests, protecting your host operating system from untrusted scripts.

Offline resilience means you can draft, revise, typeset, and compile full production builds on a flight, in a remote cabin, or anywhere without an internet connection.

Flexible export presets generate tailored specifications for hardcover, paperback, and reflowable e-book formats simultaneously from a single canonical source manuscript.

Unified model management lets you monitor local VRAM allocation, switch quantization levels on the fly, and clean up unused model weights with one click.

Custom prompt templates are stored as human-readable YAML/JSON definitions that can be version-controlled with Git, shared across teams, or forked from community repositories.

Keyboard-driven navigation and distraction-free drafting modes keep your focus on the prose while heavy background batch jobs run asynchronously in the Python worker queue.

Yield zero compromises on typography—support OpenType ligatures, drop caps, custom running headers, widows/orphans control, and exact trim sizes out of the box.

Orchestrate multi-step publishing workflows visually or via CLI flags to automate repetitive formatting and quality-assurance checklists across multiple editions.

Upgrade seamlessly via signed GitHub Releases while preserving your local SQLite databases, downloaded model weights, and custom plugin configurations intact.

Own your entire publishing stack from first word to final ISBN barcode with zero recurring overhead and zero lock-in.

Ready to ship? Clone the repository or grab the latest desktop installer from Releases to get started in seconds.

Inspect the architecture docs, contribute a module, and help keep independent publishing genuinely free.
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
