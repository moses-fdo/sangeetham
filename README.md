# Sangeetham

**Real-time Tamil Lyrics, Tanglish Transliteration & Scripture Projection Sync**

Sangeetham is a local-first worship presentation app built for Tamil and bilingual churches. It combines a fast SQLite FTS5 song & Bible database, real-time WebSocket projection sync across Operator/Display/Remote views, multi-monitor HDMI output, optional live voice/lyric tracking, custom Tamil font support, and motion/photo background optimization.

---

## Key Features

- **Multi-screen live sync:** Real-time WebSocket synchronization between:
  - `/operator` — Control desk for searching, queuing, projecting, and adjusting display output
  - `/display` — Clean fullscreen stage/projector view (auto-opens on a second HDMI monitor via desktop launcher)
  - `/remote` — Phone/tablet companion over local Wi-Fi
  - `/pairing` — LAN session pairing & code rotation
- **Fast Tamil + Tanglish + English search:** SQLite FTS5 trigram indexing over **4,019 unique songs** (`108,000+` lyric lines) and multilingual Bible translations.
- **Song & PPTX import/export:** Import PowerPoint decks (`pptx_import.py`) and structured text songs (`song_format.py`), export back cleanly.
- **Optional live recognition:**
  - Offline-safe local CTC forced alignment (`ctc_aligner.py`) + Chroma/PPG Online DTW (`online_dtw.py`)
  - Optional Sarvam AI cloud speech-to-text adapter (`cloud_asr.py`, `sarvam_audio.py`) — off unless you supply your own API key
- **Tamil Font Pack support:** Scans and serves Tamil `.ttf`/`.otf` fonts from `Tamil Font pack/` with glyph coverage detection.
- **Background media optimization:** Serves photos & looping videos from `backgrounds/` (plus custom extra folders) with Pillow resizing, EXIF auto-rotation, optional WebP conversion (`?max_width=&max_height=&format=webp`), validation, and `Cache-Control: public, max-age=86400`.
- **Frameless desktop launcher:** `backend/desktop_launcher.py` launches the operator console frameless (`frameless=True`) and auto-detects a secondary HDMI display via `webview.screens`.
- **Privacy & data portability:**
  - 100% local SQLite database (`backend/data/sangeetham.db`)
  - Backup export (`GET /api/v1/admin/export-db`)
  - Settings/voice-alias export & import (`GET /api/v1/admin/export-settings`, `POST /api/v1/admin/import-settings`) — **never exports API keys**
  - Explicit-confirmation wipe (`POST /api/v1/admin/delete-all-data` with `{"confirm": "DELETE_ALL_DATA"}`)
  - Local opt-in event logging (`POST /api/v1/events`, disabled by default — no external analytics)
- **Security headers & standardized errors:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and uniform `{ok, error: {code, message}, detail}` API error responses.

---

## Architecture

```text
sangeetham/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI routes, WebSockets, middleware, SPA serving
│   │   ├── config.py            # Paths, ports, env vars (SANGEETHAM_*)
│   │   ├── db.py                # SQLite schema, FTS5 indexing, settings, analytics table
│   │   ├── state.py             # SessionManager & live broadcast snapshots
│   │   ├── normalization.py     # Tamil Unicode cleaning, transliteration, fuzzy scoring
│   │   ├── reference_parser.py  # Tamil/English Bible reference parser + custom aliases
│   │   ├── recognition.py       # Constrained song alignment & transcript processing
│   │   ├── ctc_aligner.py       # Local CTC forced alignment utilities
│   │   ├── online_dtw.py        # Causal PPG + Chroma Online DTW tracker
│   │   ├── cloud_asr.py         # Optional Sarvam AI REST client
│   │   ├── sarvam_audio.py      # Live audio capture & telemetry
│   │   ├── offline_audio.py     # Offline audio pipeline
│   │   ├── backgrounds.py       # Media listing, validation, Pillow optimization
│   │   ├── fonts.py             # Tamil TTF/OTF discovery & serving
│   │   ├── pptx_import.py       # PowerPoint song importer
│   │   ├── song_format.py       # Structured song parser & exporter
│   │   ├── seed.py              # Initial sample fixtures
│   │   └── updater.py           # GitHub release update checker
│   ├── tests/
│   │   └── test_roadmap_api.py  # API, security, media, portability & analytics tests
│   └── desktop_launcher.py      # Frameless WebView2 launcher + HDMI auto-detection
├── frontend/
│   └── dist/                    # Pre-built React SPA + roadmap accessibility CSS/meta patch
├── docs/                        # Reference materials (gitignored if large)
├── backgrounds/                 # Local video/photo loops (gitignored)
├── Tamil Font pack/             # Local Tamil font collection (gitignored)
└── exports/                     # Exported song catalogs (gitignored)
```

---

## Quick Start

### 1. Run the web server (all views in browser)

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

Then open:
- **Operator Desk:** `http://127.0.0.1:8000/operator`
- **Projector Display:** `http://127.0.0.1:8000/display` (press `F11` for fullscreen on an HDMI screen)
- **Mobile Remote:** `http://<your-lan-ip>:8000/remote`
- **Pairing:** `http://127.0.0.1:8000/pairing`
- **API Docs:** `http://127.0.0.1:8000/api/docs`

### 2. Run the frameless desktop launcher (auto-detects HDMI)

```powershell
.\.venv\Scripts\python.exe backend\desktop_launcher.py
```

Requires `pywebview` and Microsoft Edge WebView2 Runtime. Falls back to opening `/operator` in your default browser if unavailable.

### 3. Run backend tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests\test_roadmap_api.py -v
```

---

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `SANGEETHAM_DATA_DIR` | `backend/data` | Directory containing SQLite database & imports |
| `SANGEETHAM_DB_PATH` | `backend/data/sangeetham.db` | Override database file path |
| `SANGEETHAM_HOST` | `0.0.0.0` | Server bind address |
| `SANGEETHAM_PORT` | `8000` | Server HTTP/WebSocket port |
| `SARVAM_API_KEY` | *(empty)* | Optional Sarvam AI key for cloud speech-to-text |

---

## Key API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Health check (`ok`, `version`, `port`) |
| `GET` | `/api/v1/songs` | Search & list songs via FTS5 |
| `GET` | `/api/v1/backgrounds` | List backgrounds with `width`, `height`, `format`, `size_bytes` |
| `GET` | `/api/v1/backgrounds/recommended-sizes` | Recommended 720p / 1080p / 4K presets |
| `GET` | `/api/v1/backgrounds/{kind}/{filename}` | Serve background (supports `?max_width=&max_height=&format=webp&quality=`) |
| `GET` | `/api/v1/fonts` | List discovered Tamil fonts |
| `GET` | `/api/v1/admin/export-db` | Download a live SQLite backup (`sangeetham-backup.db`) |
| `GET` | `/api/v1/admin/export-settings` | Export non-sensitive settings & custom voice aliases |
| `POST` | `/api/v1/admin/import-settings` | Import settings & custom voice aliases |
| `POST` | `/api/v1/admin/delete-all-data` | Wipe user data (requires `{"confirm": "DELETE_ALL_DATA"}`) |
| `POST` | `/api/v1/events` | Record a local opt-in event (only when enabled) |
| `GET` | `/api/v1/events` | List recent local events & opt-in status |

---

## Data & Privacy Ownership

- **You own your data:** Songs, playlists, services, voice aliases, settings, and Bible data live locally in `backend/data/sangeetham.db`.
- **No hidden telemetry:** Local event logging is **off by default** and never sends data to external services.
- **API keys stay private:** `sarvam_api_key` is excluded from `GET /api/v1/settings` and `GET /api/v1/admin/export-settings`.
- **Large assets excluded from Git:** Databases (`*.db`), `backgrounds/`, `Tamil Font pack/`, `exports/`, `dist/`, `.venv/`, `node_modules/`, and `.env` are ignored via `.gitignore`.

---

## Current Repository Notes

- **Backend (`backend/`)** contains the full Python source code and API tests.
- **Frontend (`frontend/dist/`)** currently holds the pre-built SPA bundle plus accessibility/SEO patches (`roadmap-a11y.css`, Open Graph & JSON-LD meta tags). Original `frontend/src/` and `src-tauri/` source files are not currently present in this repository.
- **Song licensing:** Always verify copyright/licensing for imported song lyrics and Bible translations before public redistribution.
