<h1 align="center">Sangeetham</h1>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.2.0-ffb400" alt="Version 1.2.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-Vite-61DAFB?logo=react&logoColor=black" alt="React + Vite">
  <img src="https://img.shields.io/badge/Tauri-v2-24C8DB?logo=tauri&logoColor=black" alt="Tauri v2">
  <img src="https://img.shields.io/badge/Windows-10%2F11-0078D4?logo=windows&logoColor=white" alt="Windows">
</p>

<p align="center"><b>Real-time Tamil Lyrics, Tanglish Transliteration &amp; Scripture Projection Sync.</b></p>

<p align="center">
  <img src="docs/screenshots/sangeetham-demo.gif" alt="Sangeetham preview: onboarding, HDMI display, and mobile remote pairing." width="720">
</p>

Sangeetham is a free, open-source, offline-first worship presentation app built for Tamil and bilingual churches. It combines a fast SQLite FTS5 song and Bible library (**7,781 deduplicated songs / 177,381 lyric lines** in `v1.2.0`), instant WebSocket sync across Operator, Projector, and Mobile Remote views, automatic secondary HDMI output, **372** Tamil fonts, **31** looping video backgrounds and **4** still backdrops, and optional voice tracking (bring your own AI) — all running locally on your machine by default.

---

## Install

> **Security:** Only download releases from [https://github.com/moses-fdo/sangeetham/releases](https://github.com/moses-fdo/sangeetham/releases). Local databases, API keys, and media files stay on your machine and are excluded from Git via `.gitignore`.

### Windows Installer (recommended)

Two installer variants are published per release:

| Variant | Contents | Size |
| --- | --- | ---: |
| **`Sangeetham-Setup-v1.2.0-Full.exe`** | App, 4 photo backgrounds, 31 looping video backgrounds, and 372 Tamil fonts | `~431 MiB` |
| **`Sangeetham-Setup-v1.2.0-Lite.exe`** | App and photo backgrounds only (recommended for faster updates) | `~79 MiB` |

- Your existing local database (`%LOCALAPPDATA%\Sangeetham\data\sangeetham.db`) is preserved across upgrades.
- Auto-updates verify `SHA256SUMS.txt` before launching an installer and fail closed if the checksum is missing or invalid.
- Windows SmartScreen may warn on first launch because installers are currently unsigned.

### Run from source

Requirements: **Python 3.11+**. Optional: **Node.js 20+** and **Rust** for rebuilding the Tauri desktop shell.

```powershell
git clone https://github.com/moses-fdo/sangeetham.git
cd sangeetham

# Create virtual environment and install Python dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Optional: copy .env.example to .env if using Sarvam AI voice tracking
Copy-Item .env.example .env

# Start the server (serves API + Operator, Display, Remote, and Pairing views)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

*(For development on an empty database, set `SANGEETHAM_SEED_DEMO=1` to seed sample demo songs and verses.)*

Open **`http://127.0.0.1:8000/operator`** in your browser.

### Build the desktop app (Tauri v2 + Python sidecar)

```powershell
# 1. Build the Python backend sidecar using the portable spec
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm sangeetham-backend.spec
Copy-Item -Force dist\sangeetham-backend.exe src-tauri\binaries\sangeetham-backend-x86_64-pc-windows-msvc.exe

# 2. Build the NSIS installer
npm install -g @tauri-apps/cli
tauri build
```

For a frameless WebView2 window without Rust/Tauri, run:

```powershell
.\.venv\Scripts\python.exe backend\desktop_launcher.py
```

---

## How it works

```mermaid
flowchart LR
    OP["Operator Desk<br/>/operator"] -->|REST + WebSocket| API["FastAPI Backend<br/>backend/app/main.py"]
    RM["Mobile Remote<br/>/remote (pairing code)"] -->|LAN Wi-Fi| API
    MIC["Mic Audio<br/>(optional)"] --> REC["Recognition Engine<br/>Sarvam AI / CTC / DTW"]
    REC --> API
    API <--> DB[("SQLite + FTS5<br/>sangeetham.db")]
    API --> MEDIA["Backgrounds &amp; Tamil Fonts<br/>Pillow WebP Optimization"]
    API -->|Live WebSocket Sync| DSP["HDMI Projector Display<br/>/display"]
```

---

## Features

- **Real-time multi-screen sync.** Every lyric change, Bible verse jump, blank/logo toggle, and theme update broadcasts instantly over WebSocket to every connected display and remote.
- **Four focused views.** `/operator` (control desk), `/display` (fullscreen projector), `/remote` (mobile companion over LAN Wi-Fi), and `/pairing` (session code & LAN URL).
- **7,781 deduplicated songs ready to search.** SQLite FTS5 trigram indexing over **177,381 lyric lines** across Tamil, Tanglish, and English — instant matches even on partial words or spelling variations.
- **Clean bilingual titles.** Tamil songs display their Tamil opening line with cleaned Tanglish alternate titles preserved for cross-script search.
- **PowerPoint & text import/export.** Import `.pptx` decks (`pptx_import.py`) and structured song text (`song_format.py`), export songs back cleanly, and convert legacy Tamil encodings (Bamini, LT-TM, TML_Gangai, shifted Unicode, NadarSK).
- **Multilingual Bible projection.** Parse references in English or Tamil (e.g., `John 3:16`, `யோவான் 3:16`) plus custom voice aliases stored in SQLite.
- **Tamil Font Pack & optimized backgrounds.** Serves `.ttf`/`.otf` fonts from `Tamil Font pack/` and photos/looping videos with Pillow resizing, EXIF auto-rotation, on-the-fly WebP conversion (`?max_width=&max_height=&format=webp`), and `Cache-Control: public, max-age=86400`.
- **Optional live voice tracking (your choice of AI).**
  - **Cloud (opt-in):** Sarvam AI client (`sarvam_audio.py`) for Tamil + Tanglish — completely off unless you configure `SARVAM_API_KEY`.
  - **Offline / bring your own API:** Experimental offline modules (`ctc_aligner.py`, `online_dtw.py`, `offline_audio.py`) are included in `backend/app/`, and cloud speech providers can be connected via API.
  - **Manual control:** Always ready with zero microphone setup from the laptop or paired phone remote.
- **Hardened for local & LAN use.**
  - Non-loopback WebSocket `role=operator` and `role=remote` connections require a valid pairing code.
  - Mutating REST endpoints (`songs`, `services`, `bible/import`, `asr/transcript`, `events`, admin actions) are restricted to the local operator machine.
  - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`), strict Tauri CSP, and `shell:allow-spawn` removed from remote webview capabilities.
  - Fail-closed `SHA256SUMS.txt` verification in the auto-updater (prefers `Lite` installers, `600 MB` safety cap).
- **Data portability & backups.** One-click SQLite backup download, non-sensitive settings/alias export & import, explicit-confirmation wipe, and an offline-only opt-in event log.

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/02-operator-desk.png" alt="Sangeetham Operator Desk" width="820">
</p>

<p align="center">
  <sub><b>Operator Desk (<code>/operator</code>)</b> — Tamil FTS5 search, looping video backgrounds, live preview, slide deck, and controls</sub>
</p>

<p align="center">
  <img src="docs/screenshots/03-operator-search.png" alt="Instant Tamil FTS5 search dropdown" width="540">
  &nbsp;
  <img src="docs/screenshots/05-remote-mobile.png" alt="Sangeetham Mobile Remote" width="160">
</p>

<p align="center">
  <sub><b>Left:</b> Instant Tamil FTS5 search (<code>கிருபை</code>) &nbsp;|&nbsp; <b>Right:</b> Mobile Remote pairing over local Wi-Fi (<code>/remote</code>)</sub>
</p>

<p align="center">
  <img src="docs/screenshots/01-onboarding.png" alt="Sangeetham first-launch language selector" width="400">
  &nbsp;
  <img src="docs/screenshots/06-api-docs.png" alt="Sangeetham FastAPI OpenAPI docs" width="380">
</p>

<p align="center">
  <sub><b>Left:</b> First-launch onboarding (English / தமிழ்) &nbsp;|&nbsp; <b>Right:</b> Interactive OpenAPI / Swagger docs (<code>/api/docs</code>)</sub>
</p>

---

## Views & Modes

| View | URL | Purpose |
| --- | --- | --- |
| **Operator** | `/operator` | Search songs & verses, manage service playlists, control stage output, backgrounds, fonts, and settings |
| **Display** | `/display` | Clean fullscreen projection view for HDMI / projector output |
| **Remote** | `/remote` | Control slides from a phone or tablet on the same local Wi-Fi |
| **Pairing** | `/pairing` | View LAN IP, port, and rotate the session pairing code |
| **API Docs** | `/api/docs` | Interactive OpenAPI / Swagger documentation |

---

## Privacy & What Leaves Your Computer

**Nothing by default.** Sangeetham runs completely offline inside your church network.

| Data | Default (Offline) | If you enable Sarvam AI |
| --- | --- | --- |
| Songs, Bible, playlists, settings | Stays in `sangeetham.db` | Same (never uploaded) |
| Backgrounds & Tamil fonts | Served locally from disk | Same |
| Usage events (`/api/v1/events`) | Disabled by default (local SQLite only if opted in) | Same |
| Microphone audio | Processed locally / disabled | Sent to `api.sarvam.ai` only while live recognition is active |
| API keys (`SARVAM_API_KEY`) | Never committed or returned by export/settings endpoints | Passed only in request header to Sarvam AI |

---

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `SANGEETHAM_DATA_DIR` | `backend/data` *(or `%LOCALAPPDATA%\Sangeetham\data` in packaged builds)* | Folder containing SQLite database & imports |
| `SANGEETHAM_DB_PATH` | `<DATA_DIR>/sangeetham.db` | Custom path to the SQLite database |
| `SANGEETHAM_HOST` | `0.0.0.0` | Server bind address |
| `SANGEETHAM_PORT` | `8000` | HTTP & WebSocket port |
| `SANGEETHAM_DISPLAY_MONITOR` | `1` | Monitor index for auto-opening `/display` in Tauri |
| `SARVAM_API_KEY` | *(empty)* | Optional Sarvam AI key for cloud speech-to-text |

---

## Key API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Health check (`ok`, `version`, `port`) |
| `GET` | `/api/v1/state` | Current live broadcast snapshot |
| `GET` | `/api/v1/songs` | List or search songs (`?q=...` via FTS5) |
| `GET` | `/api/v1/bible/translations` | List installed Bible translations |
| `GET` | `/api/v1/backgrounds` | List backgrounds with dimensions, format, and size |
| `GET` | `/api/v1/backgrounds/{kind}/{filename}` | Serve media (`?max_width=&max_height=&format=webp&quality=`) |
| `GET` | `/api/v1/fonts` | List discovered Tamil fonts |
| `GET` | `/api/v1/admin/export-db` | Download live SQLite backup (`sangeetham-backup.db`) |
| `GET` | `/api/v1/admin/export-settings` | Export non-sensitive settings & custom voice aliases |
| `POST` | `/api/v1/admin/import-settings` | Import settings & custom voice aliases |
| `POST` | `/api/v1/admin/delete-all-data` | Wipe user data (requires `{"confirm": "DELETE_ALL_DATA"}`) |
| `POST` | `/api/v1/events` | Record a local opt-in event (when `local_analytics_enabled` is true) |

---

## Project Structure

```text
sangeetham/
├── backend/
│   ├── app/                     # FastAPI server, DB/FTS5, Tamil normalization, alignment, media, updater
│   ├── scripts/                 # Catalog validation utilities
│   ├── tests/                   # 16 pytest modules (40 tests, offline, isolated temp DBs)
│   ├── sidecar_main.py          # PyInstaller entry point for Tauri desktop shell
│   └── desktop_launcher.py      # Standalone frameless WebView2 launcher + HDMI auto-detection
├── frontend/
│   ├── src/                     # React + TypeScript + Vite 4-view WebSocket scaffold
│   └── dist/                    # Pre-built production SPA bundle
├── src-tauri/
│   ├── src/main.rs              # Frameless Tauri v2 shell + secondary HDMI window
│   ├── capabilities/            # Scoped Tauri window permissions
│   ├── nsis/hooks.nsh           # Windows firewall + process cleanup + optional data wipe prompt
│   └── tauri.conf.json          # Window config (decorations: false) & CSP
├── website/                     # Next.js + TypeScript + Tailwind landing page (Vercel-ready)
├── sangeetham-backend.spec      # Portable PyInstaller spec for the backend sidecar
└── .github/workflows/           # CI tests & cross-platform release workflow
```

---

## Website (`website/`)

The project includes a standalone **Next.js + TypeScript + Tailwind** dark-mode landing page in `website/` with interactive Tanglish search and Song/Bible/Standby mode demos. Download buttons automatically point to the latest GitHub release (`releases/latest`).

```powershell
cd website
npm install
npm run dev     # local preview
npm run build   # production build
```

To deploy on **Vercel**, import this repository and set the **Root Directory** to `website`.

---

## Testing

```powershell
# Backend test suite (40 tests, isolated temp DBs — never touches your real sangeetham.db)
.\.venv\Scripts\python.exe -m pytest backend\tests -v

# Frontend TypeScript check
cd frontend
npx tsc --noEmit

# Tauri Rust check
cd ..\src-tauri
cargo check
```

---

## Uninstall

### Windows installer (NSIS)

- Open **Settings → Apps → Installed apps → Sangeetham → Uninstall** (or use the in-app **Uninstall** button in desktop mode).
- Running Sangeetham and backend processes are stopped automatically before uninstall.
- You'll be asked whether to also delete local songs, playlists, and settings (defaults to **No** so upgrades preserve your library).

### Run from source / portable

Delete the `sangeetham` folder (and optionally `%LOCALAPPDATA%\Sangeetham` or `backend\data\sangeetham.db` if you don't want to keep local data).

---

## FAQ

**Do I need an internet connection or API key?**
No. Song search, Bible projection, backgrounds, Tamil fonts, and multi-screen sync work 100% offline. An API key is only needed if you choose to enable Sarvam AI cloud speech-to-text.

**Will it automatically project to my HDMI screen?**
Yes in desktop mode (Tauri app or `backend\desktop_launcher.py`). When a second display is connected, `/display` opens fullscreen and frameless on it automatically.

**Where is my data stored, and how do I back it up?**
Packaged desktop installs store data in `%LOCALAPPDATA%\Sangeetham\data\sangeetham.db`; source runs use `backend\data\sangeetham.db`. You can download a consistent live backup anytime from `GET /api/v1/admin/export-db`.

**Why are `frontend/dist/` and `frontend/src/` both in the repo?**
`frontend/dist/` holds the currently deployed UI bundle so the app runs out of the box. `frontend/src/` provides a clean React + TypeScript + Vite 4-view WebSocket scaffold for ongoing development (`npm run build` is intentionally guarded to avoid overwriting `frontend/dist/`).

---

## Contributing, Author & Licensing

Built by **Moses Fernando** ([mosesfdo.vercel.app](https://mosesfdo.vercel.app) · `dmosesfernando@gmail.com`).

Pull requests are welcome. Run `pytest backend\tests -v` before opening a PR and never commit `.env`, API keys, databases, or copyrighted media assets.

Always verify copyright and licensing permissions for imported song lyrics and Bible translations before public redistribution.
