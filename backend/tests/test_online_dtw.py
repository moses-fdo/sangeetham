from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.online_dtw import (  # noqa: E402
    OnlineDtwAligner,
    ReferenceTrack,
    extract_chroma_frames,
)


def test_extract_chroma_frames_shape() -> None:
    pcm = np.random.randn(8192).astype(np.float32) * 0.1
    chroma = extract_chroma_frames(pcm)
    assert chroma.ndim == 2
    assert chroma.shape[1] == 12
    assert chroma.shape[0] > 0


def test_online_dtw_align_chunk() -> None:
    chroma = np.eye(12, dtype=np.float32)
    ref = ReferenceTrack(
        song_id="s1",
        ppg_frames=np.empty((0, 0), dtype=np.float32),
        chroma_frames=chroma,
        line_boundaries=((5, "sec-1", 0), (11, "sec-1", 1)),
    )
    aligner = OnlineDtwAligner(ppg_weight=0.0, search_window=20, min_confidence=0.1)
    aligner.register_reference(ref)
    assert aligner.has_reference("s1") is True
    res = aligner.align_chunk("s1", chroma[:3])
    assert res is not None
    assert res.song_id == "s1"
    assert res.confidence >= 0.0
