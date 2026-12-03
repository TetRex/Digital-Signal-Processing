"""Experiment 04: denoising real high-ISO photographs from data/real/.

Input (see README): image files directly in data/real/ are single photos
without a reference; a subfolder data/real/<scene>/ is a static scene with a
supplied reference (``reference.*``, ``mean.*`` or ``*_mean.*``, e.g. the PolyU
pairs downloaded by download_real_photos.py) or a burst of frames, whose
leave-one-out average is the pseudo ground truth. If the folder is empty the
script stops with a message and exit code 0, so run_all.py continues.

Every method from experiment 03 (parameters tuned on synthetic AWGN) is run in
four variants that differ only in where the noise sigma comes from:

  RGB / MAD        per RGB channel, MAD sigma (the synthetic-benchmark default)
  YCbCr / MAD      Y, Cb, Cr separately, MAD sigma, chroma factor k from exp. 03
  YCbCr / flat     Y, Cb, Cr separately, flat-patch sigma estimate (no reference)
  YCbCr / oracle   Y, Cb, Cr separately, true sigma = std(noisy - reference)
                   (needs a reference; shows what a perfect noise estimate gives)

Outputs in results/: real_benchmark.csv, real_summary.csv, real_benchmark.png,
real_crops_<scene>.png, real_residual_spectrum.png, real_sigma_before_after.png,
real_runtime.csv, real_singles.csv and real_single_<name>.png (photos without a reference)
"""

from __future__ import annotations

from common import (  # first: sys.path, backend
    COLORS,
    REAL_DIR,
    RESULTS,
    parse_args,
    run_parallel,
    save_figure,
    save_table,
)

import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle
from scipy import stats

from denoise.colorspace import rgb_to_gray, rgb_to_ycbcr
from denoise.datasets import center_crop, list_real_photos, load_photo, parse_polyu_name, pseudo_ground_truth
from denoise.methods import METHODS, denoise_rgb, denoise_ycbcr, load_tuned, lookup_params
from denoise.metrics import psnr, ssim
from denoise.noise import estimate_sigma_flat, estimate_sigma_mad

METHOD_NAMES = ["gaussian", "median", "wiener_local", "wiener_freq", "bilateral", "wavelet", "nlm"]
VARIANTS = ["RGB / MAD", "YCbCr / MAD", "YCbCr / flat", "YCbCr / oracle"]
LABELS = {"gaussian": "Gaussian *", "median": "Median (ref.)", "wiener_local": "Wiener local *",
          "wiener_freq": "Wiener frequency *", "bilateral": "Bilateral (ref.)", "wavelet": "Wavelet BayesShrink *",
          "nlm": "NLM (ref.)"}
SINGLE_CROP = 1024  # photos without a reference are processed on a central crop of this size
TILE = 256


def run_variant(noisy: np.ndarray, mname: str, variant: str, tuned: dict, true_sigma: np.ndarray | None) -> np.ndarray:
    m, t = METHODS[mname], tuned["awgn"][mname]
    if variant == "RGB / MAD":
        return denoise_rgb(noisy, m, lookup_params(t, float(np.mean(estimate_sigma_mad(noisy)))))
    if variant == "YCbCr / MAD":
        return denoise_ycbcr(noisy, m, t, chroma_factor=tuned["chroma_factor"].get(mname, 1.0))
    if variant == "YCbCr / flat":
        return denoise_ycbcr(noisy, m, t, sigmas=estimate_sigma_flat(rgb_to_ycbcr(noisy)))
    if variant == "YCbCr / oracle":
        return denoise_ycbcr(noisy, m, t, sigmas=true_sigma)
    raise ValueError(variant)


def luma_sigmas(img: np.ndarray) -> tuple[float, float]:
    """(flat-patch, MAD) no-reference sigma estimates of the luma channel."""
    y = rgb_to_gray(img)
    return float(estimate_sigma_flat(y)), float(estimate_sigma_mad(y))


def pair_job(job: tuple) -> list[dict]:
    item, tuned = job
    noisy, ref = item["noisy"], item["ref"]
    true_sigma = (rgb_to_ycbcr(noisy) - rgb_to_ycbcr(ref)).reshape(-1, 3).std(axis=0)
    flat0, mad0 = luma_sigmas(noisy)
    base = {"scene": item["scene"], "camera": item["camera"], "iso": item["iso"], "reference": item["kind"],
            "true_sigma_Y": true_sigma[0], "sigma_flat_before": flat0, "sigma_mad_before": mad0}
    rows = [{**base, "method": "noisy", "variant": "none", "psnr": psnr(ref, noisy), "ssim": ssim(ref, noisy),
             "sigma_flat_after": flat0, "sigma_mad_after": mad0}]
    for mname in METHOD_NAMES:
        for variant in VARIANTS:
            out = run_variant(noisy, mname, variant, tuned, true_sigma)
            flat1, mad1 = luma_sigmas(out)
            rows.append({**base, "method": mname, "variant": variant, "psnr": psnr(ref, out), "ssim": ssim(ref, out),
                         "sigma_flat_after": flat1, "sigma_mad_after": mad1})
    return rows


def load_items(limit: int | None) -> list[dict]:
    _, scenes = list_real_photos(REAL_DIR)
    items = []
    for scene, sc in list(scenes.items())[:limit]:
        if sc["reference"] is not None:
            noisy, ref, kind = load_photo(sc["frames"][0]), load_photo(sc["reference"]), "supplied reference"
        else:
            frames = [load_photo(p) for p in sc["frames"]]
            noisy, ref, kind = frames[0], pseudo_ground_truth(frames, 0), f"burst, mean of {len(frames) - 1} other frames"
        if noisy.shape != ref.shape:
            print(f"  skipping {scene}: frame and reference sizes differ")
            continue
        info = parse_polyu_name(scene.removeprefix("polyu_")) if scene.startswith("polyu_") else {"camera": "", "iso": None}
        items.append({"scene": scene, "noisy": noisy, "ref": ref, "kind": kind,
                      "camera": info["camera"], "iso": info["iso"]})
    return items


# ---------------------------------------------------------------- reference-based evaluation


def evaluate_pairs(items: list[dict], tuned: dict) -> pd.DataFrame:
    df = pd.DataFrame([r for rows in run_parallel(pair_job, [(it, tuned) for it in items]) for r in rows])
    save_table(df, "real_benchmark.csv")
    noisy = df[df.method == "noisy"].set_index("scene").psnr
    df["dpsnr"] = df.psnr - df.scene.map(noisy)
    rows = []
    for (m, v), d in df[df.method != "noisy"].groupby(["method", "variant"], sort=False):
        w = stats.wilcoxon(d.dpsnr) if len(d) > 1 and np.any(d.dpsnr != 0) else None
        rows.append({"method": m, "variant": v, "n": len(d), "psnr_mean": d.psnr.mean(), "psnr_std": d.psnr.std(),
                     "dpsnr_mean": d.dpsnr.mean(), "dpsnr_ci95": stats.t.ppf(0.975, len(d) - 1) * d.dpsnr.std() / np.sqrt(len(d)),
                     "images_improved": int((d.dpsnr > 0).sum()), "wilcoxon_p_vs_noisy": w.pvalue if w else np.nan,
                     "ssim_mean": d.ssim.mean(), "ssim_std": d.ssim.std(),
                     "sigma_flat_after_mean": d.sigma_flat_after.mean()})
    n = df[df.method == "noisy"]
    rows.append({"method": "noisy", "variant": "none", "n": len(n), "psnr_mean": n.psnr.mean(), "psnr_std": n.psnr.std(),
                 "dpsnr_mean": 0.0, "dpsnr_ci95": 0.0, "images_improved": 0, "wilcoxon_p_vs_noisy": np.nan,
                 "ssim_mean": n.ssim.mean(), "ssim_std": n.ssim.std(), "sigma_flat_after_mean": n.sigma_flat_after.mean()})
    summ = pd.DataFrame(rows)
    save_table(summ, "real_summary.csv")
    pivot = summ[summ.method != "noisy"].pivot(index="method", columns="variant", values="dpsnr_mean")
    print(f"  noisy input: {n.psnr.mean():.2f} ± {n.psnr.std():.2f} dB PSNR, SSIM {n.ssim.mean():.3f} ({len(n)} images)")
    print("  mean PSNR gain over the noisy input (dB):")
    print(pivot.reindex(METHOD_NAMES)[VARIANTS].round(2).to_string())
    print("  SSIM:")
    print(summ[summ.method != "noisy"].pivot(index="method", columns="variant", values="ssim_mean")
          .reindex(METHOD_NAMES)[VARIANTS].round(3).to_string())

    fig, axes = plt.subplots(1, 2, figsize=(16, 4.8), layout="constrained")
    x = np.arange(len(METHOD_NAMES))
    width = 0.2
    for k, v in enumerate(VARIANTS):
        d = summ[summ.variant == v].set_index("method").reindex(METHOD_NAMES)
        axes[0].bar(x + (k - 1.5) * width, d.dpsnr_mean, width, yerr=d.dpsnr_ci95, capsize=2, color=COLORS[k], label=v)
        axes[1].bar(x + (k - 1.5) * width, d.ssim_mean - n.ssim.mean(), width, color=COLORS[k], label=v)
    axes[0].set_ylabel("PSNR gain over the noisy input (dB)")
    axes[0].set_title(f"Real photos: mean ΔPSNR, 95 % CI ({len(n)} images, pseudo ground truth)")
    axes[1].set_ylabel("SSIM gain over the noisy input")
    axes[1].set_title(f"Real photos: mean ΔSSIM (noisy SSIM {n.ssim.mean():.3f})")
    lo = min(-0.5, np.floor(summ.dpsnr_mean.min()))
    axes[0].set_ylim(lo, np.ceil(summ.dpsnr_mean.max() + summ.dpsnr_ci95.max()) + 0.5)
    ds = summ.ssim_mean - n.ssim.mean()
    axes[1].set_ylim(min(-0.01, ds.min() * 1.2), ds.max() * 1.25)
    for ax in axes:
        ax.axhline(0, color="k", lw=1)
        ax.set_xticks(x)
        ax.set_xticklabels([LABELS[m] for m in METHOD_NAMES], rotation=15, ha="right", fontsize=8)
        ax.set_xlim(-0.6, len(METHOD_NAMES) - 0.4)
        ax.grid(True, axis="y", alpha=0.4)
        ax.legend(fontsize=8, title="color mode / sigma source", title_fontsize=8)
    save_figure(fig, "real_benchmark.png")
    return df


def crop_figures(items: list[dict], tuned: dict, df: pd.DataFrame, n_figs: int = 3) -> None:
    """400x400 crops (and 4x zoomed 100x100 insets) for the noisiest scenes of different cameras."""
    noisy_rows = df[df.method == "noisy"].sort_values("true_sigma_Y", ascending=False)
    chosen, cams = [], set()
    for _, r in noisy_rows.iterrows():
        if r.camera not in cams:
            chosen.append(r.scene)
            cams.add(r.camera)
        if len(chosen) == n_figs:
            break
    by_scene = {it["scene"]: it for it in items}
    for scene in chosen:
        it = by_scene[scene]
        noisy, ref = it["noisy"], it["ref"]
        true_sigma = (rgb_to_ycbcr(noisy) - rgb_to_ycbcr(ref)).reshape(-1, 3).std(axis=0)
        panels = [("Noisy input", noisy), ("Reference (pseudo ground truth)", ref)]
        for mname, variant in [("nlm", "RGB / MAD"), ("nlm", "YCbCr / oracle"), ("wavelet", "YCbCr / oracle"),
                               ("wiener_local", "YCbCr / oracle"), ("bilateral", "YCbCr / flat")]:
            out = run_variant(noisy, mname, variant, tuned, true_sigma)
            panels.append((f"{LABELS[mname]}, {variant}", out))
        size = min(400, noisy.shape[0], noisy.shape[1])
        y0, x0 = (noisy.shape[0] - size) // 2, (noisy.shape[1] - size) // 2
        # zoom window: the 100x100 block with the largest true noise energy in a flat area is hard to pick
        # automatically; use the centre of the crop
        zy, zx, zs = size // 2 - 50, size // 2 - 50, 100
        fig, axes = plt.subplots(2, len(panels), figsize=(2.7 * len(panels), 5.8), layout="constrained")
        for j, (title, im) in enumerate(panels):
            crop = np.clip(im[y0 : y0 + size, x0 : x0 + size], 0, 1)
            axes[0, j].imshow(crop, interpolation="nearest")
            axes[0, j].add_patch(Rectangle((zx, zy), zs, zs, fill=False, ec="yellow", lw=1))
            sub = "" if im is ref else f"\n{psnr(ref, im):.2f} dB, SSIM {ssim(ref, im):.3f}"
            axes[0, j].set_title(title + sub, fontsize=7)
            axes[1, j].imshow(crop[zy : zy + zs, zx : zx + zs], interpolation="nearest")
            axes[1, j].set_title("4× zoom of the yellow box", fontsize=7)
            for ax in axes[:, j]:
                ax.set_xlabel("x (pixels)", fontsize=7)
                ax.tick_params(labelsize=6)
        axes[0, 0].set_ylabel("y (pixels)", fontsize=7)
        axes[1, 0].set_ylabel("y (pixels)", fontsize=7)
        iso = f", ISO {it['iso']}" if it["iso"] else ""
        fig.suptitle(f"{scene.removeprefix('polyu_')} ({it['camera']}{iso}, true σ_Y = {true_sigma[0]:.4f}): "
                     f"central {size}×{size} crop; PSNR/SSIM vs the reference", fontsize=9)
        save_figure(fig, f"real_crops_{scene.removeprefix('polyu_')}.png")


def residual_spectrum(items: list[dict], tuned: dict, quick: bool) -> None:
    """Radial power spectrum of the method noise (noisy - denoised) vs that of the true noise (noisy - reference)."""
    sub = items[: 6 if quick else 30]
    f_edges = np.linspace(0, 0.5, 33)
    f = np.fft.fftshift(np.fft.fftfreq(TILE))
    rad = np.hypot(*np.meshgrid(f, f, indexing="ij"))
    curves: dict[str, list[np.ndarray]] = {}

    def add(name: str, resid: np.ndarray) -> None:
        r = center_crop(resid, TILE)
        r = r - r.mean()
        psd = np.fft.fftshift(np.abs(np.fft.fft2(r)) ** 2 / r.size)
        curves.setdefault(name, []).append(
            np.array([psd[(rad >= lo) & (rad < hi)].mean() for lo, hi in zip(f_edges[:-1], f_edges[1:])]))

    for it in sub:
        noisy, ref = it["noisy"], it["ref"]
        true_sigma = (rgb_to_ycbcr(noisy) - rgb_to_ycbcr(ref)).reshape(-1, 3).std(axis=0)
        add("True noise (noisy − reference)", rgb_to_gray(noisy - ref))
        for mname in ["gaussian", "wiener_local", "wavelet", "nlm"]:
            out = run_variant(noisy, mname, "YCbCr / oracle", tuned, true_sigma)
            add(f"{LABELS[mname]}, YCbCr / oracle", rgb_to_gray(noisy - out))
        out = run_variant(noisy, "nlm", "RGB / MAD", tuned, true_sigma)
        add(f"{LABELS['nlm']}, RGB / MAD", rgb_to_gray(noisy - out))
    centers = 0.5 * (f_edges[1:] + f_edges[:-1])
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for j, (name, cs) in enumerate(curves.items()):
        ax.semilogy(centers, np.mean(cs, axis=0), "-", lw=2.5 if j == 0 else 1.5,
                    color="k" if j == 0 else COLORS[(j - 1) % 10], label=name)
    ax.set_xlim(0, 0.5)
    ax.set_ylim(1e-7, 1e-2)
    ax.set_xlabel("Radial spatial frequency (cycles/pixel)")
    ax.set_ylabel("Power spectral density (luma, per pixel)")
    ax.set_title(f"What the filters remove: method-noise spectrum vs true noise ({len(sub)} real images)")
    ax.grid(True, which="both", alpha=0.4)
    ax.legend(fontsize=7)
    save_figure(fig, "real_residual_spectrum.png")


def sigma_before_after(df: pd.DataFrame) -> None:
    d = df[df.method != "noisy"].groupby(["method", "variant"]).sigma_flat_after.mean().unstack("variant")
    before = df[df.method == "noisy"].sigma_flat_before.mean()
    true = df[df.method == "noisy"].true_sigma_Y.mean()
    fig, ax = plt.subplots(figsize=(11, 4.5))
    x = np.arange(len(METHOD_NAMES))
    for k, v in enumerate(VARIANTS):
        ax.bar(x + (k - 1.5) * 0.2, d.reindex(METHOD_NAMES)[v], 0.2, color=COLORS[k], label=v)
    ax.axhline(before, color="k", ls="--", label=f"noisy input ({before:.4f})")
    ax.axhline(true, color="gray", ls=":", label=f"true σ_Y of the noisy input ({true:.4f})")
    ax.set_xticks(x)
    ax.set_xticklabels([LABELS[m] for m in METHOD_NAMES], rotation=15, ha="right", fontsize=8)
    ax.set_ylabel("Flat-patch σ estimate of luma")
    ax.set_title("No-reference noise estimate before and after denoising (mean over real images)")
    ax.set_xlim(-0.6, len(METHOD_NAMES) - 0.4)
    ax.set_ylim(0, 1.15 * max(true, before, np.nanmax(d.values)))
    ax.grid(True, axis="y", alpha=0.4)
    ax.legend(fontsize=8)
    save_figure(fig, "real_sigma_before_after.png")


def runtime(items: list[dict], singles: list, tuned: dict, quick: bool) -> None:
    """Seconds per megapixel, single process, best of 2 runs."""
    imgs = [it["noisy"] for it in items[:2]] + [center_crop(load_photo(p), SINGLE_CROP) for p in singles[:1]]
    rows = []
    for img in imgs[: 1 if quick else 3]:
        mp = img.shape[0] * img.shape[1] / 1e6
        for mname in METHOD_NAMES:
            for variant in ["RGB / MAD", "YCbCr / flat"]:
                best = np.inf
                for _ in range(1 if quick else 2):
                    t0 = time.perf_counter()
                    run_variant(img, mname, variant, tuned, None)
                    best = min(best, time.perf_counter() - t0)
                rows.append({"method": mname, "variant": variant, "megapixels": mp, "seconds": best,
                             "seconds_per_megapixel": best / mp})
    df = pd.DataFrame(rows)
    save_table(df, "real_runtime.csv")
    print("  seconds per megapixel (single process):")
    print(df.groupby(["method", "variant"]).seconds_per_megapixel.mean().unstack().reindex(METHOD_NAMES).round(3).to_string())


# ---------------------------------------------------------------- photos without a reference


def evaluate_singles(singles: list, tuned: dict) -> None:
    rows = []
    for p in singles:
        img = center_crop(load_photo(p), SINGLE_CROP)
        flat0, mad0 = luma_sigmas(img)
        rows.append({"photo": p.name, "method": "noisy", "variant": "none", "sigma_flat": flat0, "sigma_mad": mad0,
                     "seconds": 0.0, "megapixels": img.shape[0] * img.shape[1] / 1e6})
        outs = {}
        for mname in ["gaussian", "wiener_local", "wavelet", "bilateral", "nlm"]:
            for variant in ["RGB / MAD", "YCbCr / flat"]:
                t0 = time.perf_counter()
                out = run_variant(img, mname, variant, tuned, None)
                dt = time.perf_counter() - t0
                flat1, mad1 = luma_sigmas(out)
                rows.append({"photo": p.name, "method": mname, "variant": variant, "sigma_flat": flat1,
                             "sigma_mad": mad1, "seconds": dt, "megapixels": img.shape[0] * img.shape[1] / 1e6})
                outs[(mname, variant)] = out
        size = min(400, img.shape[0], img.shape[1])
        y0, x0 = (img.shape[0] - size) // 2, (img.shape[1] - size) // 2
        panels = [("Noisy input", img)] + [(f"{LABELS[m]}, {v}", outs[(m, v)]) for m, v in
                                           [("wiener_local", "YCbCr / flat"), ("wavelet", "YCbCr / flat"),
                                            ("bilateral", "YCbCr / flat"), ("nlm", "YCbCr / flat"), ("nlm", "RGB / MAD")]]
        fig, axes = plt.subplots(2, len(panels), figsize=(2.7 * len(panels), 5.8), layout="constrained")
        for j, (title, im) in enumerate(panels):
            crop = np.clip(im[y0 : y0 + size, x0 : x0 + size], 0, 1)
            axes[0, j].imshow(crop, interpolation="nearest")
            axes[0, j].add_patch(Rectangle((size // 2 - 50, size // 2 - 50), 100, 100, fill=False, ec="yellow", lw=1))
            axes[0, j].set_title(f"{title}\nflat σ_Y = {luma_sigmas(im)[0]:.4f}", fontsize=7)
            axes[1, j].imshow(crop[size // 2 - 50 : size // 2 + 50, size // 2 - 50 : size // 2 + 50],
                              interpolation="nearest")
            axes[1, j].set_title("4× zoom of the yellow box", fontsize=7)
            for ax in axes[:, j]:
                ax.set_xlabel("x (pixels)", fontsize=7)
                ax.tick_params(labelsize=6)
        axes[0, 0].set_ylabel("y (pixels)", fontsize=7)
        fig.suptitle(f"{p.name}: central {size}×{size} crop (no reference: no-reference σ estimate only)", fontsize=9)
        save_figure(fig, f"real_single_{p.stem}.png")
    df = pd.DataFrame(rows)
    df["seconds_per_megapixel"] = df.seconds / df.megapixels
    save_table(df, "real_singles.csv")
    print(df.groupby(["method", "variant"], sort=False)[["sigma_flat", "seconds_per_megapixel"]].mean().round(4).to_string())


def main() -> None:
    args = parse_args(__doc__)
    print(f"Running experiment 04: real photos from {REAL_DIR}")
    singles, scenes = list_real_photos(REAL_DIR)
    if not singles and not scenes:
        print("  data/real/ contains no photos. Put JPG/PNG files (or RAW with rawpy) into data/real/, or a burst of\n"
              "  one static scene into data/real/<scene>/, or run experiments/download_real_photos.py. Skipping.")
        return
    tuned = load_tuned(RESULTS / "tuned_params.json")
    items = load_items(limit=8 if args.quick else None)
    print(f"  {len(singles)} single photos, {len(items)} scenes with a pseudo ground truth")
    if items:
        df = evaluate_pairs(items, tuned)
        crop_figures(items, tuned, df, n_figs=1 if args.quick else 3)
        residual_spectrum(items, tuned, args.quick)
        sigma_before_after(df)
    if singles:
        evaluate_singles(singles[:2] if args.quick else singles, tuned)
    runtime(items, singles, tuned, args.quick)


if __name__ == "__main__":
    main()
