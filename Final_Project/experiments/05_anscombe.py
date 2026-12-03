"""Experiment 05: variance stabilization (generalized Anscombe transform) for Poisson-Gaussian noise.

Test images (kodim09-24, linearized sRGB) get Poisson-Gaussian noise
Var = a*I + b (ISO presets, plus a low-light condition: image scaled by 0.2
at ISO12800). Every method is applied per RGB channel in four ways:

  naive              filter the noisy image directly (one global sigma: the MAD estimate)
  GAT + algebraic    stabilize with known (a, b), filter with sigma = 1, algebraic inverse
  GAT + unbiased     same, closed-form exact unbiased inverse
  GAT (est.) + unb.  (a, b) estimated per channel from flat patches (blind)

PSNR is computed in the linear domain and after sRGB encoding (what a viewer sees).

Outputs in results/: anscombe_benchmark.csv, anscombe_summary.csv, anscombe_gain.png,
anscombe_stabilization.png
"""

from __future__ import annotations

from common import CLEAN_DIR, COLORS, RESULTS, noise_seed, parse_args, run_parallel, save_figure, save_table

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from denoise.colorspace import linear_to_srgb, srgb_to_linear
from denoise.datasets import load_clean_images
from denoise.methods import METHODS, load_tuned, lookup_params
from denoise.metrics import psnr, ssim
from denoise.noise import ISO_PRESETS, add_poisson_gaussian, estimate_sigma_mad
from denoise.vst import (
    estimate_poisson_gaussian,
    gat_denoise,
    gat_forward,
    gat_inverse_algebraic,
    gat_inverse_unbiased,
)

CONDITIONS = [("ISO800", 1.0), ("ISO3200", 1.0), ("ISO12800", 1.0), ("ISO12800", 0.2)]
METHOD_NAMES = ["gaussian", "wiener_local", "wavelet", "bilateral", "nlm"]
VARIANTS = ["naive", "GAT + algebraic", "GAT + unbiased", "GAT (est. a,b) + unbiased"]
LABELS = {"gaussian": "Gaussian *", "wiener_local": "Wiener local *", "wavelet": "Wavelet BayesShrink *",
          "bilateral": "Bilateral (ref.)", "nlm": "NLM (ref.)"}
TEST_OFFSET = 2


def condition_name(iso: str, exposure: float) -> str:
    return iso if exposure == 1.0 else f"{iso}, exposure ×{exposure:g}"


def make_denoiser(mname: str, tuned: dict):
    """Gaussian-noise denoiser with known sigma: tuned parameters for that sigma, sigma passed if the method uses it."""
    method = METHODS[mname]

    def fn(img: np.ndarray, sigma: float) -> np.ndarray:
        params = lookup_params(tuned[mname], sigma)
        if method.uses_sigma:
            params["noise_sigma"] = sigma
        return method.fn(img, **params)

    return fn


def job(args: tuple) -> list[dict]:
    name, img, ci, iso, exposure, ii, tuned = args
    clean = srgb_to_linear(img) * exposure
    a, b = ISO_PRESETS[iso]
    noisy = add_poisson_gaussian(clean, a, b, seed=noise_seed(ii, ci, TEST_OFFSET + 70))
    est = [estimate_poisson_gaussian(noisy[..., c]) for c in range(3)]
    cond = condition_name(iso, exposure)

    def scores(out: np.ndarray) -> dict:
        # sRGB PSNR: both images clipped to 0..1 and gamma-encoded; for the darkened condition the
        # exposure is undone first so that the comparison is on a normally exposed picture
        disp_ref = linear_to_srgb(np.clip(clean / exposure, 0, 1))
        disp_out = linear_to_srgb(np.clip(out / exposure, 0, 1))
        return {"psnr_linear": psnr(clean, out), "psnr_srgb": psnr(disp_ref, disp_out), "ssim_srgb": ssim(disp_ref, disp_out)}

    a_ratio = float(np.mean([e[0] for e in est]) / a)
    b_ratio = float(np.mean([e[1] for e in est]) / b)
    rows = [{"image": name, "condition": cond, "method": "noisy", "variant": "none", "a_est_over_a": a_ratio,
             "b_est_over_b": b_ratio, **scores(noisy)}]
    for mname in METHOD_NAMES:
        den = make_denoiser(mname, tuned)
        s_naive = float(np.mean(estimate_sigma_mad(noisy)))
        outs = {
            "naive": np.stack([den(noisy[..., c], s_naive) for c in range(3)], axis=-1),
            "GAT + algebraic": np.stack([gat_denoise(noisy[..., c], a, b, den, "algebraic") for c in range(3)], axis=-1),
            "GAT + unbiased": np.stack([gat_denoise(noisy[..., c], a, b, den, "unbiased") for c in range(3)], axis=-1),
            "GAT (est. a,b) + unbiased": np.stack(
                [gat_denoise(noisy[..., c], *est[c], den, "unbiased") for c in range(3)], axis=-1),
        }
        for v, out in outs.items():
            rows.append({"image": name, "condition": cond, "method": mname, "variant": v, **scores(out)})
    return rows


def stabilization_figure() -> None:
    """Noise variance before and after the GAT, and the bias of the two inverses at low counts."""
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), layout="constrained")
    levels = np.geomspace(1e-3, 1.0, 40)
    for j, iso in enumerate(["ISO800", "ISO3200", "ISO12800"]):
        a, b = ISO_PRESETS[iso]
        var_raw, var_gat = [], []
        for k, x in enumerate(levels):
            y = add_poisson_gaussian(np.full(50_000, x), a, b, seed=500 + 50 * j + k)
            var_raw.append(y.var())
            var_gat.append(gat_forward(y, a, b).var())
        axes[0].loglog(levels, np.array(var_raw) / np.mean(var_raw), "--", color=COLORS[j], label=f"{iso}: Var[y] (normalized)")
        axes[0].loglog(levels, var_gat, "-", color=COLORS[j], label=f"{iso}: Var[f(y)] after GAT")
    axes[0].axhline(1.0, color="k", lw=1)
    axes[0].set_xlabel("Clean intensity x (linear, 0..1)")
    axes[0].set_ylabel("Noise variance")
    axes[0].set_title("Variance stabilization: Var[f(y)] ≈ 1 except at very low counts")
    axes[0].set_xlim(1e-3, 1)
    axes[0].set_ylim(1e-2, 1e1)
    axes[0].grid(True, which="both", alpha=0.4)
    axes[0].legend(fontsize=7)

    a, b = 0.01, 1e-6
    counts = np.geomspace(0.3, 100, 30)
    bias_alg, bias_unb = [], []
    for k, c in enumerate(counts):
        y = add_poisson_gaussian(np.full(200_000, c * a), a, b, seed=900 + k)
        d = gat_forward(y, a, b).mean()  # ideal denoiser output: E[f(y)]
        bias_alg.append(gat_inverse_algebraic(d, a, b) / (c * a) - 1)
        bias_unb.append(gat_inverse_unbiased(d, a, b) / (c * a) - 1)
    axes[1].semilogx(counts, 100 * np.array(bias_alg), "o-", ms=3, color=COLORS[3], label="algebraic inverse")
    axes[1].semilogx(counts, 100 * np.array(bias_unb), "s-", ms=3, color=COLORS[2], label="closed-form unbiased inverse")
    axes[1].axhline(0, color="k", lw=1)
    axes[1].set_xlabel("Mean photon count x / a")
    axes[1].set_ylabel("Relative bias of the inverse (%)")
    axes[1].set_title("Inverse of an ideal denoiser output E[f(y)] (Monte Carlo)")
    axes[1].set_xlim(0.3, 100)
    axes[1].set_ylim(-35, 5)
    axes[1].grid(True, which="both", alpha=0.4)
    axes[1].legend(fontsize=8)
    save_figure(fig, "anscombe_stabilization.png")


def main() -> None:
    args = parse_args(__doc__)
    print("Running experiment 05: Anscombe transform vs naive filtering of Poisson-Gaussian noise")
    tuned = load_tuned(RESULTS / "tuned_params.json")["awgn"]
    _, test, _ = load_clean_images(CLEAN_DIR)
    if args.quick:
        test = dict(list(test.items())[:3])
    jobs = [(n, img, ci, iso, ex, ii, tuned) for ii, (n, img) in enumerate(test.items())
            for ci, (iso, ex) in enumerate(CONDITIONS)]
    df = pd.DataFrame([r for rows in run_parallel(job, jobs) for r in rows])
    save_table(df, "anscombe_benchmark.csv")
    ab = df[df.method == "noisy"].groupby("condition", sort=False)[["a_est_over_a", "b_est_over_b"]]
    print("  blind (a, b) estimate / true (mean over channels; median, min, max over images):")
    print(ab.agg(["median", "min", "max"]).round(2).to_string())
    summ = df.groupby(["condition", "method", "variant"], sort=False)[["psnr_linear", "psnr_srgb", "ssim_srgb"]] \
             .agg(["mean", "std"]).reset_index()
    summ.columns = ["_".join(c).rstrip("_") for c in summ.columns]
    save_table(summ, "anscombe_summary.csv")
    for metric in ["psnr_linear", "psnr_srgb"]:
        print(f"  mean {metric} (dB):")
        p = df.groupby(["condition", "method", "variant"], sort=False)[metric].mean().unstack("variant")
        print(p[["none"] + VARIANTS].round(2).to_string() if "none" in p else p.round(2).to_string())

    conds = [condition_name(i, e) for i, e in CONDITIONS]
    fig, axes = plt.subplots(1, 2, figsize=(15, 4.8), layout="constrained")
    for ax, metric, title in [(axes[0], "psnr_linear", "linear domain"), (axes[1], "psnr_srgb", "after sRGB encoding")]:
        x = np.arange(len(conds))
        width = 0.16
        for j, mname in enumerate(METHOD_NAMES):
            gains = []
            for cond in conds:
                d = df[(df.condition == cond) & (df.method == mname)].pivot(index="image", columns="variant", values=metric)
                gains.append((d["GAT + unbiased"] - d["naive"]).mean())
            ax.bar(x + (j - 2) * width, gains, width, color=COLORS[j], label=LABELS[mname])
        ax.axhline(0, color="k", lw=1)
        ax.set_xticks(x)
        ax.set_xticklabels(conds)
        ax.set_xlim(-0.6, len(conds) - 0.4)
        ax.set_ylabel("PSNR(GAT + unbiased) − PSNR(naive) (dB)")
        ax.set_title(f"Gain of variance stabilization, {title} (mean over {len(test)} test images)")
        ax.grid(True, axis="y", alpha=0.4)
        ax.legend(fontsize=8)
    lo = min(ax.get_ylim()[0] for ax in axes)
    hi = max(ax.get_ylim()[1] for ax in axes)
    for ax in axes:
        ax.set_ylim(lo, hi)
    save_figure(fig, "anscombe_gain.png")
    stabilization_figure()


if __name__ == "__main__":
    main()
