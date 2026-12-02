# NOTES: decision log and status

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Skeleton, venv, `requirements.txt`, `run_all.py` | done (2026-12-01) |
| 2 | `noise.py`, `metrics.py`, `colorspace.py` + tests | done (2026-12-01) |
| 3 | Gaussian filter (direct 2D, separable, FFT) + tests + experiment 00 | done (2026-12-01) |
| 4 | Wiener (local adaptive, frequency domain), wavelet thresholding + tests | done (2026-12-02) |
| 5 | Median, bilateral, NLM (+ tests); YCbCr vs RGB comparison | filters done (2026-12-02); comparison runs in experiment 02 |
| 6 | Experiment 01 (noise analysis) | done (2026-12-02) |
| 6b | Experiments 03 (tuning) and 02 (synthetic benchmark) | to do |
| 7 | Experiment 04 (real photos, burst pseudo ground truth) | to do (needs photos in `data/real/`) |
| 8 | Anscombe transform; cycle spinning (implemented in `wavelet_thresh.py`, not yet benchmarked) | to do |
| 9 | Report, README, timed full run from a clean clone | to do |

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
- **Benchmark noise sigma.** Methods that need the noise sigma get the MAD estimate from the noisy image (blind), as they would on a real photo, not the true value.

## Findings so far (from actual runs)

- Direct, separable and FFT Gaussian filters agree to about 1e-15 (`results/conv_runtime.csv`).
- On a 512x512 image (committed run): direct 2D grows as k^2 (3.5 ms at k = 5, 131 ms at k = 31), separable as k (1.4 ms to 26 ms for k = 5..103), FFT stays at 2.9-5.7 ms. FFT is faster than separable from about k = 11-13. Timings vary by about 10 % between runs on the same laptop.
- For s = 0.5 px the sampled kernel's frequency response differs clearly from the analytic Gaussian (|H(0.5)| = 0.57 instead of 0.29), because such a narrow Gaussian is undersampled.
- **MAD sigma bias.** On clean photos the estimator already returns 0.005-0.008 (texture and the photos' own noise). With added sigma = 0.02 on `camera` it returns 0.025 (+27 %). On a synthetic piecewise-smooth image and for sigma >= 0.05 on `camera` it is within 10 %. The tests check both the 10 % accuracy and this known bias.

- **MAD bias on Kodak crops** (`results/mad_check.csv`): mean relative error +37 % at sigma = 0.02 (range +13 % to +67 % over the 8 validation images), +11 % at 0.05, +5 % at 0.08 and 0.12, about +1 % at 0.16-0.20. Below sigma = 0.05 the blind estimate is unreliable, which will make blind filters over-smooth at low noise.
- **Noise spectra** (`results/noise_spectrum_stats.csv`): AWGN and Poisson-Gaussian noise are white (spectral flatness 0.94, which is the ceiling for averaging 8 periodograms; lag-1 correlation about 0). The simulated camera pipeline noise is not: flatness 0.65 (no JPEG) / 0.77 (JPEG q90), lag-1 correlation 0.38 / 0.31. Demosaicing concentrates noise power at low frequencies (up to about 10x the mean PSD near DC, 0.45x at 0.5 cycles/pixel), so the noise is "blotchy" and harder to separate from image structure.
- **Noise vs brightness** (`results/nlf_fit.csv`): from clean/noisy pairs the fit recovers `a` within 0.6 % and `b` within 14 %. After sRGB gamma encoding the variance is no longer increasing with brightness; it peaks in the shadows (about 0.1-0.2 encoded) and falls towards the highlights. The flat-patch single-image estimate gives `a` within 3-12 % on kodim02-04 but fails on the textured kodim01 (`a` +91 %, `b` negative).
- **Luma vs chroma** (`results/luma_chroma_sigma.csv`): AWGN added per RGB channel gives about equal sigma in Y, Cb, Cr (ratio 0.96). The simulated pipeline gives chroma sigma about 1.5x luma sigma at all three ISO presets, because the color matrix amplifies and mixes the channel noise.

## Remaining

See the status table. Next: experiment 03 (tuning on validation) and experiment 02 (benchmark on test), then experiment 04.
