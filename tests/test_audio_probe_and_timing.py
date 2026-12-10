"""Verify PyAV duration probe, RTF denominator, and separated model load."""
from __future__ import annotations

import os
import time
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import MetricsRecorder
from ui.detection_worker import DetectionWorker


# ----------------------------------------------------------------------
# Fakes
# ----------------------------------------------------------------------
class _FakeService:
    def __init__(self, file_segments=None, pcm_segments=None,
                 load_delay_s: float = 0.0, tx_delay_s: float = 0.0):
        self._file_segments = file_segments or []
        self._pcm_segments = pcm_segments or []
        self._load_delay_s = load_delay_s
        self._tx_delay_s = tx_delay_s
        self.loaded = False
        self.load_calls = 0

    def ensure_loaded(self) -> None:
        self.load_calls += 1
        if not self.loaded and self._load_delay_s > 0:
            time.sleep(self._load_delay_s)
        self.loaded = True

    def transcribe_file(self, path, language="en", on_segment=None):
        # Mimic TranscriptionService: ensure_loaded is a no-op after first call.
        self.ensure_loaded()
        if self._tx_delay_s > 0:
            time.sleep(self._tx_delay_s)
        for seg in self._file_segments:
            if on_segment:
                on_segment(seg)
        return list(self._file_segments)

    def transcribe_pcm(self, pcm, sample_rate=16000, language="en",
                       on_segment=None):
        self.ensure_loaded()
        if self._tx_delay_s > 0:
            time.sleep(self._tx_delay_s)
        return list(self._pcm_segments)


def _install_fake_av(monkeypatch, duration_us):
    """Fake the av.open() context manager for duration probing."""
    fake_container = MagicMock()
    fake_container.duration = duration_us     # microseconds, or None
    fake_container.streams.audio = []

    fake_open = MagicMock()
    fake_open.return_value.__enter__ = MagicMock(return_value=fake_container)
    fake_open.return_value.__exit__ = MagicMock(return_value=False)

    import av
    monkeypatch.setattr(av, "open", fake_open)
    return fake_container


def _install_fake_av_stream(monkeypatch, stream_duration, time_base):
    """Fake container with no duration, but a stream with duration."""
    fake_stream = MagicMock()
    fake_stream.duration = stream_duration
    fake_stream.time_base = time_base

    fake_container = MagicMock()
    fake_container.duration = None
    fake_container.streams.audio = [fake_stream]

    fake_open = MagicMock()
    fake_open.return_value.__enter__ = MagicMock(return_value=fake_container)
    fake_open.return_value.__exit__ = MagicMock(return_value=False)

    import av
    monkeypatch.setattr(av, "open", fake_open)


# ======================================================================
# 1. PyAV duration probe
# ======================================================================
def test_probe_reads_container_duration(monkeypatch):
    # 14.938957 s = 14_938_957 microseconds
    _install_fake_av(monkeypatch, duration_us=14_938_957)
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=_FakeService(),
    )
    duration = worker._probe_file_duration("fake.mp3")
    assert duration == pytest.approx(14.938957, abs=1e-6)


def test_probe_falls_back_to_stream_duration(monkeypatch):
    # Real PyAV: stream.time_base is a Fraction like 1/1_000_000.
    from fractions import Fraction
    import av
    monkeypatch.setattr(av, "time_base", 1_000_000)
    _install_fake_av_stream(
        monkeypatch,
        stream_duration=5_000_000,
        time_base=Fraction(1, 1_000_000),
    )
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=_FakeService(),
    )
    duration = worker._probe_file_duration("fake.mp3")
    assert duration == pytest.approx(5.0, abs=1e-3)


def test_probe_returns_zero_on_error(monkeypatch):
    import av
    monkeypatch.setattr(av, "open", MagicMock(side_effect=RuntimeError("bad file")))
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=_FakeService(),
    )
    assert worker._probe_file_duration("nope.mp3") == 0.0


# ======================================================================
# 2. RTF uses source duration, not summed segment duration
# ======================================================================
def test_rtf_denominator_is_source_duration_when_segments_overlap(monkeypatch):
    # Source: 14.938957 s. Segments sum to 22.04 s (overlaps).
    # Denominator MUST be 14938 ms, not 22040 ms.
    _install_fake_av(monkeypatch, duration_us=14_938_957)

    # Two overlapping segments: 0.0–15.0 and 5.0–12.04 = 22.04 s total
    segments = [
        {"start": 0.0, "end": 15.0, "text": "Part one."},
        {"start": 5.0, "end": 12.04, "text": "Part two."},
    ]
    service = _FakeService(file_segments=segments)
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
    assert metric.audio_ms == 14938, (
        f"RTF denominator must be source duration (14938), got {metric.audio_ms}"
    )
    assert metric.rtf == pytest.approx(metric.transcribe_ms / 14938, abs=1e-6)


# ======================================================================
# 3. Model load timed separately from transcription
# ======================================================================
def test_model_load_is_separate_from_transcribe(monkeypatch):
    _install_fake_av(monkeypatch, duration_us=5_000_000)   # 5 s

    service = _FakeService(
        file_segments=[{"start": 0.0, "end": 5.0, "text": "x"}],
        load_delay_s=0.05,    # 50 ms load
        tx_delay_s=0.01,      # 10 ms transcribe
    )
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
    assert metric.model_load_ms >= 50, (
        f"model_load_ms must include load time (≥50ms), got {metric.model_load_ms}"
    )
    assert metric.transcribe_ms >= 10, (
        f"transcribe_ms must include transcription only (≥10ms), "
        f"got {metric.transcribe_ms}"
    )
    # Transcribe must NOT include the load time
    assert metric.transcribe_ms < metric.model_load_ms
    # total_ms includes both
    assert metric.total_ms == pytest.approx(
        metric.vad_ms + metric.model_load_ms
        + metric.transcribe_ms + metric.detect_ms,
        abs=1e-3,
    )


def test_model_load_recorded_only_once(monkeypatch):
    """The load time should not be attributed to every metric."""
    _install_fake_av(monkeypatch, duration_us=1_000_000)

    service = _FakeService(
        pcm_segments=[{"start": 0.0, "end": 0.5, "text": "x"}],
        load_delay_s=0.02,
    )
    metrics = MetricsRecorder()
    worker = DetectionWorker(
        transcribe_fn=None,
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=service,
        metrics=metrics,
    )

    # Simulate mic mode: first segment carries the load, subsequent don't.
    worker._pending_model_load_ms = worker._load_model_once()
    worker._process_speech_segment(b"\x00\x00" * 16000)
    worker._process_speech_segment(b"\x00\x00" * 16000)

    assert len(metrics._window) == 2
    assert metrics._window[0].model_load_ms >= 20
    assert metrics._window[1].model_load_ms == 0.0