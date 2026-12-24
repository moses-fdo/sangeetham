<h1 align="center">Sangeetham</h1>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.3.0-ffb400" alt="Version 0.3.0">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-Vite-61DAFB?logo=react&logoColor=black" alt="React + Vite">
  <img src="https://img.shields.io/badge/Tauri-v2-24C8DB?logo=tauri&logoColor=black" alt="Tauri v2">
  <img src="https://img.shields.io/badge/Windows-10%2F11-0078D4?logo=windows&logoColor=white" alt="Windows">
</p>

<p align="center"><b>Real-time Tamil Lyrics, Tanglish Transliteration &amp; Scripture Projection Sync.</b></p>

<p align="center">
  <img src="docs/screenshots/sangeetham-demo.gif" alt="Sangeetham preview: onboarding, HDMI display, and mobile remote pairing." width="720">
</p>

Sangeetham is a local-first worship presentation app built for Tamil and bilingual churches. It combines a fast SQLite FTS5 song and Bible library (**4,114 clean songs** locally), instant WebSocket sync across Operator, Projector, and Mobile Remote views, automatic secondary HDMI output, Tamil font pack management, optimized looping backgrounds, and optional live voice/lyric tracking — all running locally on your machine by default.

---

## Install

> **Security:** Only download releases from your official repository at [https://github.com/moses-fdo/sangeetham/releases](https://github.com/moses-fdo/sangeetham/releases). Local databases, API keys, and media files stay on your machine and are excluded from Git via `.gitignore`.

### Run from source (recommended)

Requirements: **Python 3.11+** (tested on 3.14). Optional: **Node.js 20+** and **Rust** for rebuilding the Tauri desktop shell.

```powershell
git clone https://github.com/moses-fdo/sangeetham.git
cd sangeetham

# Create venv and install Python dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Optional: copy .env.example to .env if using Sarvam AI voice tracking
Copy-Item .env.example .env

# Start the server (serves API + Operator, Display, Remote, and Pairing views)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

*(Note: to seed sample demo songs/verses on an empty database for development, set `SANGEETHAM_SEED_DEMO=1` before starting.)*

Open **`http://127.0.0.1:8000/operator`** in your browser.

### Frameless desktop launcher (auto-detects HDMI)

```powershell
.\.venv\Scripts\python.exe backend\desktop_launcher.py
```

Opens `/operator` in a **frameless** Edge WebView2 window (no Windows title bar) and automatically projects `/display` fullscreen on your second HDMI monitor when connected (`len(screens) >= 2`). Falls back cleanly to your default browser if WebView2 / `pywebview` is unavailable.

### Build the Tauri desktop app (optional)

`src-tauri/tauri.conf.json` is pre-configured with `"decorations": false` (frameless) and a strict Content Security Policy.

```powershell
npm install -g @tauri-apps/cli
tauri build
```

*(If bundling asks for icons, add your icon set with `tauri icon path\to\logo.png`.)*

---

## How it works

```mermaid
flowchart LR
    OP["Operator Desk<br/>/operator"] -->|REST + WebSocket| API["FastAPI Backend<br/>backend/app/main.py"]
    RM["Mobile Remote<br/>/remote"] -->|LAN Wi-Fi| API
    MIC["Mic Audio<br/>(optional)"] --> REC["Recognition Engine<br/>CTC / Online DTW / Sarvam AI"]
    REC --> API
    API <--> DB[("SQLite + FTS5<br/>sangeetham.db")]
    API --> MEDIA["Backgrounds &amp; Tamil Fonts<br/>Pillow WebP Optimization"]
    API -->|Live WebSocket Sync| DSP["HDMI Projector Display<br/>/display"]
```

---

## Features

- **Real-time multi-screen sync.** Every lyric change, Bible verse jump, blank/logo toggle, and theme update broadcasts instantly over WebSocket to every connected display and remote.
- **Four focused views.** `/operator` (control desk), `/display` (fullscreen projector), `/remote` (phone/tablet companion over LAN Wi-Fi), and `/pairing` (session code & QR pairing).
- **4,019 unique songs ready to search.** SQLite FTS5 trigram indexing over **108,000+ lyric lines** across Tamil, Tanglish, and English — instant results even with partial words or spelling variations.
- **Legacy Tamil encoding conversion.** Supports converting and importing songbooks from Bamini, LT-TM, TML_Gangai, shifted Unicode, and NadarSK encodings into clean Unicode Tamil with strict deduplication (`title + lyrics`).
- **Multilingual Bible projection.** Parse references in English or Tamil (e.g., `John 3:16`, `யோவான் 3:16`) plus custom voice aliases stored in SQLite.
- **PowerPoint &amp; text import/export.** Import `.pptx` decks (`pptx_import.py`) and structured song text (`song_format.py`), and export songs back cleanly.
- **Tamil Font Pack support.** Scans and serves `.ttf`/`.otf` fonts from `Tamil Font pack/` with Tamil Unicode glyph coverage detection (`73+` fonts detected).
- **Optimized background media.** Serves photos and looping videos from `backgrounds/` (plus custom extra folders) with Pillow resizing, EXIF auto-rotation, on-the-fly WebP conversion (`?max_width=&max_height=&format=webp`), image validation, and `Cache-Control: public, max-age=86400`.
- **Optional live voice &amp; lyric tracking.**
  - **Cloud (opt-in):** Sarvam AI REST client (`sarvam_audio.py`) for conversational Tamil + Tanglish — completely off unless you configure your own `SARVAM_API_KEY`.
  - **Experimental offline modules:** Local CTC forced alignment (`ctc_aligner.py`) and causal PPG/Chroma Online DTW (`online_dtw.py`) are included in `backend/app/` for experimentation, but are not active in the default server runtime.
- **Frameless desktop window.** Both `backend/desktop_launcher.py` (`frameless=True`) and `src-tauri/tauri.conf.json` (`"decorations": false`) run without a Windows title bar.
- **Hardened &amp; accessible.** Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`), Tauri CSP enabled, standardized JSON errors with no raw 500 tracebacks, `:focus-visible` outlines, skip-to-content link, `#live-region` announcements, `44×44px` touch targets on mobile, and manual display text color override with live WCAG contrast ratio calculation.
- **Data portability &amp; backups.** One-click SQLite backup download, non-sensitive settings/alias export &amp; import, explicit-confirmation wipe, and an offline-only opt-in event log.

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/02-operator-desk.png" alt="Sangeetham Operator Desk with 4,019 songs, 31 video backgrounds, live Tamil lyrics preview, and slide deck" width="820">
</p>

<p align="center">
  <sub><b>Operator Desk (<code>/operator</code>)</b> — 4,019 unique songs, 31 looping video backgrounds, live Tamil preview, slide deck, and controls</sub>
</p>

<p align="center">
  <img src="docs/screenshots/03-operator-search.png" alt="Instant Tamil FTS5 search dropdown in Sangeetham Operator Desk" width="540">
  &nbsp;
  <img src="docs/screenshots/05-remote-mobile.png" alt="Sangeetham Mobile Remote — enter 4-letter pairing code" width="160">
</p>

<p align="center">
  <sub><b>Left:</b> Instant Tamil FTS5 search (<code>கிருபை</code>) &nbsp;|&nbsp; <b>Right:</b> Mobile Remote pairing over local Wi-Fi (<code>/remote</code>)</sub>
</p>

<p align="center">
  <img src="docs/screenshots/01-onboarding.png" alt="Sangeetham first-launch language selector (English / தமிழ்)" width="400">
  &nbsp;
  <img src="docs/screenshots/06-api-docs.png" alt="Sangeetham FastAPI OpenAPI docs" width="380">
</p>

<p align="center">
  <sub><b>Left:</b> First-launch onboarding (English / தமிழ்) &nbsp;|&nbsp; <b>Right:</b> Interactive OpenAPI / Swagger docs (<code>/api/docs</code>)</sub>
</p>

---

## Views &amp; Modes

| View | URL | Purpose |
| --- | --- | --- |
| **Operator** | `/operator` | Search songs &amp; verses, manage service playlists, control stage output, backgrounds, fonts, and settings |
| **Display** | `/display` | Clean fullscreen projection view for HDMI / projector output (press `F11` in browser) |
| **Remote** | `/remote` | Control slides from a phone or tablet on the same local Wi-Fi |
| **Pairing** | `/pairing` | View LAN IP, port, and rotate the session pairing code |
| **API Docs** | `/api/docs` | Interactive OpenAPI / Swagger documentation |

---

## What leaves your computer

**Nothing by default.** Sangeetham is designed to run completely offline inside your church network.

| Data | Default (Offline) | If you enable Sarvam AI |
| --- | --- | --- |
| Songs, Bible, playlists, settings | Stays in `backend/data/sangeetham.db` | Same (never uploaded) |
| Backgrounds &amp; Tamil fonts | Served locally from disk | Same |
| Usage events (`/api/v1/events`) | Disabled by default (local SQLite only if opted in) | Same |
| Microphone audio | Processed locally / disabled | Sent to `api.sarvam.ai` only while live recognition is active |
| API keys (`SARVAM_API_KEY`) | Never stored in Git or returned by `GET /api/v1/settings` or export endpoints | Passed only in request header to Sarvam AI |

---

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `SANGEETHAM_DATA_DIR` | `backend/data` | Folder containing SQLite database &amp; imports |
| `SANGEETHAM_DB_PATH` | `backend/data/sangeetham.db` | Custom path to the SQLite database |
| `SANGEETHAM_HOST` | `0.0.0.0` | Server bind address |
| `SANGEETHAM_PORT` | `8000` | HTTP &amp; WebSocket port |
| `SARVAM_API_KEY` | *(empty)* | Optional Sarvam AI key for cloud speech-to-text |

---

## Key API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Health check (`ok`, `version`, `port`) |
| `GET` | `/api/v1/state` | Current live broadcast snapshot |
| `GET` | `/api/v1/songs` | List or search songs (`?q=...` via FTS5) |
| `GET` | `/api/v1/bible/translations` | List installed Bible translations |
| `GET` | `/api/v1/backgrounds` | List backgrounds with `width`, `height`, `format`, `size_bytes` |
| `GET` | `/api/v1/backgrounds/recommended-sizes` | Recommended 720p / 1080p / 4K presets |
| `GET` | `/api/v1/backgrounds/{kind}/{filename}` | Serve media (`?max_width=&max_height=&format=webp&quality=`) |
| `GET` | `/api/v1/fonts` | List discovered Tamil fonts |
| `GET` | `/api/v1/admin/export-db` | Download live SQLite backup (`sangeetham-backup.db`) |
| `GET` | `/api/v1/admin/export-settings` | Export non-sensitive settings &amp; custom voice aliases |
| `POST` | `/api/v1/admin/import-settings` | Import settings &amp; custom voice aliases |
| `POST` | `/api/v1/admin/delete-all-data` | Wipe user data (requires `{"confirm": "DELETE_ALL_DATA"}`) |
| `POST` | `/api/v1/events` | Record a local opt-in event (when `local_analytics_enabled` is true) |
| `GET` | `/api/v1/events` | List recent local events &amp; opt-in status |

---

## Project Structure

```text
sangeetham/
├── backend/
│   ├── app/                     # FastAPI server, DB/FTS5, Tamil normalization, alignment, media, updater
│   ├── tests/                   # 12 pytest modules (24 tests, offline)
│   └── desktop_launcher.py      # Frameless WebView2 launcher + HDMI auto-detection
├── frontend/
│   ├── src/                     # React + TypeScript + Vite source scaffold
│   └── dist/                    # Pre-built production SPA + accessibility/SEO patches
├── src-tauri/
│   ├── src/main.rs              # Frameless Tauri v2 shell + secondary HDMI window
│   ├── capabilities/            # Tauri window/shell permissions
│   └── tauri.conf.json          # Window config (decorations: false) & CSP
└── .gitignore                   # Excludes DBs, media, fonts, installers, venv, node_modules, .env
```

---

## Uninstall

### Windows installer (NSIS)

- Open **Settings → Apps → Installed apps → Sangeetham → Uninstall** (or use the in-app **Uninstall** button in the top-right window bar when running the desktop app).
- The uninstaller stops any running Sangeetham / backend processes first.
- During uninstall you'll be asked whether you also want to delete your local songs, playlists, and settings (defaults to **No** so upgrades and reinstalls preserve your church library).

### Run from source / portable

Delete the `sangeetham` folder (and optionally `%LOCALAPPDATA%\Sangeetham` / `backend\data\sangeetham.db` if you don't want to keep local data).

---

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

Includes unit tests, API contract checks (verifying frontend routes match FastAPI), security guard tests, and isolated temporary databases — your real `sangeetham.db` is never touched.

---

## FAQ

**Do I need an internet connection or API key?**
No. Song search, Bible projection, backgrounds, Tamil fonts, and multi-screen sync work 100% offline. An API key is only needed if you choose to enable Sarvam AI cloud speech-to-text.

**Will it automatically project to my HDMI screen?**
Yes in desktop mode (`backend\desktop_launcher.py` or the Tauri app). When a second display is connected, `/display` opens fullscreen and frameless on it automatically. In browser-only mode, drag a browser window to the HDMI screen, open `/display`, and press `F11`.

**Where is my data stored, and how do I back it up?**
Everything lives in `backend/data/sangeetham.db`. Download a consistent live backup anytime from `GET /api/v1/admin/export-db`.

**Why are `frontend/dist/` and `frontend/src/` both in the repo?**
`frontend/dist/` holds the currently deployed UI bundle with accessibility/SEO patches so the app runs out of the box. `frontend/src/` provides a clean React + TypeScript + Vite scaffold ready for ongoing development.

---

## Roadmap

- Rebuild signed Windows installer (`tauri build`) with the updated Python sidecar binary.
- Full React Operator/Display UI parity inside `frontend/src/` with automated E2E and axe-core checks.
- Confidence threshold controls &amp; built-in song timer.
- MIDI controller support and crash recovery.

---

## Contributing &amp; Licensing

Pull requests are welcome. Run `pytest backend\tests -v` before opening a PR and never commit `.env`, API keys, databases, or copyrighted media assets.

Always verify copyright and licensing permissions for imported song lyrics and Bible translations before public redistribution.
