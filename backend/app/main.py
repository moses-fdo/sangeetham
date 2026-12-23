"""
Sangeetham — FastAPI application entry point.

Mounts all REST API routes, the WebSocket hub, and serves the
React frontend from frontend/dist for the operator, display,
remote, and pairing views.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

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
from .reference_parser import set_custom_aliases
from .sarvam_audio import SarvamAudioEngine, list_input_devices
from .seed import seed_database
from .song_format import export_sangeetham_song, parse_sangeetham_song
from .state import SessionManager
from .updater import APP_VERSION, check_github_update, download_and_launch_installer

# ---------------------------------------------------------------------------
# App bootstrap
# ---------------------------------------------------------------------------

@asynccontextmanager
async def _lifespan(app: FastAPI):
    _get_session()
    _get_aligner()
    try:
        yield
    finally:
        global _audio_engine
        if _audio_engine is not None:
            _audio_engine.stop()


app = FastAPI(title="Sangeetham", version=APP_VERSION, docs_url="/api/docs", lifespan=_lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
        _session = SessionManager(_get_conn())
        # Push custom voice aliases into the reference parser
        rows = _get_conn().execute(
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
        session = _get_session()
        from .db import get_setting

        api_key = get_setting(_get_conn(), "sarvam_api_key", "") or ""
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
    candidates = aligner.build_candidates(session)
    terms: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if c.text and c.text not in seen:
            terms.append(c.text)
            seen.add(c.text)
            if len(terms) >= 50:
                break
    return terms


def _on_audio_transcript(text: str, confidence: float) -> None:
    import asyncio

    session = _get_session()
    aligner = _get_aligner()
    result = aligner.process_transcript(session, text)
    _get_audio_engine().set_last_result(
        result.get("action", ""), result.get("confidence")
    )

    snapshot = session.build_snapshot()
    snapshot["_asr_result"] = result

    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(session.broadcast_snapshot())
    except RuntimeError:
        pass


def _on_audio_telemetry(telemetry: dict[str, Any]) -> None:
    import asyncio

    session = _get_session()
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(
                session.broadcast_event(
                    "telemetry", telemetry, roles=("operator",)
                )
            )
    except RuntimeError:
        pass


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
    if role == "remote":
        code = websocket.query_params.get("code", "").strip().upper()
        if code != session.session_code:
            await websocket.close(code=4001)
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


# ---------------------------------------------------------------------------
# State snapshot (REST fallback)
# ---------------------------------------------------------------------------


@app.get("/api/v1/state")
async def get_state() -> JSONResponse:
    return JSONResponse(_get_session().build_snapshot())


@app.post("/api/v1/command")
async def post_command(request: Request) -> JSONResponse:
    body = await request.json()
    role = str(body.get("role") or "operator")
    name = str(body.get("command") or body.get("name") or "")
    payload = body.get("payload") or {}
    if not name:
        raise HTTPException(status_code=400, detail="missing_command")
    session = _get_session()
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
        if words and fts5_available(conn):
            try:
                and_expr = " AND ".join(f'"{w}"' for w in words[:3])
                if lang_filter:
                    rows = conn.execute(
                        """
                        SELECT s.id, s.title, s.language, s.license_status,
                               s.default_arrangement, s.tempo_bpm, s.time_signature, s.musical_key
                        FROM songs s
                        JOIN songs_fts f ON f.song_id = s.id
                        WHERE songs_fts MATCH ? AND s.language = ?
                        ORDER BY bm25(songs_fts)
                        LIMIT ? OFFSET ?
                        """,
                        (and_expr, lang_filter, limit, offset),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT s.id, s.title, s.language, s.license_status,
                               s.default_arrangement, s.tempo_bpm, s.time_signature, s.musical_key
                        FROM songs s
                        JOIN songs_fts f ON f.song_id = s.id
                        WHERE songs_fts MATCH ?
                        ORDER BY bm25(songs_fts)
                        LIMIT ? OFFSET ?
                        """,
                        (and_expr, limit, offset),
                    ).fetchall()
            except Exception:
                rows = conn.execute(
                    "SELECT id, title, language, license_status, default_arrangement, tempo_bpm, time_signature, musical_key FROM songs ORDER BY title ASC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        else:
            if lang_filter:
                rows = conn.execute(
                    "SELECT id, title, language, license_status, default_arrangement, tempo_bpm, time_signature, musical_key FROM songs WHERE (title_normalized LIKE ? OR keywords_normalized LIKE ?) AND language = ? ORDER BY title ASC LIMIT ? OFFSET ?",
                    (f"%{norm_q}%", f"%{norm_q}%", lang_filter, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title, language, license_status, default_arrangement, tempo_bpm, time_signature, musical_key FROM songs WHERE title_normalized LIKE ? OR keywords_normalized LIKE ? ORDER BY title ASC LIMIT ? OFFSET ?",
                    (f"%{norm_q}%", f"%{norm_q}%", limit, offset),
                ).fetchall()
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

    total_count = conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0]
    items = [
        {
            "id": r["id"],
            "title": r["title"],
            "language": r["language"],
            "license_status": r["license_status"],
            "default_arrangement": parse_json_list(r["default_arrangement"]),
            "tempo_bpm": r["tempo_bpm"],
            "time_signature": r["time_signature"],
            "musical_key": r["musical_key"],
        }
        for r in rows
    ]
    return JSONResponse({"items": items, "total_count": int(total_count)})


@app.get("/api/v1/songs/categories")
async def list_song_categories() -> JSONResponse:
    return JSONResponse(["all"])


@app.get("/api/v1/songs/catalog-status")
async def get_song_catalog_status() -> JSONResponse:
    import os
    from .config import PROJECT_ROOT

    conn = _get_conn()
    cnt = int(conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0])
    local_catalog = PROJECT_ROOT / "exports" / "songs_catalog_merged.json"
    return JSONResponse(
        {
            "ok": True,
            "song_count": cnt,
            "catalog_url": os.environ.get("SANGEETHAM_CATALOG_URL", ""),
            "local_catalog_available": local_catalog.exists(),
        }
    )


@app.post("/api/v1/songs/download-catalog")
async def download_song_catalog(request: Request) -> JSONResponse:
    import os
    import re
    import urllib.request
    from collections import defaultdict
    from .config import PROJECT_ROOT

    body = await request.json() if (await request.body()) else {}
    catalog_url = str(
        body.get("url")
        or os.environ.get("SANGEETHAM_CATALOG_URL", "")
    ).strip()

    songs_data: list[dict[str, Any]] | None = None
    if catalog_url:
        if not catalog_url.startswith("https://"):
            raise HTTPException(status_code=400, detail="catalog_url_must_be_https")
        try:
            req = urllib.request.Request(
                catalog_url, headers={"User-Agent": f"Sangeetham/{APP_VERSION}"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                songs_data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=502, detail="catalog_download_failed")
    else:
        local_catalog = PROJECT_ROOT / "exports" / "songs_catalog_merged.json"
        if not local_catalog.exists():
            raise HTTPException(
                status_code=404,
                detail="no_catalog_url_configured",
            )
        songs_data = json.loads(local_catalog.read_text(encoding="utf-8"))

    if not isinstance(songs_data, list):
        raise HTTPException(status_code=400, detail="invalid_catalog_format")

    _non_word = re.compile(r"[^\w\u0B80-\u0BFF]+", re.UNICODE)

    def _nkey(s: str) -> str:
        return _non_word.sub("", (s or "").lower()).strip()

    conn = _get_conn()
    existing_ids = set()
    seen: dict[str, set[str]] = defaultdict(set)
    for r in conn.execute("SELECT id, title FROM songs").fetchall():
        existing_ids.add(r["id"])
        lrows = conn.execute(
            """
            SELECT l.text_tamil, l.text_tanglish, l.text_english
            FROM song_lines l JOIN song_sections s ON s.id = l.section_id
            WHERE s.song_id = ? ORDER BY s.sort_order, l.line_order
            """,
            (r["id"],),
        ).fetchall()
        lyrics = " ".join(
            str(lr[c]) for lr in lrows for c in ("text_tamil", "text_tanglish", "text_english") if lr[c]
        )
        t = _nkey(r["title"])
        if t:
            seen[t].add(_nkey(lyrics))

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


@app.get("/api/v1/songs/{song_id}")
async def get_song(song_id: str) -> JSONResponse:
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, title, language, alternate_titles, keywords_normalized, default_arrangement, license_status, source_attribution, tempo_bpm, time_signature, musical_key FROM songs WHERE id = ?",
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
            "sections": sections,
        }
    )


@app.post("/api/v1/songs")
async def create_song(request: Request) -> JSONResponse:
    body = await request.json()
    text = body.get("text") or ""
    if text:
        parsed = parse_sangeetham_song(str(text))
    else:
        parsed = body
    return _upsert_song_from_parsed(parsed, existing_id=None)


@app.put("/api/v1/songs/{song_id}")
async def update_song(song_id: str, request: Request) -> JSONResponse:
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
async def delete_song(song_id: str) -> JSONResponse:
    conn = _get_conn()
    row = conn.execute("SELECT id FROM songs WHERE id = ?", (song_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="song_not_found")
    remove_song_from_fts(conn, song_id)
    conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
    conn.commit()
    return JSONResponse({"ok": True})


@app.get("/api/v1/songs/{song_id}/export")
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
    return JSONResponse({"ok": True, "song_id": song_id})


# ---------------------------------------------------------------------------
# Song import — text / PPTX
# ---------------------------------------------------------------------------


@app.post("/api/v1/songs/import/text")
async def import_song_text(request: Request) -> JSONResponse:
    body = await request.json()
    text = str(body.get("text") or "")
    if not text.strip():
        raise HTTPException(status_code=400, detail="empty_text")
    parsed = parse_sangeetham_song(text)
    return _upsert_song_from_parsed(parsed, existing_id=None)


@app.post("/api/v1/songs/import/pptx")
async def import_song_pptx(
    file: UploadFile = File(...),
    service_id: str | None = Query(default=None),
) -> JSONResponse:
    data = await file.read()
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
    return JSONResponse(dict(row))


@app.post("/api/v1/services")
async def create_service(request: Request) -> JSONResponse:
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
async def remove_from_playlist(service_id: str, song_id: str) -> JSONResponse:
    conn = _get_conn()
    conn.execute(
        "DELETE FROM service_playlist_items WHERE service_id = ? AND song_id = ?",
        (service_id, song_id),
    )
    conn.commit()
    return JSONResponse({"ok": True})


@app.put("/api/v1/services/{service_id}/playlist/reorder")
async def reorder_playlist(service_id: str, request: Request) -> JSONResponse:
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
    return await list_books(translation)


@app.get("/api/v1/bible/passage")
async def get_passage_query(
    translation: str = Query(default="TA"),
    book: int = Query(default=19),
    chapter: int = Query(default=23),
) -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        """
        SELECT v.verse, v.text, v.book_name
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        WHERE UPPER(t.code) = UPPER(?) AND v.book_number = ? AND v.chapter = ?
        ORDER BY v.verse ASC
        """,
        (translation, book, chapter),
    ).fetchall()
    return JSONResponse(
        {
            "translation": translation,
            "book_number": book,
            "book_name": rows[0]["book_name"] if rows else "",
            "chapter": chapter,
            "verses": [{"verse": r["verse"], "text": r["text"]} for r in rows],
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
    body = await request.json()
    dataset = str(body.get("dataset") or "kjv").lower()

    from .config import BASE_DIR

    if dataset == "kjv":
        import_dir = BASE_DIR / "data" / "imports" / "Bible-kjv"
        tr_id, tr_code, tr_name, tr_lang, tr_license = (
            "tr-kjv", "KJV", "King James Version (Public Domain)", "en", "public_domain"
        )
    elif dataset == "tamil":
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
async def post_transcript(request: Request) -> JSONResponse:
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


# ---------------------------------------------------------------------------
# Audio engine
# ---------------------------------------------------------------------------


@app.get("/api/v1/audio/devices")
async def get_audio_devices() -> JSONResponse:
    return JSONResponse(list_input_devices())


@app.get("/api/v1/audio/routing")
async def get_audio_routing() -> JSONResponse:
    st = _get_audio_engine().status()
    return JSONResponse({"active_source": "lead", "sources": ["lead", "backup", "pastor"], "configured": bool(st.get("configured")), "status": st})


@app.put("/api/v1/audio/routing")
async def update_audio_routing(request: Request) -> JSONResponse:
    body = await request.json()
    engine = _get_audio_engine()
    if body.get("api_key"):
        from .db import set_setting
        api_key = str(body["api_key"]).strip()
        set_setting(_get_conn(), "sarvam_api_key", api_key)
        engine.configure(api_key=api_key)
    st = engine.status()
    return JSONResponse({"ok": True, "active_source": body.get("active_source", "lead"), "configured": bool(st.get("configured")), "status": st})


@app.get("/api/v1/audio/status")
async def get_audio_status() -> JSONResponse:
    return JSONResponse(_get_audio_engine().status())


@app.post("/api/v1/audio/start")
async def start_audio() -> JSONResponse:
    ok, err = _get_audio_engine().start()
    if not ok:
        raise HTTPException(status_code=503, detail=err or "audio_start_failed")
    return JSONResponse({"ok": True})


@app.post("/api/v1/audio/stop")
async def stop_audio() -> JSONResponse:
    _get_audio_engine().stop()
    return JSONResponse({"ok": True})


@app.post("/api/v1/audio/configure")
async def configure_audio(request: Request) -> JSONResponse:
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
async def mic_check(request: Request) -> JSONResponse:
    body = await request.json()
    duration = float(body.get("duration_seconds") or 2.5)
    return JSONResponse(_get_audio_engine().run_mic_check(duration_seconds=duration))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@app.get("/api/v1/settings")
async def get_settings() -> JSONResponse:
    from .db import get_setting
    conn = _get_conn()
    keys = [
        "display_lang", "display_font", "display_font_scale",
        "display_bg", "display_bg_mode", "display_logo", "display_auto_contrast",
        "display_text_color_override", "display_dimmer", "display_safe_margin",
        "session_code", "sarvam_budget_inr", "bg_extra_folders",
        "local_analytics_enabled",
    ]
    result = {}
    for k in keys:
        result[k] = get_setting(conn, k)
    result.pop("sarvam_api_key", None)  # never expose key on GET
    return JSONResponse(result)


@app.post("/api/v1/settings")
async def save_settings(request: Request) -> JSONResponse:
    from .db import set_setting
    body = await request.json()
    conn = _get_conn()
    session = _get_session()

    allowed_text = {
        "sarvam_api_key", "sarvam_budget_inr", "display_lang", "display_font",
        "display_font_scale", "display_bg", "display_bg_mode", "display_logo",
        "display_auto_contrast", "display_text_color_override", "display_dimmer",
        "display_safe_margin", "bg_extra_folders", "local_analytics_enabled",
    }
    for k, v in body.items():
        if k in allowed_text:
            set_setting(conn, k, str(v))

    if "sarvam_api_key" in body:
        _get_audio_engine().configure(api_key=str(body["sarvam_api_key"]))

    if "bg_extra_folders" in body:
        try:
            folders = json.loads(str(body["bg_extra_folders"]))
            set_extra_bg_folders(folders)
        except Exception:
            pass

    if "sarvam_budget_inr" in body:
        try:
            _get_audio_engine().configure(budget_inr=float(body["sarvam_budget_inr"]))
        except (ValueError, TypeError):
            pass

    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Voice aliases
# ---------------------------------------------------------------------------


@app.get("/api/v1/voice_aliases")
@app.get("/api/v1/aliases")
async def list_voice_aliases() -> JSONResponse:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, phrase_raw, book_number, chapter, verse FROM custom_voice_aliases ORDER BY phrase_raw ASC"
    ).fetchall()
    return JSONResponse([dict(r) for r in rows])


@app.post("/api/v1/voice_aliases")
async def create_voice_alias(request: Request) -> JSONResponse:
    body = await request.json()
    phrase_raw = str(body.get("phrase_raw") or "").strip()
    book_number = int(body.get("book_number") or 0)
    chapter = body.get("chapter")
    verse = body.get("verse")
    if not phrase_raw or not (1 <= book_number <= 66):
        raise HTTPException(status_code=400, detail="invalid_alias")
    import re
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
async def delete_voice_alias(alias_id: str) -> JSONResponse:
    conn = _get_conn()
    conn.execute("DELETE FROM custom_voice_aliases WHERE id = ?", (alias_id,))
    conn.commit()
    rows = conn.execute("SELECT phrase_raw, phrase_norm, book_number, chapter, verse FROM custom_voice_aliases").fetchall()
    set_custom_aliases([dict(r) for r in rows])
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------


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


@app.get("/api/v1/backgrounds/recommended-sizes")
async def get_background_recommended_sizes() -> JSONResponse:
    return JSONResponse({"recommended": get_recommended_sizes()})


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
    return _serve_background_response(path, max_width=max_width, max_height=max_height, fmt=format, quality=quality)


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
    return _serve_background_response(path, max_width=max_width, max_height=max_height, fmt=format, quality=quality)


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
    return FileResponse(str(path), media_type="font/ttf")


# ---------------------------------------------------------------------------
# FTS index management & data portability
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/reindex")
async def reindex() -> JSONResponse:
    conn = _get_conn()
    songs_result = rebuild_song_fts_index(conn)
    bible_result = rebuild_bible_fts_index(conn)
    return JSONResponse({"ok": True, **songs_result, **bible_result})


@app.get("/api/v1/admin/export-db")
async def export_database() -> FileResponse:
    import tempfile
    from starlette.background import BackgroundTask

    conn = _get_conn()
    tmp = tempfile.NamedTemporaryFile(prefix="sangeetham-backup-", suffix=".db", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    backup_conn = sqlite3.connect(str(tmp_path))
    try:
        conn.backup(backup_conn)
    finally:
        backup_conn.close()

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
async def export_settings() -> JSONResponse:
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
    import re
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
# Update checker
# ---------------------------------------------------------------------------


@app.get("/api/v1/update/check")
async def update_check(repo: str | None = Query(default=None)) -> JSONResponse:
    return JSONResponse(check_github_update(repo=repo))


@app.post("/api/v1/update/install")
async def update_install(request: Request) -> JSONResponse:
    body = await request.json()
    asset_url = str(body.get("asset_url") or "")
    asset_name = str(body.get("asset_name") or "Sangeetham-Setup.exe")
    if not asset_url:
        raise HTTPException(status_code=400, detail="asset_url_required")
    result = download_and_launch_installer(asset_url, asset_name)
    if not result.get("ok"):
        raise HTTPException(status_code=500, detail=result.get("error", "install_failed"))
    return JSONResponse(result)


# ---------------------------------------------------------------------------
# Pairing
# ---------------------------------------------------------------------------


@app.get("/api/v1/pairing")
async def get_pairing() -> JSONResponse:
    return JSONResponse(_get_session().get_pairing_info())


@app.post("/api/v1/pairing/rotate")
async def rotate_pairing() -> JSONResponse:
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
        canonical = str(request.url).split("?")[0]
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


@app.get("/")
async def root(request: Request) -> HTMLResponse:
    return await _serve_spa(request)
