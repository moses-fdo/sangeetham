from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.cloud_asr import SarvamCloudAsr, pcm_float32_to_wav_bytes  # noqa: E402


def test_pcm_float32_to_wav_bytes() -> None:
    pcm = np.zeros(1600, dtype=np.float32)
    wav = pcm_float32_to_wav_bytes(pcm, sample_rate=16000)
    assert wav[:4] == b"RIFF"
    assert b"WAVE" in wav[:16]
    assert len(wav) > 3200


def test_sarvam_cloud_asr_status_and_configure() -> None:
    asr = SarvamCloudAsr(api_key="")
    st = asr.status()
    assert st["provider"] == "sarvam_ai"
    assert st["configured"] is False
    assert st["enabled"] is False

    asr.configure(enabled=True, api_key="test-key", language_code="ta-IN")
    st2 = asr.status()
    assert st2["configured"] is True
    assert st2["enabled"] is True
    assert st2["language_code"] == "ta-IN"
