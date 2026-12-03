"""Reproduce all results: run every experiment script in order.

Usage:
    python run_all.py           # full run
    python run_all.py --quick   # smaller grids for a fast check
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPERIMENTS = [
    "download_real_photos.py",  # public real high-ISO photos (PolyU) into data/real/; skipped without network
    "00_convolution_theorem.py",
    "01_noise_analysis.py",
    "03_param_tuning.py",  # before 02: 02 evaluates the parameters tuned here on the test set
    "02_benchmark_synthetic.py",
    "04_real_photos.py",
    "05_anscombe.py",
    "collect_report_figures.py",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="smaller run for a fast check")
    args = parser.parse_args()

    total_start = time.perf_counter()
    for name in EXPERIMENTS:
        cmd = [sys.executable, str(ROOT / "experiments" / name)] + (["--quick"] if args.quick else [])
        start = time.perf_counter()
        print(f"\n=== {name} ===", flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        print(f"=== {name}: {time.perf_counter() - start:.1f} s, exit code {result.returncode} ===", flush=True)
        if result.returncode != 0:
            print(f"Stopping: {name} failed.", file=sys.stderr)
            return result.returncode
    print(f"\nAll experiments finished in {time.perf_counter() - total_start:.1f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
