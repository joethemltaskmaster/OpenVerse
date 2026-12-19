"""ChunkProfiler unit tests."""
from __future__ import annotations

import csv

import pytest

from audio.metrics import ChunkProfile, ChunkProfiler


def _profile(i=0, tx=1000.0, audio=2000):
    return ChunkProfile(
        run_label="cold",
        chunk_index=i,
        start_sample=i * 32000,
        end_sample=(i + 1) * 32000,
        start_s=i * 2.0,
        end_s=(i + 1) * 2.0,
        chunk_audio_ms=audio,
        wall_ms=tx + 10,
        transcribe_ms=tx,
        time_to_first_segment_ms=tx / 2,
        postprocess_ms=10.0,
        segment_count=2,
        text_chars=50,
        cpu_time_delta_ms=tx * 3,
        cpu_percent_effective=300.0,
        rss_mb_before=890.0,
        rss_mb_after=891.0,
        rss_mb_delta=1.0,
        backend="cpu",
        mode="file_vad_webrtc",
    )


def test_record_1_chunk():
    p = ChunkProfiler(run_label="cold")
    p.record(_profile(0))
    assert len(p.chunks) == 1


def test_chunk_index_sequential():
    p = ChunkProfiler()
    for i in range(3):
        p.record(_profile(i))
    assert [c.chunk_index for c in p.chunks] == [0, 1, 2]


def test_flush_csv_columns(tmp_path):
    p = ChunkProfiler(run_label="cold")
    p.record(_profile(0))
    out = tmp_path / "chunks.csv"
    p.flush_csv(out)

    with out.open() as f:
        rows = list(csv.reader(f))
    header = rows[0]
    for col in (
        "run_label", "chunk_index", "start_s", "end_s",
        "chunk_audio_ms", "wall_ms", "transcribe_ms",
        "time_to_first_segment_ms", "segment_count", "text_chars",
        "cpu_time_delta_ms", "cpu_percent_effective",
        "rss_mb_before", "rss_mb_after", "rss_mb_delta",
    ):
        assert col in header, f"missing column {col}"
    assert len(rows) == 2  # header + 1 chunk


def test_empty_flush_header_only(tmp_path):
    p = ChunkProfiler()
    out = tmp_path / "empty.csv"
    p.flush_csv(out)
    with out.open() as f:
        rows = list(csv.reader(f))
    assert len(rows) == 1  # header only


def test_summary_median_p95_max():
    p = ChunkProfiler()
    for i, tx in enumerate([1000, 2000, 3000, 4000, 5000]):
        p.record(_profile(i, tx=float(tx)))
    s = p.summary()
    assert s["transcribe_ms_p50"] == 3000
    assert s["transcribe_ms_max"] == 5000
    assert s["transcribe_ms_mean"] == pytest.approx(3000.0)


def test_summary_slowest_5():
    p = ChunkProfiler()
    for i, tx in enumerate([100, 5000, 200, 4000, 300, 3000]):
        p.record(_profile(i, tx=float(tx)))
    s = p.summary()
    slowest = s["slowest_5_chunks"]
    assert len(slowest) == 5
    assert slowest[0]["transcribe_ms"] == 5000