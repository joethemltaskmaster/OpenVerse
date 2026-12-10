"""Voice Activity Detection using WebRTC VAD (webrtcvad package).

Provides:
- Frame-by-frame speech/silence classification
- Speech-segment accumulation with configurable min duration, silence
  threshold, and pre-roll buffer
- Emits completed speech segments as bytes for downstream transcription

Requires:  pip install webrtcvad

Design:
    Audio is fed in fixed-size frames (20ms at 16kHz = 320 samples = 640 bytes).
    WebRTC VAD classifies each frame as speech or silence.
    A SpeechAccumulator buffers frames, closing a segment after N consecutive
    silent frames (default 700ms) and passing it forward. A short pre-roll
    of recent frames is prepended so the leading consonant is not lost.
"""
from __future__ import annotations

import collections
import logging
from dataclasses import dataclass
from typing import Callable, Optional

log = logging.getLogger(__name__)

# WebRTC VAD supports 8, 16, 32, 48 kHz. We standardise on 16 kHz because:
#   1. Whisper's internal sample rate is 16 kHz (no resampling needed)
#   2. It halves CPU vs 32 kHz for the same accuracy
SAMPLE_RATE = 16000
# WebRTC VAD supports 10, 20, 30 ms frame durations. 20 ms is the balance
# used by most production systems.
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000      # = 320 samples
FRAME_BYTES = FRAME_SAMPLES * 2                     # = 640 bytes (int16)


@dataclass
class VADConfig:
    """Tunables for the speech detector."""
    aggressiveness: int = 2              # 0–3; higher = more aggressive speech/silence split
    min_speech_ms: int = 200             # segments shorter than this are discarded as noise
    silence_trigger_ms: int = 700        # N consecutive silent frames close a segment
    pre_roll_ms: int = 300               # audio retained before speech onset
    max_segment_ms: int = 12000          # force-close very long speech (avoids unbounded buffers)


class VoiceActivityDetector:
    """Wraps webrtcvad with per-frame classification. Stateless.

    Call `is_speech(frame)` for each 20ms PCM frame.
    """

    def __init__(self, aggressiveness: int = 2):
        if not 0 <= aggressiveness <= 3:
            raise ValueError("aggressiveness must be 0..3")
        import webrtcvad
        self._vad = webrtcvad.Vad(aggressiveness)

    def is_speech(self, frame: bytes) -> bool:
        if len(frame) != FRAME_BYTES:
            raise ValueError(
                f"Frame must be exactly {FRAME_BYTES} bytes "
                f"(got {len(frame)})"
            )
        return self._vad.is_speech(frame, SAMPLE_RATE)


class SpeechAccumulator:
    """Stateful buffer that closes completed speech segments.

    Feed PCM frames via `feed()`. When a segment completes (based on
    VADConfig.silence_trigger_ms of trailing silence, or max_segment_ms
    of total length), `on_segment` is called with the PCM bytes.
    """

    def __init__(
        self,
        config: Optional[VADConfig] = None,
        on_segment: Optional[Callable[[bytes], None]] = None,
    ):
        self._config = config or VADConfig()
        self._on_segment = on_segment

        self._vad = VoiceActivityDetector(self._config.aggressiveness)

        pre_roll_frames = self._config.pre_roll_ms // FRAME_MS
        self._pre_roll: collections.deque[bytes] = collections.deque(
            maxlen=pre_roll_frames
        )

        self._active: list[bytes] = []
        self._active_speech_bytes = 0
        self._silent_tail_frames = 0
        self._speech_started = False

        # Reusable scratch buffers
        self._frame_buffer = b""

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def feed(self, chunk: bytes) -> None:
        """Feed arbitrary-length PCM. Internally buffers to frame size."""
        self._frame_buffer += chunk
        while len(self._frame_buffer) >= FRAME_BYTES:
            frame = self._frame_buffer[:FRAME_BYTES]
            self._frame_buffer = self._frame_buffer[FRAME_BYTES:]
            self._process_frame(frame)

    def flush(self) -> None:
        """Force-close any in-progress segment (e.g. on stream end)."""
        if self._speech_started:
            self._close_segment()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _process_frame(self, frame: bytes) -> None:
        speech = self._vad.is_speech(frame)

        if speech:
            if not self._speech_started:
                # Prepend pre-roll for context
                self._active = list(self._pre_roll)
                self._active_speech_bytes = 0
                self._speech_started = True
                self._pre_roll.clear()
            self._active.append(frame)
            self._active_speech_bytes += FRAME_BYTES
            self._silent_tail_frames = 0
        else:
            if self._speech_started:
                self._active.append(frame)
                self._silent_tail_frames += 1
                if self._silent_tail_frames * FRAME_MS >= self._config.silence_trigger_ms:
                    self._close_segment()
            else:
                self._pre_roll.append(frame)

        # Force-close on overrun
        if self._speech_started:
            total_ms = len(self._active) * FRAME_MS
            if total_ms >= self._config.max_segment_ms:
                self._close_segment()

    def _close_segment(self) -> None:
        audio = b"".join(self._active)
        speech_ms = self._active_speech_bytes // (SAMPLE_RATE * 2 // 1000)
        self._active = []
        self._active_speech_bytes = 0
        self._silent_tail_frames = 0
        self._speech_started = False

        if speech_ms < self._config.min_speech_ms:
            log.debug(
                "Discarded short segment: %dms speech (<%dms min)",
                speech_ms, self._config.min_speech_ms,
            )
            return

        log.debug("Closed speech segment: %dms total, %dms speech",
                  len(audio) * 1000 // (SAMPLE_RATE * 2), speech_ms)

        if self._on_segment is not None:
            try:
                self._on_segment(audio)
            except Exception:
                log.exception("on_segment callback raised")