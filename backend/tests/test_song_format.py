from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.song_format import export_sangeetham_song, parse_sangeetham_song  # noqa: E402


def test_parse_and_export_song_roundtrip() -> None:
    raw = "title: Test Song\nlanguage: ta\n\n[C]\nவணக்கம் | Vanakkam\n\n[V1]\nதுதி | Thuthi\n"
    song = parse_sangeetham_song(raw)
    assert song["title"] == "Test Song"
    assert len(song["sections"]) == 2
    exported = export_sangeetham_song(song)
    assert "title: Test Song" in exported
    assert "[C |" in exported
    assert "[V1 |" in exported
