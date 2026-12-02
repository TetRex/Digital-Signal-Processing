"""Experiment 02: synthetic benchmark on the test set (kodim09-24, 256x256 central crops).

Parameters come from experiment 03 (results/tuned_params.json, tuned on the
validation set) and are looked up with the noise sigma *estimated* from each
noisy image. Every method is blind.

A. AWGN per RGB channel, sigma in SIGMAS: PSNR, SSIM, residual noise (MAD
   sigma of the output), structure leaked into the method noise; mean +- std
   over the test images, 95 % confidence intervals, paired Wilcoxon tests.
B. Poisson-Gaussian noise in the linear domain (ISO presets), filters applied
   directly ("naive"; the Anscombe transform is compared in experiment 05).
C. Color: simulated camera pipeline noise, RGB per-channel vs YCbCr mode.
D. Weakness of the global frequency-domain Wiener filter (edge blur, oracle).
E. Method noise images: noisy - denoised.
F. Runtime (single process, separate pass).

Outputs in results/: benchmark_awgn.csv, benchmark_awgn_summary.csv,
benchmark_awgn_table.csv, benchmark_significance.csv, benchmark_psnr_ssim.png,
benchmark_poisson.csv, benchmark_poisson.png, benchmark_color.csv,
benchmark_color.png, color_crops.png, wiener_weakness.png, method_noise.png,
runtime.csv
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

import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from denoise.colorspace import rgb_to_gray, srgb_to_linear
from denoise.datasets import load_clean_images
from denoise.methods import METHODS, denoise_rgb, denoise_ycbcr, load_tuned, lookup_params
from denoise.metrics import method_noise, psnr, residual_sigma, ssim
from denoise.noise import ISO_PRESETS, add_awgn, add_poisson_gaussian, estimate_sigma_mad, simulate_camera_pipeline
from denoise.spatial import gaussian_denoise
from denoise.wavelet_thresh import wavelet_denoise
from denoise.wiener import wiener_frequency, wiener_frequency_gain, wiener_local

SIGMAS = [0.02, 0.05, 0.08, 0.12, 0.16, 0.20]
POISSON_ISOS = ["ISO800", "ISO1600", "ISO3200", "ISO6400", "ISO12800"]
CAMERA_ISOS = ["ISO3200", "ISO12800"]
COLOR_METHODS = ["gaussian", "wiener_local", "wavelet", "bilateral", "nlm"]
TEST_OFFSET = 2  # seed offset for the test set
ORDER = ["noisy", "gaussian", "median", "wiener_local", "wiener_freq", "bilateral", "wavelet", "wavelet_cs4", "nlm"]
LABELS = {
    "noisy": "Noisy input",
    "gaussian": "Gaussian *",
    "median": "Median (ref.)",
    "wiener_local": "Wiener local *",
    "wiener_freq": "Wiener frequency *",
    "bilateral": "Bilateral (ref.)",
    "wavelet": "Wavelet BayesShrink *",
    "wavelet_cs4": "Wavelet + cycle spinning *",
    "nlm": "NLM (ref.)",
}


def structure_leak(clean: np.ndarray, noisy: np.ndarray, denoised: np.ndarray) -> float:
    """Correlation of the luma method noise with the clean image's high-pass detail.

    About 0 when the denoiser removed only noise; positive when edges and
    texture were removed together with the noise.
    """
    detail = rgb_to_gray(clean) - gaussian_denoise(rgb_to_gray(clean), 1.0)
    mn = rgb_to_gray(method_noise(noisy, denoised))
    return float(np.corrcoef(detail.ravel(), mn.ravel())[0, 1])


def run_methods(clean: np.ndarray, noisy: np.ndarray, tuned: dict, names: list[str]) -> dict[str, np.ndarray]:
    """Denoise with each method, parameters looked up by the estimated sigma."""
    s_est = float(np.mean(estimate_sigma_mad(noisy)))
    outs = {"noisy": noisy}
    for name in names:
        if name == "wavelet_cs4":
            params = lookup_params(tuned["wavelet"], s_est)
            outs[name] = denoise_rgb(noisy, METHODS["wavelet"], {**params, "cycle_spins": 4})
        else:
            outs[name] = denoise_rgb(noisy, METHODS[name], lookup_params(tuned[name], s_est))
    return outs


def score(clean: np.ndarray, noisy: np.ndarray, out: np.ndarray) -> dict:
    return {
        "psnr": psnr(clean, out),
        "ssim": ssim(clean, out),
        "sigma_after": residual_sigma(out),
        "structure_leak": structure_leak(clean, noisy, out) if out is not noisy else 0.0,
    }


# ---------------------------------------------------------------- jobs (run in worker processes)


def awgn_job(job: tuple) -> list[dict]:
    name, img, li, sigma, ii, tuned = job
    noisy = add_awgn(img, sigma, seed=noise_seed(ii, li, TEST_OFFSET))
    s_est = float(np.mean(estimate_sigma_mad(noisy)))
    outs = run_methods(img, noisy, tuned, [m for m in ORDER if m != "noisy"])
    return [{"image": name, "sigma": sigma, "sigma_est": s_est, "method": m, **score(img, noisy, out)}
            for m, out in outs.items()]


def poisson_job(job: tuple) -> list[dict]:
    name, img, li, iso, ii, tuned = job
    lin = srgb_to_linear(img)
    a, b = ISO_PRESETS[iso]
    noisy = add_poisson_gaussian(lin, a, b, seed=noise_seed(ii, li, TEST_OFFSET + 20))
    outs = run_methods(lin, noisy, tuned, ["gaussian", "wiener_local", "wavelet", "bilateral", "nlm"])
    return [{"image": name, "iso": iso, "method": m, "variant": "naive", "psnr": psnr(lin, out), "ssim": ssim(lin, out)}
            for m, out in outs.items()]


def color_job(job: tuple) -> list[dict]:
    name, img, ci, iso, ii, tuned = job
    a, b = ISO_PRESETS[iso]
    noisy, ref = simulate_camera_pipeline(img, a, b, seed=noise_seed(ii, ci, TEST_OFFSET + 10), jpeg_quality=90)
    s_est = float(np.mean(estimate_sigma_mad(noisy)))
    rows = [{"image": name, "condition": iso, "method": "noisy", "mode": "none", "psnr": psnr(ref, noisy),
             "ssim": ssim(ref, noisy)}]
    for m in COLOR_METHODS:
        out = denoise_rgb(noisy, METHODS[m], lookup_params(tuned["awgn"][m], s_est))
        rows.append({"image": name, "condition": iso, "method": m, "mode": "RGB", "psnr": psnr(ref, out),
                     "ssim": ssim(ref, out)})
        out = denoise_ycbcr(noisy, METHODS[m], tuned["awgn"][m], chroma_factor=tuned["chroma_factor"][m])
        rows.append({"image": name, "condition": iso, "method": m, "mode": "YCbCr", "psnr": psnr(ref, out),
                     "ssim": ssim(ref, out)})
    return rows


# ---------------------------------------------------------------- statistics


def ci95(x: pd.Series) -> float:
    n = len(x)
    return float(stats.t.ppf(0.975, n - 1) * x.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")


def summarize(df: pd.DataFrame, by: list[str], metrics: list[str]) -> pd.DataFrame:
    agg = {}
    for m in metrics:
        agg[f"{m}_mean"] = (m, "mean")
        agg[f"{m}_std"] = (m, lambda x: x.std(ddof=1))
        agg[f"{m}_ci95"] = (m, ci95)
    out = df.groupby(by, sort=False).agg(n=("image", "count"), **agg).reset_index()
    return out


# ---------------------------------------------------------------- parts


def part_a(test: dict, tuned: dict) -> pd.DataFrame:
    print("A. AWGN benchmark on the test set")
    jobs = [(n, img, li, s, ii, tuned["awgn"]) for ii, (n, img) in enumerate(test.items()) for li, s in enumerate(SIGMAS)]
    df = pd.DataFrame([r for rows in run_parallel(awgn_job, jobs) for r in rows])
    save_table(df, "benchmark_awgn.csv")
    summ = summarize(df, ["method", "sigma"], ["psnr", "ssim", "sigma_after", "structure_leak"])
    summ["method"] = pd.Categorical(summ.method, ORDER, ordered=True)
    summ = summ.sort_values(["sigma", "method"])
    save_table(summ, "benchmark_awgn_summary.csv")

    table = summ.assign(cell=lambda d: d.psnr_mean.map("{:.2f}".format) + " ± " + d.psnr_std.map("{:.2f}".format)
                        + " / " + d.ssim_mean.map("{:.3f}".format) + " ± " + d.ssim_std.map("{:.3f}".format))
    table = table.pivot(index="method", columns="sigma", values="cell").reindex(ORDER)
    table.columns = [f"sigma={c:g} PSNR / SSIM" for c in table.columns]
    table.insert(0, "label", [LABELS[m] for m in table.index])
    save_table(table.reset_index(), "benchmark_awgn_table.csv")
    print(summ.pivot(index="method", columns="sigma", values="psnr_mean").reindex(ORDER).round(2).to_string())

    # Paired Wilcoxon signed-rank test: best vs second-best method (by mean PSNR) at each sigma
    sig_rows = []
    for s, d in df[df.method != "noisy"].groupby("sigma"):
        ranking = d.groupby("method").psnr.mean().sort_values(ascending=False)
        first, second = ranking.index[:2]
        x = d[d.method == first].set_index("image").psnr
        y = d[d.method == second].set_index("image").psnr.reindex(x.index)
        w = stats.wilcoxon(x, y)
        sig_rows.append({"sigma": s, "best": first, "second": second, "mean_diff_db": float((x - y).mean()),
                         "wins_best": int((x > y).sum()), "n": len(x), "wilcoxon_p": float(w.pvalue)})
    sig = pd.DataFrame(sig_rows)
    save_table(sig, "benchmark_significance.csv")
    print(sig.round(4).to_string(index=False))

    fig, axes = plt.subplots(1, 3, figsize=(17, 5), layout="constrained")
    for j, m in enumerate(ORDER):
        d = summ[summ.method == m]
        style = "--" if m == "noisy" else "-"
        color = "k" if m == "noisy" else COLORS[(j - 1) % 10]
        for ax, metric in zip(axes[:2], ["psnr", "ssim"]):
            ax.errorbar(d.sigma, d[f"{metric}_mean"], yerr=d[f"{metric}_ci95"], fmt="o" + style, ms=4, capsize=3,
                        color=color, label=LABELS[m])
        if m != "noisy":
            noisy = summ[summ.method == "noisy"].set_index("sigma").psnr_mean
            axes[2].plot(d.sigma, d.psnr_mean.values - noisy.loc[d.sigma].values, "o-", ms=4, color=color,
                         label=LABELS[m])
    axes[0].set_title("PSNR vs noise level (mean, 95 % CI over 16 test images)")
    axes[0].set_ylabel("PSNR (dB)")
    axes[0].set_ylim(12, 40)
    axes[1].set_title("SSIM vs noise level (mean, 95 % CI)")
    axes[1].set_ylabel("SSIM")
    axes[1].set_ylim(0, 1)
    axes[2].set_title("PSNR gain over the noisy input")
    axes[2].set_ylabel("ΔPSNR (dB)")
    axes[2].set_ylim(-6, 12)
    axes[2].axhline(0, color="k", lw=1)
    for ax in axes:
        ax.set_xlabel("AWGN σ (0..1 scale)")
        ax.set_xlim(0, 0.22)
        ax.grid(True, alpha=0.4)
    axes[0].legend(fontsize=8)
    fig.suptitle("Synthetic benchmark, AWGN per RGB channel (* = implemented from scratch, ref. = reference method)")
    save_figure(fig, "benchmark_psnr_ssim.png")
    return df


def part_b(test: dict, tuned: dict) -> None:
    print("B. Poisson-Gaussian noise, filters applied directly (naive)")
    jobs = [(n, img, li, iso, ii, tuned["awgn"]) for ii, (n, img) in enumerate(test.items())
            for li, iso in enumerate(POISSON_ISOS)]
    df = pd.DataFrame([r for rows in run_parallel(poisson_job, jobs) for r in rows])
    save_table(df, "benchmark_poisson.csv")
    summ = df.groupby(["iso", "method"], sort=False).psnr.agg(["mean", "std"]).unstack("iso")["mean"]
    print(summ[POISSON_ISOS].round(2).to_string())


def part_c(test: dict, tuned: dict) -> None:
    print("C. Color: RGB per channel vs YCbCr (simulated camera pipeline noise)")
    jobs = [(n, img, ci, iso, ii, tuned) for ii, (n, img) in enumerate(test.items()) for ci, iso in enumerate(CAMERA_ISOS)]
    df = pd.DataFrame([r for rows in run_parallel(color_job, jobs) for r in rows])
    save_table(df, "benchmark_color.csv")
    summ = summarize(df, ["condition", "method", "mode"], ["psnr", "ssim"])
    print(summ[["condition", "method", "mode", "psnr_mean", "psnr_std", "ssim_mean"]].round(3).to_string(index=False))

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), layout="constrained")
    for ax, iso in zip(axes, CAMERA_ISOS):
        d = summ[summ.condition == iso]
        noisy = d[d.method == "noisy"].psnr_mean.iloc[0]
        x = np.arange(len(COLOR_METHODS))
        for k, (mode, color) in enumerate([("RGB", COLORS[0]), ("YCbCr", COLORS[1])]):
            dd = d[d["mode"] == mode].set_index("method").reindex(COLOR_METHODS)
            ax.bar(x + (k - 0.5) * 0.38, dd.psnr_mean, 0.38, yerr=dd.psnr_ci95, capsize=3, color=color,
                   label=f"{mode} mode" + (" (k from validation)" if mode == "YCbCr" else " (per channel)"))
        ax.axhline(noisy, color="k", ls="--", label="noisy input")
        ax.set_xticks(x)
        ax.set_xticklabels([LABELS[m] for m in COLOR_METHODS], rotation=15, ha="right", fontsize=8)
        ax.set_ylabel("PSNR vs pipeline reference (dB)")
        ax.set_title(f"Simulated camera pipeline {iso} + JPEG q90")
        ax.set_xlim(-0.6, len(COLOR_METHODS) - 0.4)
        ax.set_ylim(np.floor(noisy) - 1, np.ceil(d.psnr_mean.max()) + 1.5)
        ax.grid(True, axis="y", alpha=0.4)
        ax.legend(fontsize=8)
    save_figure(fig, "benchmark_color.png")

    # Visual crops for one test image
    name = "kodim23" if "kodim23" in test else list(test)[0]
    img = test[name]
    a, b = ISO_PRESETS["ISO12800"]
    noisy, ref = simulate_camera_pipeline(img, a, b, seed=noise_seed(0, 1, TEST_OFFSET + 30), jpeg_quality=90)
    s_est = float(np.mean(estimate_sigma_mad(noisy)))
    panels = [("Reference (pipeline, no noise)", ref), ("Noisy", noisy)]
    for m in ["wavelet", "nlm"]:
        panels.append((f"{LABELS[m]}, RGB", denoise_rgb(noisy, METHODS[m], lookup_params(tuned["awgn"][m], s_est))))
        panels.append((f"{LABELS[m]}, YCbCr k={tuned['chroma_factor'][m]:g}",
                       denoise_ycbcr(noisy, METHODS[m], tuned["awgn"][m], chroma_factor=tuned["chroma_factor"][m])))
    fig, axes = plt.subplots(1, len(panels), figsize=(3.2 * len(panels), 3.6), layout="constrained")
    for ax, (title, im) in zip(axes, panels):
        crop = np.clip(im[64:192, 64:192], 0, 1)
        ax.imshow(crop, interpolation="nearest")
        p = "" if im is ref else f"\n{psnr(ref, im):.2f} dB"
        ax.set_title(title + p, fontsize=8)
        ax.set_xlabel("x (pixels)")
        ax.set_xticks([0, 64, 127])
        ax.set_yticks([0, 64, 127])
    axes[0].set_ylabel("y (pixels)")
    fig.suptitle(f"{name}, simulated ISO12800 pipeline: 128×128 crops (PSNR of the full 256×256 image)")
    save_figure(fig, "color_crops.png")


def part_d(test: dict, tuned: dict) -> None:
    print("D. Weakness of the global frequency-domain Wiener filter")
    name = "kodim19" if "kodim19" in test else list(test)[0]
    img = rgb_to_gray(test[name])
    sigma = 0.08
    noisy = add_awgn(img, sigma, seed=noise_seed(0, 2, TEST_OFFSET + 40))
    p_f = lookup_params(tuned["awgn"]["wiener_freq"], sigma)
    p_l = lookup_params(tuned["awgn"]["wiener_local"], sigma)
    outs = {
        "Noisy": noisy,
        "Wiener frequency (estimated PSD)": wiener_frequency(noisy, **p_f),
        "Wiener frequency (oracle PSD)": wiener_frequency(noisy, clean=img),
        "Wiener local (adaptive)": wiener_local(noisy, **p_l),
    }
    gain = wiener_frequency_gain(noisy, **p_f)
    fig, axes = plt.subplots(2, 4, figsize=(16, 8.4), layout="constrained")
    for ax, (title, out) in zip(axes[0], outs.items()):
        ax.imshow(np.clip(out, 0, 1), cmap="gray", vmin=0, vmax=1)
        ax.set_title(f"{title}\n{psnr(img, out):.2f} dB, SSIM {ssim(img, out):.3f}", fontsize=9)
        ax.set_xlabel("x (pixels)")
        ax.set_ylabel("y (pixels)")
    f = np.fft.fftshift(np.fft.fftfreq(gain.shape[0]))
    im = axes[1, 0].imshow(gain, extent=[f[0], f[-1], f[-1], f[0]], cmap="viridis", vmin=0, vmax=1)
    fig.colorbar(im, ax=axes[1, 0], shrink=0.8, label="H(f)")
    axes[1, 0].set_title("Estimated global gain H(f)", fontsize=9)
    axes[1, 0].set_xlabel("fx (cycles/pixel)")
    axes[1, 0].set_ylabel("fy (cycles/pixel)")
    # Local Wiener gain map: where the adaptive filter keeps the pixel
    from scipy import ndimage

    w = p_l["window"]
    mu = ndimage.uniform_filter(noisy, w, mode="reflect")
    var = np.maximum(ndimage.uniform_filter(noisy**2, w, mode="reflect") - mu**2, 1e-12)
    s_est = float(estimate_sigma_mad(noisy))
    local_gain = np.maximum(var - s_est**2, 0) / var
    im = axes[1, 1].imshow(local_gain, cmap="viridis", vmin=0, vmax=1)
    fig.colorbar(im, ax=axes[1, 1], shrink=0.8, label="gain g")
    axes[1, 1].set_title(f"Local Wiener gain map (window {w})", fontsize=9)
    axes[1, 1].set_xlabel("x (pixels)")
    axes[1, 1].set_ylabel("y (pixels)")
    # Profile across a strong edge: the row with the largest horizontal gradient
    row = int(np.argmax(np.abs(np.diff(ndimage.gaussian_filter(img, 2), axis=1)).max(axis=1)))
    col = int(np.argmax(np.abs(np.diff(ndimage.gaussian_filter(img, 2)[row]))))
    lo, hi = max(col - 20, 0), min(col + 21, img.shape[1])
    xs = np.arange(lo, hi)
    axes[1, 2].plot(xs, img[row, lo:hi], "k-", lw=2, label="clean")
    for j, (title, out) in enumerate(list(outs.items())[1:]):
        axes[1, 2].plot(xs, out[row, lo:hi], "-", color=COLORS[j], label=title)
    axes[1, 2].set_title(f"Profile across an edge (row {row})", fontsize=9)
    axes[1, 2].set_xlabel("x (pixels)")
    axes[1, 2].set_ylabel("Intensity (0..1)")
    axes[1, 2].set_xlim(lo, hi - 1)
    axes[1, 2].set_ylim(-0.1, 1.1)
    axes[1, 2].grid(True, alpha=0.4)
    axes[1, 2].legend(fontsize=7)
    # Error maps: where each filter loses (|denoised - clean|)
    err_g = np.abs(outs["Wiener frequency (estimated PSD)"] - img)
    err_l = np.abs(outs["Wiener local (adaptive)"] - img)
    im = axes[1, 3].imshow(ndimage.gaussian_filter(err_g - err_l, 2), cmap="RdBu_r", vmin=-0.03, vmax=0.03)
    fig.colorbar(im, ax=axes[1, 3], shrink=0.8, label="|err| global − |err| local")
    axes[1, 3].set_title("Error difference (smoothed): red = global worse, blue = local worse", fontsize=9)
    axes[1, 3].set_xlabel("x (pixels)")
    axes[1, 3].set_ylabel("y (pixels)")
    fig.suptitle(f"{name} (luma), AWGN σ = {sigma}: one global H(f) vs a locally adaptive gain")
    save_figure(fig, "wiener_weakness.png")


def part_e(test: dict, tuned: dict) -> None:
    print("E. Method noise images")
    name = "kodim21" if "kodim21" in test else list(test)[0]
    img = test[name]
    sigma = 0.08
    noisy = add_awgn(img, sigma, seed=noise_seed(0, 3, TEST_OFFSET + 50))
    outs = run_methods(img, noisy, tuned["awgn"], [m for m in ORDER if m != "noisy"])
    outs["noisy"] = img  # first panel: the true noise (noisy - clean) for comparison
    fig, axes = plt.subplots(2, 5, figsize=(17, 7.4), layout="constrained")
    for ax, m in zip(axes.ravel(), ORDER):
        mn = rgb_to_gray(method_noise(noisy, outs[m]))
        ax.imshow(mn, cmap="gray", vmin=-3 * sigma, vmax=3 * sigma)
        if m == "noisy":
            ax.set_title("True noise (noisy − clean)", fontsize=9)
        else:
            ax.set_title(f"{LABELS[m]}\nleak r = {structure_leak(img, noisy, outs[m]):.3f}", fontsize=9)
        ax.set_xlabel("x (pixels)")
        ax.set_ylabel("y (pixels)")
    axes.ravel()[-1].imshow(rgb_to_gray(img), cmap="gray", vmin=0, vmax=1)
    axes.ravel()[-1].set_title("Clean image (luma)", fontsize=9)
    fig.suptitle(f"Method noise (noisy − denoised, luma, ±3σ) on {name}, AWGN σ = {sigma}. "
                 "A good method leaves white noise without image structure; r = correlation with image detail.")
    save_figure(fig, "method_noise.png")


def part_f(test: dict, tuned: dict, quick: bool) -> None:
    print("F. Runtime (single process)")
    names = list(test)[:1 if quick else 3]
    sigma = 0.08
    rows = []
    for ii, name in enumerate(names):
        img = test[name]
        noisy = add_awgn(img, sigma, seed=noise_seed(ii, 2, TEST_OFFSET + 60))
        for m in ORDER[1:]:
            times = []
            for _ in range(1 if quick else 3):
                t0 = time.perf_counter()
                run_methods(img, noisy, tuned["awgn"], [m])
                times.append(time.perf_counter() - t0)
            mp = img.shape[0] * img.shape[1] / 1e6
            rows.append({"image": name, "method": m, "seconds": min(times), "seconds_per_megapixel": min(times) / mp})
    df = pd.DataFrame(rows)
    save_table(df, "runtime.csv")
    print(df.groupby("method", sort=False).seconds_per_megapixel.mean().round(3).to_string())


def main() -> None:
    args = parse_args(__doc__)
    print("Running experiment 02: synthetic benchmark on the test set")
    tuned_path = RESULTS / "tuned_params.json"
    if not tuned_path.exists():
        raise SystemExit("results/tuned_params.json not found: run experiments/03_param_tuning.py first")
    tuned = load_tuned(tuned_path)
    _, test, source = load_clean_images(CLEAN_DIR)
    if args.quick:
        test = dict(list(test.items())[:3])
    print(f"  {source}: {len(test)} test images")
    part_a(test, tuned)
    part_b(test, tuned)
    part_c(test, tuned)
    part_d(test, tuned)
    part_e(test, tuned)
    part_f(test, tuned, args.quick)


if __name__ == "__main__":
    main()
