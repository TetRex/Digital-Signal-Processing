# NOTES: decision log and status

## Status

| Stage | Content | State |
|---|---|---|
| 1 | Skeleton, venv, `requirements.txt`, `run_all.py` | done (2026-12-01) |
| 2 | `noise.py`, `metrics.py`, `colorspace.py` + tests | done (2026-12-01) |
| 3 | Gaussian filter (direct 2D, separable, FFT) + tests + experiment 00 | done (2026-12-01) |
| 4 | Wiener (local adaptive, frequency domain), wavelet thresholding | to do |
| 5 | Median, bilateral, NLM; YCbCr vs RGB processing | to do |
| 6 | Experiments 01 (noise analysis) and 02 (synthetic benchmark) | to do |
| 7 | Experiment 04 (real photos, burst pseudo ground truth) | to do (needs photos in `data/real/`) |
| 8 | Experiment 03 (tuning), Anscombe transform, cycle spinning | to do |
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

## Findings so far (from actual runs)

- Direct, separable and FFT Gaussian filters agree to about 1e-15 (`results/conv_runtime.csv`).
- On a 512x512 image (committed run): direct 2D grows as k^2 (3.5 ms at k = 5, 131 ms at k = 31), separable as k (1.4 ms to 26 ms for k = 5..103), FFT stays at 2.9-5.7 ms. FFT is faster than separable from about k = 11-13. Timings vary by about 10 % between runs on the same laptop.
- For s = 0.5 px the sampled kernel's frequency response differs clearly from the analytic Gaussian (|H(0.5)| = 0.57 instead of 0.29), because such a narrow Gaussian is undersampled.
- **MAD sigma bias.** On clean photos the estimator already returns 0.005-0.008 (texture and the photos' own noise). With added sigma = 0.02 on `camera` it returns 0.025 (+27 %). On a synthetic piecewise-smooth image and for sigma >= 0.05 on `camera` it is within 10 %. The tests check both the 10 % accuracy and this known bias.

## Remaining

See the status table. Next: Wiener filters and wavelet thresholding (December 2).
