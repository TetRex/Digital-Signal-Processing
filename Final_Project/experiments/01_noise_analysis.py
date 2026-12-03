"""Experiment 01: noise model and noise analysis.

A. MAD sigma estimate vs true sigma (AWGN on the validation images).
B. Noise power spectrum (2D and radial profile) and spectral flatness:
   AWGN, Poisson-Gaussian, the simulated camera pipeline (demosaicing,
   color matrix, gamma, JPEG) and real photos from data/real/ (noisy frame
   minus its pseudo ground truth: a supplied reference or a burst average).
C. Noise variance vs brightness with an ``a * I + b`` fit: from clean/noisy
   pairs (linear domain), after sRGB gamma encoding, and from single noisy
   images (flat patches, no reference).
D. Noise standard deviation in Y vs Cb/Cr for the different noise sources.
E. Real photos: no-reference sigma estimators (MAD, flat patches) vs the true
   noise level, and noise variance vs brightness per ISO.

Outputs in results/: mad_check.{csv,png}, noise_spectrum_2d.png,
noise_spectrum_radial.png, noise_spectrum_stats.csv, noise_vs_brightness.png,
nlf_fit.csv, luma_chroma_sigma.{csv,png}, real_noise_stats.csv,
real_noise_estimators.png, real_noise_vs_brightness.png
"""

from __future__ import annotations

from common import CLEAN_DIR, COLORS, REAL_DIR, SEED, parse_args, save_figure, save_table  # first: sys.path, backend

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from denoise.colorspace import linear_to_srgb, rgb_to_gray, rgb_to_ycbcr, srgb_to_linear
from denoise.datasets import center_crop, list_real_photos, load_clean_images, load_photo, parse_polyu_name, pseudo_ground_truth
from denoise.noise import (
    ISO_PRESETS,
    add_awgn,
    add_chroma_noise,
    add_poisson_gaussian,
    estimate_nlf_patches,
    estimate_sigma_flat,
    estimate_sigma_mad,
    fit_noise_level_function,
    noise_level_curve,
    simulate_camera_pipeline,
)

SIGMAS = [0.02, 0.05, 0.08, 0.12, 0.16, 0.20]
TILE = 256


# ---------------------------------------------------------------- helpers


def tiles(img: np.ndarray, size: int = TILE) -> list[np.ndarray]:
    """Non-overlapping ``size x size`` tiles of a 2D array."""
    h, w = img.shape
    return [img[y : y + size, x : x + size] for y in range(0, h - size + 1, size) for x in range(0, w - size + 1, size)]


def mean_psd(residuals: list[np.ndarray]) -> np.ndarray:
    """Average periodogram |DFT(r - mean r)|^2 / M over equally sized residual tiles (fft-shifted)."""
    acc = np.zeros((TILE, TILE))
    for r in residuals:
        r = r - r.mean()
        acc += np.abs(np.fft.fft2(r)) ** 2 / r.size
    return np.fft.fftshift(acc / len(residuals))


def radial_profile(psd: np.ndarray, n_bins: int = 32) -> tuple[np.ndarray, np.ndarray]:
    """Mean PSD in rings of radial frequency 0..0.5 cycles/pixel."""
    f = np.fft.fftshift(np.fft.fftfreq(TILE))
    fy, fx = np.meshgrid(f, f, indexing="ij")
    rad = np.hypot(fy, fx)
    edges = np.linspace(0, 0.5, n_bins + 1)
    centers = 0.5 * (edges[1:] + edges[:-1])
    prof = np.array([psd[(rad >= lo) & (rad < hi)].mean() for lo, hi in zip(edges[:-1], edges[1:])])
    return centers, prof


def spectral_flatness(psd: np.ndarray) -> float:
    """Geometric mean / arithmetic mean of the PSD (1 = perfectly white), DC bin excluded."""
    p = psd.copy().ravel()
    p = np.delete(p, np.ravel_multi_index((TILE // 2, TILE // 2), psd.shape))
    return float(np.exp(np.mean(np.log(p))) / np.mean(p))


def lag1_correlation(residuals: list[np.ndarray]) -> float:
    """Horizontal lag-1 correlation coefficient of the residual (0 for white noise)."""
    num = sum(float(np.sum((r[:, 1:] - r.mean()) * (r[:, :-1] - r.mean()))) for r in residuals)
    den = sum(float(np.sum((r - r.mean()) ** 2)) for r in residuals)
    return num / den


# ---------------------------------------------------------------- A


def part_a_mad_check(images: dict[str, np.ndarray]) -> None:
    print("A. MAD sigma estimate vs true sigma")
    rows = []
    for name, img in images.items():
        gray = rgb_to_gray(img)
        for i, s in enumerate(SIGMAS):
            est = estimate_sigma_mad(add_awgn(gray, s, seed=SEED + i))
            rows.append({"image": name, "sigma_true": s, "sigma_mad": est, "rel_error": est / s - 1})
    df = pd.DataFrame(rows)
    save_table(df, "mad_check.csv")
    g = df.groupby("sigma_true").rel_error.agg(["mean", "std", "min", "max"])
    print((g * 100).round(1).rename(columns=lambda c: c + " %").to_string())

    fig, ax = plt.subplots(figsize=(6, 4.5))
    for i, (name, d) in enumerate(df.groupby("image")):
        ax.plot(d.sigma_true, d.sigma_mad, "o", ms=4, color=COLORS[i % 10], alpha=0.8, label=name)
    lim = np.array([0, 0.22])
    ax.plot(lim, lim, "k-", lw=1, label="estimate = true")
    ax.fill_between(lim, 0.9 * lim, 1.1 * lim, color="gray", alpha=0.2, label="±10 %")
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_xlabel("True noise sigma (0..1 scale)")
    ax.set_ylabel("MAD estimate from finest HH subband")
    ax.set_title("MAD noise estimate on validation images (AWGN)")
    ax.grid(True, alpha=0.4)
    ax.legend(fontsize=7, ncol=2, loc="upper left")
    save_figure(fig, "mad_check.png")


# ---------------------------------------------------------------- B


def load_real_pairs(limit: int | None = None) -> list[dict]:
    """Real noisy frames with their pseudo ground truth (supplied reference or leave-one-out burst mean)."""
    _, scenes = list_real_photos(REAL_DIR)
    pairs = []
    for scene, sc in list(scenes.items())[:limit]:
        if sc["reference"] is not None:
            noisy, ref, kind = load_photo(sc["frames"][0]), load_photo(sc["reference"]), "reference"
        else:
            frames = [load_photo(p) for p in sc["frames"]]
            noisy, ref, kind = frames[0], pseudo_ground_truth(frames, 0), f"burst N={len(frames)}"
        if noisy.shape != ref.shape:
            print(f"  skipping {scene}: frame and reference sizes differ")
            continue
        info = parse_polyu_name(scene.removeprefix("polyu_")) if scene.startswith("polyu_") else {"camera": "?", "iso": None}
        pairs.append({"scene": scene, "noisy": noisy, "ref": ref, "kind": kind, **info})
    return pairs


def part_b_spectra(images: dict[str, np.ndarray], pairs: list[dict]) -> None:
    print("B. Noise power spectra")
    a, b = ISO_PRESETS["ISO3200"]
    sources: dict[str, list[np.ndarray]] = {
        "AWGN σ=0.05 (RGB)": [],
        "Poisson-Gaussian ISO3200 (linear)": [],
        "Camera pipeline ISO3200, no JPEG": [],
        "Camera pipeline ISO3200, JPEG q90": [],
    }
    keys = list(sources)
    for i, img in enumerate(images.values()):
        img = center_crop(img, TILE)
        y_clean = rgb_to_gray(img)
        sources[keys[0]].append(rgb_to_gray(add_awgn(img, 0.05, seed=SEED + i)) - y_clean)
        lin = srgb_to_linear(img)
        sources[keys[1]].append(rgb_to_gray(add_poisson_gaussian(lin, a, b, seed=SEED + i) - lin))
        noisy, ref = simulate_camera_pipeline(img, a, b, seed=SEED + i, jpeg_quality=None)
        sources[keys[2]].append(rgb_to_gray(noisy) - rgb_to_gray(ref))
        noisy, ref = simulate_camera_pipeline(img, a, b, seed=SEED + i, jpeg_quality=90)
        sources[keys[3]].append(rgb_to_gray(noisy) - rgb_to_gray(ref))

    if pairs:
        real_tiles = []
        for pr in pairs:
            real_tiles += tiles(center_crop(rgb_to_gray(pr["noisy"]) - rgb_to_gray(pr["ref"]), 4 * TILE))
        sources[f"Real photos (noisy − reference, {len(pairs)} images)"] = real_tiles
        print(f"  real photos: {len(pairs)} noisy/reference pairs, {len(real_tiles)} tiles")
    else:
        print("  no scenes with a reference or burst in data/real/: real-noise spectrum skipped")

    rows, psds = [], {}
    for name, res in sources.items():
        psd = mean_psd(res)
        psds[name] = psd
        rows.append(
            {
                "source": name,
                "n_tiles": len(res),
                "noise_std": float(np.sqrt(np.mean([r.var() for r in res]))),
                "spectral_flatness": spectral_flatness(psd),
                "lag1_correlation": lag1_correlation(res),
            }
        )
    df = pd.DataFrame(rows)
    save_table(df, "noise_spectrum_stats.csv")
    print(df.round(4).to_string(index=False))

    n = len(psds)
    fig, axes = plt.subplots(2, n, figsize=(3.4 * n, 7.0), layout="constrained")
    ext = [-0.5, 0.5, -0.5, 0.5]
    for j, (name, psd) in enumerate(psds.items()):
        crop = sources[name][0][:64, :64]
        lim = 3 * crop.std()
        axes[0, j].imshow(crop, cmap="gray", vmin=-lim, vmax=lim)
        axes[0, j].set_title(name, fontsize=8)
        axes[0, j].set_xlabel("x (pixels)")
        if j == 0:
            axes[0, j].set_ylabel("y (pixels)")
        im = axes[1, j].imshow(10 * np.log10(psd / psd.mean()), extent=ext, cmap="viridis", vmin=-15, vmax=10)
        axes[1, j].set_xlabel("fx (cycles/pixel)")
        if j == 0:
            axes[1, j].set_ylabel("fy (cycles/pixel)")
        axes[1, j].set_title("PSD / mean PSD (dB)", fontsize=8)
    fig.colorbar(im, ax=axes[1, :].tolist(), shrink=0.8, label="dB")
    fig.suptitle("Noise residual (64×64 crop, ±3σ) and its 2D power spectrum (averaged over tiles)")
    save_figure(fig, "noise_spectrum_2d.png")

    fig, ax = plt.subplots(figsize=(7, 4.5))
    for j, (name, psd) in enumerate(psds.items()):
        f, prof = radial_profile(psd)
        ax.semilogy(f, prof / psd.mean(), "-", color=COLORS[j % 10], label=name)
    ax.axhline(1.0, color="k", ls="--", lw=1, label="white noise (flat)")
    ax.set_xlim(0, 0.5)
    ax.set_ylim(0.2, 20)
    ax.set_xlabel("Radial spatial frequency (cycles/pixel)")
    ax.set_ylabel("PSD / mean PSD")
    ax.set_title("Radial profile of the noise power spectrum (luma)")
    ax.grid(True, which="both", alpha=0.4)
    ax.legend(fontsize=8)
    save_figure(fig, "noise_spectrum_radial.png")


# ---------------------------------------------------------------- C


def part_c_brightness(images: dict[str, np.ndarray]) -> None:
    print("C. Noise variance vs brightness")
    ramp = np.tile(np.linspace(0.0, 1.0, 1024), (256, 1))
    rows = []
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))
    presets = ["ISO800", "ISO3200", "ISO12800"]
    for j, iso in enumerate(presets):
        a, b = ISO_PRESETS[iso]
        noisy = add_poisson_gaussian(ramp, a, b, seed=SEED + j)
        centers, var, counts = noise_level_curve(ramp, noisy, n_bins=20)
        a_hat, b_hat = fit_noise_level_function(centers, var, counts)
        rows.append({"preset": iso, "method": "clean/noisy pairs (linear)", "image": "ramp",
                     "a_true": a, "b_true": b, "a_fit": a_hat, "b_fit": b_hat})
        ii = np.linspace(0, 1, 100)
        axes[0].semilogy(centers, var, "o", color=COLORS[j], ms=4, label=f"{iso} measured")
        axes[0].semilogy(ii, a_hat * ii + b_hat, "-", color=COLORS[j],
                         label=f"fit a={a_hat:.2e}, b={b_hat:.1e} (true {a:.1e}, {b:.1e})")
        # Same noise after sRGB gamma encoding (what a JPEG stores)
        enc_clean, enc_noisy = linear_to_srgb(ramp), linear_to_srgb(noisy)
        c2, v2, _ = noise_level_curve(enc_clean, enc_noisy, n_bins=20)
        axes[1].semilogy(c2, v2, "o-", color=COLORS[j], ms=4, label=iso)

    # Single-image estimate (flat patches) on Kodak images, linear domain, ISO3200
    a, b = ISO_PRESETS["ISO3200"]
    ii = np.linspace(0, 1, 100)
    axes[2].plot(ii, a * ii + b, "k-", lw=1.5, label=f"true: a={a:.1e}, b={b:.1e}")
    for j, (name, img) in enumerate(list(images.items())[:4]):
        lin = rgb_to_gray(srgb_to_linear(img))
        noisy = add_poisson_gaussian(lin, a, b, seed=SEED + 10 + j)
        m, v, n = estimate_nlf_patches(noisy)
        a_hat, b_hat = fit_noise_level_function(m, v, n)
        rows.append({"preset": "ISO3200", "method": "single image, flat patches", "image": name,
                     "a_true": a, "b_true": b, "a_fit": a_hat, "b_fit": b_hat})
        axes[2].plot(m, v, "o", color=COLORS[j + 3], ms=5, label=f"{name}: a={a_hat:.1e}, b={b_hat:.1e}")

    axes[0].set_title("Poisson-Gaussian noise, linear domain: Var = a·I + b")
    axes[0].set_xlabel("Clean intensity I (linear, 0..1)")
    axes[0].set_ylabel("Noise variance")
    axes[0].set_xlim(0, 1)
    axes[0].set_ylim(1e-6, 1e-1)
    axes[1].set_title("Same noise after sRGB gamma encoding")
    axes[1].set_xlabel("Clean intensity (sRGB-encoded, 0..1)")
    axes[1].set_ylabel("Noise variance")
    axes[1].set_xlim(0, 1)
    axes[1].set_ylim(1e-6, 1e-1)
    axes[2].set_title("Single-image estimate from flat patches (ISO3200)")
    axes[2].set_xlabel("Patch mean intensity (linear, 0..1)")
    axes[2].set_ylabel("Noise variance")
    axes[2].set_xlim(0, 0.5)
    axes[2].set_ylim(0, 0.0025)
    for ax in axes:
        ax.grid(True, which="both", alpha=0.4)
        ax.legend(fontsize=7)
    save_figure(fig, "noise_vs_brightness.png")
    df = pd.DataFrame(rows)
    df["a_rel_error"] = df.a_fit / df.a_true - 1
    df["b_rel_error"] = df.b_fit / df.b_true - 1
    save_table(df, "nlf_fit.csv")
    print(df.round(6).to_string(index=False))


# ---------------------------------------------------------------- D


def part_d_luma_chroma(images: dict[str, np.ndarray], pairs: list[dict]) -> None:
    print("D. Noise sigma in Y vs Cb/Cr")
    rows = []

    def add(source: str, name: str, noisy: np.ndarray, clean: np.ndarray) -> None:
        r = (rgb_to_ycbcr(noisy) - rgb_to_ycbcr(clean)).reshape(-1, 3).std(axis=0)
        rows.append({"source": source, "image": name, "sigma_Y": r[0], "sigma_Cb": r[1], "sigma_Cr": r[2],
                     "estimate": "true residual std"})

    est_rows = []  # no-reference estimators vs the true sigma on the simulated pipeline
    for i, (name, img) in enumerate(images.items()):
        add("AWGN σ=0.05 per RGB channel", name, add_awgn(img, 0.05, seed=SEED + i), img)
        add("Chroma model σY=0.02, σC=0.06", name, add_chroma_noise(img, 0.02, 0.06, seed=SEED + i), img)
        for iso in ["ISO800", "ISO3200", "ISO12800"]:
            a, b = ISO_PRESETS[iso]
            noisy, ref = simulate_camera_pipeline(img, a, b, seed=SEED + i, jpeg_quality=90)
            add(f"Camera pipeline {iso} + JPEG q90", name, noisy, ref)
            ny = rgb_to_ycbcr(noisy)
            true = (ny - rgb_to_ycbcr(ref)).reshape(-1, 3).std(axis=0)
            mad, flat = estimate_sigma_mad(ny), estimate_sigma_flat(ny)
            for c, ch in enumerate(["Y", "Cb", "Cr"]):
                est_rows.append({"condition": iso, "image": name, "channel": ch, "true_sigma": true[c],
                                 "mad_over_true": mad[c] / true[c], "flat_over_true": flat[c] / true[c]})
    est = pd.DataFrame(est_rows)
    save_table(est, "pipeline_estimators.csv")
    print("  simulated pipeline, median estimate / true sigma:")
    print(est.groupby(["condition", "channel"])[["mad_over_true", "flat_over_true"]].median().round(2).to_string())

    for pr in pairs:
        add("Real photos (noisy − reference)", pr["scene"], pr["noisy"], pr["ref"])
    singles, _ = list_real_photos(REAL_DIR)
    for p in singles:  # no reference: only the no-reference estimate is possible
        s = estimate_sigma_flat(rgb_to_ycbcr(center_crop(load_photo(p), 1024)))
        rows.append({"source": "Single real photos (flat-patch estimate)", "image": p.name, "sigma_Y": s[0],
                     "sigma_Cb": s[1], "sigma_Cr": s[2], "estimate": "flat patches (no reference)"})
    if not pairs and not singles:
        print("  no photos in data/real/: real Y/CbCr comparison skipped")

    df = pd.DataFrame(rows)
    save_table(df, "luma_chroma_sigma.csv")
    summary = df.groupby("source", sort=False)[["sigma_Y", "sigma_Cb", "sigma_Cr"]].mean()
    summary["chroma/luma"] = summary[["sigma_Cb", "sigma_Cr"]].mean(axis=1) / summary.sigma_Y
    print(summary.round(4).to_string())

    fig, ax = plt.subplots(figsize=(10, 4.5))
    x = np.arange(len(summary))
    for k, col in enumerate(["sigma_Y", "sigma_Cb", "sigma_Cr"]):
        ax.bar(x + (k - 1) * 0.27, summary[col], width=0.27, color=COLORS[k], label=col.replace("sigma_", "σ in "))
    ax.set_xticks(x)
    ax.set_xticklabels(summary.index, rotation=15, ha="right", fontsize=8)
    ax.set_ylabel("Noise standard deviation (0..1 scale)")
    ax.set_title("Luma vs chroma noise (mean over images)")
    ax.set_xlim(-0.6, len(summary) - 0.4)
    ax.set_ylim(0, 1.15 * summary[["sigma_Y", "sigma_Cb", "sigma_Cr"]].values.max())
    ax.grid(True, axis="y", alpha=0.4)
    ax.legend()
    save_figure(fig, "luma_chroma_sigma.png")


# ---------------------------------------------------------------- E


def part_e_real(pairs: list[dict]) -> None:
    print("E. Real photos: sigma estimators and noise vs brightness")
    if not pairs:
        print("  no real photos with a reference: skipped")
        return
    rows = []
    for pr in pairs:
        ny, ry = rgb_to_ycbcr(pr["noisy"]), rgb_to_ycbcr(pr["ref"])
        true = (ny - ry).reshape(-1, 3).std(axis=0)
        mad, flat = estimate_sigma_mad(ny), estimate_sigma_flat(ny)
        row = {"scene": pr["scene"], "camera": pr["camera"], "iso": pr["iso"], "reference": pr["kind"]}
        for c, ch in enumerate(["Y", "Cb", "Cr"]):
            row.update({f"true_{ch}": true[c], f"mad_{ch}": mad[c], f"flat_{ch}": flat[c]})
        rows.append(row)
    df = pd.DataFrame(rows)
    save_table(df, "real_noise_stats.csv")
    for ch in ["Y", "Cb", "Cr"]:
        print(f"  {ch}: true sigma {df[f'true_{ch}'].mean():.4f} (range {df[f'true_{ch}'].min():.4f}-"
              f"{df[f'true_{ch}'].max():.4f}); estimate/true: MAD {np.median(df[f'mad_{ch}'] / df[f'true_{ch}']):.2f}, "
              f"flat patches {np.median(df[f'flat_{ch}'] / df[f'true_{ch}']):.2f} (medians)")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), layout="constrained")
    isos = sorted(i for i in df.iso.dropna().unique())
    for ax, ch in zip(axes, ["Y", "Cb"]):
        for j, (est, marker) in enumerate([("mad", "o"), ("flat", "s")]):
            ax.scatter(df[f"true_{ch}"], df[f"{est}_{ch}"], marker=marker, s=18, color=COLORS[j], alpha=0.7,
                       label={"mad": "MAD of finest HH subband", "flat": "flat patches (plane fit)"}[est])
        lim = 1.1 * df[f"true_{ch}"].max()
        ax.plot([0, lim], [0, lim], "k-", lw=1, label="estimate = true")
        ax.set_xlim(0, lim)
        ax.set_ylim(0, lim)
        ax.set_xlabel(f"True noise σ in {ch} (std of noisy − reference)")
        ax.set_ylabel(f"No-reference estimate of σ in {ch}")
        ax.set_title(f"Real photos, {ch} channel ({len(df)} images)")
        ax.grid(True, alpha=0.4)
        ax.legend(fontsize=8)
    save_figure(fig, "real_noise_estimators.png")

    # Noise variance vs brightness (sRGB-encoded in-camera JPEG domain), grouped by ISO
    fig, ax = plt.subplots(figsize=(7, 4.6))
    groups = [("ISO ≤ 1800", lambda i: i <= 1800), ("ISO 3200", lambda i: i == 3200),
              ("ISO 4000-5000", lambda i: 4000 <= i <= 5000), ("ISO 6400", lambda i: i == 6400),
              ("ISO 12800", lambda i: i == 12800)]
    for j, (label, sel) in enumerate(groups):
        prs = [pr for pr in pairs if pr["iso"] is not None and sel(pr["iso"])]
        if not prs:
            continue
        clean = np.concatenate([rgb_to_gray(pr["ref"]).ravel() for pr in prs])
        noisy = np.concatenate([rgb_to_gray(pr["noisy"]).ravel() for pr in prs])
        c, v, _ = noise_level_curve(clean, noisy, n_bins=16, min_count=2000)
        ax.plot(c, v, "o-", ms=4, color=COLORS[j], label=f"{label} ({len(prs)} images)")
    ax.set_xlabel("Reference intensity (luma, sRGB-encoded JPEG, 0..1)")
    ax.set_ylabel("Variance of noisy − reference (luma)")
    ax.set_title("Real in-camera JPEGs: noise variance vs brightness")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, None)
    ax.grid(True, alpha=0.4)
    ax.legend(fontsize=8)
    save_figure(fig, "real_noise_vs_brightness.png")


def main() -> None:
    args = parse_args(__doc__)
    print("Running experiment 01: noise analysis")
    validation, _, source = load_clean_images(CLEAN_DIR)
    print(f"  clean images: {source}, {len(validation)} validation images")
    if args.quick:
        validation = dict(list(validation.items())[:3])
    pairs = load_real_pairs(limit=12 if args.quick else None)
    part_a_mad_check(validation)
    part_b_spectra(validation, pairs)
    part_c_brightness(validation)
    part_d_luma_chroma(validation, pairs)
    part_e_real(pairs)


if __name__ == "__main__":
    main()
