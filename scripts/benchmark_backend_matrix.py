"""Benchmark the four backend variants against the same audio file.

Runs the file demo four times with different OPENVERSE_DEVICE values,
producing four CSVs for comparison.

Usage:
    python -m scripts.benchmark_backend_matrix --file sermon.mp3
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path


VARIANTS = [
    # (name, env_overrides, may_skip_reason)
    ("auto",         {}, None),
    ("cpu",          {"OPENVERSE_DEVICE": "cpu"}, None),
    ("cuda",         {"OPENVERSE_DEVICE": "cuda"},
        "no CUDA device detected"),
    ("remote",       {"OPENVERSE_DEVICE": "remote"},
        "OPENVERSE_COLAB_URL not set"),
]


def run_variant(name, overrides, output_csv):
    env = os.environ.copy()
    env.update(overrides)
    print(f"\n=== {name} ===")
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.demo_audio_pipeline",
         "--file", args.file, "--csv", str(output_csv)],
        env=env, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(f"  {name} skipped (exit {proc.returncode})")
        print(f"  stderr: {proc.stderr.strip()[:300]}")
        return False
    print(f"  -> {output_csv}")
    return True


def main():
    global args
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--out", default="renders")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = {}
    for name, overrides, skip in VARIANTS:
        results[name] = run_variant(
            name, overrides, out_dir / f"bench_{name}.csv",
        )

    print("\n=== Summary ===")
    for name, ok in results.items():
        print(f"  {name:8s}: {'ok' if ok else 'skipped'}")


if __name__ == "__main__":
    main()