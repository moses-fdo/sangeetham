from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.offline_audio as offline_audio  # noqa: E402


def test_offline_audio_module_imports() -> None:
    assert offline_audio is not None
    assert hasattr(offline_audio, "__file__")
