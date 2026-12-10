"""Persistent faster-whisper transcription service.

Loads the model ONCE (or on explicit reload). Both file and mic paths use
the same instance so model construction is never repeated per-chunk.

Emits segments incrementally: faster-whisper's transcribe() returns a
generator; each segment is delivered as soon as it is decoded.
"""
from __future__ import annotations

import logging
import os
import tempfile
import time
import wave
from typing import Callable, Iterator, List, Optional

log = logging.getLogger(__name__)


SegmentDict = dict   # {"start": float, "end": float, "text": str}


class TranscriptionService:
    """Owns the WhisperModel instance for the application lifetime."""

    def __init__(
        self,
        model_name: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        allow_remote: bool = True,
    ):
        self._model_name = model_name
        self._device = device
        self._compute_type = compute_type
        self._allow_remote = allow_remote
        self._model = None
        self._load_ms: float = 0.0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def ensure_loaded(self) -> None:
        if self._model is not None:
            return
        from faster_whisper import WhisperModel
        t0 = time.perf_counter()
        log.info("Loading WhisperModel %s on %s (%s)...",
                 self._model_name, self._device, self._compute_type)
        self._model = WhisperModel(
            self._model_name, device=self._device, compute_type=self._compute_type,
        )
        self._load_ms = (time.perf_counter() - t0) * 1000
        log.info("WhisperModel loaded in %.0f ms", self._load_ms)

    def close(self) -> None:
        self._model = None

    @property
    def load_ms(self) -> float:
        return self._load_ms

    # ------------------------------------------------------------------
    # File transcription (whole file, streamed segments)
    # ------------------------------------------------------------------
    def transcribe_file(
        self,
        filename: str,
        language: Optional[str] = "en",
        on_segment: Optional[Callable[[SegmentDict], None]] = None,
    ) -> List[SegmentDict]:
        """Transcribe a file. `on_segment` is called for each decoded segment
        as it is produced; the returned list contains all of them."""
        self.ensure_loaded()
        segments, _info = self._model.transcribe(
            filename, language=language or None, vad_filter=True,
        )
        out: List[SegmentDict] = []
        for s in segments:
            seg = {"start": float(s.start), "end": float(s.end), "text": s.text}
            out.append(seg)
            if on_segment is not None:
                try:
                    on_segment(seg)
                except Exception:
                    log.exception("on_segment callback raised")
        return out

    # ------------------------------------------------------------------
    # PCM buffer transcription (mic path — bytes are 16kHz mono int16)
    # ------------------------------------------------------------------
    def transcribe_pcm(
        self,
        pcm: bytes,
        sample_rate: int = 16000,
        language: Optional[str] = "en",
        on_segment: Optional[Callable[[SegmentDict], None]] = None,
    ) -> List[SegmentDict]:
        """Transcribe raw PCM. Writes to a temp WAV (faster-whisper expects
        a path); deletes the file immediately after."""
        self.ensure_loaded()

        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            with wave.open(path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)   # int16
                wf.setframerate(sample_rate)
                wf.writeframes(pcm)

            segments, _info = self._model.transcribe(
                path, language=language or None, vad_filter=False,
            )
            # vad_filter=False here because we already VAD-gated upstream;
            # re-filtering would drop legitimate short speech.

            out: List[SegmentDict] = []
            for s in segments:
                seg = {"start": float(s.start), "end": float(s.end), "text": s.text}
                out.append(seg)
                if on_segment is not None:
                    try:
                        on_segment(seg)
                    except Exception:
                        log.exception("on_segment callback raised")
            return out
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass


# ----------------------------------------------------------------------
# Module-level singleton — used by detection_worker and demo script.
# ----------------------------------------------------------------------
_shared_service: Optional[TranscriptionService] = None


def get_service() -> TranscriptionService:
    global _shared_service
    if _shared_service is None:
        _shared_service = TranscriptionService()
    return _shared_service