"""Verify RTF denominator, VAD-file routing, detect_ms measurement,
and mode distinction."""
from __future__ import annotations

import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import MetricsRecorder
from audio.vad import VADConfig, SAMPLE_RATE
from ui.detection_worker import DetectionWorker


# ----------------------------------------------------------------------
# Fakes
# ----------------------------------------------------------------------
class _FakeService:
    """Deterministic service. Records which transcription path was taken."""

    def __init__(self, file_segments=None, pcm_segments=None):
        self._file_segments = file_segments or []
        self._pcm_segments = pcm_segments or []
        self.file_calls = 0
        self.pcm_calls = 0
        self.pcm_inputs: list[bytes] = []

    def ensure_loaded(self) -> None:
        pass

    def transcribe_file(self, path, language="en", on_segment=None):
        self.file_calls += 1
        for seg in self._file_segments:
            if on_segment:
                on_segment(seg)
        return list(self._file_segments)

    def transcribe_pcm(self, pcm, sample_rate=SAMPLE_RATE, language="en",
                       on_segment=None):
        self.pcm_calls += 1
        self.pcm_inputs.append(pcm)
        for seg in self._pcm_segments:
            if on_segment:
                on_segment(seg)
        return list(self._pcm_segments)


def _silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


def _sine(seconds: float, freq: float = 300.0, amp: float = 0.5) -> np.ndarray:
    n = int(SAMPLE_RATE * seconds)
    t = np.arange(n) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _install_decode(monkeypatch, audio: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    monkeypatch.setattr(
        "faster_whisper.audio.decode_audio",
        lambda path, *a, **kw: (audio, sr),
    )


# ======================================================================
# 1. RTF uses file duration, not segment sum
# ======================================================================
def test_rtf_uses_file_duration(monkeypatch):
    # File is 30s but Whisper returns only 5s of segments (5s speech,
    # 25s silence). RTF must use 30000 ms as the denominator.
    _install_decode(monkeypatch, _silence(30.0))

    service = _FakeService(file_segments=[
        {"start": 0.0, "end": 5.0, "text": "Hello"},
    ])
    metrics = MetricsRecorder()
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
    )
    worker._run_file("fake.mp3")

    metric = metrics._window[-1]
    assert metric.audio_ms == 30_000, (
        f"RTF denominator must be file duration (30000), "
        f"got {metric.audio_ms}"
    )
    assert metric.rtf == pytest.approx(
        metric.transcribe_ms / 30_000, abs=1e-6
    )


# ======================================================================
# 2. VAD-file path actually calls transcribe_pcm (not transcribe_file)
# ======================================================================
def test_vad_file_path_uses_speech_accumulator(monkeypatch):
    # 1s silence + 1s tone + 1s silence → VAD should emit ≥1 speech segment.
    audio = np.concatenate([_silence(1.0), _sine(1.0), _silence(1.0)])
    _install_decode(monkeypatch, audio)

    service = _FakeService(pcm_segments=[
        {"start": 0.0, "end": 1.0, "text": "John 3:16"},
    ])
    metrics = MetricsRecorder()
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: ["fake-ref"],
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
        use_vad_for_files=True,
        vad_config=VADConfig(min_speech_ms=200, silence_trigger_ms=300),
    )
    worker._run_file_vad("fake.mp3")

    assert service.pcm_calls >= 1, "VAD must feed transcribe_pcm"
    assert service.file_calls == 0, "VAD mode must not call transcribe_file"
    assert metrics._window[-1].vad_ms > 0, "VAD time must be recorded"
    assert metrics._window[-1].mode == "file_vad"


# ======================================================================
# 3. File and VAD modes are distinguishable
# ======================================================================
def test_file_and_vad_modes_recorded(monkeypatch):
    _install_decode(monkeypatch, _silence(5.0))

    metrics = MetricsRecorder()
    service = _FakeService(
        file_segments=[{"start": 0.0, "end": 5.0, "text": "x"}],
        pcm_segments=[{"start": 0.0, "end": 1.0, "text": "x"}],
    )

    # Whole-file run
    w1 = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
        use_vad_for_files=False,
    )
    w1._run_file("fake.mp3")

    # VAD-file run
    w2 = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
        use_vad_for_files=True,
    )
    w2._run_file_vad("fake.mp3")

    modes = [m.mode for m in metrics._window]
    assert "file" in modes
    assert "file_vad" in modes
    assert metrics.summary()["modes"] == {"file": 1, "file_vad": 1}


# ======================================================================
# 4. detect_ms is measured in file mode (not zero)
# ======================================================================
def test_detect_ms_measured_in_file_mode(monkeypatch):
    _install_decode(monkeypatch, _silence(5.0))

    def slow_detect(segments):
        time.sleep(0.05)   # 50 ms
        return []

    metrics = MetricsRecorder()
    service = _FakeService(file_segments=[
        {"start": 0.0, "end": 5.0, "text": "x"},
    ])
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=slow_detect,
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
    )
    worker._run_file("fake.mp3")

    metric = metrics._window[-1]
    assert metric.detect_ms >= 50, (
        f"detect_ms must reflect measured time (≥50ms), got {metric.detect_ms}"
    )
    assert metric.total_ms >= metric.transcribe_ms + metric.detect_ms


def test_detect_ms_measured_in_vad_file_mode(monkeypatch):
    audio = np.concatenate([_silence(0.5), _sine(0.8), _silence(0.5)])
    _install_decode(monkeypatch, audio)

    def slow_detect(segments):
        time.sleep(0.02)
        return []

    metrics = MetricsRecorder()
    service = _FakeService(pcm_segments=[
        {"start": 0.0, "end": 0.8, "text": "x"},
    ])
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=slow_detect,
        audio_source="fake.mp3",
        service=service,
        metrics=metrics,
        use_vad_for_files=True,
        vad_config=VADConfig(min_speech_ms=200, silence_trigger_ms=300),
    )
    worker._run_file_vad("fake.mp3")

    metric = metrics._window[-1]
    assert metric.detect_ms > 0
    assert metric.detect_ms >= 20.0, (
        f"Detection timing should include the 20ms delay, "
        f"got {metric.detect_ms:.3f}ms"
    )


# ======================================================================
# 5. Mic mode still records mode="mic"
# ======================================================================
def test_mic_mode_records_metric_mode(monkeypatch):
    metrics = MetricsRecorder()
    service = _FakeService(pcm_segments=[
        {"start": 0.0, "end": 1.0, "text": "x"},
    ])
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=service,
        metrics=metrics,
    )
    # Feed one synthetic speech segment directly
    worker._process_speech_segment(b"\x00\x00" * 16000)  # 1s of int16 silence

    assert len(metrics._window) == 1
    assert metrics._window[0].mode == "mic"
    assert metrics._window[0].audio_ms == 1000