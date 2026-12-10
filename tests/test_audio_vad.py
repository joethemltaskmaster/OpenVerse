"""VAD unit tests — no mic, no model, deterministic synthetic audio."""
import os
import math
import struct
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.vad import (
    SpeechAccumulator, VADConfig, VoiceActivityDetector,
    FRAME_BYTES, FRAME_MS, SAMPLE_RATE, FRAME_SAMPLES,
)


def _silent_frames(n: int) -> bytes:
    return b"\x00\x00" * (FRAME_BYTES // 2 * n)


def _speech_like_frames(n: int, freq: float = 300.0) -> bytes:
    """Generate a sine wave — speech-like enough for webrtcvad to classify."""
    samples = []
    for i in range(FRAME_BYTES // 2 * n):
        v = int(10000 * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))
        samples.append(struct.pack("<h", v))
    return b"".join(samples)


def test_frame_size():
    assert FRAME_BYTES == 640
    FRAME_SAMPLES_EXPECTED = 320
    assert FRAME_SAMPLES == FRAME_SAMPLES_EXPECTED


def test_vad_rejects_wrong_frame_size():
    v = VoiceActivityDetector()
    with pytest.raises(ValueError):
        v.is_speech(b"\x00\x00" * 10)


def test_silence_does_not_trigger_segment():
    emitted = []
    acc = SpeechAccumulator(
        config=VADConfig(min_speech_ms=100, silence_trigger_ms=200),
        on_segment=emitted.append,
    )
    acc.feed(_silent_frames(50))
    acc.flush()
    assert emitted == [], "pure silence must never emit a segment"


def test_speech_triggers_segment():
    emitted = []
    acc = SpeechAccumulator(
        config=VADConfig(min_speech_ms=200, silence_trigger_ms=300),
        on_segment=emitted.append,
    )
    acc.feed(_speech_like_frames(30))     # 600ms of speech
    acc.feed(_silent_frames(30))  # 600ms raw silence, allowing for VAD hangover
    assert len(emitted) == 1
    assert len(emitted[0]) > 0


def test_short_burst_below_min_discarded():
    emitted = []
    acc = SpeechAccumulator(
        config=VADConfig(min_speech_ms=500, silence_trigger_ms=200),
        on_segment=emitted.append,
    )
    acc.feed(_speech_like_frames(5))      # 100ms speech
    acc.feed(_silent_frames(20))
    assert emitted == [], "5-frame speech burst must be discarded"


def test_pre_roll_included():
    """Pre-roll frames should be prepended to segment audio."""
    emitted = []
    acc = SpeechAccumulator(
        config=VADConfig(
            min_speech_ms=200, silence_trigger_ms=300, pre_roll_ms=300,
        ),
        on_segment=emitted.append,
    )
    # 300ms of silence before speech (goes into pre-roll)
    acc.feed(_silent_frames(15))
    # Then speech
    acc.feed(_speech_like_frames(30))
    acc.feed(_silent_frames(30))  # 600ms raw silence, allowing for VAD hangover
    assert len(emitted) == 1
    # Emitted audio must be > just the speech (pre-roll extends it)
    total_ms = len(emitted[0]) * 1000 // (SAMPLE_RATE * 2)
    assert total_ms > 30 * FRAME_MS