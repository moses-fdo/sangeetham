"""
Optional Sarvam AI (`saarika`) Cloud Speech-to-Text Adapter.

Provides the highest real-world accuracy for conversational Tamil + Tanglish
code-switching on budget laptops with Wi-Fi. Completely optional — Sangeetham stays
100% offline-safe via local CTC Forced Alignment + Whisper when no key is set.
"""

from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import urllib.request
import wave
from typing import Any

import numpy as np


def pcm_float32_to_wav_bytes(pcm: np.ndarray, sample_rate: int = 16000) -> bytes:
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
    file_bytes: bytes,
    filename: str,
    fields: dict[str, str],
) -> tuple[bytes, str]:
    boundary = "----SangeethamSarvamBoundary7MA4YWxkTrZu0gW"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode(
                "utf-8"
            )
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'
            f"\r\nContent-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class SarvamCloudAsr:
    """Zero-dependency REST client for Sarvam AI Speech-to-Text (`saaras:v4`)."""

    ENDPOINT = "https://api.sarvam.ai/speech-to-text"

    def __init__(
        self,
        api_key: str | None = None,
        language_code: str = "ta-IN",
        model: str = "saaras:v4",
    ) -> None:
        self.api_key = (api_key or os.environ.get("SARVAM_API_KEY", "")).strip()
        self.language_code = language_code
        self.model = model
        self.enabled = False
        self.last_latency_ms = 0
        self.last_error: str | None = None

    def configure(
        self,
        enabled: bool | None = None,
        api_key: str | None = None,
        language_code: str | None = None,
    ) -> None:
        if api_key is not None:
            self.api_key = api_key.strip()
        if language_code in ("ta-IN", "en-IN", "unknown"):
            self.language_code = language_code
        if enabled is not None:
            self.enabled = bool(enabled and self.api_key)

    def status(self) -> dict[str, Any]:
        return {
            "provider": "sarvam_ai",
            "model": self.model,
            "configured": bool(self.api_key),
            "enabled": bool(self.enabled and self.api_key),
            "language_code": self.language_code,
            "last_latency_ms": self.last_latency_ms,
            "last_error": self.last_error,
        }

    def transcribe(
        self,
        pcm_16k: np.ndarray,
        sample_rate: int = 16000,
        keyterms: list[str] | None = None,
    ) -> str:
        if not self.api_key:
            raise RuntimeError("Sarvam AI API key not configured.")
        t0 = time.perf_counter()
        wav_bytes = pcm_float32_to_wav_bytes(pcm_16k, sample_rate=sample_rate)
        fields: dict[str, str] = {
            "language_code": self.language_code,
            "model": self.model,
        }
        if self.model.startswith("saaras:"):
            fields["mode"] = "transcribe"
        if keyterms and self.model == "saaras:v4":
            cleaned: list[str] = []
            for term in keyterms:
                t = str(term).strip()[:64]
                if t and t not in cleaned:
                    cleaned.append(t)
                if len(cleaned) >= 50:
                    break
            if cleaned:
                fields["keyterms"] = json.dumps(cleaned, ensure_ascii=False)
        body, content_type = _encode_multipart(wav_bytes, "chunk.wav", fields)
        req = urllib.request.Request(
            self.ENDPOINT,
            data=body,
            method="POST",
            headers={
                "api-subscription-key": self.api_key,
                "Content-Type": content_type,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self.last_latency_ms = int((time.perf_counter() - t0) * 1000)
            self.last_error = None
            return str(data.get("transcript") or "").strip()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:180]
            self.last_error = f"Sarvam HTTP {exc.code}: {detail}"
            raise RuntimeError(self.last_error) from exc
        except Exception as exc:
            self.last_error = f"Sarvam error: {exc}"
            raise RuntimeError(self.last_error) from exc
