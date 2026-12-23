from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import fts5_available, get_connection, init_db, rebuild_song_fts_index  # noqa: E402
from app.normalization import normalize_key  # noqa: E402


def test_fts5_song_search(tmp_path: Path) -> None:
    conn = get_connection(tmp_path / "fts.db")
    init_db(conn)
    assert fts5_available(conn) is True

    conn.execute(
        """
        INSERT INTO songs (id, title, title_normalized, language, keywords_normalized, license_status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("s1", "இயேசு போதுமே", normalize_key("இயேசு போதுமே"), "ta", normalize_key("இயேசு போதுமே"), "church_owned"),
    )
    conn.execute(
        "INSERT INTO song_sections (id, song_id, section_type, label, sort_order) VALUES (?, ?, ?, ?, ?)",
        ("sec1", "s1", "chorus", "C", 0),
    )
    conn.execute(
        "INSERT INTO song_lines (id, section_id, line_order, text_tamil, normalized_key) VALUES (?, ?, ?, ?, ?)",
        ("l1", "sec1", 0, "எந்த நாளிலுமே இயேசு போதுமே", normalize_key("எந்த நாளிலுமே இயேசு போதுமே")),
    )
    conn.commit()
    res = rebuild_song_fts_index(conn)
    assert res["songs_indexed"] == 1
    assert res["lines_indexed"] == 1
    conn.close()
