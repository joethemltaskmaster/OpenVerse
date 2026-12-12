"""Persistent faster-whisper transcription service.

Constructed with a BackendDecision — the service executes that decision.
It does not read environment variables or probe hardware. Backend
resolution is the responsibility of ``backend_resolver.resolve_backend``.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import wave
from typing import Callable, List, Optional

from transcription.backend_resolver import BackendDecision

log = logging.getLogger(__name__)

SegmentDict = dict


class TranscriptionService:
    def __init__(
        self,
        decision: BackendDecision,
        model_name: str = "small",
        remote_token: Optional[str] = None,
    ):
        self._decision = decision
        self._model_name = model_name
        self._remote_token = remote_token or os.environ.get(
            "OPENVERSE_COLAB_TOKEN", ""
        ).strip()
        self._model = None
        self._load_ms: float = 0.0

    # ------------------------------------------------------------------
    @property
    def decision(self) -> BackendDecision:
        return self._decision

    @property
    def device(self) -> str:
        return self._decision.device

    @property
    def compute_type(self) -> Optional[str]:
        return self._decision.compute_type

    @property
    def load_ms(self) -> float:
        return self._load_ms

    # ------------------------------------------------------------------
    def ensure_loaded(self) -> None:
        """Load the local model once. Remote requires no local load."""
        if self._decision.device == "remote":
            return
        if self._model is not None:
            return

        from faster_whisper import WhisperModel
        t0 = time.perf_counter()
        log.info(
            "Loading WhisperModel %s on %s (%s)...",
            self._model_name, self._decision.device, self._decision.compute_type,
        )
        try:
            self._model = WhisperModel(
                self._model_name,
                device=self._decision.device,
                compute_type=self._decision.compute_type or "int8",
            )
        except Exception as exc:
            log.exception(
                "WhisperModel load failed (device=%s, compute=%s)",
                self._decision.device, self._decision.compute_type,
            )
            raise
        self._load_ms = (time.perf_counter() - t0) * 1000
        log.info("WhisperModel loaded in %.0f ms", self._load_ms)

    def close(self) -> None:
        self._model = None

    # ------------------------------------------------------------------
    def transcribe_file(
        self,
        filename: str,
        language: Optional[str] = "en",
        on_segment: Optional[Callable[[SegmentDict], None]] = None,
    ) -> List[SegmentDict]:
        if self._decision.device == "remote":
            return self._transcribe_remote(filename, language, on_segment)

        self.ensure_loaded()
        return self._transcribe_local(filename, language, on_segment)

    def transcribe_pcm(
        self,
        pcm: bytes,
        sample_rate: int = 16000,
        language: Optional[str] = "en",
        on_segment: Optional[Callable[[SegmentDict], None]] = None,
    ) -> List[SegmentDict]:
        if self._decision.device == "remote":
            # Remote path expects a file; write to temp WAV.
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            try:
                with wave.open(path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(pcm)
                return self._transcribe_remote(path, language, on_segment)
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass

        self.ensure_loaded()
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            with wave.open(path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(pcm)
            segments, _info = self._model.transcribe(
                path, language=language or None, vad_filter=False,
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
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # ------------------------------------------------------------------
    def _transcribe_local(
        self,
        filename: str,
        language: Optional[str],
        on_segment: Optional[Callable[[SegmentDict], None]],
    ) -> List[SegmentDict]:
        segments, _info = self._model.transcribe(
            filename, language=language or None, vad_filter=False,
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

    def _transcribe_remote(
        self,
        filename: str,
        language: Optional[str],
        on_segment: Optional[Callable[[SegmentDict], None]],
    ) -> List[SegmentDict]:
        import requests
        url = self._decision.remote_url
        if not url:
            raise RuntimeError("Remote transcription requested but no URL set.")

        headers = {"Authorization": f"Bearer {self._remote_token}"}
        r = requests.get(f"{url}/health", headers=headers, timeout=5)
        if r.status_code == 401:
            raise PermissionError(
                "Remote server rejected the token "
                "(stale OPENVERSE_COLAB_TOKEN?)"
            )
        r.raise_for_status()

        segs: List[SegmentDict] = []
        done = False
        with open(filename, "rb") as f:
            with requests.post(
                f"{url}/transcribe",
                headers=headers,
                files={"file": f},
                data={"language": language or ""},
                stream=True,
                timeout=(10, 120),
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    msg = json.loads(line)
                    kind = msg.get("type")
                    if kind == "segment":
                        seg = {
                            "start": float(msg["start"]),
                            "end": float(msg["end"]),
                            "text": msg["text"],
                        }
                        segs.append(seg)
                        if on_segment is not None:
                            try:
                                on_segment(seg)
                            except Exception:
                                log.exception("on_segment callback raised")
                    elif kind == "error":
                        raise RuntimeError(
                            f"server error: {msg['message']}"
                        )
                    elif kind == "done":
                        done = True
        if not done:
            raise RuntimeError(
                "stream ended before server finished (connection dropped?)"
            )
        return segs


# ----------------------------------------------------------------------
# Singleton — set once by main.py after resolve_backend()
# ----------------------------------------------------------------------
_shared_service: Optional[TranscriptionService] = None


def set_service(service: TranscriptionService) -> None:
    global _shared_service
    _shared_service = service


def get_service() -> TranscriptionService:
    if _shared_service is None:
        raise RuntimeError(
            "TranscriptionService not configured. Call set_service() first."
        )
    return _shared_service


def transcribe_audio(
    filename: str,
    language: str = "en",
    on_segment: Optional[Callable[[SegmentDict], None]] = None,
) -> List[SegmentDict]:
    """Compatibility wrapper. Delegates to the configured service.

    Does NOT initiate a new backend resolution; the decision was made at
    startup and the service executes it.
    """
    return get_service().transcribe_file(
        filename, language=language, on_segment=on_segment,
    )