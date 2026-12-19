"""Verify per-chunk CPU timing via time.process_time() is real."""
from __future__ import annotations

import time

import pytest


def test_process_time_nonzero_for_busy_loop():
    t0 = time.process_time()
    sum(range(10 ** 6))
    t1 = time.process_time()
    assert (t1 - t0) > 0.01, "CPU delta should be >10 ms for a 1M-iter loop"


def test_process_time_near_zero_for_sleep():
    t0 = time.process_time()
    time.sleep(0.1)
    t1 = time.process_time()
    assert (t1 - t0) < 0.005, "CPU delta should be ~0 during sleep"


def test_cpu_percent_effective_formula():
    cpu_ms = 300.0
    wall_ms = 100.0
    pct = cpu_ms / wall_ms * 100
    assert pct == 300.0    # 3 cores worth of CPU during 1 core of wall


def test_cpu_percent_effective_handles_zero_wall():
    cpu_ms = 0.0
    wall_ms = 0.0
    pct = (cpu_ms / wall_ms * 100) if wall_ms > 0 else None
    assert pct is None


def test_busy_chunk_reports_cpu():
    """A chunk doing CPU work should report cpu_percent_effective > 0."""
    wall_t0 = time.perf_counter()
    cpu_t0 = time.process_time()
    sum(range(10 ** 6))
    wall_ms = (time.perf_counter() - wall_t0) * 1000
    cpu_ms = (time.process_time() - cpu_t0) * 1000
    pct = cpu_ms / wall_ms * 100
    assert pct >= 90.0, "single-thread busy loop should show ~100%"