from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from .backgrounds import pick_random_background
from .config import (
    ALLOWED_AUDIO_SOURCES,
    ALLOWED_CONTROL_LEVELS,
    ALLOWED_DISPLAY_LANG_MODES,
    ALLOWED_DISPLAY_STATES,
    ALLOWED_MODES,
    PORT,
    generate_session_code,
    get_lan_ip,
)
from .db import get_setting, parse_json_list, set_setting


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SessionManager:
    """Authoritative single source of truth for Sangeetham live session state."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.revision = 1
        self.mode = "song"
        self.control_level = "auto"
        self.display_state = "active"
        self.display_lang = "ta"
        self.display_font = get_setting(conn, "display_font", "noto_tamil") or "noto_tamil"
        try:
            self.display_font_scale = max(
                0.65,
                min(1.5, float(get_setting(conn, "display_font_scale", "1.0") or "1.0")),
            )
        except ValueError:
            self.display_font_scale = 1.0
        self.display_bg = get_setting(conn, "display_bg", "#000000")
        self.display_logo = get_setting(conn, "display_logo", "")
        self.display_bg_mode = get_setting(conn, "display_bg_mode", "normal")
        if self.display_bg_mode not in ("normal", "random", "blank"):
            self.display_bg_mode = "normal"
        try:
            self.display_bg_speed = max(
                0.25,
                min(2.0, float(get_setting(conn, "display_bg_speed", "1.0") or "1.0")),
            )
        except ValueError:
            self.display_bg_speed = 1.0
        saved_ar = (get_setting(conn, "display_aspect_ratio", "16:9") or "16:9").strip()
        self.display_aspect_ratio = saved_ar if saved_ar in ("16:9", "4:3", "16:10", "21:9", "9:16") else "16:9"
        self.display_auto_contrast = get_setting(conn, "display_auto_contrast", "1") != "0"
        saved_tc = (get_setting(conn, "display_text_color_override", "") or "").strip()
        self.display_text_color_override = saved_tc
        self._last_random_song_id: str | None = None
        try:
            self.display_dimmer = max(
                0, min(80, int(get_setting(conn, "display_dimmer", "0") or "0"))
            )
        except ValueError:
            self.display_dimmer = 0
        try:
            self.display_safe_margin = max(
                0, min(12, int(get_setting(conn, "display_safe_margin", "4") or "4"))
            )
        except ValueError:
            self.display_safe_margin = 4
        self.stage_message = ""
        self.display_bible_bilingual = (
            get_setting(conn, "display_bible_bilingual", "0") or "0"
        ).lower() not in ("0", "false", "no")
        self.lines_per_slide = 4
        self.repeat_line_only = False
        self.audio_source = "lead"
        self.listening = False
        self.auto_switch_locked = False
        saved_code = (get_setting(conn, "session_code", "") or "").strip().upper()
        if not saved_code or len(saved_code) < 4:
            saved_code = generate_session_code(4)
            set_setting(conn, "session_code", saved_code)
        self.session_code = saved_code
        self.service_id = self._load_active_service_id()
        self.active_song_id: str | None = None
        self.active_section_id: str | None = None
        self.active_line_index = 0
        self.active_bible: dict[str, Any] | None = None
        self.proposal: dict[str, Any] | None = None
        self.confidence: float | None = None
        self.probable_songs: list[dict[str, Any]] = []
        self.clients: dict[WebSocket, str] = {}
        self.engine_status_provider: Any = None
        self.listening_toggle_provider: Any = None
        self._cached_song_id: str | None = None
        self._cached_song_row: dict[str, Any] | None = None
        self._cached_song_sections: list[dict[str, Any]] | None = None
        self._recent_song_ids: list[str] = []

        self._load_initial_song()

    def _load_active_service_id(self) -> str:
        row = self.conn.execute(
            "SELECT id FROM services WHERE status = 'active' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            return row["id"]
        svc_id = "svc-default"
        self.conn.execute(
            "INSERT OR IGNORE INTO services (id, name, service_date, status) VALUES (?, 'Sunday Service', date('now'), 'active')",
            (svc_id,),
        )
        self.conn.commit()
        return svc_id

    def _load_initial_song(self) -> None:
        row = self.conn.execute(
            """
            SELECT s.id AS song_id
            FROM service_playlist_items p
            JOIN songs s ON s.id = p.song_id
            WHERE p.service_id = ?
            ORDER BY p.sort_order ASC
            LIMIT 1
            """,
            (self.service_id,),
        ).fetchone()
        if not row:
            row = self.conn.execute(
                "SELECT id AS song_id FROM songs ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
        if row:
            self._set_song_position(row["song_id"], section_label=None, line_index=0)

    def _get_song_sections(self, song_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, song_id, section_type, label, sort_order FROM song_sections WHERE song_id = ? ORDER BY sort_order ASC",
            (song_id,),
        ).fetchall()
        sections: list[dict[str, Any]] = []
        for r in rows:
            lines = self.conn.execute(
                """
                SELECT id, line_order, text_tamil, text_tanglish, text_english
                FROM song_lines WHERE section_id = ? ORDER BY line_order ASC
                """,
                (r["id"],),
            ).fetchall()
            sections.append(
                {
                    "id": r["id"],
                    "section_type": r["section_type"],
                    "label": r["label"],
                    "sort_order": r["sort_order"],
                    "lines": [
                        {
                            "index": ln["line_order"],
                            "text_tamil": ln["text_tamil"],
                            "text_tanglish": ln["text_tanglish"],
                            "text_english": ln["text_english"],
                        }
                        for ln in lines
                    ],
                }
            )
        return sections

    def invalidate_song_cache(self, song_id: str | None = None) -> None:
        if song_id is None or song_id == self._cached_song_id:
            self._cached_song_id = None
            self._cached_song_row = None
            self._cached_song_sections = None

    def _record_recent_song(self, song_id: str) -> None:
        if not song_id:
            return
        if song_id in self._recent_song_ids:
            self._recent_song_ids.remove(song_id)
        self._recent_song_ids.insert(0, song_id)
        if len(self._recent_song_ids) > 30:
            self._recent_song_ids = self._recent_song_ids[:30]

    def _get_song_row_cached(self, song_id: str) -> dict[str, Any] | None:
        if self._cached_song_id == song_id and self._cached_song_row is not None:
            return self._cached_song_row
        row = self.conn.execute(
            """
            SELECT id, title, default_arrangement, tempo_bpm, time_signature, musical_key
            FROM songs WHERE id = ?
            """,
            (song_id,),
        ).fetchone()
        if not row:
            return None
        song_dict = {
            "id": row["id"],
            "title": row["title"],
            "default_arrangement": parse_json_list(row["default_arrangement"]),
            "tempo_bpm": row["tempo_bpm"],
            "time_signature": row["time_signature"],
            "musical_key": row["musical_key"],
        }
        sections = self._get_song_sections(song_id)
        self._cached_song_id = song_id
        self._cached_song_row = song_dict
        self._cached_song_sections = sections
        return song_dict

    def _get_song_sections_cached(self, song_id: str) -> list[dict[str, Any]]:
        if self._cached_song_id == song_id and self._cached_song_sections is not None:
            return self._cached_song_sections
        self._get_song_row_cached(song_id)
        if self._cached_song_id == song_id and self._cached_song_sections is not None:
            return self._cached_song_sections
        return self._get_song_sections(song_id)

    def _set_song_position(
        self,
        song_id: str,
        section_label: str | None = None,
        section_id: str | None = None,
        line_index: int = 0,
    ) -> bool:
        song_dict = self._get_song_row_cached(song_id)
        if not song_dict:
            return False
        sections = self._get_song_sections_cached(song_id)
        if not sections:
            return False
        target = sections[0]
        if section_id:
            found = next((s for s in sections if s["id"] == section_id), None)
            if found:
                target = found
        elif section_label:
            found = next(
                (s for s in sections if s["label"].lower() == section_label.lower()),
                None,
            )
            if found:
                target = found
        max_idx = max(0, len(target["lines"]) - 1)
        self.active_song_id = song_id
        self.active_section_id = target["id"]
        self.active_line_index = max(0, min(line_index, max_idx))
        self.repeat_line_only = False
        self.proposal = None
        self._record_recent_song(song_id)
        return True

    def get_active_song_snapshot(self) -> dict[str, Any] | None:
        if not self.active_song_id:
            return None
        song_dict = self._get_song_row_cached(self.active_song_id)
        if not song_dict:
            return None
        sections = self._get_song_sections_cached(self.active_song_id)
        if not sections:
            return None
        active_sec = next(
            (s for s in sections if s["id"] == self.active_section_id),
            sections[0],
        )
        return {
            **song_dict,
            "section_id": active_sec["id"],
            "section_label": active_sec["label"],
            "section_type": active_sec["section_type"],
            "line_index": self.active_line_index,
            "lines": active_sec["lines"],
            "sections": sections,
        }

    def get_standby_history(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT h.id, h.book_number, h.chapter, h.verse, h.translation_code,
                   h.status, h.display_order, h.last_detected_at,
                   v.book_name, v.text
            FROM standby_history h
            LEFT JOIN bible_verses v ON v.id = h.bible_verse_id
            WHERE h.service_id = ? AND h.status != 'dismissed'
            ORDER BY h.display_order ASC, h.last_detected_at DESC
            """,
            (self.service_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "book_number": r["book_number"],
                "book_name": r["book_name"] or f"Book {r['book_number']}",
                "chapter": r["chapter"],
                "verse": r["verse"],
                "translation_code": r["translation_code"],
                "text": r["text"] or "",
                "status": r["status"],
                "display_order": r["display_order"],
                "last_detected_at": r["last_detected_at"],
            }
            for r in rows
        ]

    def get_pairing_info(self) -> dict[str, Any]:
        lan_ip = get_lan_ip()
        url = f"http://{lan_ip}:{PORT}/remote?code={self.session_code}"
        return {
            "lan_ip": lan_ip,
            "port": PORT,
            "session_code": self.session_code,
            "remote_url": url,
        }

    def rotate_pairing_code(self) -> dict[str, Any]:
        self.session_code = generate_session_code(4)
        set_setting(self.conn, "session_code", self.session_code)
        self.revision += 1
        return self.get_pairing_info()

    def build_snapshot(self) -> dict[str, Any]:
        if callable(self.engine_status_provider):
            st = self.engine_status_provider() or {}
            engine_status = {
                "backend": str(st.get("engine") or "manual"),
                "model": st.get("model"),
                "configured": bool(st.get("configured")),
                "online": bool(st.get("running") and st.get("configured") and not st.get("last_error")),
                "latency_ms": int(st.get("last_latency_ms") or 0),
                "cpu_percent": 0,
            }
        else:
            engine_status = {
                "backend": "manual",
                "configured": False,
                "online": False,
                "latency_ms": 0,
                "cpu_percent": 0,
            }
        return {
            "type": "state_snapshot",
            "revision": self.revision,
            "mode": self.mode,
            "control_level": self.control_level,
            "display_state": self.display_state,
            "display_lang": self.display_lang,
            "display_font": self.display_font,
            "display_font_scale": self.display_font_scale,
            "display_bg": self.display_bg,
            "display_logo": self.display_logo,
            "display_bg_mode": self.display_bg_mode,
            "display_bg_speed": self.display_bg_speed,
            "display_aspect_ratio": self.display_aspect_ratio,
            "display_auto_contrast": self.display_auto_contrast,
            "display_bible_bilingual": self.display_bible_bilingual,
            "display_text_color_override": self.display_text_color_override,
            "display_dimmer": self.display_dimmer,
            "display_safe_margin": self.display_safe_margin,
            "stage_message": self.stage_message,
            "lines_per_slide": self.lines_per_slide,
            "repeat_line_only": self.repeat_line_only,
            "audio_source": self.audio_source,
            "listening": self.listening,
            "auto_switch_locked": self.auto_switch_locked,
            "pairing": self.get_pairing_info(),
            "engine_status": engine_status,
            "active_song": self.get_active_song_snapshot(),
            "active_bible": self.active_bible,
            "proposal": self.proposal,
            "confidence": self.confidence,
            "probable_songs": self.probable_songs,
            "standby_history": self.get_standby_history(),
        }

    def _bump(self) -> None:
        self.revision += 1

    def _step_line(self, delta: int) -> bool:
        if self.mode == "song" and self.active_song_id:
            sections = self._get_song_sections_cached(self.active_song_id)
            if not sections:
                return False
            sec_idx = next(
                (i for i, s in enumerate(sections) if s["id"] == self.active_section_id),
                0,
            )
            cur_sec = sections[sec_idx]
            new_line = self.active_line_index + delta
            if 0 <= new_line < len(cur_sec["lines"]):
                self.active_line_index = new_line
                return True
            new_sec_idx = sec_idx + (1 if delta > 0 else -1)
            if 0 <= new_sec_idx < len(sections):
                target = sections[new_sec_idx]
                self.active_section_id = target["id"]
                self.active_line_index = 0 if delta > 0 else max(0, len(target["lines"]) - 1)
                return True
            return False

        if self.mode == "bible" and self.active_bible:
            target_verse = self.active_bible["verse"] + delta
            if target_verse >= 1:
                if self._jump_to_verse(
                    self.active_bible["translation_code"],
                    self.active_bible["book_number"],
                    self.active_bible["chapter"],
                    target_verse,
                ):
                    return True
            next_ch = self.active_bible["chapter"] + (1 if delta > 0 else -1)
            if next_ch < 1:
                return False
            if delta > 0:
                return self._jump_to_verse(
                    self.active_bible["translation_code"],
                    self.active_bible["book_number"],
                    next_ch,
                    1,
                )
            row = self.conn.execute(
                """
                SELECT MAX(v.verse) AS max_v
                FROM bible_verses v
                JOIN bible_translations t ON t.id = v.translation_id
                WHERE t.code = ? AND v.book_number = ? AND v.chapter = ?
                """,
                (
                    self.active_bible["translation_code"],
                    self.active_bible["book_number"],
                    next_ch,
                ),
            ).fetchone()
            if row and row["max_v"]:
                return self._jump_to_verse(
                    self.active_bible["translation_code"],
                    self.active_bible["book_number"],
                    next_ch,
                    int(row["max_v"]),
                )
            return False
        return False

    def _step_chapter(self, delta: int) -> bool:
        if not self.active_bible:
            return False
        target_ch = self.active_bible["chapter"] + delta
        if target_ch < 1:
            return False
        return self._jump_to_verse(
            self.active_bible["translation_code"],
            self.active_bible["book_number"],
            target_ch,
            1,
        )

    def _attach_bible_companion(self, bible_obj: dict[str, Any] | None) -> dict[str, Any] | None:
        if not bible_obj:
            return None
        if not self.display_bible_bilingual:
            bible_obj.pop("companion_text", None)
            bible_obj.pop("companion_book_name", None)
            bible_obj.pop("companion_translation_code", None)
            return bible_obj
        src_code = str(bible_obj.get("translation_code") or "").upper()
        candidates = ("KJV", "WEB", "ASV") if src_code in ("TA", "TA_DEMO") else ("TA", "TA_DEMO")
        comp = None
        for code in candidates:
            comp = self.conn.execute(
                """
                SELECT v.book_name, v.text, t.code AS translation_code
                FROM bible_verses v
                JOIN bible_translations t ON t.id = v.translation_id
                WHERE t.code = ? AND v.book_number = ? AND v.chapter = ? AND v.verse = ?
                LIMIT 1
                """,
                (code, bible_obj["book_number"], bible_obj["chapter"], bible_obj["verse"]),
            ).fetchone()
            if comp:
                break
        if comp:
            bible_obj["companion_text"] = comp["text"]
            bible_obj["companion_book_name"] = comp["book_name"]
            bible_obj["companion_translation_code"] = comp["translation_code"]
        else:
            bible_obj.pop("companion_text", None)
            bible_obj.pop("companion_book_name", None)
            bible_obj.pop("companion_translation_code", None)
        return bible_obj

    def _refresh_active_bible_companion(self) -> None:
        if self.active_bible:
            self._attach_bible_companion(self.active_bible)

    def _jump_to_verse(
        self, translation_code: str, book_number: int, chapter: int, verse: int
    ) -> bool:
        row = self.conn.execute(
            """
            SELECT v.id, v.book_number, v.book_name, v.chapter, v.verse, v.text, t.code AS translation_code
            FROM bible_verses v
            JOIN bible_translations t ON t.id = v.translation_id
            WHERE t.code = ? AND v.book_number = ? AND v.chapter = ? AND v.verse = ?
            """,
            (translation_code, book_number, chapter, verse),
        ).fetchone()
        if not row:
            return False
        self.active_bible = self._attach_bible_companion({
            "id": row["id"],
            "book_number": row["book_number"],
            "book_name": row["book_name"],
            "chapter": row["chapter"],
            "verse": row["verse"],
            "translation_code": row["translation_code"],
            "text": row["text"],
        })
        return True

    def log_standby_verse(
        self,
        translation_code: str,
        book_number: int,
        chapter: int,
        verse: int,
        status: str = "confirmed",
    ) -> dict[str, Any] | None:
        v_row = self.conn.execute(
            """
            SELECT v.id FROM bible_verses v
            JOIN bible_translations t ON t.id = v.translation_id
            WHERE t.code = ? AND v.book_number = ? AND v.chapter = ? AND v.verse = ?
            """,
            (translation_code, book_number, chapter, verse),
        ).fetchone()
        bible_verse_id = v_row["id"] if v_row else None
        now = _now_iso()

        self.conn.execute(
            "UPDATE standby_history SET display_order = display_order + 1 WHERE service_id = ?",
            (self.service_id,),
        )
        existing = self.conn.execute(
            """
            SELECT id FROM standby_history
            WHERE service_id = ? AND book_number = ? AND chapter = ? AND verse = ? AND translation_code = ?
            """,
            (self.service_id, book_number, chapter, verse, translation_code),
        ).fetchone()
        if existing:
            self.conn.execute(
                """
                UPDATE standby_history
                SET status = ?, display_order = 0, last_detected_at = ?, bible_verse_id = ?
                WHERE id = ?
                """,
                (status, now, bible_verse_id, existing["id"]),
            )
            entry_id = existing["id"]
        else:
            entry_id = str(uuid.uuid4())
            self.conn.execute(
                """
                INSERT INTO standby_history (
                    id, service_id, bible_verse_id, book_number, chapter, verse,
                    translation_code, status, display_order, last_detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    entry_id,
                    self.service_id,
                    bible_verse_id,
                    book_number,
                    chapter,
                    verse,
                    translation_code,
                    status,
                    now,
                ),
            )
        self.conn.commit()
        history = self.get_standby_history()
        return next((h for h in history if h["id"] == entry_id), None)

    def handle_command(
        self, role: str, name: str, payload: dict[str, Any]
    ) -> tuple[bool, str | None]:
        if role == "display":
            return (False, "unauthorized_role")

        if name == "set_mode":
            mode = payload.get("mode")
            if mode not in ALLOWED_MODES:
                return (False, "invalid_mode")
            self.mode = mode
            if mode == "song" and self.audio_source == "pastor":
                self.audio_source = "lead"
            elif mode in ("bible", "standby") and self.audio_source in ("lead", "backup"):
                self.audio_source = "pastor"
            self._bump()
            return (True, None)

        if name == "set_control_level":
            level = payload.get("level")
            if level not in ALLOWED_CONTROL_LEVELS:
                return (False, "invalid_control_level")
            self.control_level = level
            self._bump()
            return (True, None)

        if name == "set_display_state":
            state = payload.get("state")
            if state not in ALLOWED_DISPLAY_STATES:
                return (False, "invalid_display_state")
            self.display_state = state
            self._bump()
            return (True, None)

        if name == "set_display_lang":
            # Projected script is locked to Tamil (or English for English songs) — no Tanglish/bilingual.
            self.display_lang = "ta"
            set_setting(self.conn, "display_lang", "ta")
            self._bump()
            return (True, None)

        if name == "set_lines_per_slide":
            try:
                val = int(payload.get("lines_per_slide", 4))
            except (TypeError, ValueError):
                return (False, "invalid_lines_per_slide")
            if val not in (2, 4):
                return (False, "invalid_lines_per_slide")
            self.lines_per_slide = val
            self._bump()
            return (True, None)

        if name == "set_repeat_line_only":
            self.repeat_line_only = bool(payload.get("repeat_line_only"))
            self._bump()
            return (True, None)

        if name == "set_auto_switch_lock":
            self.auto_switch_locked = bool(payload.get("locked"))
            self._bump()
            return (True, None)

        if name == "set_display_style":
            font = payload.get("display_font")
            scale = payload.get("display_font_scale")
            bg = payload.get("display_bg")

            # Validate the complete payload before mutating state or persisting settings.
            new_font: str | None = None
            if isinstance(font, str):
                cleaned_font = font.strip()
                is_builtin = cleaned_font in ("noto_tamil", "sans", "serif", "mono")
                is_pack_font = (
                    cleaned_font.startswith("pack:")
                    and 6 <= len(cleaned_font) <= 128
                    and "/" not in cleaned_font
                    and "\\" not in cleaned_font
                    and ".." not in cleaned_font
                )
                if is_builtin or is_pack_font:
                    new_font = cleaned_font

            new_scale: float | None = None
            if scale is not None:
                try:
                    new_scale = max(0.65, min(1.5, float(scale)))
                except (TypeError, ValueError):
                    return (False, "invalid_scale")

            new_bg: str | None = None
            if isinstance(bg, str) and bg.strip():
                cleaned_bg = bg.strip()
                if cleaned_bg.startswith("data:image/"):
                    if len(cleaned_bg) > 2500000:
                        return (False, "background_image_too_large")
                    max_len = 2500000
                elif cleaned_bg.startswith(("http://", "https://", "/api/v1/backgrounds/", "/api/v1/display/")):
                    max_len = 1024
                else:
                    max_len = 64
                new_bg = cleaned_bg[:max_len]

            new_speed: float | None = None
            if "display_bg_speed" in payload:
                try:
                    new_speed = round(max(0.25, min(2.0, float(payload["display_bg_speed"]))), 2)
                except (TypeError, ValueError):
                    return (False, "invalid_bg_speed")

            new_aspect: str | None = None
            if "display_aspect_ratio" in payload:
                ar_val = str(payload["display_aspect_ratio"] or "").strip()
                if ar_val not in ("16:9", "4:3", "16:10", "21:9", "9:16"):
                    return (False, "invalid_aspect_ratio")
                new_aspect = ar_val

            new_bg_mode: str | None = None
            if "display_bg_mode" in payload:
                bg_mode = str(payload.get("display_bg_mode") or "").strip()
                if bg_mode in ("normal", "random", "blank"):
                    new_bg_mode = bg_mode

            new_tc: str | None = None
            if "display_text_color_override" in payload:
                raw_tc = str(payload.get("display_text_color_override") or "").strip()
                if raw_tc == "":
                    new_tc = ""
                elif len(raw_tc) in (4, 7, 9) and raw_tc.startswith("#") and all(
                    c in "0123456789abcdefABCDEF" for c in raw_tc[1:]
                ):
                    new_tc = raw_tc
                else:
                    return (False, "invalid_text_color")

            new_logo: str | None = None
            if "display_logo" in payload:
                raw_logo = payload.get("display_logo")
                if raw_logo is None or raw_logo == "":
                    new_logo = ""
                elif isinstance(raw_logo, str) and raw_logo.strip():
                    cleaned_logo = raw_logo.strip()
                    if cleaned_logo.startswith("data:image/"):
                        if len(cleaned_logo) > 2500000:
                            return (False, "logo_too_large")
                        new_logo = cleaned_logo
                    elif cleaned_logo.startswith(("http://", "https://", "/api/v1/display/logo")):
                        new_logo = cleaned_logo[:1024]
                    else:
                        return (False, "invalid_logo_url")

            if new_font is not None:
                self.display_font = new_font
                set_setting(self.conn, "display_font", new_font)
            if new_scale is not None:
                self.display_font_scale = new_scale
                set_setting(self.conn, "display_font_scale", str(new_scale))
            if new_bg is not None:
                self.display_bg = new_bg
                set_setting(self.conn, "display_bg", new_bg)
            if new_speed is not None:
                self.display_bg_speed = new_speed
                set_setting(self.conn, "display_bg_speed", str(new_speed))
            if new_aspect is not None:
                self.display_aspect_ratio = new_aspect
                set_setting(self.conn, "display_aspect_ratio", new_aspect)
            if new_bg_mode is not None:
                self.display_bg_mode = new_bg_mode
                set_setting(self.conn, "display_bg_mode", new_bg_mode)
                if new_bg_mode == "random":
                    chosen = pick_random_background(self.display_bg)
                    if chosen:
                        self.display_bg = chosen["url"]
                        set_setting(self.conn, "display_bg", self.display_bg)
                        self._last_random_song_id = self.active_song_id
            if "display_auto_contrast" in payload:
                self.display_auto_contrast = bool(payload.get("display_auto_contrast"))
                set_setting(
                    self.conn,
                    "display_auto_contrast",
                    "1" if self.display_auto_contrast else "0",
                )
            if "display_bible_bilingual" in payload:
                self.display_bible_bilingual = bool(payload.get("display_bible_bilingual"))
                set_setting(
                    self.conn,
                    "display_bible_bilingual",
                    "1" if self.display_bible_bilingual else "0",
                )
                self._refresh_active_bible_companion()
            if new_tc is not None:
                self.display_text_color_override = new_tc
                set_setting(self.conn, "display_text_color_override", new_tc)
            if new_logo is not None:
                self.display_logo = new_logo
                set_setting(self.conn, "display_logo", new_logo)
            self._bump()
            return (True, None)

        if name == "set_audio_source":
            source = payload.get("source")
            if source not in ALLOWED_AUDIO_SOURCES:
                return (False, "invalid_audio_source")
            self.audio_source = source
            self._bump()
            return (True, None)

        if name == "set_listening":
            target = bool(payload.get("listening"))
            if callable(self.listening_toggle_provider):
                ok, err = self.listening_toggle_provider(target)
                if not ok:
                    return (False, err or ("audio_start_failed" if target else "audio_stop_failed"))
            self.listening = target
            self._bump()
            return (True, None)

        if name == "next_line":
            if self._step_line(1):
                self._bump()
            return (True, None)

        if name == "prev_line":
            if self._step_line(-1):
                self._bump()
            return (True, None)

        if name == "jump_to_song":
            song_id = payload.get("song_id")
            prev_song_id = self.active_song_id
            if not song_id or not self._set_song_position(
                song_id,
                section_label=payload.get("section_label"),
                section_id=payload.get("section_id"),
                line_index=int(payload.get("line_index", 0)),
            ):
                return (False, "invalid_song")
            if self.display_bg_mode == "random" and self.active_song_id != prev_song_id:
                chosen = pick_random_background(self.display_bg)
                if chosen:
                    self.display_bg = chosen["url"]
                    set_setting(self.conn, "display_bg", self.display_bg)
                    self._last_random_song_id = self.active_song_id
            self.mode = "song"
            self.display_state = "active"
            self._bump()
            return (True, None)

        if name == "jump_to_line":
            section_id = payload.get("section_id")
            try:
                line_index = int(payload.get("line_index", 0))
            except (TypeError, ValueError):
                return (False, "invalid_line_index")
            if not self.active_song_id or not section_id:
                return (False, "invalid_section")
            if not self._set_song_position(
                self.active_song_id, section_id=section_id, line_index=line_index
            ):
                return (False, "invalid_section")
            self.mode = "song"
            self.display_state = "active"
            self._bump()
            return (True, None)

        if name == "jump_to_verse":
            trans = payload.get("translation")
            if not trans:
                has_ta = self.conn.execute(
                    """
                    SELECT 1 FROM bible_verses v
                    JOIN bible_translations t ON t.id = v.translation_id
                    WHERE t.code = 'TA' LIMIT 1
                    """
                ).fetchone()
                trans = "TA" if has_ta else "TA_DEMO"
            try:
                book_num = int(payload.get("book_number", 0))
                chapter_num = int(payload.get("chapter", 0))
                verse_num = int(payload.get("verse", 0))
            except (TypeError, ValueError):
                return (False, "invalid_verse_reference")
            ok = self._jump_to_verse(
                str(trans),
                book_num,
                chapter_num,
                verse_num,
            )
            if not ok:
                return (False, "verse_not_found")
            self.mode = "bible"
            self.display_state = "active"
            self._bump()
            return (True, None)

        if name == "standby_log":
            trans = payload.get("translation")
            if not trans:
                has_ta = self.conn.execute(
                    """
                    SELECT 1 FROM bible_verses v
                    JOIN bible_translations t ON t.id = v.translation_id
                    WHERE t.code = 'TA' LIMIT 1
                    """
                ).fetchone()
                trans = "TA" if has_ta else "TA_DEMO"
            entry = self.log_standby_verse(
                str(trans),
                int(payload.get("book_number", 0)),
                int(payload.get("chapter", 0)),
                int(payload.get("verse", 0)),
                status=str(payload.get("status", "confirmed")),
            )
            if not entry:
                return (False, "standby_log_failed")
            self._bump()
            return (True, None)

        if name == "standby_show":
            entry_id = payload.get("entry_id")
            row = self.conn.execute(
                "SELECT translation_code, book_number, chapter, verse FROM standby_history WHERE id = ? AND service_id = ?",
                (entry_id, self.service_id),
            ).fetchone()
            if not row:
                return (False, "entry_not_found")
            if self._jump_to_verse(
                row["translation_code"],
                row["book_number"],
                row["chapter"],
                row["verse"],
            ):
                self.mode = "bible"
                self.display_state = "active"
                self._bump()
                return (True, None)
            return (False, "verse_not_found")

        if name == "standby_approve":
            entry_id = payload.get("entry_id")
            self.conn.execute(
                "UPDATE standby_history SET status = 'confirmed' WHERE id = ? AND service_id = ?",
                (entry_id, self.service_id),
            )
            self.conn.commit()
            self._bump()
            return (True, None)

        if name == "standby_delete":
            entry_id = payload.get("entry_id")
            self.conn.execute(
                "DELETE FROM standby_history WHERE id = ? AND service_id = ?",
                (entry_id, self.service_id),
            )
            self.conn.commit()
            self._bump()
            return (True, None)

        if name == "standby_reorder":
            ordered_ids = payload.get("ordered_ids", [])
            for idx, entry_id in enumerate(ordered_ids):
                self.conn.execute(
                    "UPDATE standby_history SET display_order = ? WHERE id = ? AND service_id = ?",
                    (idx, entry_id, self.service_id),
                )
            self.conn.commit()
            self._bump()
            return (True, None)

        if name == "confirm_proposal":
            if (
                self.proposal
                and self.proposal.get("kind") == "section"
                and self.active_song_id
            ):
                self._set_song_position(
                    self.active_song_id,
                    section_id=self.proposal.get("target_id"),
                    line_index=0,
                )
                self._bump()
            self.proposal = None
            return (True, None)

        if name == "dismiss_proposal":
            self.proposal = None
            self._bump()
            return (True, None)

        if name == "set_stage_message":
            self.stage_message = str(payload.get("message") or "").strip()[:120]
            self._bump()
            return (True, None)

        if name == "set_display_tuning":
            if "display_dimmer" in payload:
                self.display_dimmer = max(0, min(80, int(payload["display_dimmer"])))
                set_setting(self.conn, "display_dimmer", str(self.display_dimmer))
            if "display_safe_margin" in payload:
                self.display_safe_margin = max(
                    0, min(12, int(payload["display_safe_margin"]))
                )
                set_setting(
                    self.conn, "display_safe_margin", str(self.display_safe_margin)
                )
            self._bump()
            return (True, None)

        return (False, "unknown_command")

    async def broadcast_event(
        self,
        event_type: str,
        data: dict[str, Any],
        roles: tuple[str, ...] = ("operator", "remote"),
    ) -> None:
        payload = {"type": event_type, **data}
        dead: list[WebSocket] = []
        for ws, role in list(self.clients.items()):
            if role not in roles:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.pop(ws, None)

    async def broadcast_snapshot(self) -> None:
        snapshot = self.build_snapshot()
        public_snapshot = {k: v for k, v in snapshot.items() if k != "pairing"}
        dead: list[WebSocket] = []
        for ws, role in list(self.clients.items()):
            try:
                await ws.send_json(snapshot if role == "operator" else public_snapshot)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.pop(ws, None)
