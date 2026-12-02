"""Experiment 03: parameter tuning on the validation set (kodim01-08).

Phase 1 (AWGN per RGB channel, sigma in SIGMAS): every method is run with
every parameter set of its grid (``METHODS`` in ``src/denoise/methods.py``);
for each noise level the parameters with the highest mean validation PSNR
are selected. Methods estimate the noise sigma themselves (blind).

Phase 2 (color): for the YCbCr mode (Y, Cb, Cr filtered separately, each with
parameters looked up from its own estimated sigma), the chroma factor k
(Cb/Cr use the parameters for k x their estimated sigma) is selected on the
validation set, using noise from the simulated camera pipeline.

The test set is not touched here; experiment 02 evaluates the selected
parameters on it.

Outputs in results/: tuning_grid.csv, tuning_chroma.csv, tuned_params.json,
tuning_optimal_params.png, tuning_curves.png, wavelet_comparison.png
"""

from __future__ import annotations

from common import (  # first: sys.path, backend
    CLEAN_DIR,
    COLORS,
    RESULTS,
    noise_seed,
    parse_args,
    run_parallel,
    save_figure,
    save_table,
)

import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from denoise.datasets import load_clean_images
from denoise.methods import METHODS, denoise_rgb, denoise_ycbcr, lookup_params, save_tuned
from denoise.metrics import psnr, ssim
from denoise.noise import ISO_PRESETS, add_awgn, estimate_sigma_mad, simulate_camera_pipeline

SIGMAS = [0.02, 0.05, 0.08, 0.12, 0.16, 0.20]
CHROMA_FACTORS = [1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0]
COLOR_METHODS = ["gaussian", "wiener_local", "wavelet", "bilateral", "nlm"]
CAMERA_CONDITIONS = ["ISO3200", "ISO12800"]
VAL_OFFSET = 1  # seed offset for the validation set


def tune_job(job: tuple) -> list[dict]:
    name, img, li, sigma, ii = job
    noisy = add_awgn(img, sigma, seed=noise_seed(ii, li, VAL_OFFSET))
    rows = []
    for method in METHODS.values():
        for params in method.param_sets():
            out = denoise_rgb(noisy, method, params)
            rows.append({"image": name, "sigma": sigma, "method": method.name,
                         "params": json.dumps(params, sort_keys=True),
                         "psnr": psnr(img, out), "ssim": ssim(img, out)})
    return rows


def chroma_job(job: tuple) -> list[dict]:
    name, img, ci, iso, ii, tuned = job
    a, b = ISO_PRESETS[iso]
    noisy, ref = simulate_camera_pipeline(img, a, b, seed=noise_seed(ii, ci, VAL_OFFSET + 10), jpeg_quality=90)
    rows = [{"image": name, "condition": iso, "method": "noisy", "mode": "none", "chroma_factor": np.nan,
             "psnr": psnr(ref, noisy), "ssim": ssim(ref, noisy)}]
    for mname in COLOR_METHODS:
        method = METHODS[mname]
        # RGB mode: one parameter set, looked up with the mean estimated sigma of R, G, B
        out = denoise_rgb(noisy, method, lookup_params(tuned[mname], float(np.mean(estimate_sigma_mad(noisy)))))
        rows.append({"image": name, "condition": iso, "method": mname, "mode": "RGB", "chroma_factor": np.nan,
                     "psnr": psnr(ref, out), "ssim": ssim(ref, out)})
        for k in CHROMA_FACTORS:
            out = denoise_ycbcr(noisy, method, tuned[mname], chroma_factor=k)
            rows.append({"image": name, "condition": iso, "method": mname, "mode": "YCbCr", "chroma_factor": k,
                         "psnr": psnr(ref, out), "ssim": ssim(ref, out)})
    return rows


def main() -> None:
    args = parse_args(__doc__)
    print("Running experiment 03: parameter tuning on the validation set")
    validation, _, source = load_clean_images(CLEAN_DIR)
    if args.quick:
        validation = dict(list(validation.items())[:2])
    print(f"  {source}: {len(validation)} validation images, {sum(len(m.param_sets()) for m in METHODS.values())} "
          f"parameter sets x {len(SIGMAS)} noise levels")

    # ---------------- phase 1: AWGN grid search
    jobs = [(name, img, li, s, ii) for ii, (name, img) in enumerate(validation.items()) for li, s in enumerate(SIGMAS)]
    grid = pd.DataFrame([r for rows in run_parallel(tune_job, jobs) for r in rows])
    save_table(grid, "tuning_grid.csv")
    mean = grid.groupby(["method", "sigma", "params"], as_index=False)[["psnr", "ssim"]].mean()
    best = mean.loc[mean.groupby(["method", "sigma"]).psnr.idxmax()].sort_values(["method", "sigma"])
    tuned = {m: {f"{s:g}": json.loads(p) for s, p in zip(d.sigma, d.params)} for m, d in best.groupby("method")}
    print("  best parameters (mean validation PSNR):")
    for _, r in best.iterrows():
        print(f"    {r.method:13s} sigma={r.sigma:.2f}  {r.params:70s} {r.psnr:6.2f} dB")

    # ---------------- phase 2: chroma factor for the YCbCr mode
    jobs = [(name, img, ci, iso, ii, tuned) for ii, (name, img) in enumerate(validation.items())
            for ci, iso in enumerate(CAMERA_CONDITIONS)]
    chroma = pd.DataFrame([r for rows in run_parallel(chroma_job, jobs) for r in rows])
    save_table(chroma, "tuning_chroma.csv")
    ycc = chroma[chroma["mode"] == "YCbCr"].groupby(["method", "chroma_factor"]).psnr.mean().reset_index()
    best_k = {m: float(d.loc[d.psnr.idxmax(), "chroma_factor"]) for m, d in ycc.groupby("method")}
    print("  chroma factor (mean validation PSNR over camera-pipeline conditions):")
    print(ycc.pivot(index="method", columns="chroma_factor", values="psnr").round(2).to_string())
    save_tuned({"awgn": tuned, "chroma_factor": best_k}, RESULTS / "tuned_params.json")
    print(f"  saved results/tuned_params.json  (chroma factors: {best_k})")

    plot_optimal_params(best)
    plot_tuning_curves(mean)
    plot_wavelets(mean)


# ---------------------------------------------------------------- figures


def plot_optimal_params(best: pd.DataFrame) -> None:
    # parameter columns get a "p_" prefix: the Gaussian's kernel "sigma" must not overwrite the noise "sigma"
    p = {m: pd.concat([d, pd.DataFrame([json.loads(x) for x in d.params], index=d.index).add_prefix("p_")], axis=1)
         for m, d in best.groupby("method")}
    panels = [
        ("gaussian", ["sigma"], "Kernel σ (pixels, 0 = no filtering)", (-0.1, 3.5)),
        ("wiener_local", ["window"], "Window side (pixels)", (0, 17)),
        ("wiener_freq", ["psd_smoothing"], "PSD smoothing (frequency bins)", (0, 34)),
        ("median", ["size"], "Window side (pixels)", (0, 10)),
        ("bilateral", ["sigma_s", "sigma_r_factor"], "σ_s (pixels) / σ_r factor", (0, 6.5)),
        ("nlm", ["h_factor"], "h / σ", (0, 1.3)),
        ("wavelet", ["levels"], "Decomposition levels", (0, 6)),
    ]
    fig, axes = plt.subplots(2, 4, figsize=(16, 7), layout="constrained")
    for ax, (m, cols, ylabel, ylim) in zip(axes.ravel(), panels):
        d = p[m]
        for j, col in enumerate(cols):
            ax.plot(d.sigma, d["p_" + col], "o-", color=COLORS[j], label=col)
        if m == "wavelet":
            for s, w, r, md, lv in zip(d.sigma, d.p_wavelet, d.p_rule, d.p_mode, d.p_levels):
                ax.annotate(f"{w}\n{r}/{md}", (s, lv), textcoords="offset points", xytext=(0, 8),
                            ha="center", fontsize=6)
        ax.set_title(f"{METHODS[m].label}: optimal parameter")
        ax.set_xlabel("Noise σ (0..1 scale)")
        ax.set_ylabel(ylabel)
        ax.set_xlim(0, 0.22)
        ax.set_ylim(*ylim)
        ax.grid(True, alpha=0.4)
        if len(cols) > 1:
            ax.legend(fontsize=8)
    axes.ravel()[-1].axis("off")
    fig.suptitle("Parameters with the highest mean validation PSNR vs noise level (AWGN, kodim01-08)")
    save_figure(fig, "tuning_optimal_params.png")


def plot_tuning_curves(mean: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2), layout="constrained")
    for ax, (m, key, xlabel) in zip(axes, [("gaussian", "sigma", "Kernel σ (pixels)"),
                                           ("wiener_local", "window", "Window side (pixels)"),
                                           ("nlm", "h_factor", "h / σ")]):
        d = mean[mean.method == m].copy()
        d["x"] = [json.loads(p)[key] for p in d.params]
        for j, (s, g) in enumerate(d.groupby("sigma")):
            g = g.sort_values("x")
            ax.plot(g.x, g.psnr, "o-", ms=3, color=COLORS[j], label=f"σ = {s:g}")
        ax.set_title(f"{METHODS[m].label}: validation PSNR vs parameter")
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Mean PSNR (dB)")
        ax.set_xlim(d.x.min() - 0.1 * np.ptp(d.x), d.x.max() + 0.1 * np.ptp(d.x))
        ax.set_ylim(np.floor(d.psnr.min()) - 0.5, np.ceil(d.psnr.max()) + 0.5)
        ax.grid(True, alpha=0.4)
        ax.legend(fontsize=7)
    save_figure(fig, "tuning_curves.png")


def plot_wavelets(mean: pd.DataFrame) -> None:
    d = mean[mean.method == "wavelet"].copy()
    params = pd.DataFrame([json.loads(p) for p in d.params], index=d.index)
    d = pd.concat([d, params], axis=1)
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), layout="constrained")
    styles = {0.05: "-", 0.12: "--", 0.2: ":"}
    for j, w in enumerate(["haar", "db4", "sym8"]):
        for s, ls in styles.items():
            g = d[(d.wavelet == w) & (d.rule == "bayes") & (d["mode"] == "soft") & np.isclose(d.sigma, s)]
            g = g.sort_values("levels")
            axes[0].plot(g.levels, g.psnr, "o" + ls, color=COLORS[j], ms=4, label=f"{w}, σ={s:g}")
    axes[0].set_title("BayesShrink (soft): wavelet and number of levels")
    axes[0].set_xlabel("Decomposition levels")
    axes[0].set_ylabel("Mean validation PSNR (dB)")
    axes[0].set_xlim(0.5, 5.5)
    axes[0].set_ylim(np.floor(d.psnr.min()), np.ceil(d.psnr.max()) + 0.5)
    axes[0].grid(True, alpha=0.4)
    axes[0].legend(fontsize=7, ncol=3)

    for j, (rule, mode) in enumerate([("visu", "soft"), ("visu", "hard"), ("bayes", "soft"), ("bayes", "hard")]):
        g = d[(d.rule == rule) & (d["mode"] == mode)].groupby("sigma").psnr.max()
        axes[1].plot(g.index, g.values, "o-", color=COLORS[j], label=f"{rule.capitalize()}Shrink, {mode} (best wavelet/levels)")
    noisy = [10 * np.log10(1 / s**2) for s in SIGMAS]
    axes[1].plot(SIGMAS, noisy, "k--", label="noisy input")
    axes[1].set_title("Threshold rule and shrinkage type")
    axes[1].set_xlabel("Noise σ (0..1 scale)")
    axes[1].set_ylabel("Mean validation PSNR (dB)")
    axes[1].set_xlim(0, 0.22)
    axes[1].set_ylim(12, 40)
    axes[1].grid(True, alpha=0.4)
    axes[1].legend(fontsize=8)
    save_figure(fig, "wavelet_comparison.png")


if __name__ == "__main__":
    main()
