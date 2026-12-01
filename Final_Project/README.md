# Denoising High-ISO Photographs with Classical DSP

Final project for the Digital Signal Processing course (Savonia UAS, 2026).

The project studies how classical DSP methods suppress noise in high-ISO images and why each one works or fails: a noise model and noise analysis, filters implemented from scratch (Gaussian by direct and FFT convolution, Wiener, wavelet thresholding), reference methods, a quantitative benchmark and a test on real photographs.

> Work in progress. See `NOTES.md` for the current status and the decision log.

## Install

Python 3.11 or newer, no GPU needed.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run

```bash
.venv/bin/python run_all.py           # all experiments
.venv/bin/python run_all.py --quick   # smaller grids, fast check
.venv/bin/python -m pytest            # tests
```

Each experiment can also be run on its own, for example `.venv/bin/python experiments/00_convolution_theorem.py`.

## What is where

| Path | Content |
|---|---|
| `src/denoise/noise.py` | AWGN, Poisson-Gaussian and chroma noise models; MAD sigma estimate; noise level function fit |
| `src/denoise/colorspace.py` | RGB <-> YCbCr, separate luma / chroma processing, sRGB gamma |
| `src/denoise/spatial.py` | Gaussian filter: direct 2D, separable and FFT convolution |
| `src/denoise/metrics.py` | PSNR, SSIM, timing, method noise, residual sigma |
| `experiments/00_convolution_theorem.py` | runtime vs kernel size, agreement of the three convolutions, kernel frequency response |
| `tests/` | pytest suite |
| `results/` | generated CSV tables and PNG figures |
| `NOTES.md` | decision log and status |
