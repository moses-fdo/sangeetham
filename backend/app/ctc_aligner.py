"""
Constrained CTC Forced Aligner Prototype for Live Tamil Worship Song Tracking.

Key advantage over generative ASR (Whisper):
- Zero hallucinations: scores ONLY the known Tamil phoneme/character sequences
  of the active song's candidate lines.
- Handles singing & stretched notes naturally: CTC blank/repeat transitions
  model held vowels ("அப்பாஆஆ...") without breaking alignment.
- Tiny runtime footprint: pure `numpy` + `onnxruntime` (no PyTorch needed at runtime).
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

NEG_INF = -1e30


@dataclass(frozen=True)
class CtcLineCandidate:
    song_id: str
    section_id: str
    section_label: str
    line_index: int
    text: str
    token_ids: tuple[int, ...]


@dataclass(frozen=True)
class CtcScoreResult:
    candidate: CtcLineCandidate
    log_prob: float
    avg_log_prob: float
    confidence: float


def log_softmax(logits: np.ndarray, axis: int = -1) -> np.ndarray:
    max_vals = np.max(logits, axis=axis, keepdims=True)
    shifted = logits - max_vals
    lse = np.log(np.sum(np.exp(shifted), axis=axis, keepdims=True) + 1e-12)
    return shifted - lse


def _logsumexp2(a: float, b: float) -> float:
    if a <= NEG_INF / 2:
        return b
    if b <= NEG_INF / 2:
        return a
    if a > b:
        return float(a + np.log1p(np.exp(b - a)))
    return float(b + np.log1p(np.exp(a - b)))


def ctc_forward_log_prob(
    log_probs: np.ndarray,
    target_ids: tuple[int, ...],
    blank_id: int = 0,
) -> float:
    t_len, v_len = log_probs.shape
    if t_len == 0 or not target_ids:
        return NEG_INF

    ext_len = 2 * len(target_ids) + 1
    ext = [blank_id] * ext_len
    for i, tok in enumerate(target_ids):
        if 0 <= tok < v_len:
            ext[2 * i + 1] = tok

    prev = np.full(ext_len, NEG_INF, dtype=np.float64)
    prev[0] = float(log_probs[0, ext[0]])
    if ext_len > 1:
        prev[1] = float(log_probs[0, ext[1]])

    for t in range(1, t_len):
        curr = np.full(ext_len, NEG_INF, dtype=np.float64)
        frame = log_probs[t]
        for s in range(ext_len):
            emit = float(frame[ext[s]])
            val = prev[s]
            if s > 0:
                val = _logsumexp2(val, prev[s - 1])
            if s > 1 and ext[s] != blank_id and ext[s] != ext[s - 2]:
                val = _logsumexp2(val, prev[s - 2])
            if val > NEG_INF / 2:
                curr[s] = val + emit
        prev = curr

    end_score = prev[ext_len - 1]
    if ext_len > 1:
        end_score = _logsumexp2(end_score, prev[ext_len - 2])
    return float(end_score)


def decode_ctc_greedy(
    log_probs: np.ndarray,
    id_to_token: dict[int, str],
    blank_id: int = 0,
) -> str:
    if log_probs.size == 0:
        return ""
    best_ids = np.argmax(log_probs, axis=-1).tolist()
    out: list[str] = []
    prev_id = None
    for idx in best_ids:
        if idx != prev_id and idx != blank_id:
            tok = id_to_token.get(int(idx), "")
            if tok == "|":
                out.append(" ")
            elif tok and not (tok.startswith("<") and tok.endswith(">")):
                out.append(tok)
        prev_id = idx
    return "".join(out).strip()


class TamilCtcTokenizer:
    """Character-level tokenizer matching Hugging Face Wav2Vec2 Tamil vocab.json."""

    def __init__(
        self,
        vocab: dict[str, int],
        word_delim: str = "|",
        blank_token: str = "<pad>",
    ) -> None:
        self.vocab = vocab
        self.id_to_token = {int(v): k for k, v in vocab.items()}
        self.word_delim = word_delim
        self.blank_id = int(vocab.get(blank_token, 0))

    @classmethod
    def from_json(cls, path: Path) -> "TamilCtcTokenizer":
        data = json.loads(path.read_text(encoding="utf-8"))
        for blank in ("<pad>", "<blk>", "<blank>", "[PAD]"):
            if blank in data:
                return cls(data, blank_token=blank)
        return cls(data)

    def encode(self, text: str) -> tuple[int, ...]:
        cleaned = " ".join(text.strip().split())
        ids: list[int] = []
        for ch in cleaned:
            if ch == " ":
                if self.word_delim in self.vocab:
                    ids.append(int(self.vocab[self.word_delim]))
            elif ch in self.vocab:
                ids.append(int(self.vocab[ch]))
        return tuple(ids)


class ConstrainedCtcSongAligner:
    """
    Scores candidate song lines directly against CTC frame log-probabilities.
    Converts log-likelihood margin across candidates into a calibrated 0..1 confidence.
    """

    def __init__(self, blank_id: int = 0, min_confidence: float = 0.45) -> None:
        self.blank_id = blank_id
        self.min_confidence = min_confidence

    def score_candidates(
        self,
        log_probs: np.ndarray,
        candidates: list[CtcLineCandidate],
    ) -> list[CtcScoreResult]:
        if not candidates or log_probs.size == 0:
            return []

        raw_scores: list[tuple[CtcLineCandidate, float, float]] = []
        for cand in candidates:
            if not cand.token_ids:
                continue
            lp = ctc_forward_log_prob(log_probs, cand.token_ids, blank_id=self.blank_id)
            avg_lp = lp / max(1, len(log_probs))
            raw_scores.append((cand, lp, avg_lp))

        if not raw_scores:
            return []

        arr = np.array([s[2] for s in raw_scores], dtype=np.float64)
        scaled = arr * 3.0
        scaled -= np.max(scaled)
        probs = np.exp(scaled)
        probs /= np.sum(probs) + 1e-12

        results = [
            CtcScoreResult(
                candidate=cand,
                log_prob=round(lp, 4),
                avg_log_prob=round(avg_lp, 4),
                confidence=round(float(prob), 4),
            )
            for (cand, lp, avg_lp), prob in zip(raw_scores, probs)
        ]
        results.sort(key=lambda r: r.avg_log_prob, reverse=True)
        return results

    def pick_best(
        self,
        log_probs: np.ndarray,
        candidates: list[CtcLineCandidate],
    ) -> CtcScoreResult | None:
        scored = self.score_candidates(log_probs, candidates)
        if not scored:
            return None
        top = scored[0]
        if top.confidence < self.min_confidence:
            return None
        return top


def default_ctc_model_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models" / "tamil-ctc"
    return Path(__file__).resolve().parent.parent / "models" / "tamil-ctc"


class OnnxCtcAcousticModel:
    """
    Lightweight ONNX Runtime wrapper for Tamil Wav2Vec2 / IndicConformer CTC models.
    Runs with zero PyTorch dependency once exported via `backend/scripts/export_ctc_onnx.py`.
    """

    def __init__(self, model_dir: Path | None = None, cpu_threads: int = 4) -> None:
        self.model_dir = model_dir or default_ctc_model_dir()
        self.cpu_threads = max(1, cpu_threads)
        self._session = None
        self._tokenizer = None
        self._provider = "CPUExecutionProvider"
        self._last_latency_ms = 0

    def model_path(self) -> Path | None:
        for name in ("model.int8.onnx", "model.onnx"):
            cand = self.model_dir / name
            if cand.exists():
                return cand
        return None

    def vocab_path(self) -> Path | None:
        cand = self.model_dir / "vocab.json"
        return cand if cand.exists() else None

    def status(self) -> dict[str, Any]:
        ort_installed = False
        try:
            import onnxruntime

            ort_installed = True
        except ImportError:
            pass

        mp = self.model_path()
        vp = self.vocab_path()
        return {
            "engine": "ctc_forced_aligner",
            "onnxruntime_installed": ort_installed,
            "model_dir": str(self.model_dir),
            "model_present": mp is not None,
            "model_file": mp.name if mp else None,
            "vocab_present": vp is not None,
            "ready": bool(ort_installed and mp and vp),
            "provider": self._provider,
            "last_latency_ms": self._last_latency_ms,
        }

    def load(self) -> None:
        if self._session is not None and self._tokenizer is not None:
            return
        import onnxruntime as ort

        mp = self.model_path()
        vp = self.vocab_path()
        if not mp or not vp:
            raise FileNotFoundError(
                f"Tamil CTC ONNX model not found in {self.model_dir}. Run backend/scripts/export_ctc_onnx.py once to export it."
            )

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = self.cpu_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        available = ort.get_available_providers()
        preferred = [
            p
            for p in (
                "CoreMLExecutionProvider",
                "CUDAExecutionProvider",
                "DmlExecutionProvider",
                "CPUExecutionProvider",
            )
            if p in available
        ]
        if not preferred:
            preferred = ["CPUExecutionProvider"]

        try:
            self._session = ort.InferenceSession(str(mp), sess_options=opts, providers=preferred)
        except Exception:
            self._session = ort.InferenceSession(str(mp), sess_options=opts, providers=["CPUExecutionProvider"])
        self._provider = self._session.get_providers()[0]
        self._tokenizer = TamilCtcTokenizer.from_json(vp)

    def infer_log_probs(self, pcm_16k_float32: np.ndarray) -> np.ndarray:
        self.load()
        t0 = time.perf_counter()

        x = pcm_16k_float32.astype(np.float32)
        std = float(np.std(x))
        if std > 1e-6:
            x = (x - float(np.mean(x))) / std

        inp_name = self._session.get_inputs()[0].name
        logits = self._session.run(None, {inp_name: x[np.newaxis, :]})[0][0]
        self._last_latency_ms = int((time.perf_counter() - t0) * 1000)
        return log_softmax(logits, axis=-1)

    @property
    def tokenizer(self) -> TamilCtcTokenizer:
        self.load()
        assert self._tokenizer is not None
        return self._tokenizer
