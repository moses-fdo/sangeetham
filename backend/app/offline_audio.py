"""
Level 3 Offline Local Audio Capture, VAD Gating, and Whisper int8 Pipeline.

- Zero internet required once the optional model is cached locally.
- Runs on CPU with thread capping (`max(1, cpu_count - 2)`) so HDMI output
  and WebSocket commands never stutter on older church laptops.
- Gracefully reports availability if `sounddevice`, `numpy`, or `faster-whisper`
  are not yet installed in the environment.
"""

from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("sangeetham.offline_audio")

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.1

STEP_SECONDS = 1.4
OVERLAP_SECONDS = 0.5
MAX_WINDOW_SECONDS = 2.4
MIN_SPEECH_RMS = 0.008
SILENCE_HANGOVER_CHUNKS = 2
HIGHPASS_CUTOFF_HZ = 120.0

DEFAULT_BEAM_SIZE = max(1, min(5, int(os.environ.get("SANGEETHAM_WHISPER_BEAM", "1"))))


def apply_highpass_filter(
    pcm: Any, sample_rate: int = SAMPLE_RATE, cutoff_hz: float = HIGHPASS_CUTOFF_HZ
) -> Any:
    import numpy as np

    x = np.asarray(pcm, dtype=np.float32)
    if x.size < 16:
        return x

    x_dc = x - np.mean(x)
    freqs = np.fft.rfftfreq(x_dc.size, d=1.0 / float(sample_rate))
    gain = freqs / np.sqrt(freqs * freqs + cutoff_hz * cutoff_hz)
    y = np.fft.irfft(np.fft.rfft(x_dc) * gain, n=x_dc.size)
    return y.astype(np.float32, copy=False)


def _default_cpu_threads() -> int:
    return min(6, max(1, (os.cpu_count() or 4) - 2))


def _register_nvidia_dlls() -> None:
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    try:
        import site

        roots = [Path(p) for p in site.getsitepackages()]
        if sys.prefix:
            roots.append(Path(sys.prefix) / "Lib" / "site-packages")
        seen = set()
        for root in roots:
            nv_dir = root / "nvidia"
            if not nv_dir.is_dir():
                continue
            for bin_dir in nv_dir.glob("*/bin"):
                b_str = str(bin_dir)
                if b_str not in seen and bin_dir.is_dir():
                    seen.add(b_str)
                    os.add_dll_directory(b_str)
                    os.environ["PATH"] = b_str + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        return


def _detect_compute_device() -> tuple[str, str]:
    env_dev = os.environ.get("SANGEETHAM_WHISPER_DEVICE", "").strip().lower()
    if env_dev == "cpu":
        return ("cpu", "int8")
    try:
        _register_nvidia_dlls()
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return ("cuda", "float16")
    except Exception:
        pass
    return ("cpu", "int8")


def _default_model_size() -> str:
    env_model = os.environ.get("SANGEETHAM_WHISPER_MODEL")
    if env_model:
        return env_model

    base_dirs = (
        [Path(sys.executable).resolve().parent / "models"]
        if getattr(sys, "frozen", False)
        else [Path(__file__).resolve().parent.parent / "models"]
    )
    has_gpu = _detect_compute_device()[0] == "cuda"
    preferred = (
        ["faster-whisper-large-v3-turbo-ct2", "whisper-tamil-medium-ct2"]
        if has_gpu
        else ["whisper-tamil-medium-ct2", "faster-whisper-large-v3-turbo-ct2"]
    )
    for b in base_dirs:
        for name in preferred:
            cand = b / name
            if (cand / "model.bin").exists():
                return str(cand)
    return "small"


def _check_imports() -> dict[str, bool]:
    available: dict[str, bool] = {}
    for mod in ("numpy", "sounddevice", "faster_whisper"):
        try:
            __import__(mod)
            available[mod] = True
        except ImportError:
            available[mod] = False
    return available


def list_input_devices() -> list[dict[str, Any]]:
    try:
        import sounddevice as sd
    except ImportError:
        return []
    devices: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    try:
        hostapis = sd.query_hostapis()
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", f"Input {idx}")).strip()
            if "@System32" in name or name.startswith("Input (@"):
                continue
            if name in seen_names:
                continue
            seen_names.add(name)
            api_idx = int(dev.get("hostapi", 0))
            api_name = str(hostapis[api_idx].get("name", "")) if api_idx < len(hostapis) else ""
            label = f"{name} ({api_name})" if api_name else name
            devices.append(
                {
                    "id": idx,
                    "name": label,
                    "channels": int(dev.get("max_input_channels", 1)),
                    "default_samplerate": float(dev.get("default_samplerate", SAMPLE_RATE)),
                }
            )
    except Exception:
        return []
    return devices


def is_hallucination_loop(text: str) -> bool:
    words = [w for w in text.strip().split() if w]
    if not words:
        return True
    streak = 1
    for i in range(1, len(words)):
        if words[i] == words[i - 1]:
            streak += 1
            if streak >= 3:
                return True
        else:
            streak = 1
    if len(words) >= 6 and len(set(words)) / len(words) < 0.38:
        return True
    return False


class OfflineAudioEngine:
    """Thread-safe local mic capture + energy VAD + lazy faster-whisper int8 ASR."""

    def __init__(
        self,
        model_size: str | None = None,
        cpu_threads: int | None = None,
        language: str = "ta",
        on_transcript: Callable[[str, float], None] | None = None,
        prompt_provider: Callable[[], str] | None = None,
        on_audio_chunk: Callable[[Any], bool] | None = None,
    ) -> None:
        self.model_size = model_size or _default_model_size()
        self.cpu_threads = max(1, cpu_threads or _default_cpu_threads())
        self.language = language
        self.device_index: int | None = None
        self.on_transcript = on_transcript
        self.prompt_provider = prompt_provider
        self.on_audio_chunk = on_audio_chunk
        self.beam_size = DEFAULT_BEAM_SIZE
        self.min_speech_rms = MIN_SPEECH_RMS

        self._running = False
        self._stop_event = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._audio_queue: queue.Queue[Any] = queue.Queue(maxsize=3)
        self._model: Any = None
        self._active_device = "cpu"
        self._active_compute_type = "int8"
        self._last_error: str | None = None
        self._last_transcript = ""
        self._last_action = ""
        self._last_confidence: float | None = None
        self._last_latency_ms = 0
        self._current_rms = 0.0
        self._speech_active = False

    def set_last_result(self, action: str, confidence: float | None = None) -> None:
        self._last_action = action
        self._last_confidence = round(confidence, 4) if confidence is not None else None

    def capabilities(self) -> dict[str, Any]:
        mods = _check_imports()
        ready = all(mods.values())
        display_model = (
            Path(self.model_size).name
            if (os.sep in self.model_size or "/" in self.model_size)
            else self.model_size
        )
        return {
            "ready": ready,
            "modules": mods,
            "model_size": display_model,
            "cpu_threads": self.cpu_threads,
            "language": self.language,
            "device_index": self.device_index,
        }

    def status(self) -> dict[str, Any]:
        caps = self.capabilities()
        return {
            **caps,
            "running": self._running,
            "speech_active": self._speech_active,
            "rms_level": round(self._current_rms, 4),
            "last_transcript": self._last_transcript,
            "last_action": self._last_action,
            "last_confidence": self._last_confidence,
            "last_latency_ms": self._last_latency_ms,
            "last_error": self._last_error,
            "beam_size": self.beam_size,
            "device": self._active_device,
            "compute_type": self._active_compute_type,
        }

    def configure(
        self,
        device_index: int | None = None,
        language: str | None = None,
        model_size: str | None = None,
    ) -> None:
        if device_index is not None:
            self.device_index = device_index
        if language in ("ta", "en", "auto"):
            self.language = language
        if model_size and model_size != self.model_size:
            self.model_size = model_size
            self._model = None

    def start(self) -> tuple[bool, str | None]:
        if self._running:
            return (True, None)
        caps = self.capabilities()
        if not caps["ready"]:
            missing = [k for k, ok in caps["modules"].items() if not ok]
            msg = f"Offline audio extras not installed: {', '.join(missing)}"
            self._last_error = msg
            return (False, msg)

        self._last_error = None
        self._stop_event.clear()
        self._running = True

        self._capture_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._worker_thread = threading.Thread(target=self._inference_loop, daemon=True)
        self._capture_thread.start()
        self._worker_thread.start()
        return (True, None)

    def stop(self) -> None:
        self._stop_event.set()
        self._running = False
        self._speech_active = False
        self._current_rms = 0.0
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                return

    def _capture_loop(self) -> None:
        import numpy as np
        import sounddevice as sd

        block_frames = int(SAMPLE_RATE * BLOCK_SECONDS)
        step_samples = int(SAMPLE_RATE * STEP_SECONDS)
        overlap_samples = int(SAMPLE_RATE * OVERLAP_SECONDS)
        max_window_samples = int(SAMPLE_RATE * MAX_WINDOW_SECONDS)
        buffer: list[Any] = []
        buffered_samples = 0
        tail_overlap: Any = None
        speech_seen = False
        silence_blocks = 0

        try:
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=block_frames,
                device=self.device_index,
            ) as stream:
                while not self._stop_event.is_set():
                    data, _overflowed = stream.read(block_frames)
                    mono = data[:, 0].copy()
                    rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
                    self._current_rms = rms

                    if rms >= self.min_speech_rms:
                        speech_seen = True
                        self._speech_active = True
                        silence_blocks = 0
                        buffer.append(mono)
                        buffered_samples += mono.size
                    elif speech_seen:
                        silence_blocks += 1
                        buffer.append(mono)
                        buffered_samples += mono.size
                        if silence_blocks >= SILENCE_HANGOVER_CHUNKS:
                            self._speech_active = False
                    else:
                        self._speech_active = False

                    should_flush = speech_seen and (
                        buffered_samples >= step_samples
                        or silence_blocks >= SILENCE_HANGOVER_CHUNKS
                    )
                    if not (should_flush and buffer):
                        continue

                    fresh = np.concatenate(buffer, axis=0)
                    ended_by_silence = silence_blocks >= SILENCE_HANGOVER_CHUNKS
                    buffer.clear()
                    buffered_samples = 0
                    speech_seen = False
                    silence_blocks = 0

                    if tail_overlap is not None and tail_overlap.size:
                        chunk = np.concatenate([tail_overlap, fresh], axis=0)
                    else:
                        chunk = fresh
                    if chunk.size > max_window_samples:
                        chunk = chunk[-max_window_samples:]

                    if ended_by_silence:
                        tail_overlap = None
                    else:
                        tail_overlap = (
                            chunk[-overlap_samples:].copy()
                            if chunk.size > overlap_samples
                            else chunk.copy()
                        )

                    if chunk.size < int(SAMPLE_RATE * 0.5):
                        continue

                    if self._audio_queue.full():
                        try:
                            self._audio_queue.get_nowait()
                        except queue.Empty:
                            pass
                    self._audio_queue.put_nowait(chunk)
        except Exception as exc:
            self._last_error = f"Mic capture error: {exc}"
            self._running = False

    def _load_model(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            dev, ctype = _detect_compute_device()
            if dev == "cuda":
                try:
                    import numpy as np

                    self._model = WhisperModel(
                        self.model_size,
                        device="cuda",
                        compute_type=ctype,
                    )
                    self._active_device = "cuda"
                    self._active_compute_type = ctype
                    if not os.environ.get("SANGEETHAM_WHISPER_BEAM"):
                        self.beam_size = 3
                    try:
                        list(
                            self._model.transcribe(
                                np.zeros(SAMPLE_RATE, dtype=np.float32),
                                language="ta",
                                beam_size=1,
                                vad_filter=False,
                            )[0]
                        )
                    except Exception as exc:
                        logger.debug("CUDA warmup failed (%s): %s", ctype, exc)
                    return self._model
                except Exception as exc:
                    logger.debug("CUDA Whisper init failed (%s), falling back to CPU: %s", ctype, exc)

            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=self.cpu_threads,
            )
            self._active_device = "cpu"
            self._active_compute_type = "int8"
        return self._model

    def _inference_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.3)
            except queue.Empty:
                continue

            t0 = time.perf_counter()
            try:
                import numpy as np

                if float(np.max(np.abs(chunk))) < 0.015:
                    continue

                chunk = apply_highpass_filter(chunk, sample_rate=SAMPLE_RATE)

                if self.on_audio_chunk is not None:
                    try:
                        if self.on_audio_chunk(chunk):
                            continue
                    except Exception as ctc_exc:
                        self._last_error = f"CTC aligner fallback: {ctc_exc}"

                model = self._load_model()
                lang_arg = None if self.language == "auto" else self.language

                segments, _info = model.transcribe(
                    chunk,
                    language=lang_arg,
                    beam_size=self.beam_size,
                    vad_filter=True,
                    vad_parameters={
                        "threshold": 0.35,
                        "min_silence_duration_ms": 350,
                        "speech_pad_ms": 250,
                    },
                    condition_on_previous_text=False,
                    repetition_penalty=1.18,
                    no_repeat_ngram_size=3,
                    compression_ratio_threshold=2.0,
                    no_speech_threshold=0.6,
                    log_prob_threshold=-0.95,
                    temperature=0.0,
                )

                parts: list[str] = []
                for seg in segments:
                    txt = (seg.text or "").strip()
                    if not txt:
                        continue
                    no_sp = getattr(seg, "no_speech_prob", 0.0)
                    avg_lp = getattr(seg, "avg_logprob", 0.0)
                    comp = getattr(seg, "compression_ratio", 0.0)
                    if comp and comp > 2.1:
                        continue
                    if no_sp > 0.6 and avg_lp < -0.9:
                        continue
                    if is_hallucination_loop(txt):
                        continue
                    parts.append(txt)

                text = " ".join(parts).strip()
                self._last_latency_ms = int((time.perf_counter() - t0) * 1000)
                if text and not is_hallucination_loop(text):
                    self._last_transcript = text
                    if self.on_transcript:
                        self.on_transcript(text, 0.8)
            except Exception as exc:
                self._last_error = f"Offline ASR error: {exc}"
                time.sleep(0.5)
