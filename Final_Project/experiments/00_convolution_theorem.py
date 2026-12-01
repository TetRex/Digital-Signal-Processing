"""Experiment 00: Gaussian filter by direct, separable and FFT convolution.

* Checks that the three implementations give the same result (convolution theorem).
* Measures runtime vs kernel size on a 512x512 image: O(k^2), O(k) and ~O(1) per pixel.
* Compares the measured frequency response of the sampled kernel with the
  analytic Gaussian response exp(-2 pi^2 s^2 f^2).

Outputs: results/conv_runtime.csv, results/conv_runtime.png, results/gaussian_frequency_response.png
"""

from __future__ import annotations

from common import COLORS, parse_args, save_figure, save_table  # first: sets sys.path and the Agg backend

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from skimage import data, img_as_float

from denoise.metrics import timed
from denoise.spatial import gaussian_denoise, gaussian_kernel_1d

MAX_DIRECT2D_SIZE = 41  # the O(k^2) version gets slow beyond this


def best_time(fn, repeats: int) -> tuple[np.ndarray, float]:
    times, out = [], None
    for _ in range(repeats):
        out, t = timed(fn)
        times.append(t)
    return out, min(times)


def main() -> None:
    args = parse_args(__doc__)
    print("Running experiment 00: convolution theorem and Gaussian runtime")
    img = img_as_float(data.camera())  # 512x512
    sigmas = [0.5, 1, 2, 3, 5, 7, 10] if args.quick else [0.5, 1, 1.5, 2, 3, 4, 5, 6.67, 8.33, 10, 13.33, 16.67]
    repeats = 1 if args.quick else 3

    rows = []
    for s in sigmas:
        size = gaussian_kernel_1d(s).size
        sep, t_sep = best_time(lambda: gaussian_denoise(img, s, "separable"), repeats)
        fft, t_fft = best_time(lambda: gaussian_denoise(img, s, "fft"), repeats)
        row = {
            "kernel_sigma": s,
            "kernel_size": size,
            "t_separable_s": t_sep,
            "t_fft_s": t_fft,
            "max_abs_diff_fft_vs_separable": float(np.max(np.abs(sep - fft))),
            "t_direct2d_s": np.nan,
            "max_abs_diff_direct2d_vs_separable": np.nan,
        }
        if size <= MAX_DIRECT2D_SIZE:
            d2, t_d2 = best_time(lambda: gaussian_denoise(img, s, "direct2d"), repeats)
            row["t_direct2d_s"] = t_d2
            row["max_abs_diff_direct2d_vs_separable"] = float(np.max(np.abs(sep - d2)))
        rows.append(row)
        print(
            f"  size {size:3d}: separable {t_sep * 1e3:7.1f} ms, fft {t_fft * 1e3:7.1f} ms, "
            f"direct2d {row['t_direct2d_s'] * 1e3:8.1f} ms, max|sep-fft| {row['max_abs_diff_fft_vs_separable']:.1e}"
        )

    save_table(pd.DataFrame(rows), "conv_runtime.csv")
    df = pd.DataFrame(rows)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    ax1.plot(df.kernel_size, df.t_direct2d_s * 1e3, "o-", color=COLORS[0], label="direct 2D, O(k²)")
    ax1.plot(df.kernel_size, df.t_separable_s * 1e3, "s-", color=COLORS[1], label="separable, O(k)")
    ax1.plot(df.kernel_size, df.t_fft_s * 1e3, "^-", color=COLORS[2], label="FFT, O(log N)")
    ax1.set_yscale("log")
    ax1.set_xlabel("Kernel side k (pixels)")
    ax1.set_ylabel("Runtime (ms, log scale)")
    ax1.set_title("Gaussian filter runtime on a 512×512 image")
    ax1.set_xlim(0, df.kernel_size.max() + 5)
    ax1.grid(True, which="both", alpha=0.4)
    ax1.legend()

    ax2.semilogy(df.kernel_size, df.max_abs_diff_fft_vs_separable, "^-", color=COLORS[2], label="FFT vs separable")
    ax2.semilogy(df.kernel_size, df.max_abs_diff_direct2d_vs_separable, "o-", color=COLORS[0], label="direct 2D vs separable")
    ax2.axhline(1e-10, color="gray", ls="--", label="test tolerance 1e-10")
    ax2.set_xlabel("Kernel side k (pixels)")
    ax2.set_ylabel("Max |difference| (0..1 intensity scale)")
    ax2.set_title("Agreement of the three implementations")
    ax2.set_xlim(0, df.kernel_size.max() + 5)
    ax2.set_ylim(1e-18, 1e-8)
    ax2.grid(True, which="both", alpha=0.4)
    ax2.legend()
    save_figure(fig, "conv_runtime.png")

    # Frequency response of the sampled kernel vs the analytic Gaussian
    fig, ax = plt.subplots(figsize=(6, 4))
    f = np.linspace(0, 0.5, 512)
    for i, s in enumerate([0.5, 1.0, 2.0, 4.0]):
        g = gaussian_kernel_1d(s)
        n = np.arange(g.size) - g.size // 2
        h = np.abs(np.exp(-2j * np.pi * np.outer(f, n)) @ g)  # DTFT of the kernel
        ax.plot(f, h, color=COLORS[i], label=f"s = {s} px (sampled kernel)")
        ax.plot(f, np.exp(-2 * np.pi**2 * s**2 * f**2), "--", color=COLORS[i], alpha=0.7)
    ax.set_xlabel("Spatial frequency (cycles/pixel)")
    ax.set_ylabel("|H(f)|")
    ax.set_title("Gaussian kernel frequency response (dashed: analytic)")
    ax.set_xlim(0, 0.5)
    ax.set_ylim(0, 1.05)
    ax.grid(True, alpha=0.4)
    ax.legend(loc="center right", bbox_to_anchor=(1.0, 0.33))
    save_figure(fig, "gaussian_frequency_response.png")


if __name__ == "__main__":
    main()
