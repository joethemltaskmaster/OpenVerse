"""Silero VAD via faster-whisper's vendored implementation.

This module does NOT reimplement Silero. It calls the exact same
`faster_whisper.vad.get_speech_timestamps` that Config A's internal
`vad_filter=True` path uses — but it calls it independently, so
segmentation happens before Whisper is invoked (Config C), rather than
inside Whisper's decode pipeline (Config A).

Purpose: enable a four-way comparison —
    Baseline     : no VAD
    Config A     : faster-whisper's internal Silero filtering
    Config B     : WebRTC VAD via audio/vad.py SpeechAccumulator
    Config C     : faster-whisper's Silero used externally
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000


@dataclass(frozen=True)
class SileroConfig:
    """Silero VAD tunables, mapped onto faster-whisper's VadOptions.

    Defaults match faster-whisper's own vad_filter defaults except
    min_silence_duration_ms, which is reduced from 2000 to 700 ms so
    pauses shorter than 2 s (typical sermon breaks between clauses) do
    not merge into a single long segment — segmenting on 700 ms produces
    the same effective behaviour as the WebRTC pre-gate.
    """
    threshold: float = 0.5
    min_speech_duration_ms: int = 0
    max_speech_duration_s: float = float("inf")
    min_silence_duration_ms: int = 700
    speech_pad_ms: int = 400


def extract_speech_segments(
    audio: np.ndarray,
    config: SileroConfig | None = None,
    sampling_rate: int = SAMPLE_RATE,
) -> List[Tuple[int, bytes]]:
    """Return [(start_sample, pcm_int16_bytes), ...] for each speech region.

    ``audio`` must be a 1-D float32 numpy array at ``sampling_rate`` Hz,
    in the range [-1.0, 1.0] — exactly what `faster_whisper.audio.
    decode_audio` produces.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    cfg = config or SileroConfig()
    vad_options = VadOptions(
        threshold=cfg.threshold,
        min_speech_duration_ms=cfg.min_speech_duration_ms,
        max_speech_duration_s=cfg.max_speech_duration_s,
        min_silence_duration_ms=cfg.min_silence_duration_ms,
        speech_pad_ms=cfg.speech_pad_ms,
    )

    try:
        regions = get_speech_timestamps(
            audio, vad_options, sampling_rate=sampling_rate,
        )
    except Exception:
        log.exception("Silero get_speech_timestamps failed")
        return []

    if not regions:
        log.info("Silero VAD: no speech regions detected")
        return []

    result: List[Tuple[int, bytes]] = []
    for r in regions:
        start_s = int(r["start"])
        end_s = int(r["end"])
        if end_s <= start_s:
            continue
        slice_f32 = audio[start_s:end_s]
        # Convert float32 [-1.0, 1.0] to int16 bytes — same format
        # SpeechAccumulator emits, so downstream _process_* is identical.
        int16 = (
            np.clip(slice_f32, -1.0, 1.0) * 32767
        ).astype(np.int16).tobytes()
        result.append((start_s, int16))

    speech_samples = sum(len(pcm) // 2 for _, pcm in result)
    log.info(
        "Silero VAD: %d region(s), %.2fs speech / %.2fs total (%.0f%%)",
        len(result),
        speech_samples / sampling_rate,
        len(audio) / sampling_rate,
        100.0 * speech_samples / max(1, len(audio)),
    )
    return result