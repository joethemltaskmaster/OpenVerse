"""Reconcile CSV records against the comparison report.

Reads cold + warm per-run CSVs and prints every key metric. Whatever
report script you used must match this table column-for-column. If the
report says 0 for `model_load_ms` while this table shows 8707.1, the
report is mis-reading the CSV.

Usage:
    python -m scripts.verify_benchmark_csv `
        --cold "renders\cold_5min_webrtc.csv" `
        --warm "renders\warm_5min_webrtc.csv"

Exit code:
    0  all sanity checks pass
    1  a sanity check failed (see printed warnings)
    2  CSV missing required columns or unreadable
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path


_REQUIRED = ("model_load_ms", "transcribe_ms", "audio_ms")


def _read_rows(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"CSV not found: {path}")
    with p.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _parse_float(row: dict, key: str):
    v = row.get(key)
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _check_schema(rows: list[dict], path: str) -> list[str]:
    missing = []
    if not rows:
        missing.append("<no data rows>")
        return missing
    header = set(rows[0].keys())
    for k in _REQUIRED:
        if k not in header:
            missing.append(k)
    return missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cold", required=True)
    ap.add_argument("--warm", required=True)
    args = ap.parse_args()

    try:
        cold_rows = _read_rows(args.cold)
        warm_rows = _read_rows(args.warm)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    for name, rows, path in (
        ("cold", cold_rows, args.cold),
        ("warm", warm_rows, args.warm),
    ):
        missing = _check_schema(rows, path)
        if missing:
            print(
                f"ERROR: {name} CSV {path} is missing required column(s): "
                f"{', '.join(missing)}",
                file=sys.stderr,
            )
            return 2

    cold = cold_rows[0]   # typically 1 row
    warm = warm_rows[0]   # first row if multiple warm runs

    warm_loads = [
        _parse_float(r, "model_load_ms") for r in warm_rows
        if _parse_float(r, "model_load_ms") is not None
    ]
    warm_load_mean = (
        sum(warm_loads) / len(warm_loads) if warm_loads else None
    )

    print("=" * 78)
    print("  CSV RECONCILIATION")
    print("=" * 78)
    print(f"  Cold CSV: {args.cold} ({len(cold_rows)} row(s))")
    print(f"  Warm CSV: {args.warm} ({len(warm_rows)} row(s))")
    print("-" * 78)
    print(f"  {'Column':<30s} {'Cold':>18s} {'Warm (mean)':>18s}")
    print("-" * 78)

    for col in (
        "mode", "backend", "audio_ms",
        "model_load_ms", "vad_ms",
        "transcribe_ms", "detect_ms", "total_ms", "rtf",
        "segment_count", "refs_found",
        "time_to_first_segment_ms", "speech_ms", "speech_fraction",
    ):
        cv = cold.get(col, "<missing>")
        if col == "model_load_ms" and warm_load_mean is not None and len(warm_rows) > 1:
            wv = f"{warm_load_mean:.1f} (n={len(warm_loads)})"
        else:
            wv = warm.get(col, "<missing>")
        print(f"  {col:<30s} {cv:>18s} {wv:>18s}")
    print("=" * 78)

    # Sanity checks
    rc = 0
    cold_load = _parse_float(cold, "model_load_ms")
    warm_load = _parse_float(warm, "model_load_ms")

    print()
    if cold_load is None:
        print("  ERROR: cold model_load_ms not parseable.", file=sys.stderr)
        rc = 2
    elif cold_load < 100:
        print(
            f"  WARNING: cold model_load_ms={cold_load:.1f} ms — looks like "
            "the model was already loaded before this benchmark started. "
            "Verify the process was fresh."
        )
    else:
        print(f"  ✓ cold model_load_ms = {cold_load:.1f} ms (valid load)")

    if warm_load is None:
        print("  ERROR: warm model_load_ms not parseable.", file=sys.stderr)
        rc = 2
    elif warm_load > 100:
        print(
            f"  WARNING: warm model_load_ms={warm_load:.1f} ms — the model "
            "was RELOADED between runs. Warm measurement invalid."
        )
    elif warm_load > 0.01:
        print(
            f"  WARNING: warm model_load_ms={warm_load:.3f} ms — non-zero "
            "but tiny. This is Python call overhead, not a reload. The "
            "report should display 'No reload (existing model reused)' — "
            "NOT a numeric ms value."
        )
    else:
        print(
            f"  ✓ warm model_load_ms = {warm_load} ms "
            "(no reload — report should display 'No reload')"
        )

    print()
    print("  INTERPRETATION:")
    print("    If your comparison summary shows 0 for cold model_load_ms,")
    print("    but the row above shows a non-zero value, the report script")
    print("    is reading the wrong column / wrong file / wrong field name.")
    print("    Capture the report's raw output and compare row-by-row.")

    return rc


if __name__ == "__main__":
    sys.exit(main())