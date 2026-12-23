from __future__ import annotations

import io
import json
import re
import sqlite3
import uuid
from typing import Any

from .normalization import clean_unicode, normalize_key

_TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")


def _is_tamil(text: str) -> bool:
    return bool(_TAMIL_CHAR_RE.search(text))


def import_pptx_bytes(
    conn: sqlite3.Connection,
    data: bytes,
    filename: str,
    service_id: str | None = None,
    license_status: str = "church_owned",
) -> dict[str, Any]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    base_title = re.sub(r"\.pptx?$", "", filename.strip(), flags=re.IGNORECASE)
    base_title = clean_unicode(base_title.replace("_", " ").replace("-", " ")) or "Imported Song"

    sections: list[dict[str, Any]] = []
    first_non_empty_line: str | None = None

    for idx, slide in enumerate(prs.slides, start=1):
        raw_lines: list[str] = []
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for paragraph in shape.text_frame.paragraphs:
                line = clean_unicode(paragraph.text)
                if line:
                    raw_lines.append(line)

        if not raw_lines:
            continue

        if first_non_empty_line is None:
            first_non_empty_line = raw_lines[0]

        sections.append(
            {
                "section_type": "chorus" if idx == 1 else "verse",
                "label": f"S{len(sections) + 1}",
                "lines": raw_lines,
            }
        )

    if not sections:
        raise ValueError("No text lines found in the PowerPoint file.")

    title = (
        base_title
        if len(base_title) >= 3 and not base_title.lower().startswith("presentation")
        else (first_non_empty_line or base_title)
    )
    song_id = f"song-{uuid.uuid4().hex[:8]}"
    arrangement = [s["label"] for s in sections]
    has_tamil = any(_is_tamil(ln) for s in sections for ln in s["lines"])

    conn.execute(
        """
        INSERT INTO songs (
            id, title, title_normalized, language, alternate_titles,
            keywords_normalized, default_arrangement, license_status, source_attribution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            song_id,
            title,
            normalize_key(title),
            "ta" if has_tamil else "en",
            json.dumps(
                [first_non_empty_line] if first_non_empty_line and first_non_empty_line != title else [],
                ensure_ascii=False,
            ),
            normalize_key(f"{title} {first_non_empty_line or ''}"),
            json.dumps(arrangement),
            license_status,
            f"Imported from {filename}",
        ),
    )

    for s_idx, sec in enumerate(sections):
        sec_id = f"sec-{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO song_sections (id, song_id, section_type, label, sort_order) VALUES (?, ?, ?, ?, ?)",
            (sec_id, song_id, sec["section_type"], sec["label"], s_idx),
        )
        for l_idx, line in enumerate(sec["lines"]):
            is_ta = _is_tamil(line)
            conn.execute(
                """
                INSERT INTO song_lines (id, section_id, line_order, text_tamil, text_tanglish, text_english, normalized_key)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{sec_id}-l{l_idx}",
                    sec_id,
                    l_idx,
                    line if is_ta else None,
                    None,
                    None if is_ta else line,
                    normalize_key(line),
                ),
            )

    if service_id:
        max_order_row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) AS m FROM service_playlist_items WHERE service_id = ?",
            (service_id,),
        ).fetchone()
        next_order = int(max_order_row["m"]) + 1 if max_order_row else 0
        conn.execute(
            "INSERT OR IGNORE INTO service_playlist_items (id, service_id, song_id, sort_order) VALUES (?, ?, ?, ?)",
            (str(uuid.uuid4()), service_id, song_id, next_order),
        )

    conn.commit()

    return {
        "song_id": song_id,
        "title": title,
        "section_count": len(sections),
        "line_count": sum(len(s["lines"]) for s in sections),
    }
