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