"""Copy the figures used in report/report.md from results/ into report/figures/ (run last)."""

from __future__ import annotations

import shutil

from common import RESULTS, ROOT, parse_args

FIGURES = [
    "noise_spectrum_2d.png",
    "noise_spectrum_radial.png",
    "noise_vs_brightness.png",
    "real_noise_vs_brightness.png",
    "luma_chroma_sigma.png",
    "mad_check.png",
    "real_noise_estimators.png",
    "conv_runtime.png",
    "wavelet_comparison.png",
    "tuning_optimal_params.png",
    "benchmark_psnr_ssim.png",
    "method_noise.png",
    "wiener_weakness.png",
    "benchmark_color.png",
    "color_crops.png",
    "anscombe_stabilization.png",
    "anscombe_gain.png",
    "real_benchmark.png",
    "real_crops_NikonD800_10_100_6400_planandsofa_2.png",
    "real_residual_spectrum.png",
]


def main() -> None:
    parse_args(__doc__)
    dest = ROOT / "report" / "figures"
    dest.mkdir(parents=True, exist_ok=True)
    missing = []
    for name in FIGURES:
        src = RESULTS / name
        if src.exists():
            shutil.copy2(src, dest / name)
        else:
            missing.append(name)
    print(f"  copied {len(FIGURES) - len(missing)} figures to report/figures/")
    if missing:
        print(f"  missing (experiment not run or no real photos): {', '.join(missing)}")


if __name__ == "__main__":
    main()
