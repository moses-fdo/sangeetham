from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import DB_PATH

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS songs (
    id                  TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    title_normalized    TEXT NOT NULL,
    language            TEXT NOT NULL DEFAULT 'ta',
    alternate_titles    TEXT NOT NULL DEFAULT '[]',
    keywords_normalized TEXT NOT NULL DEFAULT '',
    default_arrangement TEXT NOT NULL DEFAULT '[]',
    tempo_bpm           INTEGER,
    time_signature      TEXT,
    musical_key         TEXT,
    license_status      TEXT NOT NULL DEFAULT 'unverified'
                        CHECK (license_status IN ('public_domain', 'licensed', 'church_owned', 'unverified')),
    source_attribution  TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS song_sections (
    id            TEXT PRIMARY KEY,
    song_id       TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    section_type  TEXT NOT NULL
                  CHECK (section_type IN ('verse', 'pre_chorus', 'chorus', 'bridge', 'tag', 'intro', 'outro', 'custom')),
    label         TEXT NOT NULL,
    sort_order    INTEGER NOT NULL,
    UNIQUE (song_id, label)
);

CREATE TABLE IF NOT EXISTS song_lines (
    id              TEXT PRIMARY KEY,
    section_id      TEXT NOT NULL REFERENCES song_sections(id) ON DELETE CASCADE,
    line_order      INTEGER NOT NULL,
    text_tamil      TEXT,
    text_tanglish   TEXT,
    text_english    TEXT,
    normalized_key  TEXT NOT NULL,
    UNIQUE (section_id, line_order)
);

CREATE TABLE IF NOT EXISTS bible_translations (
    id              TEXT PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    language        TEXT NOT NULL,
    license_status  TEXT NOT NULL DEFAULT 'unverified'
                    CHECK (license_status IN ('public_domain', 'licensed', 'unverified'))
);

CREATE TABLE IF NOT EXISTS bible_verses (
    id              TEXT PRIMARY KEY,
    translation_id  TEXT NOT NULL REFERENCES bible_translations(id) ON DELETE CASCADE,
    book_number     INTEGER NOT NULL CHECK (book_number BETWEEN 1 AND 66),
    book_name       TEXT NOT NULL,
    book_name_alt   TEXT NOT NULL DEFAULT '[]',
    chapter         INTEGER NOT NULL CHECK (chapter >= 1),
    verse           INTEGER NOT NULL CHECK (verse >= 1),
    text            TEXT NOT NULL,
    normalized_key  TEXT NOT NULL,
    UNIQUE (translation_id, book_number, chapter, verse)
);

CREATE INDEX IF NOT EXISTS idx_bible_ref
    ON bible_verses (translation_id, book_number, chapter, verse);

CREATE INDEX IF NOT EXISTS idx_song_lines_norm
    ON song_lines (normalized_key);

CREATE INDEX IF NOT EXISTS idx_song_sections_song
    ON song_sections (song_id, sort_order);

CREATE TABLE IF NOT EXISTS services (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    service_date  TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('draft', 'active', 'archived')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS service_playlist_items (
    id            TEXT PRIMARY KEY,
    service_id    TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    song_id       TEXT NOT NULL REFERENCES songs(id) ON DELETE RESTRICT,
    sort_order    INTEGER NOT NULL,
    UNIQUE (service_id, song_id)
);

CREATE TABLE IF NOT EXISTS standby_history (
    id                TEXT PRIMARY KEY,
    service_id        TEXT NOT NULL REFERENCES services(id) ON DELETE CASCADE,
    bible_verse_id    TEXT REFERENCES bible_verses(id) ON DELETE SET NULL,
    book_number       INTEGER NOT NULL,
    chapter           INTEGER NOT NULL,
    verse             INTEGER NOT NULL,
    translation_code  TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'confirmed'
                      CHECK (status IN ('pending', 'confirmed', 'dismissed')),
    display_order     INTEGER NOT NULL DEFAULT 0,
    last_detected_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (service_id, book_number, chapter, verse, translation_code)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS custom_voice_aliases (
    id            TEXT PRIMARY KEY,
    phrase_raw    TEXT NOT NULL,
    phrase_norm   TEXT NOT NULL UNIQUE,
    book_number   INTEGER NOT NULL CHECK (book_number BETWEEN 1 AND 66),
    chapter       INTEGER,
    verse         INTEGER,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS analytics_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_name  TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_analytics_events_created
    ON analytics_events (created_at DESC);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    # Performance tuning for fast local FTS5 song & Bible search
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA cache_size = -32000;")       # 32 MB page cache
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA mmap_size = 134217728;")     # 128 MB mmap
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)

    existing_cols = {
        row["name"] for row in conn.execute("PRAGMA table_info(songs)").fetchall()
    }
    migrations = [
        ("tempo_bpm", "ALTER TABLE songs ADD COLUMN tempo_bpm INTEGER"),
        ("time_signature", "ALTER TABLE songs ADD COLUMN time_signature TEXT"),
        ("musical_key", "ALTER TABLE songs ADD COLUMN musical_key TEXT"),
        ("notes", "ALTER TABLE songs ADD COLUMN notes TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, ddl in migrations:
        if col_name not in existing_cols:
            conn.execute(ddl)

    if fts5_available(conn):
        conn.executescript(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS songs_fts USING fts5(
                song_id UNINDEXED,
                title_normalized,
                keywords_normalized,
                tokenize='trigram'
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS song_lines_fts USING fts5(
                line_id UNINDEXED,
                song_id UNINDEXED,
                section_id UNINDEXED,
                section_type UNINDEXED,
                normalized_key,
                tokenize='trigram'
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS bible_verses_fts USING fts5(
                verse_id UNINDEXED,
                translation_code UNINDEXED,
                book_number UNINDEXED,
                chapter UNINDEXED,
                verse UNINDEXED,
                normalized_key,
                tokenize='trigram'
            );
            """
        )

        song_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM songs").fetchone()["cnt"]
        fts_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM songs_fts").fetchone()["cnt"]
        if song_cnt > 0 and fts_cnt == 0:
            rebuild_song_fts_index(conn)

        verse_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM bible_verses").fetchone()["cnt"]
        bible_fts_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM bible_verses_fts").fetchone()[
            "cnt"
        ]
        if verse_cnt > 0 and bible_fts_cnt == 0:
            rebuild_bible_fts_index(conn)

    conn.commit()


_FTS5_AVAILABLE_CACHE: bool | None = None


def fts5_available(conn: sqlite3.Connection) -> bool:
    global _FTS5_AVAILABLE_CACHE
    if _FTS5_AVAILABLE_CACHE is not None:
        return _FTS5_AVAILABLE_CACHE
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='songs_fts'"
        ).fetchone()
        if row:
            _FTS5_AVAILABLE_CACHE = True
            return True
    except sqlite3.OperationalError:
        pass

    import uuid

    probe = f"_fts5_probe_{uuid.uuid4().hex[:8]}"
    try:
        conn.execute(f"CREATE VIRTUAL TABLE temp.{probe} USING fts5(x, tokenize='trigram')")
        conn.execute(f"DROP TABLE temp.{probe}")
        _FTS5_AVAILABLE_CACHE = True
        return True
    except sqlite3.OperationalError:
        _FTS5_AVAILABLE_CACHE = False
        return False


def remove_song_from_fts(conn: sqlite3.Connection, song_id: str) -> None:
    if not fts5_available(conn):
        return
    conn.execute("DELETE FROM songs_fts WHERE song_id = ?", (song_id,))
    conn.execute("DELETE FROM song_lines_fts WHERE song_id = ?", (song_id,))


def index_song_in_fts(conn: sqlite3.Connection, song_id: str) -> None:
    if not fts5_available(conn):
        return
    remove_song_from_fts(conn, song_id)
    row = conn.execute(
        "SELECT id, title_normalized, keywords_normalized FROM songs WHERE id = ?",
        (song_id,),
    ).fetchone()
    if not row:
        return
    conn.execute(
        "INSERT INTO songs_fts (song_id, title_normalized, keywords_normalized) VALUES (?, ?, ?)",
        (row["id"], row["title_normalized"], row["keywords_normalized"]),
    )
    lines = conn.execute(
        """
        SELECT l.id, s.song_id, l.section_id, s.section_type, l.normalized_key
        FROM song_lines l
        JOIN song_sections s ON s.id = l.section_id
        WHERE s.song_id = ?
        """,
        (song_id,),
    ).fetchall()
    conn.executemany(
        """
        INSERT INTO song_lines_fts (line_id, song_id, section_id, section_type, normalized_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (ln["id"], ln["song_id"], ln["section_id"], ln["section_type"], ln["normalized_key"])
            for ln in lines
        ],
    )


def rebuild_song_fts_index(conn: sqlite3.Connection) -> dict[str, int]:
    if not fts5_available(conn):
        return {"songs_indexed": 0, "lines_indexed": 0}
    conn.execute("DELETE FROM songs_fts")
    conn.execute("DELETE FROM song_lines_fts")
    songs = conn.execute(
        "SELECT id, title_normalized, keywords_normalized FROM songs"
    ).fetchall()
    conn.executemany(
        "INSERT INTO songs_fts (song_id, title_normalized, keywords_normalized) VALUES (?, ?, ?)",
        [(s["id"], s["title_normalized"], s["keywords_normalized"]) for s in songs],
    )
    lines = conn.execute(
        """
        SELECT l.id, s.song_id, l.section_id, s.section_type, l.normalized_key
        FROM song_lines l
        JOIN song_sections s ON s.id = l.section_id
        """
    ).fetchall()
    conn.executemany(
        """
        INSERT INTO song_lines_fts (line_id, song_id, section_id, section_type, normalized_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (ln["id"], ln["song_id"], ln["section_id"], ln["section_type"], ln["normalized_key"])
            for ln in lines
        ],
    )
    conn.commit()
    return {"songs_indexed": len(songs), "lines_indexed": len(lines)}


def rebuild_bible_fts_index(conn: sqlite3.Connection) -> dict[str, int]:
    if not fts5_available(conn):
        return {"verses_indexed": 0}
    conn.execute("DELETE FROM bible_verses_fts")
    conn.execute(
        """
        INSERT INTO bible_verses_fts (
            verse_id, translation_code, book_number, chapter, verse, normalized_key
        )
        SELECT v.id, t.code, v.book_number, v.chapter, v.verse, v.normalized_key
        FROM bible_verses v
        JOIN bible_translations t ON t.id = v.translation_id
        """
    )
    cnt = conn.execute("SELECT COUNT(*) AS cnt FROM bible_verses_fts").fetchone()["cnt"]
    conn.commit()
    return {"verses_indexed": int(cnt)}


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')
        """,
        (key, value),
    )
    conn.commit()
