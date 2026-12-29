"""
Sangeetham — FastAPI application entry point.

Mounts all REST API routes, the WebSocket hub, and serves the
React frontend from frontend/dist for the operator, display,
remote, and pairing views.
"""

from __future__ import annotations

import asyncio
import html as _html
import ipaddress
import json
import logging
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger("sangeetham")

ALLOWED_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
]

ALLOWED_CATALOG_PREFIXES = (
    "https://github.com/moses-fdo/sangeetham/",
    "https://raw.githubusercontent.com/moses-fdo/sangeetham/",
)
DEFAULT_CATALOG_URL = (
    "https://github.com/moses-fdo/sangeetham/releases/download/v1.0.0/songs_catalog.json"
)
MAX_CATALOG_BYTES = 50 * 1024 * 1024
MAX_PPTX_BYTES = 15 * 1024 * 1024

from .backgrounds import (
    get_extra_bg_folders,
    get_recommended_sizes,
    list_backgrounds,
    optimize_background_image,
    pick_random_background,
    resolve_background_file,
    resolve_extra_background_file,
    set_extra_bg_folders,
)
from .config import FRONTEND_DIST, PORT
from .db import (
    fts5_available,
    get_connection,
    index_song_in_fts,
    init_db,
    parse_json_list,
    rebuild_bible_fts_index,
    rebuild_song_fts_index,
    remove_song_from_fts,
)
from .fonts import list_tamil_fonts, resolve_font_file
from .normalization import normalize_key
from .pptx_import import import_pptx_bytes
from .recognition import ConstrainedSongAligner, MockRecognitionBackend
from .reference_parser import parse_bible_reference, set_custom_aliases
from .sarvam_audio import SarvamAudioEngine, list_input_devices
from .seed import seed_database
from .song_format import export_sangeetham_song, parse_sangeetham_song
from .state import SessionManager
from .updater import (
    APP_VERSION,
    DEFAULT_GITHUB_REPO,
    check_github_update,
    download_and_launch_installer,
    is_valid_repo,
    launch_silent_update_and_restart,
)

# ---------------------------------------------------------------------------
# App bootstrap & security helpers
# ---------------------------------------------------------------------------

_main_loop: asyncio.AbstractEventLoop | None = None


def _is_loopback(request: Request) -> bool:
    host = (request.client.host if request.client else "") or ""
    if host in ("127.0.0.1", "::1", "localhost", "testclient"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _require_loopback(request: Request) -> None:
    if not _is_loopback(request):
        raise HTTPException(
            status_code=403,
            detail="operator_local_only: this action is only allowed from the operator machine.",
        )


_PAIRING_FAILURES: dict[str, list[float]] = {}
_PAIRING_MAX_FAILS = 10
_PAIRING_WINDOW_SEC = 60.0


def _verify_pairing_code(client_ip: str, supplied_code: str) -> tuple[bool, int]:
    """Validate pairing code with simple per-IP failed-attempt rate limiting.
    Returns (ok, error_status) where error_status is 403 or 429 when not ok.
    """
    import time

    now = time.monotonic()
    recent = [t for t in _PAIRING_FAILURES.get(client_ip, ()) if now - t < _PAIRING_WINDOW_SEC]
    if len(recent) >= _PAIRING_MAX_FAILS:
        _PAIRING_FAILURES[client_ip] = recent
        return (False, 429)
    code = supplied_code.strip().upper()
    if code and code == _get_session().session_code:
        _PAIRING_FAILURES.pop(client_ip, None)
        return (True, 200)
    recent.append(now)
    _PAIRING_FAILURES[client_ip] = recent
    return (False, 403)


def _require_loopback_or_pairing_code(request: Request) -> None:
    if _is_loopback(request):
        return
    client_ip = (request.client.host if request.client else "") or "unknown"
    supplied_code = str(
        request.headers.get("X-Session-Code")
        or request.query_params.get("code")
        or ""
    )
    ok, status = _verify_pairing_code(client_ip, supplied_code)
    if not ok:
        if status == 429:
            raise HTTPException(
                status_code=429,
                detail="too_many_attempts: wait a minute before trying another pairing code.",
            )
        raise HTTPException(
            status_code=403,
            detail="invalid_pairing_code: pair this device to control live listening.",
        )


@asynccontextmanager
async def _lifespan(app: FastAPI):
    global _main_loop
    _main_loop = asyncio.get_running_loop()
    _get_session()
    _get_aligner()
    # Keep SQLite WAL lean on startup
    try:
        _get_conn().execute("PRAGMA wal_checkpoint(PASSIVE)")
    except Exception as exc:
        logger.debug("Startup WAL checkpoint skipped: %s", exc)
    try:
        yield
    finally:
        _main_loop = None
        global _audio_engine
        if _audio_engine is not None:
            _audio_engine.stop()


app = FastAPI(title="Sangeetham", version=APP_VERSION, docs_url="/api/docs", lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Session-Code"],
)


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next: Any) -> Response:
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(HTTPException)
async def _http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    code = message if isinstance(exc.detail, str) and " " not in message else f"http_{exc.status_code}"
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "error": {"code": code, "message": message},
            "detail": exc.detail,
        },
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    import logging

    logging.getLogger("sangeetham").exception(
        "Unhandled error on %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error": {"code": "internal_error", "message": "An unexpected server error occurred."},
            "detail": "internal_error",
        },
    )

# ---------------------------------------------------------------------------
# Shared singletons (module-level, one per process)
# ---------------------------------------------------------------------------

_conn: sqlite3.Connection | None = None
_session: SessionManager | None = None
_aligner: ConstrainedSongAligner | None = None
_audio_engine: SarvamAudioEngine | None = None


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = get_connection()
        init_db(_conn)
        seed_database(_conn)
    return _conn


def _get_session() -> SessionManager:
    global _session
    if _session is None:
        conn = _get_conn()
        _session = SessionManager(conn)
        _session.engine_status_provider = lambda: _audio_engine.status() if _audio_engine is not None else {
            "engine": "sarvam_ai" if (os.environ.get("SARVAM_API_KEY", "").strip() or (conn.execute("SELECT value FROM app_settings WHERE key = 'sarvam_api_key'").fetchone() or [None])[0]) else "manual",
            "configured": bool(os.environ.get("SARVAM_API_KEY", "").strip() or (conn.execute("SELECT value FROM app_settings WHERE key = 'sarvam_api_key'").fetchone() or [None])[0]),
            "running": False,
            "last_latency_ms": 0,
            "last_error": None,
        }

        def _toggle_listening(enable: bool) -> tuple[bool, str | None]:
            engine = _get_audio_engine()
            if enable:
                return engine.start()
            engine.stop()
            return (True, None)

        _session.listening_toggle_provider = _toggle_listening
        # Restore saved extra background folders from SQLite
        from .db import get_setting
        raw_folders = get_setting(conn, "bg_extra_folders")
        if raw_folders:
            try:
                parsed = json.loads(raw_folders)
                if isinstance(parsed, list):
                    set_extra_bg_folders(parsed)
            except Exception:
                logger.warning("Failed to parse saved bg_extra_folders")
        # Push custom voice aliases into the reference parser
        rows = conn.execute(
            "SELECT phrase_raw, phrase_norm, book_number, chapter, verse FROM custom_voice_aliases"
        ).fetchall()
        set_custom_aliases([dict(r) for r in rows])
    return _session


def _get_aligner() -> ConstrainedSongAligner:
    global _aligner
    if _aligner is None:
        _aligner = ConstrainedSongAligner(backend=MockRecognitionBackend())
    return _aligner


def _get_audio_engine() -> SarvamAudioEngine:
    global _audio_engine
    if _audio_engine is None:
        from .db import get_setting

        api_key = (
            get_setting(_get_conn(), "sarvam_api_key", "")
            or os.environ.get("SARVAM_API_KEY", "")
            or ""
        ).strip()
        engine = SarvamAudioEngine(
            api_key=api_key,
            on_transcript=_on_audio_transcript,
            keyterms_provider=_build_keyterms,
            on_telemetry=_on_audio_telemetry,
        )
        _audio_engine = engine
    return _audio_engine


# ---------------------------------------------------------------------------
# Audio callbacks
# ---------------------------------------------------------------------------


def _build_keyterms() -> list[str]:
    session = _get_session()
    aligner = _get_aligner()
    terms: list[str] = []
    seen: set[str] = set()

    def _push_text(raw: str) -> bool:
        for piece in re.split(r"[,;:\n\r\t]+", raw):
            for word in piece.split():
                clean = word.strip(" .,;:!?\"'()[]{}-–—/\\|")
                if len(clean) < 2 or clean in seen:
                    continue
                terms.append(clean[:64])
                seen.add(clean)
                if len(terms) >= 50:
                    return True
        return False

    # Bible/Standby Mode: feed the active chapter's book name + key words so
    # Sarvam recognizes rare Tamil biblical names & chapter vocabulary better.
    if session.mode in ("bible", "standby"):
        ab = session.active_bible or {}
        b_num = ab.get("book_number")
        ch = ab.get("chapter")
        b_name = str(ab.get("book_name") or "").strip()
        if b_name and _push_text(b_name):
            return terms
        if b_num and ch:
            try:
                cur_v = int(ab.get("verse") or 1)
                rows = _get_conn().execute(
                    """
                    SELECT v.text FROM bible_verses v
                    JOIN bible_translations t ON t.id = v.translation_id
                    WHERE v.book_number = ? AND v.chapter = ? AND v.verse >= ?
                    ORDER BY v.verse ASC
                    LIMIT 10
                    """,
                    (b_num, ch, max(1, cur_v)),
                ).fetchall()
                for r in rows:
                    if _push_text(str(r["text"] or "")):
                        return terms
            except Exception as exc:
                logger.debug("Bible keyterms query failed: %s", exc)
        return terms

    # Song Mode: prioritize chorus/active song words first.
    # Sarvam rejects keyterms containing commas or semicolons (HTTP 400).
    candidates = aligner.build_candidates(session)
    ordered = sorted(
        candidates,
        key=lambda c: 0 if str(getattr(c, "section_type", "")).lower() == "chorus" else 1,
    )
    for c in ordered:
        raw = str(getattr(c, "text", "") or "").strip()
        if raw and _push_text(raw):
            return terms
    return terms


def _schedule_coro(coro: Any) -> None:
    if _main_loop is not None and _main_loop.is_running():
        try:
            asyncio.run_coroutine_threadsafe(coro, _main_loop)
            return
        except RuntimeError:
            pass
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        coro.close()


def _on_audio_transcript(text: str, confidence: float) -> None:
    session = _get_session()
    engine = _get_audio_engine()
    # Never advance or switch songs/verses when recording is off
    if not session.listening or not engine.status().get("running"):
        return
    aligner = _get_aligner()
    result = aligner.process_transcript(session, text)
    engine.set_last_result(
        result.get("action", ""),
        result.get("confidence"),
        combined_phrase=getattr(aligner, "last_combined_phrase", ""),
    )
    _schedule_coro(session.broadcast_snapshot())


def _on_audio_telemetry(telemetry: dict[str, Any]) -> None:
    session = _get_session()
    _schedule_coro(
        session.broadcast_event("telemetry", telemetry, roles=("operator",))
    )


# ---------------------------------------------------------------------------
# WebSocket hub
# ---------------------------------------------------------------------------


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, role: str = Query("operator")) -> None:
    allowed_roles = ("operator", "remote", "display")
    if role not in allowed_roles:
        await websocket.close(code=4003)
        return

    session = _get_session()
    client_ip = (websocket.client.host if websocket.client else "") or "unknown"
    is_ws_loopback = client_ip in ("127.0.0.1", "::1", "localhost", "testclient")
    if not is_ws_loopback:
        try:
            is_ws_loopback = ipaddress.ip_address(client_ip).is_loopback
        except ValueError:
            is_ws_loopback = False

    if role == "remote" or (role == "operator" and not is_ws_loopback):
        code = websocket.query_params.get("code", "")
        ok, status = _verify_pairing_code(client_ip, code)
        if not ok:
            await websocket.close(code=4008 if status == 429 else 4001)
            return

    await websocket.accept()
    session.clients[websocket] = role
    try:
        await session.broadcast_snapshot()
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "invalid_json"})
                continue

            name = str(msg.get("command") or msg.get("name") or "")
            payload = msg.get("payload") or {}
            if not name:
                await websocket.send_json({"type": "error", "detail": "missing_command"})
                continue

            ok, err = session.handle_command(role, name, payload)
            if not ok:
                await websocket.send_json({"type": "ack", "ok": False, "error": err})
                continue

            await session.broadcast_snapshot()
            await websocket.send_json({"type": "ack", "ok": True})
    except WebSocketDisconnect:
        pass
    finally:
        session.clients.pop(websocket, None)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/api/v1/health")
async def health() -> JSONResponse:
    return JSONResponse({"ok": True, "version": APP_VERSION, "port": PORT})


@app.get("/api/v1/readiness")
async def readiness_check(request: Request) -> JSONResponse:
    """Pre-service readiness checklist for operator desktop."""
    _require_loopback(request)
    import shutil
    import subprocess

    conn = _get_conn()
    song_count = int(conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0])
    bible_count = int(conn.execute("SELECT COUNT(*) FROM bible_verses").fetchone()[0])
    ffmpeg_ok = bool(shutil.which("ffmpeg"))

    eng = _get_audio_engine()
    eng_st = eng.status() if eng else {}
    voice_backend = str(eng_st.get("engine") or "manual")
    voice_ready = bool(eng_st.get("configured")) or voice_backend == "manual"

    wifi_profile = "unknown"
    if os.name == "nt":
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            proc = await asyncio.to_thread(
                subprocess.run,
                [
                    "powershell", "-NoProfile", "-Command",
                    "(Get-NetConnectionProfile | Select-Object -First 1 -ExpandProperty NetworkCategory)",
                ],
                capture_output=True, text=True, timeout=4, creationflags=creationflags,
            )
            val = (proc.stdout or "").strip()
            if val:
                wifi_profile = val
        except Exception as exc:
            logger.debug("Readiness wifi profile check failed: %s", exc)

    bg_items = list_backgrounds()
    bg_videos = sum(1 for it in bg_items if it.get("kind") == "video")
    bg_photos = sum(1 for it in bg_items if it.get("kind") == "photo")

    checks = [
        {
            "id": "songs",
            "label": "Song Library",
            "ok": song_count > 0,
            "detail": f"{song_count:,} songs loaded",
        },
        {
            "id": "bible",
            "label": "Bible Database",
            "ok": bible_count > 0,
            "detail": f"{bible_count:,} verses loaded",
        },
        {
            "id": "network",
            "label": "Wi-Fi Network Profile",
            "ok": wifi_profile.lower() in ("private", "domainauthenticated", "unknown"),
            "warn": wifi_profile.lower() == "public",
            "detail": (
                "Public Wi-Fi — switch to Private so phones can connect"
                if wifi_profile.lower() == "public"
                else f"Profile: {wifi_profile}"
            ),
        },
        {
            "id": "voice",
            "label": "Voice Recognition",
            "ok": voice_ready,
            "detail": (
                "Manual slide mode"
                if voice_backend == "manual"
                else (f"{voice_backend} configured" if voice_ready else f"{voice_backend} needs API key or model")
            ),
        },
        {
            "id": "backgrounds",
            "label": "Background Media",
            "ok": (bg_videos + bg_photos) > 0,
            "detail": f"{bg_videos} videos, {bg_photos} photos",
        },
        {
            "id": "thumbs",
            "label": "Fast Video Thumbnails (ffmpeg)",
            "ok": ffmpeg_ok,
            "detail": "Ready (cached 320px JPEGs)" if ffmpeg_ok else "ffmpeg not installed — using live preview",
        },
    ]
    return JSONResponse({"ok": all(c["ok"] for c in checks), "checks": checks})


# ---------------------------------------------------------------------------
# State snapshot (REST fallback)
# ---------------------------------------------------------------------------


@app.get("/api/v1/state")
async def get_state(request: Request) -> JSONResponse:
    snap = _get_session().build_snapshot()
    if not _is_loopback(request):
        snap.pop("pairing", None)
    return JSONResponse(snap)


@app.post("/api/v1/command")
async def post_command(request: Request) -> JSONResponse:
    body = await request.json()
    session = _get_session()
    is_local = _is_loopback(request)
    if is_local:
        role = str(body.get("role") or "operator")
        if role not in ("operator", "remote", "display"):
            raise HTTPException(status_code=400, detail="invalid_role")
    else:
        client_ip = (request.client.host if request.client else "") or "unknown"
        supplied_code = str(
            body.get("code")
            or request.headers.get("X-Session-Code")
            or ""
        )
        ok_code, status = _verify_pairing_code(client_ip, supplied_code)
        if not ok_code:
            if status == 429:
                raise HTTPException(status_code=429, detail="too_many_attempts")
            raise HTTPException(status_code=403, detail="invalid_pairing_code")
        role = "remote"
    name = str(body.get("command") or body.get("name") or "")
    payload = body.get("payload") or {}
    if not name:
        raise HTTPException(status_code=400, detail="missing_command")
    ok, err = session.handle_command(role, name, payload)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "command_failed")
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Songs CRUD
# ---------------------------------------------------------------------------


@app.get("/api/v1/songs")
async def list_songs(
    q: str | None = Query(default=None),
    lang: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=10000),
    offset: int = Query(default=0, ge=0),
) -> JSONResponse:
    conn = _get_conn()
    lang_filter = lang.strip().lower() if lang and lang.strip().lower() not in ("all", "") else None
    if q and q.strip():
        norm_q = normalize_key(q.strip())
        words = [w for w in norm_q.split() if len(w) >= 2]
        seen_ids: set[str] = set()
        merged_rows: list[Any] = []

        def _add_rows(batch: list[Any]) -> None:
            for row in batch:
                rid = row["id"]
                if rid not in seen_ids:
                    seen_ids.add(rid)
                    merged_rows.append(row)

        base_cols = (
            "s.id, s.title, s.language, s.license_status, "
            "s.default_arrangement, s.tempo_bpm, s.time_signature, s.musical_key"
        )
        # SQLite FTS5 trigram needs tokens with >= 3 chars; 2-char tokens break MATCH
        fts_words = [w for w in words if len(w) >= 3]
        if norm_q and fts5_available(conn):
            # 0) Exact phrase in title/keywords FTS5 (fastest, highest precision)
            if len(norm_q) >= 3:
                try:
                    phrase_expr = f'"{norm_q}"'
                    if lang_filter:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? AND s.language = ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (phrase_expr, lang_filter, limit + offset),
                        ).fetchall())
                    else:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (phrase_expr, limit + offset),
                        ).fetchall())
                except Exception as exc:
                    logger.warning("FTS5 song phrase query failed: %s", exc)

                # 0b) Exact phrase in lyric lines FTS5 (puts exact lyric matches right in the pool!)
                try:
                    phrase_expr = f'"{norm_q}"'
                    if lang_filter:
                        _add_rows(conn.execute(
                            f"""
                            SELECT DISTINCT {base_cols}
                            FROM song_lines_fts lf
                            JOIN songs s ON s.id = lf.song_id
                            WHERE song_lines_fts MATCH ? AND s.language = ?
                            ORDER BY bm25(song_lines_fts)
                            LIMIT ?
                            """,
                            (phrase_expr, lang_filter, (limit + offset) * 2),
                        ).fetchall())
                    else:
                        _add_rows(conn.execute(
                            f"""
                            SELECT DISTINCT {base_cols}
                            FROM song_lines_fts lf
                            JOIN songs s ON s.id = lf.song_id
                            WHERE song_lines_fts MATCH ?
                            ORDER BY bm25(song_lines_fts)
                            LIMIT ?
                            """,
                            (phrase_expr, (limit + offset) * 2),
                        ).fetchall())
                except Exception as exc:
                    logger.warning("FTS5 line phrase query failed: %s", exc)

            # 1) Title/keyword FTS5 AND (3+ char tokens only)
            if fts_words and len(merged_rows) < limit + offset:
                try:
                    and_expr = " AND ".join(f'"{w}"' for w in fts_words[:4])
                    if lang_filter:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? AND s.language = ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (and_expr, lang_filter, limit + offset),
                        ).fetchall())
                    else:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (and_expr, limit + offset),
                        ).fetchall())
                except Exception as exc:
                    logger.warning("FTS5 song AND query failed: %s", exc)

            # 2) Lyric-line FTS5 AND (3+ char tokens only)
            if fts_words and len(merged_rows) < limit + offset:
                try:
                    line_expr = " AND ".join(f'"{w}"' for w in fts_words[:4])
                    if lang_filter:
                        _add_rows(conn.execute(
                            f"""
                            SELECT DISTINCT {base_cols}
                            FROM song_lines_fts lf
                            JOIN songs s ON s.id = lf.song_id
                            WHERE song_lines_fts MATCH ? AND s.language = ?
                            ORDER BY bm25(song_lines_fts)
                            LIMIT ?
                            """,
                            (line_expr, lang_filter, (limit + offset) * 2),
                        ).fetchall())
                    else:
                        _add_rows(conn.execute(
                            f"""
                            SELECT DISTINCT {base_cols}
                            FROM song_lines_fts lf
                            JOIN songs s ON s.id = lf.song_id
                            WHERE song_lines_fts MATCH ?
                            ORDER BY bm25(song_lines_fts)
                            LIMIT ?
                            """,
                            (line_expr, (limit + offset) * 2),
                        ).fetchall())
                except Exception as exc:
                    logger.warning("FTS5 line AND query failed: %s", exc)

            # 3) Broader OR match on songs_fts & song_lines_fts if still sparse
            if len(merged_rows) < min(10, limit + offset) and len(fts_words) > 1:
                or_expr = " OR ".join(f'"{w}"' for w in fts_words[:4])
                try:
                    if lang_filter:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? AND s.language = ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (or_expr, lang_filter, limit + offset),
                        ).fetchall())
                    else:
                        _add_rows(conn.execute(
                            f"SELECT {base_cols} FROM songs s JOIN songs_fts f ON f.song_id = s.id WHERE songs_fts MATCH ? ORDER BY bm25(songs_fts) LIMIT ?",
                            (or_expr, limit + offset),
                        ).fetchall())
                except Exception as exc:
                    logger.warning("FTS5 song OR query failed: %s", exc)

        # 4) LIKE fallback on normalized title/keywords AND lyrics (handles 2-char tokens like "By Thee the")
        if len(merged_rows) < min(10, limit + offset) and norm_q:
            like_pat = f"%{norm_q}%"
            if lang_filter:
                _add_rows(conn.execute(
                    f"SELECT {base_cols} FROM songs s WHERE (s.title_normalized LIKE ? OR s.keywords_normalized LIKE ?) AND s.language = ? ORDER BY s.title ASC LIMIT ?",
                    (like_pat, like_pat, lang_filter, limit + offset),
                ).fetchall())
                if len(merged_rows) < min(10, limit + offset):
                    _add_rows(conn.execute(
                        f"""
                        SELECT DISTINCT {base_cols}
                        FROM song_lines l JOIN song_sections sec ON sec.id = l.section_id
                        JOIN songs s ON s.id = sec.song_id
                        WHERE l.normalized_key LIKE ? AND s.language = ?
                        LIMIT ?
                        """,
                        (like_pat, lang_filter, limit + offset),
                    ).fetchall())
            else:
                _add_rows(conn.execute(
                    f"SELECT {base_cols} FROM songs s WHERE s.title_normalized LIKE ? OR s.keywords_normalized LIKE ? ORDER BY s.title ASC LIMIT ?",
                    (like_pat, like_pat, limit + offset),
                ).fetchall())
                if len(merged_rows) < min(10, limit + offset):
                    _add_rows(conn.execute(
                        f"""
                        SELECT DISTINCT {base_cols}
                        FROM song_lines l JOIN song_sections sec ON sec.id = l.section_id
                        JOIN songs s ON s.id = sec.song_id
                        WHERE l.normalized_key LIKE ?
                        LIMIT ?
                        """,
                        (like_pat, limit + offset),
                    ).fetchall())

        rows = merged_rows[offset : offset + limit]
    else:
        if lang_filter:
            rows = conn.execute(
                "SELECT id, title, language, license_status, default_arrangement, tempo_bpm, time_signature, musical_key FROM songs WHERE language = ? ORDER BY title ASC LIMIT ? OFFSET ?",
                (lang_filter, limit, offset),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, language, license_status, default_arrangement, tempo_bpm, time_signature, musical_key FROM songs ORDER BY title ASC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()

    counts_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_count,
            SUM(CASE WHEN language IN ('ta', 'mixed') THEN 1 ELSE 0 END) AS tamil_count,
            SUM(CASE WHEN language = 'en' THEN 1 ELSE 0 END) AS english_count,
            SUM(CASE WHEN language = 'mixed' THEN 1 ELSE 0 END) AS mixed_count
        FROM songs
        """
    ).fetchone()
    total_count = int(counts_row["total_count"] or 0)
    tamil_count = int(counts_row["tamil_count"] or 0)
    english_count = int(counts_row["english_count"] or 0)
    mixed_count = int(counts_row["mixed_count"] or 0)
    norm_q_for_score = normalize_key(q.strip()) if (q and q.strip()) else ""
    # Batch-fetch matched lyric lines in ONE query (eliminates N+1 per-song SELECTs)
    matched_lines_by_song: dict[str, str] = {}
    if norm_q_for_score and rows:
        song_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" for _ in song_ids)
        lrows = conn.execute(
            f"""
            SELECT sec.song_id, l.text_tamil, l.text_english, l.text_tanglish
            FROM song_lines l
            JOIN song_sections sec ON sec.id = l.section_id
            WHERE sec.song_id IN ({placeholders}) AND l.normalized_key LIKE ?
            """,
            (*song_ids, f"%{norm_q_for_score}%"),
        ).fetchall()
        for lr in lrows:
            sid_m = lr["song_id"]
            if sid_m not in matched_lines_by_song:
                matched_lines_by_song[sid_m] = lr["text_tamil"] or lr["text_english"] or lr["text_tanglish"] or ""

    items = []
    for idx, r in enumerate(rows):
        entry: dict[str, Any] = {
            "id": r["id"],
            "title": r["title"],
            "language": r["language"],
            "license_status": r["license_status"],
            "default_arrangement": parse_json_list(r["default_arrangement"]),
            "tempo_bpm": r["tempo_bpm"],
            "time_signature": r["time_signature"],
            "musical_key": r["musical_key"],
        }
        if norm_q_for_score:
            from .normalization import weighted_edit_similarity
            norm_title = normalize_key(r["title"] or "")
            matched_line: str | None = matched_lines_by_song.get(r["id"]) or None
            phrase_in_line = bool(matched_line)
            if norm_title == norm_q_for_score:
                conf = 100
            elif norm_title.startswith(norm_q_for_score):
                conf = min(99, max(90, int(round(92 + 7 * (len(norm_q_for_score) / max(1, len(norm_title)))))))
            elif norm_q_for_score in norm_title:
                conf = min(95, max(82, int(round(82 + 13 * (len(norm_q_for_score) / max(1, len(norm_title)))))))
            elif phrase_in_line:
                conf = 90
            else:
                sim = weighted_edit_similarity(norm_q_for_score, norm_title)
                rank_floor = max(55, 84 - idx * 3)
                conf = min(88, max(rank_floor, int(round(sim * 100))))
            entry["confidence"] = conf
            if matched_line:
                entry["matched_line"] = matched_line
            recent_ids = _get_session()._recent_song_ids
            recent_rank = (len(recent_ids) - recent_ids.index(r["id"])) if r["id"] in recent_ids else 0
            entry["_sort_key"] = (
                1 if norm_title == norm_q_for_score else 0,
                1 if phrase_in_line else 0,
                conf,
                recent_rank,
            )
        items.append(entry)
    if norm_q_for_score:
        items.sort(key=lambda x: x.pop("_sort_key", (0, 0, 0, 0)), reverse=True)
    return JSONResponse(
        {
            "items": items,
            "total_count": total_count,
            "tamil_count": tamil_count,
            "english_count": english_count,
            "mixed_count": mixed_count,
        }
    )


@app.get("/api/v1/songs/categories")
async def list_song_categories() -> JSONResponse:
    conn = _get_conn()
    counts_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_count,
            SUM(CASE WHEN language IN ('ta', 'mixed') THEN 1 ELSE 0 END) AS tamil_count,
            SUM(CASE WHEN language = 'en' THEN 1 ELSE 0 END) AS english_count,
            SUM(CASE WHEN language = 'mixed' THEN 1 ELSE 0 END) AS mixed_count
        FROM songs
        """
    ).fetchone()
    return JSONResponse(
        {
            "categories": [],
            "total_count": int(counts_row["total_count"] or 0),
            "tamil_count": int(counts_row["tamil_count"] or 0),
            "english_count": int(counts_row["english_count"] or 0),
            "mixed_count": int(counts_row["mixed_count"] or 0),
        }
    )


@app.get("/api/v1/songs/catalog-status")
async def get_song_catalog_status() -> JSONResponse:
    import os
    from .config import PROJECT_ROOT

    conn = _get_conn()
    cnt = int(conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0])
    _exports_dir = (
        PROJECT_ROOT / "resources" / "exports"
        if (PROJECT_ROOT / "resources" / "exports").exists()
        else PROJECT_ROOT / "exports"
    )
    local_clean = _exports_dir / "songs_catalog.json"
    local_catalog = _exports_dir / "songs_catalog_merged.json"
    return JSONResponse(
        {
            "ok": True,
            "song_count": cnt,
            "catalog_url": os.environ.get("SANGEETHAM_CATALOG_URL") or DEFAULT_CATALOG_URL,
            "local_catalog_available": local_clean.exists() or local_catalog.exists(),
        }
    )


@app.post("/api/v1/songs/download-catalog")
async def download_song_catalog(request: Request) -> JSONResponse:
    _require_loopback(request)
    import urllib.request
    from collections import defaultdict
    from .config import PROJECT_ROOT

    raw_body = await request.body()
    body = json.loads(raw_body) if raw_body else {}
    explicit_url = str(body.get("url") or os.environ.get("SANGEETHAM_CATALOG_URL", "")).strip()
    _exports_dir = (
        PROJECT_ROOT / "resources" / "exports"
        if (PROJECT_ROOT / "resources" / "exports").exists()
        else PROJECT_ROOT / "exports"
    )
    local_clean = _exports_dir / "songs_catalog.json"
    local_merged = _exports_dir / "songs_catalog_merged.json"
    local_catalog = local_clean if local_clean.exists() else local_merged

    songs_data: list[dict[str, Any]] | None = None
    if explicit_url:
        catalog_url = explicit_url
    elif local_catalog.exists():
        catalog_url = ""
    else:
        catalog_url = DEFAULT_CATALOG_URL

    if catalog_url:
        if not catalog_url.startswith(ALLOWED_CATALOG_PREFIXES):
            raise HTTPException(
                status_code=400,
                detail="catalog_url_not_allowed",
            )
        try:
            req = urllib.request.Request(
                catalog_url, headers={"User-Agent": f"Sangeetham/{APP_VERSION}"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit() and int(cl) > MAX_CATALOG_BYTES:
                    raise HTTPException(status_code=413, detail="catalog_too_large")
                payload = resp.read(MAX_CATALOG_BYTES + 1)
                if len(payload) > MAX_CATALOG_BYTES:
                    raise HTTPException(status_code=413, detail="catalog_too_large")
                songs_data = json.loads(payload.decode("utf-8"))
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=502, detail="catalog_download_failed")
    else:
        songs_data = json.loads(local_catalog.read_text(encoding="utf-8"))

    if not isinstance(songs_data, list):
        raise HTTPException(status_code=400, detail="invalid_catalog_format")

    _non_word = re.compile(r"[^\w\u0B80-\u0BFF]+", re.UNICODE)

    def _nkey(s: str) -> str:
        return _non_word.sub("", (s or "").lower()).strip()

    conn = _get_conn()
    existing_ids: set[str] = set()
    existing_titles: dict[str, str] = {}
    lyrics_by_song: dict[str, list[str]] = defaultdict(list)
    for r in conn.execute("SELECT id, title FROM songs").fetchall():
        existing_ids.add(r["id"])
        existing_titles[r["id"]] = r["title"]
    for lr in conn.execute(
        """
        SELECT s.song_id, l.text_tamil, l.text_tanglish, l.text_english
        FROM song_lines l
        JOIN song_sections s ON s.id = l.section_id
        ORDER BY s.song_id, s.sort_order, l.line_order
        """
    ).fetchall():
        buf = lyrics_by_song[lr["song_id"]]
        for col in ("text_tamil", "text_tanglish", "text_english"):
            val = lr[col]
            if val:
                buf.append(str(val))
    seen: dict[str, set[str]] = defaultdict(set)
    for sid, title in existing_titles.items():
        t = _nkey(title)
        if t:
            seen[t].add(_nkey(" ".join(lyrics_by_song.get(sid, ()))))

    allowed_sec_types = {"verse", "pre_chorus", "chorus", "bridge", "tag", "intro", "outro", "custom"}
    added = 0
    skipped = 0
    for song in songs_data:
        if not isinstance(song, dict):
            continue
        title = str(song.get("title") or "").strip()
        if not title:
            continue
        lyrics_parts = [
            str(ln[f])
            for sec in (song.get("sections") or [])
            for ln in (sec.get("lines") or [])
            for f in ("text_tamil", "text_tanglish", "text_english")
            if ln.get(f)
        ]
        tn = _nkey(title)
        lk = _nkey(" ".join(lyrics_parts))
        if tn and lk in seen[tn]:
            skipped += 1
            continue

        orig_sid = str(song.get("id") or f"cat-{uuid.uuid4().hex[:8]}")
        sid = orig_sid
        if sid in existing_ids:
            k = 2
            while f"{orig_sid}-{k}" in existing_ids:
                k += 1
            sid = f"{orig_sid}-{k}"

        alt_titles = song.get("alternate_titles") or []
        arr = song.get("default_arrangement") or []
        conn.execute(
            """
            INSERT INTO songs (
                id, title, title_normalized, language, alternate_titles,
                keywords_normalized, default_arrangement, tempo_bpm,
                time_signature, musical_key, license_status, source_attribution
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                title,
                normalize_key(title),
                song.get("language") or "ta",
                json.dumps(alt_titles, ensure_ascii=False),
                normalize_key(" ".join([title] + [str(a) for a in alt_titles])),
                json.dumps(arr, ensure_ascii=False),
                song.get("tempo_bpm"),
                song.get("time_signature"),
                song.get("musical_key"),
                "unverified",
                song.get("source_attribution") or "downloaded catalog",
            ),
        )
        used_labels: set[str] = set()
        for s_idx, sec in enumerate(song.get("sections") or []):
            sec_id = f"{sid}-sec-{s_idx}"
            stype = sec.get("section_type") or "verse"
            if stype not in allowed_sec_types:
                stype = "custom"
            label = str(sec.get("label") or f"V{s_idx + 1}")
            base = label
            k = 2
            while label in used_labels:
                label = f"{base}{k}"
                k += 1
            used_labels.add(label)
            conn.execute(
                "INSERT INTO song_sections (id, song_id, section_type, label, sort_order) VALUES (?, ?, ?, ?, ?)",
                (sec_id, sid, stype, label, int(sec.get("sort_order", s_idx))),
            )
            for l_idx, ln in enumerate(sec.get("lines") or []):
                ta, tg, en = ln.get("text_tamil"), ln.get("text_tanglish"), ln.get("text_english")
                norm_src = " ".join(x for x in (ta, tg, en) if x)
                conn.execute(
                    """
                    INSERT INTO song_lines (id, section_id, line_order, text_tamil, text_tanglish, text_english, normalized_key)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (f"{sec_id}-l{l_idx}", sec_id, l_idx, ta, tg, en, normalize_key(norm_src)),
                )
        existing_ids.add(sid)
        if tn:
            seen[tn].add(lk)
        added += 1

    conn.commit()
    rebuild_song_fts_index(conn)
    total_songs = int(conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0])
    return JSONResponse(
        {
            "ok": True,
            "added": added,
            "skipped_duplicates": skipped,
            "total_songs": total_songs,
        }
    )


def _find_exact_duplicate_groups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    _non_word = re.compile(r"[^\w\u0B80-\u0BFF]+", re.UNICODE)
    def _nkey(s: str) -> str:
        return _non_word.sub("", (s or "").lower()).strip()

    songs = conn.execute(
        "SELECT id, title, language, created_at FROM songs ORDER BY created_at ASC, id ASC"
    ).fetchall()
    # Batch-fetch all lines once instead of N+1
    lyrics_by_song: dict[str, list[str]] = {}
    for lr in conn.execute(
        """
        SELECT s.song_id, l.text_tamil, l.text_tanglish, l.text_english
        FROM song_lines l
        JOIN song_sections s ON s.id = l.section_id
        ORDER BY s.sort_order, l.line_order
        """
    ).fetchall():
        parts = lyrics_by_song.setdefault(lr["song_id"], [])
        for col in ("text_tamil", "text_tanglish", "text_english"):
            v = lr[col]
            if v:
                parts.append(str(v))

    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in songs:
        tkey = _nkey(row["title"])
        lkey = _nkey(" ".join(lyrics_by_song.get(row["id"], [])))
        if not tkey:
            continue
        buckets.setdefault((tkey, lkey), []).append({
            "id": row["id"],
            "title": row["title"],
            "language": row["language"],
            "created_at": row["created_at"],
        })

    groups: list[dict[str, Any]] = []
    for entries in buckets.values():
        if len(entries) > 1:
            groups.append({
                "keep": entries[0],
                "duplicates": entries[1:],
            })
    return groups


@app.get("/api/v1/songs/duplicates")
async def get_song_duplicates(request: Request) -> JSONResponse:
    _require_loopback(request)
    groups = _find_exact_duplicate_groups(_get_conn())
    total_removable = sum(len(g["duplicates"]) for g in groups)
    return JSONResponse({
        "ok": True,
        "group_count": len(groups),
        "total_removable": total_removable,
        "groups": groups[:50],
    })


@app.post("/api/v1/songs/duplicates/clean")
async def clean_song_duplicates(request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    groups = _find_exact_duplicate_groups(conn)
    removed = 0
    session = _get_session()
    for g in groups:
        keep_id = g["keep"]["id"]
        for dup in g["duplicates"]:
            dup_id = dup["id"]
            # Repoint playlist entries to the kept song (or remove if already present)
            # to satisfy service_playlist_items.song_id ON DELETE RESTRICT.
            conn.execute(
                """
                UPDATE OR IGNORE service_playlist_items
                SET song_id = ?
                WHERE song_id = ?
                """,
                (keep_id, dup_id),
            )
            conn.execute("DELETE FROM service_playlist_items WHERE song_id = ?", (dup_id,))
            remove_song_from_fts(conn, dup_id)
            conn.execute("DELETE FROM songs WHERE id = ?", (dup_id,))
            session.invalidate_song_cache(dup_id)
            removed += 1
    if removed:
        conn.commit()
    return JSONResponse({"ok": True, "removed": removed, "groups_cleaned": len(groups)})


@app.get("/api/v1/songs/{song_id}")
async def get_song(song_id: str) -> JSONResponse:
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, title, language, alternate_titles, keywords_normalized, default_arrangement, license_status, source_attribution, tempo_bpm, time_signature, musical_key, notes FROM songs WHERE id = ?",
        (song_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    sections = _get_session()._get_song_sections(song_id)
    return JSONResponse(
        {
            "id": row["id"],
            "title": row["title"],
            "language": row["language"],
            "alternate_titles": parse_json_list(row["alternate_titles"]),
            "default_arrangement": parse_json_list(row["default_arrangement"]),
            "license_status": row["license_status"],
            "source_attribution": row["source_attribution"],
            "tempo_bpm": row["tempo_bpm"],
            "time_signature": row["time_signature"],
            "musical_key": row["musical_key"],
            "notes": row["notes"] or "",
            "sections": sections,
        }
    )


@app.put("/api/v1/songs/{song_id}/notes")
async def update_song_notes(song_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    if not conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone():
        raise HTTPException(status_code=404, detail="song_not_found")
    body = await request.json()
    notes = str(body.get("notes") or "")[:4000]
    conn.execute(
        "UPDATE songs SET notes = ?, updated_at = datetime('now') WHERE id = ?",
        (notes, song_id),
    )
    conn.commit()
    return JSONResponse({"ok": True, "song_id": song_id, "notes": notes})


@app.post("/api/v1/songs")
async def create_song(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    text = body.get("text") or ""
    if text:
        parsed = parse_sangeetham_song(str(text))
    else:
        parsed = body
    force = bool(body.get("force", False))
    if not force:
        title = str(parsed.get("title") or "").strip()
        if title:
            _non_word = re.compile(r"[^\w\u0B80-\u0BFF]+", re.UNICODE)
            def _nkey(s: str) -> str:
                return _non_word.sub("", (s or "").lower()).strip()
            tn = _nkey(title)
            def _extract_line_parts(ln: Any) -> list[str]:
                if isinstance(ln, dict):
                    return [str(ln[f]) for f in ("text_tamil", "text_tanglish", "text_english") if ln.get(f)]
                if isinstance(ln, (list, tuple)):
                    return [str(x) for x in ln if x]
                return [str(ln)] if ln else []
            new_lyrics = _nkey(" ".join(
                part
                for sec in (parsed.get("sections") or [])
                for ln in (sec.get("lines") or [])
                for part in _extract_line_parts(ln)
            ))
            conn = _get_conn()
            for r in conn.execute("SELECT id, title FROM songs").fetchall():
                if _nkey(r["title"]) != tn:
                    continue
                lrows = conn.execute(
                    """
                    SELECT l.text_tamil, l.text_tanglish, l.text_english
                    FROM song_lines l JOIN song_sections s ON s.id = l.section_id
                    WHERE s.song_id = ?
                    ORDER BY s.sort_order, l.line_order
                    """,
                    (r["id"],),
                ).fetchall()
                existing_lyrics = _nkey(" ".join(
                    str(lr[c]) for lr in lrows for c in ("text_tamil", "text_tanglish", "text_english") if lr[c]
                ))
                if existing_lyrics == new_lyrics:
                    raise HTTPException(
                        status_code=409,
                        detail=f"duplicate_song: '{r['title']}' already exists (id={r['id']}). Pass force=true to add anyway.",
                    )
    return _upsert_song_from_parsed(parsed, existing_id=None)


@app.put("/api/v1/songs/{song_id}")
async def update_song(song_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    row = conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    body = await request.json()
    text = body.get("text") or ""
    if text:
        parsed = parse_sangeetham_song(str(text))
    else:
        parsed = body
    return _upsert_song_from_parsed(parsed, existing_id=song_id)


@app.delete("/api/v1/songs/{song_id}")
async def delete_song(song_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    row = conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    remove_song_from_fts(conn, song_id)
    conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
    conn.commit()
    _get_session().invalidate_song_cache(song_id)
    return JSONResponse({"ok": True})


@app.get("/api/v1/songs/{song_id}/export")
@app.get("/api/v1/songs/{song_id}/format")
async def export_song(song_id: str) -> JSONResponse:
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, title, language, alternate_titles, default_arrangement, license_status, source_attribution, tempo_bpm, time_signature, musical_key FROM songs WHERE id = ?",
        (song_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    sections = _get_session()._get_song_sections(song_id)
    song_dict = {
        "id": row["id"],
        "title": row["title"],
        "language": row["language"],
        "alternate_titles": parse_json_list(row["alternate_titles"]),
        "default_arrangement": parse_json_list(row["default_arrangement"]),
        "license_status": row["license_status"],
        "source_attribution": row["source_attribution"],
        "tempo_bpm": row["tempo_bpm"],
        "time_signature": row["time_signature"],
        "musical_key": row["musical_key"],
        "sections": sections,
    }
    text = export_sangeetham_song(song_dict)
    return JSONResponse({"text": text, "filename": f"{row['title']}.sangeetham.txt"})


@app.put("/api/v1/songs/{song_id}/format")
async def update_song_format(song_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    row = conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    body = await request.json()
    text = str(body.get("text") or "")
    if not text.strip():
        raise HTTPException(status_code=400, detail="empty_text")
    fallback_title = str(body.get("fallback_title") or "Untitled Song")
    parsed = parse_sangeetham_song(text, fallback_title=fallback_title)
    return _upsert_song_from_parsed(parsed, existing_id=song_id)


def _upsert_song_from_parsed(parsed: dict[str, Any], existing_id: str | None) -> JSONResponse:
    conn = _get_conn()
    song_id = existing_id or f"song-{uuid.uuid4().hex[:8]}"
    title = str(parsed.get("title") or "Untitled Song")
    language = str(parsed.get("language") or "ta")
    alt_titles = parsed.get("alternate_titles") or []
    keywords = str(parsed.get("keywords") or "")
    arrangement = parsed.get("default_arrangement") or []
    license_status = str(parsed.get("license_status") or "church_owned")
    source_attr = str(parsed.get("source_attribution") or "")
    tempo = parsed.get("tempo_bpm")
    time_sig = parsed.get("time_signature")
    musical_key = parsed.get("musical_key")
    sections = parsed.get("sections") or []

    if existing_id:
        conn.execute(
            """
            UPDATE songs SET
                title = ?, title_normalized = ?, language = ?, alternate_titles = ?,
                keywords_normalized = ?, default_arrangement = ?, license_status = ?,
                source_attribution = ?, tempo_bpm = ?, time_signature = ?, musical_key = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                title, normalize_key(title), language,
                json.dumps(alt_titles, ensure_ascii=False),
                normalize_key(keywords + " " + " ".join(alt_titles)),
                json.dumps(arrangement),
                license_status, source_attr, tempo, time_sig, musical_key,
                existing_id,
            ),
        )
        conn.execute("DELETE FROM song_sections WHERE song_id = ?", (existing_id,))
    else:
        conn.execute(
            """
            INSERT INTO songs (
                id, title, title_normalized, language, alternate_titles,
                keywords_normalized, default_arrangement, license_status, source_attribution,
                tempo_bpm, time_signature, musical_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                song_id, title, normalize_key(title), language,
                json.dumps(alt_titles, ensure_ascii=False),
                normalize_key(keywords + " " + " ".join(alt_titles)),
                json.dumps(arrangement),
                license_status, source_attr, tempo, time_sig, musical_key,
            ),
        )

    for s_idx, sec in enumerate(sections):
        sec_id = sec.get("id") or f"sec-{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO song_sections (id, song_id, section_type, label, sort_order) VALUES (?, ?, ?, ?, ?)",
            (sec_id, song_id, sec.get("section_type", "verse"), sec.get("label", f"S{s_idx+1}"), s_idx),
        )
        for l_idx, ln in enumerate(sec.get("lines") or []):
            if isinstance(ln, (list, tuple)):
                ta, tg, en = (ln + [None, None, None])[:3]
            elif isinstance(ln, dict):
                ta = ln.get("text_tamil")
                tg = ln.get("text_tanglish")
                en = ln.get("text_english")
            else:
                ta, tg, en = None, str(ln), None
            norm_src = " ".join(filter(None, [ta, tg, en]))
            conn.execute(
                """
                INSERT INTO song_lines (id, section_id, line_order, text_tamil, text_tanglish, text_english, normalized_key)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (f"{sec_id}-l{l_idx}", sec_id, l_idx, ta, tg, en, normalize_key(norm_src)),
            )

    conn.commit()
    index_song_in_fts(conn, song_id)
    _get_session().invalidate_song_cache(song_id)
    return JSONResponse({"ok": True, "song_id": song_id})


# ---------------------------------------------------------------------------
# Song import — text / PPTX
# ---------------------------------------------------------------------------


@app.post("/api/v1/songs/import/text")
@app.post("/api/v1/songs/import-format")
async def import_song_text(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    text = str(body.get("text") or "")
    if not text.strip():
        raise HTTPException(status_code=400, detail="empty_text")
    fallback_title = str(body.get("fallback_title") or "Untitled Song")
    parsed = parse_sangeetham_song(text, fallback_title=fallback_title)
    res = _upsert_song_from_parsed(parsed, existing_id=None)
    if body.get("add_to_playlist"):
        data = json.loads(res.body)
        conn = _get_conn()
        svc_id = _get_session().service_id
        max_row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) AS m FROM service_playlist_items WHERE service_id = ?",
            (svc_id,),
        ).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO service_playlist_items (id, service_id, song_id, sort_order) VALUES (?, ?, ?, ?)",
            (str(uuid.uuid4()), svc_id, data["song_id"], int(max_row["m"]) + 1),
        )
        conn.commit()
    return res


@app.post("/api/v1/songs/import/pptx")
@app.post("/api/v1/songs/import-pptx")
async def import_song_pptx(
    request: Request,
    file: UploadFile = File(...),
    service_id: str | None = Query(default=None),
) -> JSONResponse:
    _require_loopback(request)
    data = await file.read(MAX_PPTX_BYTES + 1)
    if len(data) > MAX_PPTX_BYTES:
        raise HTTPException(status_code=413, detail="pptx_file_too_large")
    conn = _get_conn()
    session = _get_session()
    svc_id = service_id or session.service_id
    try:
        result = import_pptx_bytes(conn, data, file.filename or "import.pptx", service_id=svc_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    index_song_in_fts(conn, result["song_id"])
    return JSONResponse(result)


# ---------------------------------------------------------------------------
# Services & playlist
# ---------------------------------------------------------------------------


@app.get("/api/v1/services")
async def list_services() -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, name, service_date, status, created_at FROM services ORDER BY created_at DESC LIMIT 50"
    ).fetchall()
    return JSONResponse([dict(r) for r in rows])


@app.get("/api/v1/services/active")
async def get_active_service() -> JSONResponse:
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, name, service_date, status, created_at FROM services WHERE status = 'active' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        row = conn.execute(
            "SELECT id, name, service_date, status, created_at FROM services ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="no_active_service")
    svc = dict(row)
    return JSONResponse({**svc, "service": svc})


@app.get("/api/v1/services/{service_id}/standby/export")
async def export_standby_history(service_id: str) -> PlainTextResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT h.book_number, h.chapter, h.verse, h.translation_code, h.status,
               h.last_detected_at, v.book_name, v.text
        FROM standby_history h
        LEFT JOIN bible_verses v ON v.id = h.bible_verse_id
        WHERE h.service_id = ? AND h.status != 'dismissed'
        ORDER BY h.display_order ASC, h.last_detected_at DESC
        """,
        (service_id,),
    ).fetchall()
    lines = [
        f"{r['book_name'] or ('Book ' + str(r['book_number']))} {r['chapter']}:{r['verse']} ({r['translation_code']})\n{r['text'] or ''}\n"
        for r in rows
    ]
    body = "\n".join(lines).strip() or "No standby verses recorded for this service."
    return PlainTextResponse(
        content=body + "\n",
        headers={"Content-Disposition": f'attachment; filename="standby-{service_id}.txt"'},
    )


@app.post("/api/v1/services")
async def create_service(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    svc_id = f"svc-{uuid.uuid4().hex[:8]}"
    name = str(body.get("name") or "Sunday Service")
    service_date = str(body.get("service_date") or "")
    conn = _get_conn()
    conn.execute(
        "INSERT INTO services (id, name, service_date, status) VALUES (?, ?, COALESCE(NULLIF(?, ''), date('now')), 'active')",
        (svc_id, name, service_date),
    )
    conn.commit()
    return JSONResponse({"ok": True, "service_id": svc_id})


@app.get("/api/v1/services/{service_id}/playlist")
async def get_playlist(service_id: str) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT p.id AS item_id, p.sort_order, s.id, s.title, s.language,
               s.default_arrangement, s.tempo_bpm, s.time_signature, s.musical_key
        FROM service_playlist_items p
        JOIN songs s ON s.id = p.song_id
        WHERE p.service_id = ?
        ORDER BY p.sort_order ASC
        """,
        (service_id,),
    ).fetchall()
    return JSONResponse(
        [
            {
                "item_id": r["item_id"],
                "sort_order": r["sort_order"],
                "id": r["id"],
                "title": r["title"],
                "language": r["language"],
                "default_arrangement": parse_json_list(r["default_arrangement"]),
                "tempo_bpm": r["tempo_bpm"],
                "time_signature": r["time_signature"],
                "musical_key": r["musical_key"],
            }
            for r in rows
        ]
    )


@app.post("/api/v1/services/{service_id}/playlist")
async def add_to_playlist(service_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    song_id = str(body.get("song_id") or "")
    conn = _get_conn()
    if not conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone():
        raise HTTPException(status_code=404, detail="song_not_found")
    max_row = conn.execute(
        "SELECT COALESCE(MAX(sort_order), -1) AS m FROM service_playlist_items WHERE service_id = ?",
        (service_id,),
    ).fetchone()
    next_order = int(max_row["m"]) + 1
    conn.execute(
        "INSERT OR IGNORE INTO service_playlist_items (id, service_id, song_id, sort_order) VALUES (?, ?, ?, ?)",
        (str(uuid.uuid4()), service_id, song_id, next_order),
    )
    conn.commit()
    return JSONResponse({"ok": True})


@app.delete("/api/v1/services/{service_id}/playlist/{song_id}")
async def remove_from_playlist(service_id: str, song_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    conn.execute(
        "DELETE FROM service_playlist_items WHERE service_id = ? AND song_id = ?",
        (service_id, song_id),
    )
    conn.commit()
    return JSONResponse({"ok": True})


@app.put("/api/v1/services/{service_id}/playlist/reorder")
async def reorder_playlist(service_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    ordered_ids: list[str] = body.get("song_ids") or []
    conn = _get_conn()
    for idx, sid in enumerate(ordered_ids):
        conn.execute(
            "UPDATE service_playlist_items SET sort_order = ? WHERE service_id = ? AND song_id = ?",
            (idx, service_id, sid),
        )
    conn.commit()
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Bible translations & verses
# ---------------------------------------------------------------------------


@app.get("/api/v1/bible/translations")
async def list_translations() -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, code, name, language, license_status FROM bible_translations ORDER BY name ASC"
    ).fetchall()
    return JSONResponse([dict(r) for r in rows])


@app.get("/api/v1/bible/books")
async def list_books_query(translation: str = Query(default="TA")) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT v.book_number, v.book_name, v.book_name_alt,
               MAX(v.chapter) AS chapter_count
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        WHERE UPPER(t.code) = UPPER(?)
        GROUP BY v.book_number, v.book_name, v.book_name_alt
        ORDER BY v.book_number ASC
        """,
        (translation,),
    ).fetchall()
    items = [
        {
            "book_number": r["book_number"],
            "book_name": r["book_name"],
            "book_name_alt": parse_json_list(r["book_name_alt"]),
            "chapter_count": int(r["chapter_count"] or 1),
            "chapters": int(r["chapter_count"] or 1),
        }
        for r in rows
    ]
    return JSONResponse({"items": items, "translation": translation})


@app.get("/api/v1/bible/search")
async def search_bible(
    q: str = Query(default=""),
    translation: str = Query(default="ALL"),
    limit: int = Query(default=25, ge=1, le=200),
) -> JSONResponse:
    query = q.strip()
    if not query:
        return JSONResponse({"items": []})
    conn = _get_conn()
    tr_filter = translation.strip().upper()
    filter_single = tr_filter not in ("", "ALL", "*")

    def _run_ref(use_filter: bool) -> list[Any]:
        # Guard against full verse sentences accidentally containing a book/number word
        if len(query.split()) > 5:
            return []
        parsed = parse_bible_reference(query)
        if not (parsed and parsed.chapter):
            return []
        if parsed.verse is not None:
            if use_filter:
                return conn.execute(
                    """
                    SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
                    FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
                    WHERE UPPER(t.code) = ? AND v.book_number = ? AND v.chapter = ? AND v.verse = ?
                    LIMIT ?
                    """,
                    (tr_filter, parsed.book_number, parsed.chapter, parsed.verse, limit),
                ).fetchall()
            return conn.execute(
                """
                SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
                FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
                WHERE v.book_number = ? AND v.chapter = ? AND v.verse = ?
                ORDER BY CASE WHEN UPPER(t.code) = 'TA' THEN 0 ELSE 1 END, t.code ASC
                LIMIT ?
                """,
                (parsed.book_number, parsed.chapter, parsed.verse, limit),
            ).fetchall()
        if use_filter:
            return conn.execute(
                """
                SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
                FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
                WHERE UPPER(t.code) = ? AND v.book_number = ? AND v.chapter = ?
                ORDER BY v.verse ASC LIMIT ?
                """,
                (tr_filter, parsed.book_number, parsed.chapter, limit),
            ).fetchall()
        return conn.execute(
            """
            SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
            FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
            WHERE v.book_number = ? AND v.chapter = ?
            ORDER BY CASE WHEN UPPER(t.code) = 'TA' THEN 0 ELSE 1 END, v.verse ASC LIMIT ?
            """,
            (parsed.book_number, parsed.chapter, limit),
        ).fetchall()

    # 1) Direct Bible reference parsing (prefers filter, falls back across ALL translations)
    ref_rows = _run_ref(filter_single)
    if not ref_rows and filter_single:
        ref_rows = _run_ref(False)
    if ref_rows:
        return JSONResponse({"items": [dict(r) for r in ref_rows]})

    norm_q = normalize_key(query)
    words = [w for w in norm_q.split() if len(w) >= 3]
    pool_limit = max(limit * 8, 60)
    rows: list[Any] = []
    if words and fts5_available(conn):
        phrase_expr = f'"{norm_q}"' if len(norm_q) >= 3 else None
        and_expr = " AND ".join(f'"{w}"' for w in words[:4])
        for expr in ([phrase_expr, and_expr] if phrase_expr else [and_expr]):
            if rows:
                break
            try:
                if filter_single:
                    rows = conn.execute(
                        """
                        SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
                        FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
                        JOIN bible_verses_fts f ON f.verse_id = v.id
                        WHERE bible_verses_fts MATCH ? AND UPPER(t.code) = ?
                        ORDER BY bm25(bible_verses_fts) LIMIT ?
                        """,
                        (expr, tr_filter, pool_limit),
                    ).fetchall()
                if not rows:
                    rows = conn.execute(
                        """
                        SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
                        FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
                        JOIN bible_verses_fts f ON f.verse_id = v.id
                        WHERE bible_verses_fts MATCH ?
                        ORDER BY bm25(bible_verses_fts) LIMIT ?
                        """,
                        (expr, pool_limit),
                    ).fetchall()
            except Exception as exc:
                logger.warning("FTS5 bible search failed, falling back to LIKE: %s", exc)
    if not rows:
        rows = conn.execute(
            """
            SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
            FROM bible_verses v JOIN bible_translations t ON t.id = v.translation_id
            WHERE v.normalized_key LIKE ? OR v.text LIKE ? OR v.book_name LIKE ?
            ORDER BY CASE WHEN UPPER(t.code) = 'TA' THEN 0 ELSE 1 END, v.book_number, v.chapter, v.verse
            LIMIT ?
            """,
            (f"%{norm_q}%", f"%{query}%", f"%{query}%", pool_limit),
        ).fetchall()
    # Re-rank Bible hits so exact normalized phrase matches always come first
    # (e.g. "for God so loved" -> John 3:16 ahead of 1 John 4:7)
    out_items = [dict(r) for r in rows]
    if norm_q and out_items:
        def _bible_rank(item: dict[str, Any]) -> tuple[int, int, int]:
            nk = normalize_key(f"{item.get('book_name', '')} {item.get('text', '')}")
            exact_phrase = 1 if norm_q in nk else 0
            raw_phrase = 1 if query.lower() in (item.get("text") or "").lower() else 0
            prefer_ta = 1 if str(item.get("translation_code") or "").upper() == "TA" else 0
            return (raw_phrase, exact_phrase, prefer_ta)
        out_items.sort(key=_bible_rank, reverse=True)
    return JSONResponse({"items": out_items[:limit]})


@app.get("/api/v1/search")
async def universal_search(
    q: str = Query(default=""),
    limit: int = Query(default=25, ge=1, le=100),
) -> JSONResponse:
    """Universal search across ALL song titles, lyrics, and Bible verses/references.
    Always ignores the current recognition mode (song vs bible).
    """
    query = q.strip()
    if not query:
        return JSONResponse({"songs": [], "bible": [], "items": []})
    song_res = await list_songs(q=query, lang=None, category=None, limit=limit, offset=0)
    bible_res = await search_bible(q=query, translation="ALL", limit=min(limit, 20))
    songs = json.loads(song_res.body.decode("utf-8")).get("items", [])
    bible = json.loads(bible_res.body.decode("utf-8")).get("items", [])
    combined = (
        [{"kind": "bible", **b} for b in bible[:10]]
        + [{"kind": "song", **s} for s in songs[:limit]]
    )
    return JSONResponse({"songs": songs, "bible": bible, "items": combined})


@app.get("/api/v1/bible/passage")
async def get_passage_query(
    translation: str = Query(default="TA"),
    book: int = Query(default=19),
    chapter: int = Query(default=23),
) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT v.id, v.book_number, v.chapter, v.verse, v.text, v.book_name,
               t.code AS translation_code
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        WHERE UPPER(t.code) = UPPER(?) AND v.book_number = ? AND v.chapter = ?
        ORDER BY v.verse ASC
        """,
        (translation, book, chapter),
    ).fetchall()
    items = [dict(r) for r in rows]
    return JSONResponse(
        {
            "translation": translation,
            "book_number": book,
            "book_name": rows[0]["book_name"] if rows else "",
            "chapter": chapter,
            "verses": [{"verse": r["verse"], "text": r["text"]} for r in rows],
            "items": items,
        }
    )


@app.get("/api/v1/bible/{translation_code}/books")
async def list_books(translation_code: str) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT DISTINCT v.book_number, v.book_name, v.book_name_alt
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        WHERE t.code = ?
        ORDER BY v.book_number ASC
        """,
        (translation_code,),
    ).fetchall()
    return JSONResponse(
        [
            {
                "book_number": r["book_number"],
                "book_name": r["book_name"],
                "book_name_alt": parse_json_list(r["book_name_alt"]),
            }
            for r in rows
        ]
    )


@app.get("/api/v1/bible/{translation_code}/{book_number}/{chapter}")
async def get_chapter(translation_code: str, book_number: int, chapter: int) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        WHERE t.code = ? AND v.book_number = ? AND v.chapter = ?
        ORDER BY v.verse ASC
        """,
        (translation_code, book_number, chapter),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="chapter_not_found")
    return JSONResponse([dict(r) for r in rows])


@app.post("/api/v1/bible/import")
async def import_bible(request: Request) -> JSONResponse:
    """
    Import Bible verses from a JSON array payload.
    Payload: { translation: {...}, books: [{book_number, book_name, chapters: {1: ["...", ...]}}] }
    """
    _require_loopback(request)
    body = await request.json()
    conn = _get_conn()
    tr_data = body.get("translation") or {}
    tr_id = str(tr_data.get("id") or f"tr-{uuid.uuid4().hex[:8]}")
    tr_code = str(tr_data.get("code") or "").upper()
    tr_name = str(tr_data.get("name") or tr_code)
    tr_lang = str(tr_data.get("language") or "ta")
    tr_license = str(tr_data.get("license_status") or "unverified")

    if not tr_code:
        raise HTTPException(status_code=400, detail="translation_code_required")

    conn.execute(
        "INSERT OR IGNORE INTO bible_translations (id, code, name, language, license_status) VALUES (?, ?, ?, ?, ?)",
        (tr_id, tr_code, tr_name, tr_lang, tr_license),
    )

    books = body.get("books") or []
    verse_count = 0
    for book in books:
        book_num = int(book.get("book_number") or 0)
        book_name = str(book.get("book_name") or "")
        book_name_alt = json.dumps(book.get("book_name_alt") or [], ensure_ascii=False)
        chapters = book.get("chapters") or {}
        for ch_str, verses in chapters.items():
            ch = int(ch_str)
            for vs_idx, text in enumerate(verses, start=1):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO bible_verses (
                        id, translation_id, book_number, book_name, book_name_alt,
                        chapter, verse, text, normalized_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        tr_id,
                        book_num,
                        book_name,
                        book_name_alt,
                        ch,
                        vs_idx,
                        str(text),
                        normalize_key(str(text)),
                    ),
                )
                verse_count += 1

    conn.commit()
    rebuild_bible_fts_index(conn)
    return JSONResponse({"ok": True, "translation_id": tr_id, "verses_imported": verse_count})


# ---------------------------------------------------------------------------
# Bible bulk import from bundled JSON files
# ---------------------------------------------------------------------------


@app.post("/api/v1/bible/import/bundled")
async def import_bundled_bible(request: Request) -> JSONResponse:
    """
    Import from the bundled Bible-kjv / Bible-tamil JSON files.
    Body: { "dataset": "kjv" | "tamil" }
    """
    _require_loopback(request)
    body = await request.json()
    dataset = str(body.get("dataset") or "kjv").lower()

    from .config import BASE_DIR, DATA_DIR

    if dataset == "kjv":
        import_dir = DATA_DIR / "imports" / "Bible-kjv"
        if not import_dir.exists():
            import_dir = BASE_DIR / "data" / "imports" / "Bible-kjv"
        tr_id, tr_code, tr_name, tr_lang, tr_license = (
            "tr-kjv", "KJV", "King James Version (Public Domain)", "en", "public_domain"
        )
    elif dataset == "tamil":
        import_dir = DATA_DIR / "imports" / "Bible-tamil"
        if not import_dir.exists():
            import_dir = BASE_DIR / "data" / "imports" / "Bible-tamil"
        tr_id, tr_code, tr_name, tr_lang, tr_license = (
            "tr-ta", "TA", "Tamil Bible (Public Domain)", "ta", "public_domain"
        )
    else:
        raise HTTPException(status_code=400, detail="unknown_dataset")

    if not import_dir.exists():
        raise HTTPException(status_code=404, detail="import_directory_not_found")

    books_meta_path = import_dir / "Books.json"
    if not books_meta_path.exists():
        raise HTTPException(status_code=404, detail="Books.json_not_found")

    with books_meta_path.open(encoding="utf-8") as f:
        books_meta = json.load(f)

    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO bible_translations (id, code, name, language, license_status) VALUES (?, ?, ?, ?, ?)",
        (tr_id, tr_code, tr_name, tr_lang, tr_license),
    )

    verse_count = 0
    for book_entry in books_meta:
        book_num = int(book_entry.get("book_number") or book_entry.get("num") or 0)
        book_name = str(book_entry.get("book_name") or book_entry.get("name") or "")
        book_file = str(book_entry.get("file") or book_name)
        json_path = import_dir / f"{book_file}.json"
        if not json_path.exists():
            continue
        with json_path.open(encoding="utf-8") as f:
            book_data = json.load(f)
        for ch_str, verses in book_data.items():
            if not ch_str.isdigit():
                continue
            ch = int(ch_str)
            if isinstance(verses, list):
                verse_items = enumerate(verses, start=1)
            elif isinstance(verses, dict):
                verse_items = ((int(k), v) for k, v in verses.items())
            else:
                continue
            for vs, text in verse_items:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO bible_verses (
                        id, translation_id, book_number, book_name, book_name_alt,
                        chapter, verse, text, normalized_key
                    ) VALUES (?, ?, ?, ?, '[]', ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), tr_id, book_num, book_name,
                        ch, int(vs), str(text), normalize_key(str(text)),
                    ),
                )
                verse_count += 1

    conn.commit()
    rebuild_bible_fts_index(conn)
    return JSONResponse({"ok": True, "translation_id": tr_id, "verses_imported": verse_count})


# ---------------------------------------------------------------------------
# ASR transcript endpoint (manual / REST)
# ---------------------------------------------------------------------------


@app.post("/api/v1/asr/transcript")
@app.post("/api/v1/recognition/simulate")
async def post_transcript(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    text = str(body.get("text") or "").strip()
    force = bool(body.get("force") or False)
    alternatives = body.get("alternatives") or []
    if not text:
        raise HTTPException(status_code=400, detail="empty_text")
    session = _get_session()
    aligner = _get_aligner()
    result = aligner.process_transcript(session, text, force=force, alternatives=alternatives)
    await session.broadcast_snapshot()
    return JSONResponse(result)


@app.post("/api/v1/recognition/parse-reference")
async def api_parse_reference(request: Request) -> JSONResponse:
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        return JSONResponse({"matched": False, "result": None})
    parsed = parse_bible_reference(text)
    if not parsed:
        return JSONResponse({"matched": False, "result": None})
    return JSONResponse(
        {
            "matched": True,
            "result": {
                "book_number": parsed.book_number,
                "chapter": parsed.chapter,
                "verse": parsed.verse,
                "confidence": parsed.confidence,
                "matched_alias": parsed.matched_alias,
            },
        }
    )


# ---------------------------------------------------------------------------
# Audio engine
# ---------------------------------------------------------------------------


@app.get("/api/v1/audio/devices")
async def get_audio_devices() -> JSONResponse:
    return JSONResponse(list_input_devices())


@app.get("/api/v1/audio/routing")
async def get_audio_routing() -> JSONResponse:
    session = _get_session()
    st = _get_audio_engine().status()
    return JSONResponse(
        {
            **st,
            "active_source": session.audio_source,
            "sources": ["lead", "backup", "pastor"],
            "configured": bool(st.get("configured")),
        }
    )


@app.put("/api/v1/audio/routing")
async def update_audio_routing(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    body = await request.json()
    session = _get_session()
    engine = _get_audio_engine()
    if body.get("active_source") in ("lead", "backup", "pastor"):
        session.audio_source = str(body["active_source"])
        session._bump()
        await session.broadcast_snapshot()
    if body.get("api_key"):
        api_key = str(body["api_key"]).strip()
        set_setting(_get_conn(), "sarvam_api_key", api_key)
        engine.configure(api_key=api_key)
    if "device_index" in body:
        engine.configure(device_index=body.get("device_index"))
    if body.get("language_code"):
        engine.configure(language_code=str(body["language_code"]))
    if "budget_inr" in body and body["budget_inr"] is not None:
        try:
            budget_val = max(0.0, float(body["budget_inr"]))
            engine.configure(budget_inr=budget_val)
            set_setting(_get_conn(), "sarvam_budget_inr", str(budget_val))
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="invalid_budget_inr")
    st = engine.status()
    return JSONResponse(
        {
            **st,
            "ok": True,
            "active_source": session.audio_source,
            "configured": bool(st.get("configured")),
        }
    )


@app.post("/api/v1/audio/reset-usage")
async def reset_audio_usage(request: Request) -> JSONResponse:
    _require_loopback(request)
    engine = _get_audio_engine()
    engine.reset_usage()
    return JSONResponse(engine.status())


@app.get("/api/v1/audio/status")
async def get_audio_status() -> JSONResponse:
    return JSONResponse(_get_audio_engine().status())


@app.post("/api/v1/audio/start")
async def start_audio(request: Request) -> JSONResponse:
    _require_loopback_or_pairing_code(request)
    session = _get_session()
    ok, err = _get_audio_engine().start()
    if not ok:
        session.listening = False
        session._bump()
        await session.broadcast_snapshot()
        raise HTTPException(status_code=503, detail=err or "audio_start_failed")
    session.listening = True
    session._bump()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True, "listening": True})


@app.post("/api/v1/audio/stop")
async def stop_audio(request: Request) -> JSONResponse:
    _require_loopback_or_pairing_code(request)
    session = _get_session()
    _get_audio_engine().stop()
    session.listening = False
    session._bump()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True, "listening": False})


@app.post("/api/v1/audio/configure")
async def configure_audio(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    engine = _get_audio_engine()
    engine.configure(
        device_index=body.get("device_index"),
        language_code=body.get("language_code"),
        api_key=body.get("api_key"),
        budget_inr=body.get("budget_inr"),
    )
    if body.get("api_key"):
        from .db import set_setting
        set_setting(_get_conn(), "sarvam_api_key", str(body["api_key"]).strip())
    return JSONResponse({"ok": True})


@app.post("/api/v1/audio/mic_check")
@app.post("/api/v1/audio/mic-check")
async def mic_check(request: Request) -> JSONResponse:
    _require_loopback(request)
    raw = await request.body()
    body = json.loads(raw) if raw else {}
    duration = float(body.get("duration_seconds") or 2.5)
    return JSONResponse(_get_audio_engine().run_mic_check(duration_seconds=duration))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@app.get("/api/v1/settings")
async def get_settings(request: Request) -> JSONResponse:
    from .db import get_setting
    conn = _get_conn()
    keys = [
        "display_lang", "display_font", "display_font_scale",
        "display_bg", "display_bg_mode", "display_bg_speed", "display_aspect_ratio",
        "display_logo", "display_auto_contrast", "display_text_color_override",
        "display_bible_bilingual",
        "display_dimmer", "display_safe_margin", "session_code",
        "sarvam_budget_inr", "bg_extra_folders", "local_analytics_enabled",
    ]
    result = {}
    for k in keys:
        result[k] = get_setting(conn, k)
    result.pop("sarvam_api_key", None)  # never expose key on GET
    if not _is_loopback(request):
        result.pop("session_code", None)
    return JSONResponse(result)


@app.post("/api/v1/settings")
async def save_settings(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    body = await request.json()
    conn = _get_conn()
    session = _get_session()

    allowed_text = {
        "sarvam_api_key", "sarvam_budget_inr", "display_lang", "display_font",
        "display_font_scale", "display_bg", "display_bg_mode", "display_bg_speed",
        "display_aspect_ratio", "display_logo", "display_auto_contrast",
        "display_bible_bilingual",
        "display_text_color_override", "display_dimmer", "display_safe_margin",
        "bg_extra_folders", "local_analytics_enabled",
    }
    if "display_text_color_override" in body and body["display_text_color_override"]:
        col = str(body["display_text_color_override"]).strip()
        if not re.match(r"^#[0-9a-fA-F]{3,8}$", col):
            raise HTTPException(status_code=400, detail="invalid_color_hex")
    if "display_bg_mode" in body and body["display_bg_mode"] not in ("normal", "random", "blank"):
        raise HTTPException(status_code=400, detail="invalid_display_bg_mode")
    if "display_lang" in body and body["display_lang"] not in ("ta", "tanglish", "bilingual"):
        raise HTTPException(status_code=400, detail="invalid_display_lang")
    validated_bg_speed: float | None = None
    if "display_bg_speed" in body:
        try:
            validated_bg_speed = round(max(0.25, min(2.0, float(body["display_bg_speed"]))), 2)
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="invalid_bg_speed")
    validated_aspect_ratio: str | None = None
    if "display_aspect_ratio" in body:
        ar_val = str(body["display_aspect_ratio"] or "").strip()
        if ar_val not in ("16:9", "4:3", "16:10", "21:9", "9:16"):
            raise HTTPException(status_code=400, detail="invalid_aspect_ratio")
        validated_aspect_ratio = ar_val

    for k, v in body.items():
        if k in allowed_text:
            set_setting(conn, k, str(v))

    if "sarvam_api_key" in body:
        _get_audio_engine().configure(api_key=str(body["sarvam_api_key"]))

    if "bg_extra_folders" in body:
        try:
            folders = json.loads(str(body["bg_extra_folders"]))
            set_extra_bg_folders(folders)
        except Exception as exc:
            logger.warning("Failed to parse bg_extra_folders: %s", exc)

    if "sarvam_budget_inr" in body:
        try:
            _get_audio_engine().configure(budget_inr=float(body["sarvam_budget_inr"]))
        except (ValueError, TypeError) as exc:
            logger.warning("Invalid sarvam_budget_inr: %s", exc)

    # Reflect display settings live on the active session & connected displays
    display_changed = False
    if "display_lang" in body:
        session.display_lang = str(body["display_lang"])
        display_changed = True
    if "display_font" in body:
        session.display_font = str(body["display_font"])
        display_changed = True
    if "display_font_scale" in body:
        try:
            session.display_font_scale = max(0.65, min(1.5, float(body["display_font_scale"])))
            display_changed = True
        except (ValueError, TypeError) as exc:
            logger.warning("Invalid display_font_scale: %s", exc)
    if "display_bg" in body:
        session.display_bg = str(body["display_bg"])
        display_changed = True
    if "display_bg_mode" in body:
        session.display_bg_mode = str(body["display_bg_mode"])
        display_changed = True
    if validated_bg_speed is not None:
        session.display_bg_speed = validated_bg_speed
        display_changed = True
    if validated_aspect_ratio is not None:
        session.display_aspect_ratio = validated_aspect_ratio
        display_changed = True
    if "display_auto_contrast" in body:
        session.display_auto_contrast = str(body["display_auto_contrast"]).lower() not in ("0", "false", "no")
        display_changed = True
    if "display_bible_bilingual" in body:
        session.display_bible_bilingual = str(body["display_bible_bilingual"]).lower() not in ("0", "false", "no")
        session._refresh_active_bible_companion()
        display_changed = True
    if "display_text_color_override" in body:
        session.display_text_color_override = str(body["display_text_color_override"] or "").strip()
        display_changed = True
    if "display_dimmer" in body:
        try:
            session.display_dimmer = max(0, min(80, int(body["display_dimmer"])))
            display_changed = True
        except (ValueError, TypeError) as exc:
            logger.warning("Invalid display_dimmer: %s", exc)
    if "display_safe_margin" in body:
        try:
            session.display_safe_margin = max(0, min(12, int(body["display_safe_margin"])))
            display_changed = True
        except (ValueError, TypeError) as exc:
            logger.warning("Invalid display_safe_margin: %s", exc)
    if display_changed:
        session._bump()
        await session.broadcast_snapshot()

    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Voice aliases
# ---------------------------------------------------------------------------


@app.get("/api/v1/voice_aliases")
async def list_voice_aliases() -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, phrase_raw, book_number, chapter, verse FROM custom_voice_aliases ORDER BY phrase_raw ASC"
    ).fetchall()
    return JSONResponse([dict(r) for r in rows])


@app.get("/api/v1/aliases")
async def list_aliases_envelope() -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, phrase_raw, book_number, chapter, verse FROM custom_voice_aliases ORDER BY phrase_raw ASC"
    ).fetchall()
    return JSONResponse({"items": [dict(r) for r in rows]})


@app.post("/api/v1/voice_aliases")
@app.post("/api/v1/aliases")
async def create_voice_alias(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    phrase_raw = str(body.get("phrase_raw") or "").strip()
    book_number = int(body.get("book_number") or 0)
    chapter = body.get("chapter")
    verse = body.get("verse")
    if not phrase_raw or not (1 <= book_number <= 66):
        raise HTTPException(status_code=400, detail="invalid_alias")
    phrase_norm = normalize_key(re.sub(r"[:.,;\-/]", " ", phrase_raw))
    conn = _get_conn()
    alias_id = str(uuid.uuid4())
    conn.execute(
        "INSERT OR REPLACE INTO custom_voice_aliases (id, phrase_raw, phrase_norm, book_number, chapter, verse) VALUES (?, ?, ?, ?, ?, ?)",
        (alias_id, phrase_raw, phrase_norm, book_number, chapter, verse),
    )
    conn.commit()
    rows = conn.execute("SELECT phrase_raw, phrase_norm, book_number, chapter, verse FROM custom_voice_aliases").fetchall()
    set_custom_aliases([dict(r) for r in rows])
    return JSONResponse({"ok": True, "id": alias_id})


@app.delete("/api/v1/voice_aliases/{alias_id}")
@app.delete("/api/v1/aliases/{alias_id}")
async def delete_voice_alias(alias_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    conn.execute("DELETE FROM custom_voice_aliases WHERE id = ?", (alias_id,))
    conn.commit()
    rows = conn.execute("SELECT phrase_raw, phrase_norm, book_number, chapter, verse FROM custom_voice_aliases").fetchall()
    set_custom_aliases([dict(r) for r in rows])
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------


@app.get("/api/v1/backgrounds/thumb")
async def get_background_thumb(url: str = Query(default="")) -> Response:
    """Return a cached 320x180 JPEG thumbnail for a local background video."""
    import hashlib
    import shutil
    import subprocess
    from urllib.parse import unquote
    from .config import DATA_DIR

    raw_url = (url or "").split("?")[0].strip()
    if not raw_url.startswith("/api/v1/backgrounds/"):
        raise HTTPException(status_code=400, detail="invalid_background_url")

    parts = [p for p in raw_url.removeprefix("/api/v1/backgrounds/").split("/") if p]
    target: Path | None = None
    if len(parts) == 2 and parts[0] in ("videos", "photos"):
        target = resolve_background_file(parts[0], unquote(parts[1]))
    elif len(parts) == 3 and parts[0] == "extra":
        target = resolve_extra_background_file(parts[1], unquote(parts[2]))

    if target is None or not target.exists():
        raise HTTPException(status_code=404, detail="background_not_found")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HTTPException(status_code=404, detail="ffmpeg_not_available")

    thumbs_dir = DATA_DIR / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{target}:{target.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:24]
    thumb_path = thumbs_dir / f"{key}.jpg"

    if not thumb_path.exists():
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
            await asyncio.to_thread(
                subprocess.run,
                [
                    ffmpeg, "-y", "-ss", "1.0", "-i", str(target),
                    "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "4",
                    str(thumb_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                creationflags=creationflags,
            )
        except Exception as exc:
            logger.debug("Video thumb generation failed for %s: %s", target, exc)
            raise HTTPException(status_code=404, detail="thumb_failed")

    if not thumb_path.exists():
        raise HTTPException(status_code=404, detail="thumb_failed")
    return FileResponse(str(thumb_path), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/v1/backgrounds")
async def get_backgrounds() -> JSONResponse:
    items = list_backgrounds()
    videos = sum(1 for it in items if it.get("kind") == "video")
    photos = sum(1 for it in items if it.get("kind") == "photo")
    return JSONResponse({"items": items, "videos": videos, "photos": photos})


@app.get("/api/v1/backgrounds/folders")
@app.get("/api/v1/backgrounds/folders/")
async def get_background_folders() -> JSONResponse:
    return JSONResponse({"items": get_extra_bg_folders()})


@app.post("/api/v1/backgrounds/folders")
async def add_background_folder(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    body = await request.json()
    raw_path = str(body.get("path") or "").strip()
    kind = str(body.get("kind") or "auto").strip().lower()
    if kind not in ("auto", "video", "photo"):
        kind = "auto"
    if not raw_path:
        raise HTTPException(status_code=400, detail="folder_path_required")
    folder = Path(raw_path)
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail="folder_not_found")
    resolved = str(folder.resolve())
    existing = get_extra_bg_folders()
    if not any(f["path"] == resolved for f in existing):
        existing.append({"id": f"f-{uuid.uuid4().hex[:8]}", "path": resolved, "kind": kind})
        set_extra_bg_folders(existing)
        set_setting(_get_conn(), "bg_extra_folders", json.dumps(get_extra_bg_folders()))
    return JSONResponse({"ok": True, "items": get_extra_bg_folders()})


@app.delete("/api/v1/backgrounds/folders/{folder_id}")
async def remove_background_folder(folder_id: str, request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    existing = [f for f in get_extra_bg_folders() if f["id"] != folder_id]
    set_extra_bg_folders(existing)
    set_setting(_get_conn(), "bg_extra_folders", json.dumps(get_extra_bg_folders()))
    return JSONResponse({"ok": True, "items": get_extra_bg_folders()})


@app.post("/api/v1/backgrounds/pick-folder")
async def pick_background_folder(request: Request) -> JSONResponse:
    _require_loopback(request)
    def _open_dialog() -> str:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        try:
            return filedialog.askdirectory(title="Select backgrounds folder") or ""
        finally:
            root.destroy()

    try:
        chosen = await asyncio.to_thread(_open_dialog)
        return JSONResponse({"ok": True, "path": chosen})
    except Exception:
        return JSONResponse(
            {"ok": False, "supported": False, "detail": "Folder picker unavailable; paste a folder path instead."},
            status_code=501,
        )


@app.get("/api/v1/backgrounds/recommended-sizes")
async def get_background_recommended_sizes() -> JSONResponse:
    return JSONResponse({"recommended": get_recommended_sizes()})


# ---------------------------------------------------------------------------
# Safe Church Logo & Background Photo Upload (avoids corrupted truncated base64)
# ---------------------------------------------------------------------------

MAX_LOGO_BYTES = 10 * 1024 * 1024


def _logo_file_path() -> Path:
    from .config import DATA_DIR

    return DATA_DIR / "church_logo.png"


@app.post("/api/v1/display/logo")
async def upload_display_logo(request: Request, file: UploadFile = File(...)) -> JSONResponse:
    _require_loopback(request)
    import io
    import time
    from PIL import Image, ImageOps

    raw = await file.read(MAX_LOGO_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="empty_logo_file")
    if len(raw) > MAX_LOGO_BYTES:
        raise HTTPException(status_code=413, detail="logo_file_too_large")

    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGBA", "RGB"):
                img = img.convert("RGBA")
            img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            dest = _logo_file_path()
            dest.parent.mkdir(parents=True, exist_ok=True)
            img.save(dest, format="PNG", optimize=True)
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_logo_image")

    version = int(time.time() * 1000)
    logo_url = f"/api/v1/display/logo?v={version}"
    session = _get_session()
    session.display_logo = logo_url
    from .db import set_setting

    set_setting(_get_conn(), "display_logo", logo_url)
    session._bump()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True, "url": logo_url})


@app.get("/api/v1/display/logo")
async def serve_display_logo() -> FileResponse:
    dest = _logo_file_path()
    if not dest.exists():
        raise HTTPException(status_code=404, detail="logo_not_found")
    return FileResponse(
        str(dest),
        media_type="image/png",
        headers={"Cache-Control": "no-cache"},
    )


@app.delete("/api/v1/display/logo")
async def delete_display_logo(request: Request) -> JSONResponse:
    _require_loopback(request)
    dest = _logo_file_path()
    dest.unlink(missing_ok=True)
    session = _get_session()
    session.display_logo = ""
    from .db import set_setting

    set_setting(_get_conn(), "display_logo", "")
    session._bump()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True})


@app.post("/api/v1/backgrounds/upload-photo")
async def upload_background_photo(request: Request, file: UploadFile = File(...)) -> JSONResponse:
    _require_loopback(request)
    import io
    from PIL import Image, ImageOps
    from .backgrounds import PHOTOS_DIR

    raw = await file.read(25 * 1024 * 1024 + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="empty_image_file")
    if len(raw) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="image_file_too_large")

    stem = re.sub(r"[^a-zA-Z0-9_\-]+", "-", Path(file.filename or "photo").stem).strip("-") or "photo"
    filename = f"{stem}-{uuid.uuid4().hex[:6]}.webp"
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1920, 1080), Image.Resampling.LANCZOS)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
            img.save(PHOTOS_DIR / filename, format="WEBP", quality=84, method=4)
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_image_file")

    url = f"/api/v1/backgrounds/photos/{filename}"
    session = _get_session()
    session.display_bg = url
    session.display_bg_mode = "normal"
    from .db import set_setting

    set_setting(_get_conn(), "display_bg", url)
    set_setting(_get_conn(), "display_bg_mode", "normal")
    session._bump()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True, "url": url, "filename": filename, "kind": "photo"})


@app.get("/api/v1/backgrounds/random")
@app.post("/api/v1/backgrounds/random")
async def get_random_background(exclude: str | None = Query(default=None)) -> JSONResponse:
    item = pick_random_background(exclude_url=exclude or "")
    if not item:
        raise HTTPException(status_code=404, detail="no_backgrounds")
    return JSONResponse(item)


def _serve_background_response(
    path: Path,
    max_width: int | None = None,
    max_height: int | None = None,
    fmt: str | None = None,
    quality: int = 82,
) -> Response:
    cache_headers = {"Cache-Control": "public, max-age=86400"}
    if path.suffix.lower() in {".png", ".webp", ".jpeg", ".jpg", ".avif"} and (
        max_width or max_height or fmt
    ):
        try:
            data, media_type = optimize_background_image(
                path,
                max_width=int(max_width or 1920),
                max_height=int(max_height or 1080),
                fmt=fmt,
                quality=int(quality),
            )
            return Response(content=data, media_type=media_type, headers=cache_headers)
        except Exception:
            pass
    return FileResponse(str(path), headers=cache_headers)


@app.get("/api/v1/backgrounds/{kind}/{filename:path}")
async def serve_background(
    kind: str,
    filename: str,
    max_width: int | None = Query(default=None, ge=64, le=3840),
    max_height: int | None = Query(default=None, ge=64, le=2160),
    format: str | None = Query(default=None),
    quality: int = Query(default=82, ge=30, le=95),
) -> Response:
    path = resolve_background_file(kind, filename)
    if path is None:
        raise HTTPException(status_code=404, detail="background_not_found")
    return await asyncio.to_thread(
        _serve_background_response,
        path,
        max_width,
        max_height,
        format,
        quality,
    )


@app.get("/api/v1/backgrounds/extra/{folder_id}/{filename:path}")
async def serve_extra_background(
    folder_id: str,
    filename: str,
    max_width: int | None = Query(default=None, ge=64, le=3840),
    max_height: int | None = Query(default=None, ge=64, le=2160),
    format: str | None = Query(default=None),
    quality: int = Query(default=82, ge=30, le=95),
) -> Response:
    path = resolve_extra_background_file(folder_id, filename)
    if path is None:
        raise HTTPException(status_code=404, detail="background_not_found")
    return await asyncio.to_thread(
        _serve_background_response,
        path,
        max_width,
        max_height,
        format,
        quality,
    )


# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------


@app.get("/api/v1/fonts")
async def get_fonts() -> JSONResponse:
    return JSONResponse(list_tamil_fonts())


@app.get("/api/v1/fonts/{filename:path}")
async def serve_font(filename: str) -> FileResponse:
    path = resolve_font_file(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="font_not_found")
    media_type = "font/otf" if path.suffix.lower() == ".otf" else "font/ttf"
    return FileResponse(
        str(path),
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


# ---------------------------------------------------------------------------
# FTS index management & data portability
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/reindex")
async def reindex(request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    songs_result = rebuild_song_fts_index(conn)
    bible_result = rebuild_bible_fts_index(conn)
    return JSONResponse({"ok": True, **songs_result, **bible_result})


@app.get("/api/v1/admin/export-db")
async def export_database(request: Request) -> FileResponse:
    _require_loopback(request)
    import tempfile
    from starlette.background import BackgroundTask

    conn = _get_conn()
    tmp = tempfile.NamedTemporaryFile(prefix="sangeetham-backup-", suffix=".db", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    def _run_backup() -> None:
        backup_conn = sqlite3.connect(str(tmp_path))
        try:
            conn.backup(backup_conn)
        finally:
            backup_conn.close()

    await asyncio.to_thread(_run_backup)

    def _cleanup() -> None:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass

    return FileResponse(
        str(tmp_path),
        media_type="application/x-sqlite3",
        filename="sangeetham-backup.db",
        background=BackgroundTask(_cleanup),
    )


_EXPORTABLE_SETTINGS = (
    "display_lang",
    "display_font",
    "display_font_scale",
    "display_bg",
    "display_bg_mode",
    "display_logo",
    "display_auto_contrast",
    "display_text_color_override",
    "display_dimmer",
    "display_safe_margin",
    "sarvam_budget_inr",
    "bg_extra_folders",
    "local_analytics_enabled",
)


@app.get("/api/v1/admin/export-settings")
async def export_settings(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import get_setting

    conn = _get_conn()
    settings = {
        k: get_setting(conn, k)
        for k in _EXPORTABLE_SETTINGS
        if get_setting(conn, k) is not None
    }
    aliases = [
        dict(r)
        for r in conn.execute(
            "SELECT phrase_raw, book_number, chapter, verse FROM custom_voice_aliases ORDER BY phrase_raw ASC"
        ).fetchall()
    ]
    return JSONResponse(
        {
            "version": APP_VERSION,
            "settings": settings,
            "voice_aliases": aliases,
            "extra_bg_folders": get_extra_bg_folders(),
        }
    )


@app.post("/api/v1/admin/import-settings")
async def import_settings(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    body = await request.json()
    conn = _get_conn()
    imported_settings = 0
    settings = body.get("settings") or {}
    if isinstance(settings, dict):
        for k, v in settings.items():
            if k in _EXPORTABLE_SETTINGS and v is not None:
                set_setting(conn, k, str(v))
                imported_settings += 1
        if "bg_extra_folders" in settings:
            try:
                set_extra_bg_folders(json.loads(str(settings["bg_extra_folders"])))
            except Exception:
                pass

    imported_aliases = 0
    aliases = body.get("voice_aliases") or []
    if isinstance(aliases, list):
        for a in aliases:
            if not isinstance(a, dict):
                continue
            phrase_raw = str(a.get("phrase_raw") or "").strip()
            book_number = int(a.get("book_number") or 0)
            if not phrase_raw or not (1 <= book_number <= 66):
                continue
            phrase_norm = normalize_key(re.sub(r"[:.,;\-/]", " ", phrase_raw))
            conn.execute(
                "INSERT OR REPLACE INTO custom_voice_aliases (id, phrase_raw, phrase_norm, book_number, chapter, verse) VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), phrase_raw, phrase_norm, book_number, a.get("chapter"), a.get("verse")),
            )
            imported_aliases += 1
        conn.commit()
        rows = conn.execute(
            "SELECT phrase_raw, phrase_norm, book_number, chapter, verse FROM custom_voice_aliases"
        ).fetchall()
        set_custom_aliases([dict(r) for r in rows])

    if isinstance(body.get("extra_bg_folders"), list):
        set_extra_bg_folders(body["extra_bg_folders"])
        set_setting(conn, "bg_extra_folders", json.dumps(get_extra_bg_folders()))

    return JSONResponse(
        {
            "ok": True,
            "imported_settings": imported_settings,
            "imported_aliases": imported_aliases,
        }
    )


@app.post("/api/v1/admin/delete-all-data")
async def delete_all_data(request: Request) -> JSONResponse:
    _require_loopback(request)
    body = await request.json()
    if str(body.get("confirm") or "") != "DELETE_ALL_DATA":
        raise HTTPException(
            status_code=400,
            detail="confirmation_required: pass confirm='DELETE_ALL_DATA'",
        )
    conn = _get_conn()
    conn.execute("DELETE FROM standby_history")
    conn.execute("DELETE FROM service_playlist_items")
    conn.execute("DELETE FROM services")
    conn.execute("DELETE FROM song_lines")
    conn.execute("DELETE FROM song_sections")
    conn.execute("DELETE FROM songs")
    conn.execute("DELETE FROM custom_voice_aliases")
    conn.execute("DELETE FROM analytics_events")
    conn.execute("DELETE FROM app_settings")
    conn.commit()
    set_custom_aliases([])
    set_extra_bg_folders([])
    rebuild_song_fts_index(conn)
    session = _get_session()
    session.active_song_id = None
    session.active_bible = None
    session.probable_songs = []
    session.invalidate_song_cache()
    await session.broadcast_snapshot()
    return JSONResponse({"ok": True, "deleted": True})


# ---------------------------------------------------------------------------
# Local opt-in usage events (100% offline, disabled by default)
# ---------------------------------------------------------------------------


def _is_local_analytics_enabled(conn: sqlite3.Connection) -> bool:
    from .db import get_setting

    val = (get_setting(conn, "local_analytics_enabled", "false") or "false").strip().lower()
    return val in ("true", "1", "yes", "on")


@app.post("/api/v1/events")
async def log_local_event(request: Request) -> JSONResponse:
    _require_loopback(request)
    conn = _get_conn()
    if not _is_local_analytics_enabled(conn):
        return JSONResponse({"ok": True, "recorded": False, "reason": "analytics_disabled"})
    body = await request.json()
    event_name = str(body.get("event") or body.get("event_name") or "").strip()[:80]
    if not event_name:
        raise HTTPException(status_code=400, detail="event_name_required")
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    conn.execute(
        "INSERT INTO analytics_events (event_name, payload) VALUES (?, ?)",
        (event_name, json.dumps(payload, ensure_ascii=False)),
    )
    conn.commit()
    return JSONResponse({"ok": True, "recorded": True})


@app.get("/api/v1/events")
async def list_local_events(limit: int = Query(default=50, ge=1, le=500)) -> JSONResponse:
    conn = _get_conn()
    enabled = _is_local_analytics_enabled(conn)
    rows = conn.execute(
        "SELECT id, event_name, payload, created_at FROM analytics_events ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    events = []
    for r in rows:
        try:
            payload = json.loads(r["payload"])
        except Exception:
            payload = {}
        events.append(
            {
                "id": r["id"],
                "event_name": r["event_name"],
                "payload": payload,
                "created_at": r["created_at"],
            }
        )
    return JSONResponse({"enabled": enabled, "events": events})


# ---------------------------------------------------------------------------
# Offline ASR model detection & download
# ---------------------------------------------------------------------------

_OFFLINE_DL_STATE: dict[str, Any] = {
    "running": False,
    "model_id": None,
    "status": "idle",  # idle | downloading | done | error
    "error": None,
}

_OFFLINE_MODEL_CATALOG = [
    {
        "id": "tiny",
        "repo_id": "Systran/faster-whisper-tiny",
        "name": "Small / Fast (tiny)",
        "size": "~75 MB",
        "tier": "Low-end",
        "spec": "Older laptops (4 GB RAM, CPU only)",
    },
    {
        "id": "base",
        "repo_id": "Systran/faster-whisper-base",
        "name": "Balanced Light (base)",
        "size": "~145 MB",
        "tier": "Low-end",
        "spec": "4–8 GB RAM, CPU only",
    },
    {
        "id": "small",
        "repo_id": "Systran/faster-whisper-small",
        "name": "Mid-range (small)",
        "size": "~465 MB",
        "tier": "Mid-range",
        "spec": "8–16 GB RAM, modern CPU or 4 GB GPU",
    },
    {
        "id": "large-v3-turbo",
        "repo_id": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "name": "High-end (large-v3-turbo)",
        "size": "~1.6 GB",
        "tier": "High-end",
        "spec": "16+ GB RAM & RTX 3060+ (6+ GB VRAM)",
    },
]


def _detect_pc_specs() -> dict[str, Any]:
    cpu_cores = os.cpu_count() or 4
    ram_gb = 8.0
    if os.name == "nt":
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                ram_gb = round(stat.ullTotalPhys / (1024**3), 1)
        except Exception as exc:
            logger.debug("RAM detection failed: %s", exc)
    else:
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            ram_gb = round((pages * page_size) / (1024**3), 1)
        except Exception:
            pass

    has_cuda = False
    try:
        import ctranslate2  # type: ignore

        has_cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        has_cuda = False

    if has_cuda and ram_gb >= 12:
        recommended = "large-v3-turbo"
    elif ram_gb <= 6 or cpu_cores <= 2:
        recommended = "base"
    else:
        recommended = "small"

    return {
        "ram_gb": ram_gb,
        "cpu_cores": cpu_cores,
        "has_cuda": has_cuda,
        "recommended_model": recommended,
    }


@app.get("/api/v1/offline/models")
async def list_offline_models() -> JSONResponse:
    specs = _detect_pc_specs()
    rec = specs["recommended_model"]
    models = [{**m, "recommended": m["id"] == rec} for m in _OFFLINE_MODEL_CATALOG]
    return JSONResponse({"ok": True, "specs": specs, "models": models, "download": _OFFLINE_DL_STATE})


@app.get("/api/v1/offline/download/status")
async def offline_download_status() -> JSONResponse:
    return JSONResponse({"ok": True, **_OFFLINE_DL_STATE})


@app.post("/api/v1/offline/download")
async def download_offline_model(request: Request) -> JSONResponse:
    _require_loopback(request)
    import threading

    body = await request.json()
    model_id = str(body.get("model_id") or "").strip()
    meta = next((m for m in _OFFLINE_MODEL_CATALOG if m["id"] == model_id), None)
    if not meta:
        raise HTTPException(status_code=400, detail="invalid_model_id")
    if _OFFLINE_DL_STATE["running"]:
        return JSONResponse({"ok": True, "already_running": True, **_OFFLINE_DL_STATE})

    _OFFLINE_DL_STATE.update({
        "running": True,
        "model_id": model_id,
        "status": "downloading",
        "error": None,
    })

    def _worker() -> None:
        try:
            from huggingface_hub import snapshot_download  # type: ignore

            snapshot_download(repo_id=meta["repo_id"])
            _OFFLINE_DL_STATE.update({"running": False, "status": "done", "error": None})
        except Exception as exc:
            logger.warning("Offline model download failed (%s): %s", model_id, exc)
            _OFFLINE_DL_STATE.update({"running": False, "status": "error", "error": str(exc)})

    threading.Thread(target=_worker, daemon=True).start()
    return JSONResponse({"ok": True, **_OFFLINE_DL_STATE})


# ---------------------------------------------------------------------------
# Update checker
# ---------------------------------------------------------------------------


@app.get("/api/v1/update/check")
@app.get("/api/v1/updates/check")
async def update_check(request: Request, repo: str | None = Query(default=None)) -> JSONResponse:
    _require_loopback(request)
    if repo and repo.strip() != DEFAULT_GITHUB_REPO:
        raise HTTPException(status_code=400, detail="unsupported_github_repo")
    return JSONResponse(check_github_update(repo=DEFAULT_GITHUB_REPO))


@app.get("/api/v1/updates/repo")
async def get_update_repo(request: Request) -> JSONResponse:
    _require_loopback(request)
    return JSONResponse({"repo": DEFAULT_GITHUB_REPO})


@app.put("/api/v1/updates/repo")
async def set_update_repo(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    body = await request.json()
    repo = str(body.get("repo") or "").strip()
    if not is_valid_repo(repo) or repo != DEFAULT_GITHUB_REPO:
        raise HTTPException(status_code=400, detail="invalid_github_repo")
    set_setting(_get_conn(), "update_github_repo", repo)
    return JSONResponse({"ok": True, "repo": repo})


@app.post("/api/v1/update/install")
@app.post("/api/v1/updates/install")
async def update_install(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import set_setting

    raw = await request.body()
    body = json.loads(raw) if raw else {}
    asset_url = str(body.get("asset_url") or "") or None
    asset_name = str(body.get("asset_name") or "") or None
    stage_only = bool(body.get("stage_only", True))
    result = download_and_launch_installer(
        asset_url=asset_url,
        asset_name=asset_name,
        repo=DEFAULT_GITHUB_REPO,
        auto_launch=not stage_only,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "install_failed"))
    if result.get("staged") and result.get("downloaded_path"):
        set_setting(_get_conn(), "pending_update_path", str(result["downloaded_path"]))
    return JSONResponse(result)


@app.get("/api/v1/updates/pending")
async def update_pending(request: Request) -> JSONResponse:
    _require_loopback(request)
    from .db import get_setting

    p = (get_setting(_get_conn(), "pending_update_path", "") or "").strip()
    exists = bool(p and Path(p).exists())
    return JSONResponse({"ok": True, "pending": exists, "path": p if exists else None})


@app.post("/api/v1/updates/apply-restart")
async def update_apply_restart(request: Request) -> JSONResponse:
    _require_loopback(request)
    import threading
    from .db import get_setting, set_setting

    conn = _get_conn()
    p = (get_setting(conn, "pending_update_path", "") or "").strip()
    if not p:
        raise HTTPException(status_code=400, detail="no_pending_update")
    res = launch_silent_update_and_restart(p)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "restart_update_failed"))
    set_setting(conn, "pending_update_path", "")

    def _exit_soon() -> None:
        import time
        time.sleep(0.35)
        os._exit(0)

    threading.Thread(target=_exit_soon, daemon=True).start()
    return JSONResponse(res)


# ---------------------------------------------------------------------------
# Pairing
# ---------------------------------------------------------------------------


@app.get("/api/v1/pairing")
@app.get("/api/v1/session/pairing")
async def get_pairing(request: Request) -> JSONResponse:
    _require_loopback(request)
    return JSONResponse(_get_session().get_pairing_info())


@app.post("/api/v1/pairing/rotate")
@app.post("/api/v1/session/pairing/rotate")
async def rotate_pairing(request: Request) -> JSONResponse:
    _require_loopback(request)
    info = _get_session().rotate_pairing_code()
    return JSONResponse(info)


# ---------------------------------------------------------------------------
# Frontend SPA — serve React build, fallback all unknown routes to index.html
# ---------------------------------------------------------------------------

_FRONTEND_INDEX = FRONTEND_DIST / "index.html"
_FRONTEND_ASSETS = FRONTEND_DIST / "assets"


if _FRONTEND_ASSETS.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(_FRONTEND_ASSETS)),
        name="assets",
    )


async def _serve_spa(request: Request | None = None, path: str = "") -> HTMLResponse:
    if not _FRONTEND_INDEX.exists():
        return HTMLResponse("<h1>Frontend not built. Run: cd frontend && npm run build</h1>", status_code=503)
    html = _FRONTEND_INDEX.read_text(encoding="utf-8")
    if request is not None:
        canonical = _html.escape(str(request.url).split("?")[0], quote=True)
        seo_tags = (
            f'    <link rel="canonical" href="{canonical}" />\n'
            f'    <meta property="og:url" content="{canonical}" />\n'
        )
        if "</head>" in html and 'rel="canonical"' not in html:
            html = html.replace("</head>", f"{seo_tags}  </head>", 1)
    return HTMLResponse(html)


@app.get("/manifest.json")
async def serve_manifest() -> FileResponse:
    path = FRONTEND_DIST / "manifest.json"
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(str(path))


@app.get("/favicon.ico")
async def serve_favicon() -> FileResponse:
    path = FRONTEND_DIST / "assets" / "brand" / "favicon.ico"
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(str(path), media_type="image/x-icon", headers={"Cache-Control": "public, max-age=86400"})


# Named SPA routes the launcher opens
@app.get("/operator")
@app.get("/operator/{path:path}")
async def operator_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/display")
@app.get("/display/{path:path}")
async def display_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/remote")
@app.get("/remote/{path:path}")
async def remote_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/pairing")
@app.get("/pairing/{path:path}")
async def pairing_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/stage")
@app.get("/stage/{path:path}")
async def stage_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/lower-third")
@app.get("/lower-third/{path:path}")
async def lower_third_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/tutorial")
@app.get("/tutorial/{path:path}")
async def tutorial_view(request: Request, path: str = "") -> HTMLResponse:
    return await _serve_spa(request, path)


@app.get("/")
async def root() -> RedirectResponse:
    return RedirectResponse(url="/operator", status_code=307)
