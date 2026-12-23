from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.reference_parser import parse_bible_reference, set_custom_aliases  # noqa: E402


def test_parse_english_reference() -> None:
    ref = parse_bible_reference("John 3:16")
    assert ref is not None
    assert ref.book_number == 43
    assert ref.chapter == 3
    assert ref.verse == 16


def test_parse_tamil_reference() -> None:
    ref = parse_bible_reference("யோவான் 3:16")
    assert ref is not None
    assert ref.book_number == 43
    assert ref.chapter == 3
    assert ref.verse == 16


def test_custom_alias_clearing() -> None:
    set_custom_aliases([])
    assert parse_bible_reference("Psalms 23:1") is not None
