from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.sarvam_audio import SarvamAudioEngine  # noqa: E402


def test_sarvam_audio_engine_status() -> None:
    engine = SarvamAudioEngine(api_key="")
    st = engine.status()
    assert isinstance(st, dict)
    assert "running" in st
