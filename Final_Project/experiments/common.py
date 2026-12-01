"""Shared paths and helpers for the experiment scripts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

RESULTS = ROOT / "results"
DATA = ROOT / "data"
CLEAN_DIR = DATA / "clean"
REAL_DIR = DATA / "real"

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
    print(f"  saved {path.relative_to(ROOT)}")
    return path


def save_figure(fig: plt.Figure, name: str) -> Path:
    """Save a figure as PNG into results/ and close it."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / name
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  saved {path.relative_to(ROOT)}")
    return path
