"""Command-line denoiser.

    PYTHONPATH=src python -m denoise photo.jpg --method wavelet
    PYTHONPATH=src python -m denoise photo.jpg --method nlm --mode rgb --sigma flat -o out.png

Parameters come from results/tuned_params.json (written by experiment 03); if
that file is missing, the middle of each method's parameter grid is used.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from .colorspace import rgb_to_ycbcr
from .datasets import load_photo
from .methods import METHODS, denoise_rgb, denoise_ycbcr, load_tuned, lookup_params
from .noise import estimate_sigma_flat, estimate_sigma_mad

TUNED = Path(__file__).resolve().parents[2] / "results" / "tuned_params.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m denoise", description="Denoise a photo with a classical DSP method.")
    parser.add_argument("input", type=Path, help="input image (JPG/PNG/TIFF)")
    parser.add_argument("--method", default="wavelet", choices=sorted(METHODS))
    parser.add_argument("--mode", default="ycbcr", choices=["ycbcr", "rgb"], help="color handling (default: ycbcr)")
    parser.add_argument("--sigma", default="flat", choices=["flat", "mad"],
                        help="noise estimator: flat patches (default, robust to correlated noise) or MAD of the HH subband")
    parser.add_argument("-o", "--output", type=Path, help="output PNG (default: <input>_<method>.png)")
    args = parser.parse_args(argv)

    method = METHODS[args.method]
    if TUNED.exists():
        tuned = load_tuned(TUNED)["awgn"][args.method]
    else:
        middle = method.param_sets()[len(method.param_sets()) // 2]
        tuned = {"0.05": middle}
        print(f"{TUNED} not found: using {middle}")
    img = load_photo(args.input)
    estimator = estimate_sigma_flat if args.sigma == "flat" else estimate_sigma_mad
    t0 = time.perf_counter()
    if args.mode == "ycbcr":
        sigmas = estimator(rgb_to_ycbcr(img))
        out = denoise_ycbcr(img, method, tuned, sigmas=sigmas)
        print(f"estimated noise sigma ({args.sigma}): Y {sigmas[0]:.4f}, Cb {sigmas[1]:.4f}, Cr {sigmas[2]:.4f}")
    else:
        s = float(np.mean(estimator(img)))
        out = denoise_rgb(img, method, lookup_params(tuned, s))
        print(f"estimated noise sigma ({args.sigma}, mean of R, G, B): {s:.4f}")
    dt = time.perf_counter() - t0
    output = args.output or args.input.with_name(f"{args.input.stem}_{args.method}.png")
    Image.fromarray(np.round(np.clip(out, 0, 1) * 255).astype(np.uint8)).save(output)
    mp = img.shape[0] * img.shape[1] / 1e6
    print(f"{args.method} ({args.mode}): {dt:.2f} s for {mp:.2f} MP ({dt / mp:.2f} s/MP) -> {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
