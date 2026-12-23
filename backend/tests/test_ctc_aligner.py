from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ctc_aligner import ctc_forward_log_prob, log_softmax  # noqa: E402


def test_log_softmax_normalized() -> None:
    logits = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
    lp = log_softmax(logits)
    assert np.isclose(float(np.exp(lp).sum()), 1.0, atol=1e-5)


def test_ctc_forward_log_prob_finite() -> None:
    logits = np.zeros((10, 5), dtype=np.float32)
    lp = log_softmax(logits)
    score = ctc_forward_log_prob(lp, [1, 2], blank_id=0)
    assert np.isfinite(score)
    assert score <= 0.0
