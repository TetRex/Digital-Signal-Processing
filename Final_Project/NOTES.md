# NOTES: decision log and status

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Skeleton, venv, `requirements.txt`, `run_all.py` | done (2026-12-01) |
| 2 | `noise.py`, `metrics.py`, `colorspace.py` + tests | done (2026-12-01) |
| 3 | Gaussian filter (direct 2D, separable, FFT) + tests + experiment 00 | done (2026-12-01) |
| 4 | Wiener (local adaptive, frequency domain), wavelet thresholding + tests | done (2026-12-02) |
| 5 | Median, bilateral, NLM (+ tests); YCbCr vs RGB comparison | done (2026-12-02) |
| 6 | Experiment 01 (noise analysis) | done (2026-12-02) |
| 6b | Experiments 03 (tuning on validation) and 02 (benchmark on test) | done (2026-12-02) |
| 7 | Real photos (PolyU download), flat-patch sigma estimator, experiment 04 | done (2026-12-03) |
| 8 | Anscombe transform (experiment 05); cycle spinning (`wavelet_cs4`); CLI `python -m denoise` | done (2026-12-03) |
| 9 | Report, README, timed full run from a clean clone | done (2026-12-03) |
| - | Colab notebook `notebooks/demo.ipynb` (COULD) | not done |

## Decisions

- **Folder name.** The instructions show `FInal-Project/`; the existing folder `Final_Project/` is kept. The project lives inside the course repository, so `.gitignore` entries are in the repository root.
- **Python version.** Developed and tested with Python 3.11.18. The pinned NumPy 2.4 and pandas 3.1 need Python 3.11 or newer, so the README asks for 3.11+ (the instructions said 3.10+).
- **Import path.** The package lives in `src/denoise/`. Tests find it through `pythonpath = ["src"]` in `pyproject.toml`; experiment scripts add `src/` to `sys.path` in `experiments/common.py`. No `pip install -e` step is needed.
- **Image convention.** Float64 images on the 0..1 scale, shaped (H, W) or (H, W, 3).
- **Noise is not clipped by default** (`clip=False`), so synthetic noise is exactly Gaussian, as is usual in denoising benchmarks. Clipping at 0 and 1 is available as an option.
- **Boundary handling.** All convolutions use symmetric extension (`numpy` "symmetric" = `scipy.ndimage` "reflect"). The FFT version zero-pads to the full linear-convolution length, so it equals the direct version (max difference about 1e-15).
- **Gaussian kernel radius** `ceil(3 sigma)`.
- **MAD sigma estimator** uses the finest HH subband of a one-level `db2` DWT with periodization.
- **Experiment 00** is an extra script (`experiments/00_convolution_theorem.py`) for the runtime vs kernel size plot and the kernel frequency response; it is not in the original structure.
- **YCbCr** is full-range BT.601 (JPEG), chroma centered at 0.5.
- **Poisson-Gaussian presets** (`ISO_PRESETS` in `noise.py`) are illustrative, not calibrated to a camera: `a` scales with the gain, `b` with the gain squared.
- **Clean images.** Kodak 24 is downloaded by `src/denoise/datasets.py` into `data/clean/` (gitignored); without network the loader falls back to scikit-image photos and says so. kodim01-08 = validation, kodim09-24 = test. Every image is reduced to its central 256x256 crop to keep the full run within 15 minutes.
- **Simulated camera pipeline** (`simulate_camera_pipeline` in `noise.py`): sRGB -> linear -> inverse color matrix -> RGGB mosaic -> Poisson-Gaussian noise -> bilinear demosaicing -> color matrix -> sRGB gamma -> optional JPEG. It is synthetic and labeled as such everywhere; it is used because no real photos were available yet, and because it has a ground truth. The color matrix is illustrative, not from a specific camera.
- **JPEG in the simulation uses 4:4:4 chroma.** With Pillow's default 4:2:0, the subsampling error of the clean image's own color detail (0.047 in Cb on kodim01) would be counted as "chroma noise" and dominate it.
- **Pillow** is pinned in `requirements.txt`. It is already a dependency of scikit-image and matplotlib; it is used directly for JPEG encoding and for reading photos with EXIF orientation.
- **Single-image noise level function** (`estimate_nlf_patches`): Immerkaer high-pass, 16x16 tiles, the 30 % lowest-variance tiles per brightness bin, chi-square correction for the selection bias. Needed for real photos, which have no clean reference.
- **Real photos.** The user asked me (2026-12-03) to find suitable photos. Used: PolyU Real-World Noisy Images dataset, 100 cropped 512x512 in-camera JPEGs (5 cameras, ISO 800-12800) with a "mean" reference averaged from many shots (Xu et al., 2018; non-commercial teaching use). Downloaded by `experiments/download_real_photos.py` into `data/real/polyu_<name>/` (gitignored, not redistributed); citation and license note in `data/real/POLYU_SOURCE.txt`. No photos were generated or edited.
- **Scenes in `data/real/<scene>/`.** A file `reference.*`, `mean.*` or `*_mean.*` is a supplied pseudo ground truth; otherwise two or more frames form a burst and frame k is compared with the mean of the other frames (leave-one-out, so the frame's own noise is not in its reference). The burst path was checked only with a synthetic code-path test in the scratchpad (no results from it are reported); no real burst was available.
- **Flat-patch sigma estimator** (`estimate_sigma_flat`): residual std after a plane fit in the 20 % flattest 16x16 tiles. Added because the MAD estimator fails on correlated noise.
- **Experiment 04 variants.** Each method runs with four sigma sources: RGB/MAD (the benchmark default), YCbCr/MAD with the tuned chroma factor, YCbCr/flat-patch, YCbCr/oracle (true std of noisy - reference, upper bound). Parameters were not re-tuned on real photos.
- **Anscombe inverse.** The closed-form unbiased inverse maps D <= 2 sqrt(3/8) to 0; without that, dark pixels exploded (first run of experiment 05 gave PSNR down to -63 dB). The stabilization test is parametrized by photon count: at about 3 photons the transformed variance is about 1.07, not 1 (known limitation of the transform).
- **Report figures** are copied from `results/` to `report/figures/` by `experiments/collect_report_figures.py`, the last step of `run_all.py`.
- **Code-path overrides.** `DENOISE_REAL_DIR` and `DENOISE_RESULTS_DIR` point the experiments at other folders; used only to check the single-photo, burst and empty-folder paths of experiment 04 without touching `results/`.
- **Benchmark noise sigma.** Methods that need the noise sigma get the MAD estimate from the noisy image (blind), as they would on a real photo, not the true value.
- **Tuning before benchmark.** `run_all.py` runs experiment 03 before 02: 03 selects parameters on the validation set (best mean PSNR per method per noise level, `results/tuned_params.json`), 02 evaluates them on the test set. At test time the parameters are looked up with the *estimated* sigma (nearest tuned level on a log scale), so the whole pipeline is blind. The method registry is `src/denoise/methods.py`.
- **Grids** were widened once after a first run showed optima at the grid edges (Gaussian kernel σ = 0 and 0.35 added, NLM h/σ down to 0.2, median 9, bilateral σ_r factor up to 6, frequency-Wiener PSD smoothing up to 32). Only the validation set was used for that decision.
- **YCbCr mode.** Y, Cb and Cr are filtered separately; each channel's MAD sigma is estimated, and for Cb/Cr it is multiplied by a chroma factor k, which is used both for the parameter lookup and as the sigma given to the method. k is chosen on the validation set with simulated camera-pipeline noise (ISO3200 and ISO12800 together). A first version applied k only to the parameter lookup; it had no effect on wavelets (same parameters at all levels), so it was changed.
- **Runtime** is measured in a separate single-process pass (3 test images, best of 3 runs), because the benchmark itself runs in 8 parallel processes.
- **Structure leak** (method-noise diagnostic): Pearson correlation between the luma method noise and the clean image's high-pass detail (luma minus its Gaussian blur, σ = 1). 0 = the residual contains no image detail.
- **Wilcoxon signed-rank test** (paired over the 16 test images) between the best and the second-best method at each noise level.

## Findings so far (from actual runs)

- Direct, separable and FFT Gaussian filters agree to about 1e-15 (`results/conv_runtime.csv`).
- On a 512x512 image (committed run): direct 2D grows as k^2 (3.5 ms at k = 5, 131 ms at k = 31), separable as k (1.4 ms to 26 ms for k = 5..103), FFT stays at 2.9-5.7 ms. FFT is faster than separable from about k = 11-13. Timings vary by about 10 % between runs on the same laptop.
- For s = 0.5 px the sampled kernel's frequency response differs clearly from the analytic Gaussian (|H(0.5)| = 0.57 instead of 0.29), because such a narrow Gaussian is undersampled.
- **MAD sigma bias.** On clean photos the estimator already returns 0.005-0.008 (texture and the photos' own noise). With added sigma = 0.02 on `camera` it returns 0.025 (+27 %). On a synthetic piecewise-smooth image and for sigma >= 0.05 on `camera` it is within 10 %. The tests check both the 10 % accuracy and this known bias.
- **MAD bias on Kodak crops** (`results/mad_check.csv`): mean relative error +37 % at sigma = 0.02 (range +13 % to +67 % over the 8 validation images), +11 % at 0.05, +5 % at 0.08 and 0.12, about +1 % at 0.16-0.20. Below sigma = 0.05 the blind estimate is unreliable, which will make blind filters over-smooth at low noise.
- **Noise spectra** (`results/noise_spectrum_stats.csv`): AWGN and Poisson-Gaussian noise are white (spectral flatness 0.94, which is the ceiling for averaging 8 periodograms; lag-1 correlation about 0). The simulated camera pipeline noise is not: flatness 0.65 (no JPEG) / 0.77 (JPEG q90), lag-1 correlation 0.38 / 0.31. Demosaicing concentrates noise power at low frequencies (up to about 10x the mean PSD near DC, 0.45x at 0.5 cycles/pixel), so the noise is "blotchy" and harder to separate from image structure.
- **Noise vs brightness** (`results/nlf_fit.csv`): from clean/noisy pairs the fit recovers `a` within 0.6 % and `b` within 14 %. After sRGB gamma encoding the variance is no longer increasing with brightness; it peaks in the shadows (about 0.1-0.2 encoded) and falls towards the highlights. The flat-patch single-image estimate gives `a` within 3-12 % on kodim02-04 but fails on the textured kodim01 (`a` +91 %, `b` negative).
- **Luma vs chroma** (`results/luma_chroma_sigma.csv`): AWGN added per RGB channel gives about equal sigma in Y, Cb, Cr (ratio 0.96). The simulated pipeline gives chroma sigma about 1.5x luma sigma at all three ISO presets, because the color matrix amplifies and mixes the channel noise.

- **Tuning** (`results/tuning_grid.csv`, `results/tuned_params.json`): optimal Gaussian kernel σ rises from 0.35 px (σ = 0.02) to 1.5 px (σ = 0.2); local Wiener window from 3 to 9; median 3 to 7; bilateral σ_r from 1.5σ to 4σ. Wavelet: sym8, 4 levels, BayesShrink, soft at every noise level; db4 is within 0.1 dB, haar about 0.4-0.5 dB worse; one level is clearly too few, more than 3-4 gives nothing. VisuShrink is worse than the noisy input at σ = 0.02 and 1.5-2.3 dB below BayesShrink at σ ≥ 0.08 (over-smoothing). (An earlier version of this note said 3-4 dB; corrected after checking `tuning_grid.csv`.) NLM h/σ = 0.4 at σ = 0.02 and 0.6 above; the low value at small σ compensates for the MAD over-estimate there.
- **AWGN benchmark, test set** (`results/benchmark_awgn_summary.csv`): NLM is best at every σ (29.25 dB at σ = 0.08 vs 21.94 dB noisy). Best from-scratch method: wavelet with cycle spinning (28.42 dB), then local Wiener (28.00), frequency Wiener (27.94), plain BayesShrink (27.68), Gaussian (27.27); median is worst (25.99) and below the noisy input at σ = 0.02 (29.21 vs 33.98 dB). Cycle spinning adds 0.6-0.8 dB to BayesShrink at 7-8x the runtime. NLM vs the runner-up is significant at σ ≥ 0.05 (Wilcoxon p ≤ 0.006, NLM better on 14-16 of 16 images), not at σ = 0.02 (p = 0.74).
- **Method noise**: NLM leaves the least image detail in the residual (leak r = 0.33 at σ = 0.08), local Wiener 0.39, the linear Gaussian the most (0.57).
- **Global vs local Wiener** (`results/wiener_weakness.png`, kodim19, σ = 0.08): with the estimated PSD the global filter reaches 27.53 dB, with the oracle PSD 28.91 dB, the local filter 26.26 dB on this image. The global gain H(f) is a cross-shaped low-pass (it keeps the horizontal and vertical edge frequencies) and leaves noise in flat areas; the local filter is better in flat areas and worse in fine texture (fence, grass). On the test-set average both are equal at σ = 0.08 and the global one is better at σ ≥ 0.12.
- **Poisson-Gaussian, naive filtering** (`results/benchmark_poisson.csv`): all methods gain 1-5 dB; at ISO12800 bilateral and NLM reach 28.5 dB (noisy 23.5). Baseline for the Anscombe transform.
- **Color, simulated camera pipeline** (`results/benchmark_color.csv`): in RGB mode the blind filters gain only 0.4-1.6 dB, because the MAD estimate reads about half the true sigma of this spatially correlated noise (Y: 0.015 vs 0.029 at ISO3200). YCbCr mode is better for every method at ISO12800 (+1.3 to +2.6 dB). At ISO3200 it is better for local Wiener, bilateral and NLM (k = 2, about +1 to +1.5 dB) but slightly worse on average for Gaussian (k = 8) and wavelet (k = 4), with a large spread: colorful, detailed images (kodim11, kodim13) lose up to 4 dB, others gain up to 3 dB. A single k does not fit all noise levels, and part of the chosen k only compensates the sigma under-estimate.
- **Runtime** (`results/runtime.csv`, s per megapixel, single process): Gaussian 0.06, local Wiener 0.11, wavelet 0.17, median 0.32, bilateral 0.48, frequency Wiener 0.67, wavelet + cycle spinning 2.2, NLM 2.5.

- **Real photos** (`results/real_noise_stats.csv`, `results/real_summary.csv`): noise is mild (true sigma_Y 0.0066-0.0227) and strongly correlated (spectral flatness 0.44, lag-1 correlation 0.57); chroma sigma is 0.43x luma (camera noise reduction); variance peaks in the mid-tones. MAD reports 0.17 of the true luma sigma, flat patches 0.52. Gains over the noisy input (35.97 dB): blind MAD <= 0.15 dB for all methods; flat patches 0.47-0.74 dB; oracle sigma NLM 1.77, local Wiener 1.16, frequency Wiener 1.10, bilateral 0.87, wavelet 0.80 dB; median 0.78 dB in all variants.
- **Simulated pipeline estimators** (`results/pipeline_estimators.csv`): MAD 0.37-0.65 of the true sigma, flat patches 0.87-1.18.
- **Anscombe** (`results/anscombe_summary.csv`): linear-domain gain over direct filtering for the adaptive methods in all conditions (NLM +0.79 / +1.31 / +1.85 / +0.87 dB at ISO800 / 3200 / 12800 / dark), none for the Gaussian; unbiased inverse 0.6-0.9 dB better than algebraic in the dark condition; after sRGB encoding the gain shrinks and in the dark condition reverses (NLM -1.05 dB). Blind (a, b) estimate: median a/a_true 1.41 at ISO800 (up to 14.7), 0.93-1.06 at higher ISO.
- **Full run** (`python run_all.py`, all experiments 00-05): 323 s on this laptop (8 cores), within the 15-minute limit.

## Remaining

Only the optional Colab notebook (COULD) was not done. Possible next steps: a better no-reference noise estimate for in-camera JPEGs, parameters tuned on real noise, a chroma factor that depends on the noise level.
