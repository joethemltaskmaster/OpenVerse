"""DetectionWorker._transcribe_positioned per-chunk profiling."""
from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from audio.metrics import ChunkProfiler, MetricsRecorder
from audio.vad import SAMPLE_RATE
from ui.detection_worker import DetectionWorker


class _FakePCMService:
    device = "cpu"

    def __init__(self, segs_per_call):
        self._segs = segs_per_call
        self._i = 0

    def ensure_loaded(self): pass

    def transcribe_pcm(self, pcm, sample_rate=16000, language="en",
                       on_segment=None):
        segs = self._segs[self._i] if self._i < len(self._segs) else []
        self._i += 1
        for s in segs:
            if on_segment:
                on_segment(s)
        return list(segs)


def _positioned(n_chunks, chunk_samples=SAMPLE_RATE):
    return [
        (i * chunk_samples, b"\x00\x00" * chunk_samples)
        for i in range(n_chunks)
    ]


def test_one_profile_per_positioned_chunk():
    svc = _FakePCMService([[], [], []])
    metrics = MetricsRecorder()
    profiler = ChunkProfiler(run_label="cold")
    w = DetectionWorker(
        detect_text_fn=lambda t: [],
        detect_segments_fn=lambda s: [],
        service=svc,
        metrics=metrics,
        chunk_profiler=profiler,
        use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(3),
        mode="file_vad_webrtc",
        vad_ms=5.0,
        file_duration_s=3.0,
        model_load_ms=0.0,
    )
    assert len(profiler.chunks) == 3
    assert [c.chunk_index for c in profiler.chunks] == [0, 1, 2]


def test_start_s_and_end_s_correct():
    svc = _FakePCMService([[]])
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=MetricsRecorder(),
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        [(SAMPLE_RATE * 2, b"\x00\x00" * SAMPLE_RATE)],
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=5.0, model_load_ms=0.0,
    )
    c = profiler.chunks[0]
    assert c.start_sample == SAMPLE_RATE * 2
    assert c.end_sample == SAMPLE_RATE * 3
    assert c.start_s == pytest.approx(2.0)
    assert c.end_s == pytest.approx(3.0)
    assert c.chunk_audio_ms == 1000


def test_chunk_audio_ms_matches_segment_audio_ms_tuple():
    """Sanity: chunk_audio_ms should equal the value in the aggregate tuple."""
    svc = _FakePCMService([[]])
    metrics = MetricsRecorder()
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=metrics,
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(1),
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=1.0, model_load_ms=0.0,
    )
    assert profiler.chunks[0].chunk_audio_ms == metrics._window[0].speech_ms_per_segment[0]


def test_segment_count_and_text_chars_per_chunk():
    svc = _FakePCMService([
        [{"start": 0.0, "end": 1.0, "text": "hello"},
         {"start": 1.0, "end": 2.0, "text": "world"}],
        [{"start": 0.0, "end": 1.0, "text": "abc"}],
    ])
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=MetricsRecorder(),
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(2),
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=2.0, model_load_ms=0.0,
    )
    assert profiler.chunks[0].segment_count == 2
    assert profiler.chunks[0].text_chars == 10
    assert profiler.chunks[1].segment_count == 1
    assert profiler.chunks[1].text_chars == 3


def test_time_to_first_segment_per_chunk():
    svc = _FakePCMService([
        [{"start": 0.0, "end": 1.0, "text": "one"}],
        [{"start": 0.0, "end": 1.0, "text": "two"}],
    ])
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=MetricsRecorder(),
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(2),
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=2.0, model_load_ms=0.0,
    )
    for c in profiler.chunks:
        assert c.time_to_first_segment_ms is not None
        assert c.time_to_first_segment_ms >= 0


def test_cpu_percent_effective_populated():
    svc = _FakePCMService([[]])
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=MetricsRecorder(),
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(1),
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=1.0, model_load_ms=0.0,
    )
    c = profiler.chunks[0]
    assert c.cpu_percent_effective is not None
    assert c.cpu_time_delta_ms >= 0


def test_worker_no_longer_sets_run_level_cpu_percent():
    """Deprecation: worker passes cpu_percent=None — the field stays but is not populated."""
    svc = _FakePCMService([[]])
    metrics = MetricsRecorder()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=metrics,
        use_vad_for_files=True,
    )
    w._transcribe_positioned(
        _positioned(1),
        mode="file_vad_webrtc", vad_ms=5.0,
        file_duration_s=1.0, model_load_ms=0.0,
    )
    assert metrics._window[0].cpu_percent is None


def test_empty_positioned_no_crash():
    svc = _FakePCMService([])
    profiler = ChunkProfiler()
    w = DetectionWorker(
        detect_text_fn=lambda t: [], detect_segments_fn=lambda s: [],
        service=svc, metrics=MetricsRecorder(),
        chunk_profiler=profiler, use_vad_for_files=True,
    )
    w._transcribe_positioned(
        [],
        mode="file_vad_webrtc", vad_ms=0.0,
        file_duration_s=0.0, model_load_ms=0.0,
    )
    assert len(profiler.chunks) == 0