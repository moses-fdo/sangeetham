"""Release-gate validator for Sangeetham songs_catalog.json files.

Usage:
    python backend/scripts/validate_catalog.py releases/v1.0.0-beta.1/songs_catalog.json
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

RE_TAMIL = re.compile(r"[\u0B80-\u0BFF]")
RE_LATIN = re.compile(r"[A-Za-z]")
RE_TAMIL_LATIN_ADJ = re.compile(r"[\u0B80-\u0BFF][A-Za-z]|[A-Za-z][\u0B80-\u0BFF]")
RE_TAMIL_DIGIT_MIX = re.compile(r"[\u0B80-\u0BFF]\d|\d[\u0B80-\u0BFF]")
RE_INVALID_TAMIL_START = re.compile(r"(?:^|\s)[\u0BBE-\u0BCD\u0BD7]")
RE_DOUBLE_PULLI = re.compile(r"\u0BCD\u0BCD")
RE_CURLY_TAG = re.compile(r"\{/?[a-zA-Z0-9_]+\}")
RE_HTML_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
RE_SECTION_LABEL = re.compile(
    r"^\s*(?:verse|chorus|bridge|pre[- ]?chorus|outro|intro|refrain|pallavi|charanam)\s*\d*\s*[:.\-–—]*\s*$",
    re.I,
)


def validate_catalog(path: Path) -> tuple[dict[str, int], dict[str, int]]:
    songs = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(songs, list):
        raise ValueError("Catalog JSON must be a list of songs")

    errors: Counter[str] = Counter()
    warnings: Counter[str] = Counter()

    for song in songs:
        lang = song.get("language")
        if lang == "mixed":
            errors["mixed_language_song"] += 1
        elif lang not in ("ta", "en"):
            errors["unexpected_language"] += 1

        sections = song.get("sections") or []
        if not sections:
            errors["empty_song"] += 1
            continue

        valid_labels = {sec.get("label") for sec in sections}
        for lbl in song.get("default_arrangement") or []:
            if lbl not in valid_labels:
                errors["dangling_arrangement_label"] += 1

        for sec in sections:
            lines = sec.get("lines") or []
            if not lines:
                errors["empty_section"] += 1
                continue
            for ln in lines:
                ta = ln.get("text_tamil")
                tg = ln.get("text_tanglish")
                en = ln.get("text_english")
                if not any(v and str(v).strip() for v in (ta, tg, en)):
                    errors["empty_line"] += 1
                    continue

                if lang == "ta":
                    if tg and str(tg).strip():
                        errors["ta_song_has_tanglish"] += 1
                    if en and str(en).strip():
                        errors["ta_song_has_english"] += 1

                for val in (ta, tg, en):
                    if not isinstance(val, str) or not val.strip():
                        continue
                    if RE_CURLY_TAG.search(val):
                        errors["curly_formatting_tag"] += 1
                    if RE_HTML_TAG.search(val):
                        errors["html_tag"] += 1
                    if RE_SECTION_LABEL.match(val):
                        errors["section_label_in_line"] += 1
                    if val != val.strip() or "  " in val:
                        warnings["whitespace_anomaly"] += 1

                if isinstance(ta, str) and ta.strip():
                    if RE_DOUBLE_PULLI.search(ta):
                        errors["double_pulli"] += 1
                    if RE_TAMIL_LATIN_ADJ.search(ta):
                        warnings["ocr_latin_fused_with_tamil"] += 1
                    if RE_TAMIL_DIGIT_MIX.search(ta):
                        warnings["ocr_digit_stuck_to_tamil"] += 1
                    if RE_INVALID_TAMIL_START.search(ta):
                        warnings["ocr_broken_tamil_vowel_start"] += 1

    return dict(errors), dict(warnings)


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python validate_catalog.py <songs_catalog.json>")
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        return 2
    errors, warnings = validate_catalog(path)
    print(f"Catalog validation: {path}")
    print(f"  Errors:   {errors or 'none'}")
    print(f"  Warnings: {warnings or 'none'}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
