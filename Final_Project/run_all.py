"""Run the whole project: download the data, run every experiment, copy the report figures.

Usage:
    python run_all.py           # full run (about 5-6 minutes)
    python run_all.py --quick   # smaller run for a fast check
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

EXPERIMENTS = [
    "00_convolution_theorem.py",
    "01_noise_analysis.py",
    "03_param_tuning.py",  # before 02: 02 tests the parameters tuned here
    "02_benchmark_synthetic.py",
    "04_real_photos.py",
    "05_anscombe.py",
]

# Figures used in README.md and report/report.md
REPORT_FIGURES = [
    "noise_spectrum_radial.png",
    "noise_vs_brightness.png",
    "real_noise_estimators.png",
    "conv_runtime.png",
    "tuning_optimal_params.png",
    "benchmark_psnr_ssim.png",
    "method_noise.png",
    "wiener_weakness.png",
    "color_crops.png",
    "anscombe_gain.png",
    "real_benchmark.png",
    "real_crops_NikonD800_10_100_6400_planandsofa_2.png",
]


def download_real_photos() -> None:
    """Real high-ISO photos with a reference (PolyU dataset) into data/real/; skipped without network."""
    from denoise.datasets import download_polyu

    try:
        n = download_polyu(ROOT / "data" / "real")
        print(f"  {n} real photos with a reference in data/real/")
    except OSError as err:
        print(f"  download failed ({err}); using the photos already in data/real/")


def copy_report_figures() -> None:
    dest = ROOT / "report" / "figures"
    dest.mkdir(parents=True, exist_ok=True)
    for name in REPORT_FIGURES:
        src = ROOT / "results" / name
        if src.exists():
            shutil.copy2(src, dest / name)
        else:
            print(f"  missing figure: {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true", help="smaller run for a fast check")
    args = parser.parse_args()

    total_start = time.perf_counter()
    print("=== downloading real photos ===", flush=True)
    download_real_photos()
    for name in EXPERIMENTS:
        cmd = [sys.executable, str(ROOT / "experiments" / name)] + (["--quick"] if args.quick else [])
        start = time.perf_counter()
        print(f"\n=== {name} ===", flush=True)
        result = subprocess.run(cmd, cwd=ROOT)
        print(f"=== {name}: {time.perf_counter() - start:.1f} s, exit code {result.returncode} ===", flush=True)
        if result.returncode != 0:
            print(f"Stopping: {name} failed.", file=sys.stderr)
            return result.returncode
    copy_report_figures()
    print(f"\nAll experiments finished in {time.perf_counter() - total_start:.1f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
