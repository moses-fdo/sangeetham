"""
Sarvam AI (`saaras:v4`) Live Audio Capture & Transcription Engine for Sangeetham.

Pure Sarvam setup (zero local Whisper / CTC / ONNX models):
- Captures 16 kHz mono audio from the selected OS microphone via `sounddevice`.
- Applies a fast vectorized 120 Hz rFFT high-pass filter + RMS silence gate so
  only real speech/singing is sent to Sarvam (minimizes credit usage).
- Supports dynamic `keyterms` biasing (50 exact Tamil Bible book names in Bible/Standby
  mode; up to 50 unique words from the active song/playlist in Song mode).
- Stores API key strictly in local SQLite `app_settings` (never exposed on GET).
"""

from __future__ import annotations

import collections
import io
import json
import queue
import threading
import time
import urllib.error
import urllib.request
import wave
from typing import Any, Callable

import numpy as np

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.1

STEP_SECONDS = 2.6
OVERLAP_SECONDS = 1.0
MAX_WINDOW_SECONDS = 4.2
MIN_SPEECH_RMS = 0.004
MIN_CHUNK_PEAK = 0.012
MIN_CHUNK_SECONDS = 1.1
SILENCE_HANGOVER_CHUNKS = 8
HIGHPASS_CUTOFF_HZ = 120.0
PRE_ROLL_CHUNKS = 3
RATE_INR_PER_MIN = 0.49
GST_MULTIPLIER = 1.18

SARVAM_ENDPOINT = "https://api.sarvam.ai/speech-to-text"
SARVAM_MODEL = "saaras:v4"


def apply_highpass_filter(
    pcm: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    cutoff_hz: float = HIGHPASS_CUTOFF_HZ,
) -> np.ndarray:
    x = np.asarray(pcm, dtype=np.float32)
    if x.size < 16:
        return x
    x_dc = x - np.mean(x)
    freqs = np.fft.rfftfreq(x_dc.size, d=1.0 / float(sample_rate))
    gain = freqs / np.sqrt(freqs * freqs + cutoff_hz * cutoff_hz)
    y = np.fft.irfft(np.fft.rfft(x_dc) * gain, n=x_dc.size)
    return y.astype(np.float32, copy=False)


def apply_auto_gain(
    pcm: np.ndarray, target_rms: float = 0.10, max_gain: float = 10.0
) -> np.ndarray:
    x = np.asarray(pcm, dtype=np.float32)
    if x.size == 0:
        return x
    rms = float(np.sqrt(np.mean(np.square(x))))
    if rms < 0.002:
        return x
    gain = min(max_gain, target_rms / rms)
    return np.clip(x * gain, -0.98, 0.98).astype(np.float32, copy=False)


def pcm_float32_to_wav_bytes(
    pcm: np.ndarray, sample_rate: int = SAMPLE_RATE
) -> bytes:
    clipped = np.clip(pcm, -1.0, 1.0)
    int16 = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(int16.tobytes())
    return buf.getvalue()


def _encode_multipart(
    file_bytes: bytes, filename: str, fields: dict[str, str]
) -> tuple[bytes, str]:
    boundary = "----SangeethamSarvamBoundary7MA4YWxkTrZu0gW"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n"
                f"{v}\r\n"
            ).encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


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


def transcribe_with_sarvam(
    pcm_16k: np.ndarray,
    api_key: str,
    language_code: str = "ta-IN",
    model: str = SARVAM_MODEL,
    keyterms: list[str] | None = None,
    timeout: float = 8.0,
) -> str:
    if not api_key:
        raise RuntimeError("Sarvam AI API key not set. Open Settings and paste your key.")
    wav_bytes = pcm_float32_to_wav_bytes(pcm_16k, sample_rate=SAMPLE_RATE)
    fields: dict[str, str] = {
        "language_code": language_code,
        "model": model,
    }
    if model.startswith("saaras:"):
        fields["mode"] = "transcribe"
    if keyterms and model == "saaras:v4":
        cleaned: list[str] = []
        seen_kt: set[str] = set()
        for term in keyterms:
            # Sarvam rejects comma- or semicolon-separated values inside a keyterm (HTTP 400)
            raw_term = str(term).replace(";", ",").strip()
            for part in raw_term.split(","):
                t = part.strip(" .,;:!?\"'()[]{}")[:64]
                if t and t not in seen_kt:
                    cleaned.append(t)
                    seen_kt.add(t)
                if len(cleaned) >= 50:
                    break
            if len(cleaned) >= 50:
                break
        if cleaned:
            fields["keyterms"] = json.dumps(cleaned, ensure_ascii=False)
    body, content_type = _encode_multipart(wav_bytes, "chunk.wav", fields)
    req = urllib.request.Request(
        SARVAM_ENDPOINT,
        data=body,
        method="POST",
        headers={
            "api-subscription-key": api_key,
            "Content-Type": content_type,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data.get("transcript") or "").strip()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:200]
        raise RuntimeError(f"Sarvam HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise RuntimeError(f"Sarvam request failed: {exc}") from exc


class SarvamAudioEngine:
    """Thread-safe local mic capture + 120 Hz HPF + RMS gate + Sarvam AI saaras:v4."""

    def __init__(
        self,
        api_key: str = "",
        language_code: str = "ta-IN",
        on_transcript: Callable[[str, float], None] | None = None,
        keyterms_provider: Callable[[], list[str]] | None = None,
        language_provider: Callable[[], str] | None = None,
        on_telemetry: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.language_code = (
            language_code if language_code in ("ta-IN", "en-IN", "unknown") else "ta-IN"
        )
        self.device_index: int | None = None
        self.model = SARVAM_MODEL
        self.on_transcript = on_transcript
        self.keyterms_provider = keyterms_provider
        self.language_provider = language_provider
        self.on_telemetry = on_telemetry

        self._running = False
        self._stop_event = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=2)

        self._current_rms = 0.0
        self._noise_floor = 0.0025
        self._speech_active = False
        self._last_transcript = ""
        self._last_combined = ""
        self._last_action = ""
        self._last_confidence: float | None = None
        self._last_latency_ms = 0
        self._last_error: str | None = None
        self._audio_seconds_sent = 0.0
        self._budget_inr = 0.0
        self._last_telemetry_at = 0.0

    def set_last_result(
        self, action: str, confidence: float | None = None, combined_phrase: str | None = None
    ) -> None:
        self._last_action = action
        self._last_confidence = round(confidence, 4) if confidence is not None else None
        if combined_phrase is not None:
            self._last_combined = combined_phrase

    def _emit_telemetry(self, force: bool = False) -> None:
        if not self.on_telemetry:
            return
        now = time.monotonic()
        if not force and now - self._last_telemetry_at < 0.14:
            return
        self._last_telemetry_at = now
        try:
            self.on_telemetry(self.status())
        except Exception:
            return

    def est_cost_inr(self) -> float:
        return (self._audio_seconds_sent / 60.0) * RATE_INR_PER_MIN * GST_MULTIPLIER

    def configure(
        self,
        device_index: int | None = None,
        language_code: str | None = None,
        api_key: str | None = None,
        budget_inr: float | None = None,
    ) -> None:
        if device_index is not None:
            self.device_index = device_index
        if language_code in ("ta-IN", "en-IN", "unknown"):
            self.language_code = language_code
        if api_key is not None:
            self.api_key = api_key.strip()
            if self.api_key:
                self._last_error = None
        if budget_inr is not None and budget_inr >= 0:
            self._budget_inr = float(budget_inr)

    def reset_usage(self) -> None:
        self._audio_seconds_sent = 0.0
        self._emit_telemetry(force=True)

    def status(self) -> dict[str, Any]:
        cost = self.est_cost_inr()
        budget_pct = (cost / self._budget_inr) * 100.0 if self._budget_inr > 0 else 0.0
        return {
            "engine": "sarvam_ai",
            "model": self.model,
            "configured": bool(self.api_key),
            "ready": bool(self.api_key),
            "running": self._running,
            "speech_active": self._speech_active,
            "language_code": self.language_code,
            "device_index": self.device_index,
            "rms_level": round(self._current_rms, 4),
            "noise_floor": round(self._noise_floor, 4),
            "last_transcript": self._last_transcript,
            "last_combined": self._last_combined,
            "last_action": self._last_action,
            "last_confidence": self._last_confidence,
            "last_latency_ms": self._last_latency_ms,
            "last_error": self._last_error,
            "audio_seconds_sent": round(self._audio_seconds_sent, 1),
            "est_cost_inr": round(cost, 2),
            "budget_inr": round(self._budget_inr, 2),
            "budget_pct": round(budget_pct, 1),
        }

    def run_mic_check(self, duration_seconds: float = 2.5) -> dict[str, Any]:
        try:
            import sounddevice as sd

            samples = int(SAMPLE_RATE * max(0.8, min(4.0, duration_seconds)))
            audio = sd.rec(
                samples,
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=self.device_index,
            )
            sd.wait()
            x = audio[:, 0]
            rms = float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0
            peak = float(np.max(np.abs(x))) if x.size else 0.0
            if peak >= 0.96:
                verdict = "CLIPPING"
                hint = "Lower mic gain on your mixer or Windows Input volume."
            elif rms < 0.005 or peak < 0.02:
                verdict = "TOO_QUIET"
                hint = "Select your close mic or raise Windows Input volume to 90–100%."
            elif self._noise_floor > 0.015 and rms < self._noise_floor * 2.0:
                verdict = "NOISY"
                hint = "High background noise. Move closer to the mic or use a mixer feed."
            else:
                verdict = "GOOD"
                hint = "Clean, healthy signal for Sarvam saaras:v4."
            return {
                "ok": True,
                "verdict": verdict,
                "hint": hint,
                "rms": round(rms, 4),
                "peak": round(peak, 4),
                "device_index": self.device_index,
            }
        except Exception as exc:
            return {
                "ok": False,
                "verdict": "ERROR",
                "hint": str(exc),
                "rms": 0.0,
                "peak": 0.0,
            }

    def start(self) -> tuple[bool, str | None]:
        if self._running:
            return (True, None)
        if not self.api_key:
            msg = "Sarvam AI API key is not set. Open Settings and save your key."
            self._last_error = msg
            return (False, msg)
        try:
            import sounddevice  # noqa: F401
        except ImportError:
            msg = "sounddevice is not installed for microphone capture."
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
                break
        current = threading.current_thread()
        for t in (getattr(self, "_capture_thread", None), getattr(self, "_worker_thread", None)):
            if t is not None and t.is_alive() and t is not current:
                t.join(timeout=1.5)

    def _capture_loop(self) -> None:
        import sounddevice as sd

        block_frames = int(SAMPLE_RATE * BLOCK_SECONDS)
        step_samples = int(SAMPLE_RATE * STEP_SECONDS)
        overlap_samples = int(SAMPLE_RATE * OVERLAP_SECONDS)
        max_window_samples = int(SAMPLE_RATE * MAX_WINDOW_SECONDS)
        min_chunk_samples = int(SAMPLE_RATE * MIN_CHUNK_SECONDS)

        buffer: list[np.ndarray] = []
        pre_roll: collections.deque[np.ndarray] = collections.deque(maxlen=PRE_ROLL_CHUNKS)
        buffered_samples = 0
        tail_overlap: np.ndarray | None = None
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

                    if not speech_seen and rms < self._noise_floor * 2.4:
                        self._noise_floor = (
                            0.96 * self._noise_floor + 0.04 * max(0.0005, rms)
                        )
                    gate = max(0.0035, min(0.028, self._noise_floor * 2.3))

                    if rms >= gate:
                        if not speech_seen and pre_roll:
                            for pr in pre_roll:
                                buffer.append(pr)
                                buffered_samples += pr.size
                            pre_roll.clear()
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
                        pre_roll.append(mono)

                    self._emit_telemetry(force=False)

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

                    chunk = (
                        np.concatenate([tail_overlap, fresh], axis=0)
                        if tail_overlap is not None and tail_overlap.size
                        else fresh
                    )
                    if chunk.size > max_window_samples:
                        chunk = chunk[-max_window_samples:]

                    tail_overlap = (
                        None
                        if ended_by_silence
                        else (
                            chunk[-overlap_samples:].copy()
                            if chunk.size > overlap_samples
                            else chunk.copy()
                        )
                    )

                    if chunk.size < min_chunk_samples:
                        continue
                    if float(np.max(np.abs(chunk))) < MIN_CHUNK_PEAK:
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
            self._emit_telemetry(force=True)

    def _inference_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.25)
            except queue.Empty:
                continue

            t0 = time.perf_counter()
            if self._budget_inr > 0 and self.est_cost_inr() >= self._budget_inr:
                self._last_error = f"Service budget cap reached (₹{self._budget_inr:.0f}). Auto-paused."
                self.stop()
                self._emit_telemetry(force=True)
                return

            try:
                cleaned = apply_highpass_filter(chunk, sample_rate=SAMPLE_RATE)
                cleaned = apply_auto_gain(cleaned)
                keyterms = self.keyterms_provider() if self.keyterms_provider else None
                lang = self.language_provider() if self.language_provider else self.language_code
                text = transcribe_with_sarvam(
                    cleaned,
                    api_key=self.api_key,
                    language_code=lang,
                    model=self.model,
                    keyterms=keyterms,
                )
                self._last_latency_ms = int((time.perf_counter() - t0) * 1000)
                self._audio_seconds_sent += cleaned.size / float(SAMPLE_RATE)
                self._last_error = None
                if text:
                    self._last_transcript = text
                    if self.on_transcript:
                        self.on_transcript(text, 0.92)
                self._emit_telemetry(force=True)
            except Exception as exc:
                self._last_error = str(exc)
                self._emit_telemetry(force=True)
                time.sleep(0.3)
