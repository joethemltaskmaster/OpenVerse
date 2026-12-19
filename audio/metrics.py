"""In-process metrics for the audio pipeline.

Records per-run timing and resource metrics. New Stage-2 fields
(time_to_first_segment_ms, speech_ms, speech_fraction, peak_rss_mb,
cpu_percent) are optional; older CSV files without these columns
remain readable.
"""
from __future__ import annotations

import csv
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Optional

log = logging.getLogger(__name__)


@dataclass
class SegmentMetric:
    segment_id: int
    audio_ms: int
    vad_ms: float
    model_load_ms: float
    transcribe_ms: float
    detect_ms: float
    total_ms: float
    rtf: float
    segment_count: int
    refs_found: int
    mode: str = "unknown"
    backend: str = "unknown"
    # --- Stage 2 additions (optional) ---
    time_to_first_segment_ms: Optional[float] = None
    speech_ms: Optional[int] = None
    speech_fraction: Optional[float] = None
    peak_rss_mb: Optional[float] = None
    cpu_percent: Optional[float] = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    transcribe_ms_per_segment: tuple[float, ...] = ()
    speech_ms_per_segment: tuple[int, ...] = ()


class MetricsRecorder:
    def __init__(self, window: int = 200):
        self._window: Deque[SegmentMetric] = deque(maxlen=window)
        self._count = 0

    def record(
        self,
        audio_ms: int,
        vad_ms: float,
        transcribe_ms: float,
        detect_ms: float,
        segment_count: int,
        refs_found: int,
        model_load_ms: float = 0.0,
        mode: str = "unknown",
        backend: str = "unknown",
        time_to_first_segment_ms: Optional[float] = None,
        speech_ms: Optional[int] = None,
        speech_fraction: Optional[float] = None,
        peak_rss_mb: Optional[float] = None,
        cpu_percent: Optional[float] = None,
        transcribe_ms_per_segment: tuple[float, ...] = (),
        speech_ms_per_segment: tuple[int, ...] = (),
    ) -> SegmentMetric:
        self._count += 1
        total_ms = vad_ms + model_load_ms + transcribe_ms + detect_ms
        rtf = (transcribe_ms / audio_ms) if audio_ms > 0 else 0.0
        metric = SegmentMetric(
            segment_id=self._count,
            audio_ms=audio_ms,
            vad_ms=vad_ms,
            model_load_ms=model_load_ms,
            transcribe_ms=transcribe_ms,
            detect_ms=detect_ms,
            total_ms=total_ms,
            rtf=rtf,
            segment_count=segment_count,
            refs_found=refs_found,
            mode=mode,
            backend=backend,
            time_to_first_segment_ms=time_to_first_segment_ms,
            speech_ms=speech_ms,
            speech_fraction=speech_fraction,
            peak_rss_mb=peak_rss_mb,
            cpu_percent=cpu_percent,
            transcribe_ms_per_segment=tuple(
                transcribe_ms_per_segment
            ),
            speech_ms_per_segment=tuple(
                speech_ms_per_segment
            ),
        )
        self._window.append(metric)
        return metric

    def summary(self) -> dict:
        if not self._window:
            return {"count": 0, "modes": {}, "backends": {}}
        data = list(self._window)
        rtf = sorted(m.rtf for m in data)
        transcribe = sorted(m.transcribe_ms for m in data)
        total = sorted(m.total_ms for m in data)
        detect = sorted(m.detect_ms for m in data)
        model_load = sorted(m.model_load_ms for m in data)

        ttfs = sorted(
            m.time_to_first_segment_ms for m in data
            if m.time_to_first_segment_ms is not None
        )
        speech_frac = [
            m.speech_fraction for m in data
            if m.speech_fraction is not None
        ]
        peak_rss = [
            m.peak_rss_mb for m in data if m.peak_rss_mb is not None
        ]
        cpu = [m.cpu_percent for m in data if m.cpu_percent is not None]

        def pct(arr, p):
            if not arr:
                return None
            idx = min(len(arr) - 1, int(len(arr) * p))
            return arr[idx]

        modes: dict[str, int] = {}
        for m in data:
            modes[m.mode] = modes.get(m.mode, 0) + 1
        backends: dict[str, int] = {}
        for m in data:
            backends[m.backend] = backends.get(m.backend, 0) + 1

        return {
            "count": len(data),
            "audio_ms_total": sum(m.audio_ms for m in data),
            "model_load_ms_total": sum(m.model_load_ms for m in data),
            "model_load_ms_p50": pct(model_load, 0.5),
            "rtf_avg": sum(m.rtf for m in data) / len(data),
            "rtf_p50": pct(rtf, 0.5),
            "rtf_p95": pct(rtf, 0.95),
            "transcribe_ms_p50": pct(transcribe, 0.5),
            "transcribe_ms_p95": pct(transcribe, 0.95),
            "detect_ms_p50": pct(detect, 0.5),
            "detect_ms_p95": pct(detect, 0.95),
            "total_ms_p50": pct(total, 0.5),
            "total_ms_p95": pct(total, 0.95),
            "refs_found_total": sum(m.refs_found for m in data),
            "modes": modes,
            "backends": backends,
            "time_to_first_segment_ms_p50": pct(ttfs, 0.5),
            "time_to_first_segment_ms_p95": pct(ttfs, 0.95),
            "speech_fraction_mean": (
                sum(speech_frac) / len(speech_frac) if speech_frac else None
            ),
            "peak_rss_mb_max": max(peak_rss) if peak_rss else None,
            "cpu_percent_mean": (
                sum(cpu) / len(cpu) if cpu else None
            ),
        }

    def flush_csv(self, path: str | Path) -> None:
        path = Path(path)
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([
                "segment_id", "timestamp", "mode", "backend",
                "audio_ms", "vad_ms", "model_load_ms",
                "transcribe_ms", "detect_ms", "total_ms", "rtf",
                "segment_count", "refs_found",
                "time_to_first_segment_ms", "speech_ms",
                "speech_fraction", "peak_rss_mb", "cpu_percent",
            ])
            for m in self._window:
                w.writerow([
                    m.segment_id, m.timestamp, m.mode, m.backend,
                    m.audio_ms,
                    round(m.vad_ms, 1), round(m.model_load_ms, 1),
                    round(m.transcribe_ms, 1), round(m.detect_ms, 1),
                    round(m.total_ms, 1), round(m.rtf, 3),
                    m.segment_count, m.refs_found,
                    "" if m.time_to_first_segment_ms is None
                        else round(m.time_to_first_segment_ms, 1),
                    "" if m.speech_ms is None else m.speech_ms,
                    "" if m.speech_fraction is None
                        else round(m.speech_fraction, 3),
                    "" if m.peak_rss_mb is None
                        else round(m.peak_rss_mb, 1),
                    "" if m.cpu_percent is None
                        else round(m.cpu_percent, 1),
                ])
        log.info("Wrote metrics to %s", path)


# ======================================================================
# Stage 3 — Per-chunk profiling
# ======================================================================

@dataclass(frozen=True)
class ChunkProfile:
    """One row per VAD-generated audio chunk processed by Whisper.

    Captures per-chunk inference timing, CPU consumption and position
    information. Complements (does not replace) the run-level SegmentMetric.
    """
    # Position in the run
    run_label: str = ""              # "cold" | "warm" | ""
    chunk_index: int = 0             # 0-based within this run

    # Position in the source audio
    start_sample: int = 0            # in 16 kHz sample units
    end_sample: int = 0
    start_s: float = 0.0
    end_s: float = 0.0
    chunk_audio_ms: int = 0          # = (end_sample - start_sample) * 1000 // 16000

    # Timing (ms)
    wall_ms: float = 0.0             # whole chunk iteration
    transcribe_ms: float = 0.0       # only the transcribe_pcm() call
    time_to_first_segment_ms: Optional[float] = None
    postprocess_ms: float = 0.0      # wall_ms - transcribe_ms

    # Output characteristics
    segment_count: int = 0           # Whisper segments emitted by this chunk
    text_chars: int = 0              # sum of emitted segment text lengths

    # CPU telemetry (per-chunk, NOT deprecated)
    cpu_time_delta_ms: float = 0.0   # process CPU seconds during this chunk
    cpu_percent_effective: Optional[float] = None
    # = cpu_time_delta_ms / wall_ms * 100 (None when wall_ms == 0)

    # Memory
    rss_mb_before: Optional[float] = None
    rss_mb_after: Optional[float] = None
    rss_mb_delta: Optional[float] = None

    # Per-chunk VAD attribution is not computed — VAD is a single
    # streaming pass over the source audio before transcription begins.
    # The aggregate is available as vad_ms on the SegmentMetric.
    vad_pipeline_ms: Optional[float] = None

    # Context
    backend: str = "unknown"
    mode: str = "unknown"
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class ChunkProfiler:
    """Collects ChunkProfile rows for one benchmark run."""

    def __init__(self, run_label: str = ""):
        self._run_label = run_label
        self._chunks: list[ChunkProfile] = []

    @property
    def run_label(self) -> str:
        return self._run_label

    @property
    def chunks(self) -> list[ChunkProfile]:
        return list(self._chunks)

    def record(self, profile: ChunkProfile) -> None:
        self._chunks.append(profile)

    def flush_csv(self, path: str | Path) -> None:
        path = Path(path)
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([
                "run_label", "chunk_index",
                "start_sample", "end_sample", "start_s", "end_s",
                "chunk_audio_ms",
                "wall_ms", "transcribe_ms", "time_to_first_segment_ms",
                "postprocess_ms",
                "segment_count", "text_chars",
                "cpu_time_delta_ms", "cpu_percent_effective",
                "rss_mb_before", "rss_mb_after", "rss_mb_delta",
                "vad_pipeline_ms",
                "backend", "mode", "timestamp",
            ])
            for c in self._chunks:
                w.writerow([
                    c.run_label, c.chunk_index,
                    c.start_sample, c.end_sample,
                    round(c.start_s, 3), round(c.end_s, 3),
                    c.chunk_audio_ms,
                    round(c.wall_ms, 1),
                    round(c.transcribe_ms, 1),
                    "" if c.time_to_first_segment_ms is None
                        else round(c.time_to_first_segment_ms, 1),
                    round(c.postprocess_ms, 1),
                    c.segment_count, c.text_chars,
                    round(c.cpu_time_delta_ms, 1),
                    "" if c.cpu_percent_effective is None
                        else round(c.cpu_percent_effective, 1),
                    "" if c.rss_mb_before is None
                        else round(c.rss_mb_before, 1),
                    "" if c.rss_mb_after is None
                        else round(c.rss_mb_after, 1),
                    "" if c.rss_mb_delta is None
                        else round(c.rss_mb_delta, 1),
                    "" if c.vad_pipeline_ms is None
                        else round(c.vad_pipeline_ms, 1),
                    c.backend, c.mode, c.timestamp,
                ])
        log.info("Wrote %d chunk profile rows to %s", len(self._chunks), path)

    def summary(self) -> dict:
        if not self._chunks:
            return {"count": 0}

        def pct(arr, p):
            if not arr:
                return None
            s = sorted(arr)
            idx = min(len(s) - 1, int(len(s) * p))
            return s[idx]

        tx = [c.transcribe_ms for c in self._chunks]
        wall = [c.wall_ms for c in self._chunks]
        audio = [c.chunk_audio_ms for c in self._chunks]
        cpus = [
            c.cpu_percent_effective for c in self._chunks
            if c.cpu_percent_effective is not None
        ]
        rtfs = [
            c.transcribe_ms / c.chunk_audio_ms
            for c in self._chunks if c.chunk_audio_ms > 0
        ]
        slowest = sorted(
            self._chunks, key=lambda c: c.transcribe_ms, reverse=True,
        )[:5]

        return {
            "count": len(self._chunks),
            "chunk_audio_ms_p50": pct(audio, 0.5),
            "chunk_audio_ms_p95": pct(audio, 0.95),
            "chunk_audio_ms_max": max(audio) if audio else None,
            "wall_ms_p50": pct(wall, 0.5),
            "wall_ms_p95": pct(wall, 0.95),
            "transcribe_ms_p50": pct(tx, 0.5),
            "transcribe_ms_p95": pct(tx, 0.95),
            "transcribe_ms_max": max(tx) if tx else None,
            "transcribe_ms_mean": sum(tx) / len(tx) if tx else None,
            "per_chunk_rtf_p50": pct(rtfs, 0.5),
            "per_chunk_rtf_p95": pct(rtfs, 0.95),
            "per_chunk_rtf_max": max(rtfs) if rtfs else None,
            "cpu_percent_effective_p50": pct(cpus, 0.5),
            "cpu_percent_effective_p95": pct(cpus, 0.95),
            "cpu_percent_effective_mean": (
                sum(cpus) / len(cpus) if cpus else None
            ),
            "cpu_time_delta_ms_total": (
                sum(c.cpu_time_delta_ms for c in self._chunks)
            ),
            "rss_mb_delta_total": (
                sum(
                    c.rss_mb_delta for c in self._chunks
                    if c.rss_mb_delta is not None
                ) if any(c.rss_mb_delta is not None for c in self._chunks)
                else None
            ),
            "slowest_5_chunks": [
                {
                    "chunk_index": c.chunk_index,
                    "start_s": round(c.start_s, 2),
                    "chunk_audio_ms": c.chunk_audio_ms,
                    "transcribe_ms": round(c.transcribe_ms, 1),
                    "rtf": (
                        round(c.transcribe_ms / c.chunk_audio_ms, 3)
                        if c.chunk_audio_ms > 0 else None
                    ),
                    "segment_count": c.segment_count,
                    "cpu_percent_effective": (
                        round(c.cpu_percent_effective, 1)
                        if c.cpu_percent_effective is not None else None
                    ),
                }
                for c in slowest
            ],
        }