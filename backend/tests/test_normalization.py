from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.normalization import (  # noqa: E402
    clean_unicode,
    edit_similarity,
    ngram_similarity,
    normalize_key,
    transliterate_tamil,
)


def test_clean_unicode_and_normalize_key() -> None:
    assert clean_unicode("  hello   world \n ") == "hello world"
    k = normalize_key("யோவான் 3:16!")
    assert isinstance(k, str) and len(k) > 0


def test_transliterate_tamil() -> None:
    out = transliterate_tamil("இயேசு")
    assert isinstance(out, str) and len(out.strip()) > 0


def test_similarities() -> None:
    assert edit_similarity("grace", "grace") == 1.0
    assert edit_similarity("grace", "peace") < 1.0
    assert ngram_similarity("yesu kirubai", "yesu kirubai") == 1.0
