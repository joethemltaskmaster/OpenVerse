"""Analyze a chunks CSV for temporal trends and outlier chunks.

Usage:
    python -m scripts.analyze_chunks "renders\cold_30min_webrtc_chunks.csv"
    python -m scripts.analyze_chunks "renders\cold_30min_webrtc_chunks.csv" --top 40
    python -m scripts.analyze_chunks "renders\cold_30min_webrtc_chunks.csv" --no-quartiles

Prints:
    - Quartile breakdown (chunk_index quartiles)
    - Temporal trend verdict (Q4 vs Q1)
    - CPU utilisation trend (throttling signal)
    - Top N slowest chunks with position percentiles
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path


def _safe_float(row: dict, key: str):
    v = row.get(key)
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    # sort by chunk_index to guarantee chronology
    rows.sort(key=lambda r: int(r["chunk_index"]))
    return rows


def _pct(values: list[float], p: float):
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, int(len(s) * p))
    return s[idx]


def print_quartiles(rows: list[dict]) -> None:
    n = len(rows)
    if n < 4:
        print(f"Only {n} chunks — quartile analysis not meaningful.\n")
        return

    q = n // 4
    quartiles = [
        ("Q1", rows[0:q]),
        ("Q2", rows[q:2 * q]),
        ("Q3", rows[2 * q:3 * q]),
        ("Q4", rows[3 * q:]),
    ]

    print("=" * 78)
    print("  QUARTILE ANALYSIS (by chunk_index — chronological)")
    print("=" * 78)
    print(f"  {'Q':<4s} {'n':>4s} "
          f"{'tx_ms_mean':>11s} {'tx_ms_p95':>11s} "
          f"{'audio_ms_mean':>14s} "
          f"{'cpu%_mean':>10s} {'rtf_mean':>10s}")
    print("-" * 78)

    quartile_stats = []
    for name, qrows in quartiles:
        tx = [float(r["transcribe_ms"]) for r in qrows]
        au = [float(r["chunk_audio_ms"]) for r in qrows]
        cpu = [
            _safe_float(r, "cpu_percent_effective") for r in qrows
        ]
        cpu = [c for c in cpu if c is not None]
        rtf = [t / a for t, a in zip(tx, au) if a > 0]

        tx_mean = statistics.mean(tx)
        tx_p95 = _pct(tx, 0.95)
        au_mean = statistics.mean(au)
        cpu_mean = statistics.mean(cpu) if cpu else None
        rtf_mean = statistics.mean(rtf) if rtf else None

        print(f"  {name:<4s} {len(qrows):>4d} "
              f"{tx_mean:>11.0f} {tx_p95:>11.0f} "
              f"{au_mean:>14.0f} "
              f"{(cpu_mean if cpu_mean is not None else -1):>10.0f} "
              f"{(rtf_mean if rtf_mean is not None else 0):>10.2f}")

        quartile_stats.append({
            "name": name, "tx_mean": tx_mean, "tx_p95": tx_p95,
            "audio_mean": au_mean, "cpu_mean": cpu_mean,
            "rtf_mean": rtf_mean,
        })

    print("-" * 78)

    # Temporal trend verdict
    q1, q4 = quartile_stats[0], quartile_stats[-1]
    tx_change_pct = ((q4["tx_mean"] - q1["tx_mean"]) / q1["tx_mean"]) * 100
    print(f"\n  Transcribe time change Q1 → Q4: {tx_change_pct:+.1f}% "
          f"(Q1={q1['tx_mean']:.0f} ms, Q4={q4['tx_mean']:.0f} ms)")
    if tx_change_pct > 20:
        print("  ⚠ SUSTAINED DEGRADATION: Q4 is >20% slower than Q1.")
        print("    Likely causes: thermal throttling, memory pressure, "
              "progressive slowdown.")
    elif tx_change_pct > 10:
        print("  ⚠ MILD DEGRADATION: Q4 is 10-20% slower than Q1.")
    else:
        print("  ✓ No significant temporal degradation — "
              "chunk cost is stable throughout the run.")

    if q1["cpu_mean"] is not None and q4["cpu_mean"] is not None:
        cpu_change = q4["cpu_mean"] - q1["cpu_mean"]
        print(f"\n  CPU% change Q1 → Q4: {q1['cpu_mean']:.0f}% → "
              f"{q4['cpu_mean']:.0f}%  ({cpu_change:+.0f} pts)")
        if cpu_change < -50:
            print("  ⚠ CPU% DROPPED significantly — "
                  "throttling or contention indicator.")
        elif cpu_change > 50:
            print("  Note: CPU% INCREASED — later chunks work harder "
                  "(longer audio, more decoding).")
        else:
            print("  ✓ CPU% stable — no throttling signal from this metric.")

    if q1["audio_mean"] > 0:
        au_change = ((q4["audio_mean"] - q1["audio_mean"]) /
                     q1["audio_mean"]) * 100
        print(f"\n  Avg chunk duration change Q1 → Q4: {au_change:+.1f}% "
              f"(Q1={q1['audio_mean']:.0f} ms, Q4={q4['audio_mean']:.0f} ms)")
        if abs(au_change) > 20:
            print("  Note: chunk size CHANGED — speech density varies "
                  "across the recording.")

    print("=" * 78)


def print_top(rows: list[dict], top_n: int) -> None:
    n = len(rows)
    rows_sorted = sorted(rows, key=lambda r: float(r["transcribe_ms"]),
                         reverse=True)

    print(f"\n{'=' * 78}")
    print(f"  TOP {top_n} SLOWEST CHUNKS (by transcribe_ms)")
    print(f"{'=' * 78}")
    print(f"  {'idx':>6s} {'pos%':>6s} "
          f"{'start_s':>9s} {'audio_ms':>9s} "
          f"{'tx_ms':>9s} {'rtf':>6s} "
          f"{'segs':>5s} {'chars':>6s} "
          f"{'cpu%':>6s} {'rss_MB':>7s}")
    print("-" * 78)

    median_tx = statistics.median(
        [float(r["transcribe_ms"]) for r in rows]
    )

    for r in rows_sorted[:top_n]:
        idx = int(r["chunk_index"])
        pos_pct = 100.0 * idx / max(1, n - 1)
        audio_ms = float(r["chunk_audio_ms"])
        tx_ms = float(r["transcribe_ms"])
        rtf = tx_ms / audio_ms if audio_ms > 0 else 0
        segs = r.get("segment_count", "")
        chars = r.get("text_chars", "")
        cpu = _safe_float(r, "cpu_percent_effective")
        rss = _safe_float(r, "rss_mb_after")
        cpu_s = f"{cpu:.0f}" if cpu is not None else "—"
        rss_s = f"{rss:.0f}" if rss is not None else "—"
        ratio = tx_ms / median_tx if median_tx > 0 else 0
        flag = " ⚠" if ratio > 3 else ""
        print(f"  {idx:>6d} {pos_pct:>5.1f}% "
              f"{float(r['start_s']):>9.2f} {audio_ms:>9.0f} "
              f"{tx_ms:>9.0f} {rtf:>6.2f} "
              f"{segs:>5s} {chars:>6s} "
              f"{cpu_s:>6s} {rss_s:>7s}{flag}")

    print("-" * 78)
    print(f"  Median transcribe_ms across all {n} chunks: {median_tx:.0f}")
    print(f"  Chunks with transcribe_ms > 3× median marked ⚠ — inspect these.")
    print(f"{'=' * 78}\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--no-quartiles", action="store_true")
    ap.add_argument("--no-top", action="store_true")
    args = ap.parse_args()

    if not Path(args.csv_path).exists():
        print(f"ERROR: file not found: {args.csv_path}", file=sys.stderr)
        return 2

    try:
        rows = _load(args.csv_path)
    except Exception as exc:
        print(f"ERROR: could not read CSV: {exc}", file=sys.stderr)
        return 2

    if not rows:
        print("ERROR: no chunks in CSV", file=sys.stderr)
        return 2

    print(f"\nLoaded {len(rows)} chunks from {args.csv_path}\n")

    if not args.no_quartiles:
        print_quartiles(rows)

    if not args.no_top:
        print_top(rows, args.top)

    return 0


if __name__ == "__main__":
    sys.exit(main())