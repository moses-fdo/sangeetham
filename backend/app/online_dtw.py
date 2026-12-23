"""
Real-Time PPG + Chroma Online DTW Song Tracker.

Implements the hybrid architecture from:
- Park et al., "A Real-Time Lyrics Alignment System Using Chroma and Phonetic
  Features for Classical Singing Performance" (LaurenceYoon/real-time-lyrics-alignment)
- Schulze-Forster et al., "Phoneme Level Lyrics Alignment and Text-Informed
  Singing Voice Separation" (schufo/plla-tisvs)

Zero extra heavy dependencies (pure `numpy` rFFT chromagram + existing ONNX CTC PPGs).
Runs strictly causally (past & current frames only) in milliseconds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np


def extract_chroma_frames(
    pcm_16k: np.ndarray,
    sample_rate: int = 16000,
    frame_size: int = 2048,
    hop_size: int = 512,
    min_hz: float = 80.0,
    max_hz: float = 2000.0,
) -> np.ndarray:
    x = np.asarray(pcm_16k, dtype=np.float32)
    if x.size < frame_size:
        pad = np.zeros(frame_size, dtype=np.float32)
        pad[: x.size] = x
        x = pad

    num_frames = 1 + (x.size - frame_size) // hop_size
    window = np.hanning(frame_size).astype(np.float32)
    freqs = np.fft.rfftfreq(frame_size, d=1.0 / float(sample_rate))

    valid = (freqs >= min_hz) & (freqs <= max_hz)
    valid_idx = np.where(valid)[0]
    midi = 69.0 + 12.0 * np.log2(np.maximum(freqs[valid_idx], 1e-6) / 440.0)
    bins = np.mod(np.round(midi).astype(np.int32), 12)

    chroma = np.zeros((num_frames, 12), dtype=np.float32)
    for t in range(num_frames):
        start = t * hop_size
        frame = x[start : start + frame_size] * window
        mag = np.abs(np.fft.rfft(frame))
        np.add.at(chroma[t], bins, mag[valid_idx] ** 2)
        norm = float(np.linalg.norm(chroma[t]))
        if norm > 1e-8:
            chroma[t] /= norm
    return chroma


def _resample_frames(feat: np.ndarray, target_len: int) -> np.ndarray:
    t_len = feat.shape[0]
    if t_len == target_len:
        return feat
    if t_len == 0 or target_len <= 0:
        return np.zeros((max(0, target_len), feat.shape[1]), dtype=np.float32)
    idx = np.linspace(0, t_len - 1, target_len)
    lo = np.floor(idx).astype(np.int32)
    hi = np.minimum(lo + 1, t_len - 1)
    frac = (idx - lo)[:, np.newaxis].astype(np.float32)
    return (1.0 - frac) * feat[lo] + frac * feat[hi]


def cosine_distance_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    an = a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-8)
    bn = b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-8)
    sim = np.clip(an @ bn.T, -1.0, 1.0)
    return (1.0 - sim).astype(np.float32)


@dataclass(frozen=True)
class ReferenceTrack:
    song_id: str
    ppg_frames: np.ndarray
    chroma_frames: np.ndarray
    line_boundaries: tuple[tuple[int, str, int], ...]


@dataclass(frozen=True)
class OnlineDtwResult:
    song_id: str
    ref_frame: int
    section_id: str
    line_index: int
    cost: float
    confidence: float


class OnlineDtwAligner:
    """
    Strictly causal Online DTW tracker over fused PPG + Chroma features.
    Tracks tempo changes (faster/slower singing) inside a local causal search window
    around the current reference position without ever looking at future live frames.
    """

    def __init__(
        self,
        ppg_weight: float = 0.7,
        search_window: int = 80,
        min_confidence: float = 0.4,
    ) -> None:
        self.ppg_weight = max(0.0, min(1.0, ppg_weight))
        self.search_window = max(10, search_window)
        self.min_confidence = min_confidence
        self._refs: dict[str, ReferenceTrack] = {}
        self._cursor: dict[str, int] = {}

    def register_reference(self, ref: ReferenceTrack) -> None:
        self._refs[ref.song_id] = ref
        self._cursor[ref.song_id] = 0

    def reset_cursor(self, song_id: str, frame: int = 0) -> None:
        if song_id in self._refs:
            max_f = max(0, self._refs[song_id].chroma_frames.shape[0] - 1)
            self._cursor[song_id] = max(0, min(frame, max_f))

    def has_reference(self, song_id: str) -> bool:
        return song_id in self._refs

    def status(self) -> dict[str, Any]:
        return {
            "engine": "online_dtw_ppg_chroma",
            "ppg_weight": self.ppg_weight,
            "chroma_weight": round(1.0 - self.ppg_weight, 2),
            "search_window": self.search_window,
            "registered_songs": sorted(self._refs.keys()),
            "ready": True,
        }

    def _fused_distance(
        self,
        live_chroma: np.ndarray,
        live_ppg: np.ndarray | None,
        ref_chroma: np.ndarray,
        ref_ppg: np.ndarray,
    ) -> np.ndarray:
        d_chroma = cosine_distance_matrix(live_chroma, ref_chroma)
        if live_ppg is not None and live_ppg.size > 0 and ref_ppg.size > 0:
            aligned_ppg = _resample_frames(live_ppg, live_chroma.shape[0])
            d_ppg = cosine_distance_matrix(aligned_ppg, ref_ppg)
            return self.ppg_weight * d_ppg + (1.0 - self.ppg_weight) * d_chroma
        return d_chroma

    def _lookup_line(self, ref: ReferenceTrack, frame_idx: int) -> tuple[str, int]:
        for end_f, sec_id, line_idx in ref.line_boundaries:
            if frame_idx <= end_f:
                return (sec_id, line_idx)
        return (ref.line_boundaries[-1][1], ref.line_boundaries[-1][2])

    def align_chunk(
        self,
        song_id: str,
        live_chroma: np.ndarray,
        live_ppg: np.ndarray | None = None,
    ) -> OnlineDtwResult | None:
        ref = self._refs.get(song_id)
        if not ref or live_chroma.shape[0] == 0 or ref.chroma_frames.shape[0] == 0:
            return None

        cur = self._cursor.get(song_id, 0)
        n_ref = ref.chroma_frames.shape[0]

        lo = max(0, cur - 10)
        hi = min(n_ref, cur + self.search_window)
        if hi <= lo:
            lo, hi = 0, n_ref

        ref_c = ref.chroma_frames[lo:hi]
        ref_p = (
            ref.ppg_frames[lo:hi]
            if ref.ppg_frames.size > 0
            else np.empty((0, 0), dtype=np.float32)
        )
        dist = self._fused_distance(live_chroma, live_ppg, ref_c, ref_p)

        t_len, r_len = dist.shape
        dp = np.full((t_len, r_len), math.inf, dtype=np.float32)
        dp[0, :] = dist[0, :]
        for i in range(1, t_len):
            row = dist[i]
            prev = dp[i - 1]
            for j in range(r_len):
                best_prev = prev[j]
                if j > 0:
                    if prev[j - 1] < best_prev:
                        best_prev = prev[j - 1]
                    if dp[i, j - 1] < best_prev:
                        best_prev = dp[i, j - 1]
                dp[i, j] = row[j] + best_prev

        end_j = int(np.argmin(dp[t_len - 1]))
        raw_cost = float(dp[t_len - 1, end_j]) / max(1, t_len)
        conf = max(0.0, min(1.0, 1.0 - raw_cost / 1.2))
        best_frame = lo + end_j

        if conf >= self.min_confidence:
            self._cursor[song_id] = best_frame
        sec_id, line_idx = self._lookup_line(ref, best_frame)
        return OnlineDtwResult(
            song_id=song_id,
            ref_frame=best_frame,
            section_id=sec_id,
            line_index=line_idx,
            cost=round(raw_cost, 4),
            confidence=round(conf, 4),
        )
