"""Shared paths and helpers for the experiment scripts."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

RESULTS = Path(os.environ.get("DENOISE_RESULTS_DIR", ROOT / "results"))  # override only for code-path checks
DATA = ROOT / "data"
CLEAN_DIR = DATA / "clean"
# DENOISE_REAL_DIR points experiment 04 at another folder (used to check its code paths)
REAL_DIR = Path(os.environ.get("DENOISE_REAL_DIR", DATA / "real"))

SEED = 42

# MATLAB-like default color order (matplotlib "tab10")
COLORS = plt.rcParams["axes.prop_cycle"].by_key()["color"]


def parse_args(description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--quick", action="store_true", help="smaller run for a fast check")
    return parser.parse_args()


def save_table(df, name: str) -> Path:
    """Save a pandas DataFrame as CSV into results/."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / name
    df.to_csv(path, index=False, float_format="%.6g")
    print(f"  saved {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return path


def save_figure(fig: plt.Figure, name: str) -> Path:
    """Save a figure as PNG into results/ and close it."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / name
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  saved {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return path


def run_parallel(fn, jobs: list, workers: int | None = None) -> list:
    """Run ``fn(job)`` for every job in worker processes; results keep the order of ``jobs``.

    Each job is independent and seeds its own noise, so the results do not
    depend on the number of workers.
    """
    import os
    from concurrent.futures import ProcessPoolExecutor

    workers = workers or min(8, os.cpu_count() or 1)
    if workers <= 1 or len(jobs) <= 1:
        return [fn(job) for job in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, jobs, chunksize=1))


def noise_seed(image_index: int, level_index: int, offset: int = 0) -> int:
    """Deterministic seed for one (image, noise level) pair."""
    return SEED + 1000 * offset + 100 * level_index + image_index
