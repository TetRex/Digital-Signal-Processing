# Denoising High-ISO Photographs with Classical DSP

Final project for the Digital Signal Processing course (Savonia UAS, 2026).

The project analyzes the noise in high-ISO images and compares classical denoisers on synthetic noise (Kodak images) and on 100 real high-ISO photos (PolyU dataset, with a reference image averaged from many shots). Three methods are written from scratch: the **Gaussian filter** (direct and FFT convolution), the **Wiener filter** (local adaptive and frequency domain) and **wavelet thresholding** (VisuShrink and BayesShrink). Median, bilateral and non-local means (NLM) serve as reference methods. Everything runs blind: each method estimates the noise level from the image itself.

Full write-up: [`report/report.md`](report/report.md).

## Results

| | Noisy | Gaussian | Wiener (local) | Wavelet + cycle spinning | NLM |
|---|---|---|---|---|---|
| Synthetic, σ = 0.08 (PSNR, dB) | 21.94 | 27.27 | 28.00 | 28.42 | **29.25** |
| Real photos, true σ given (PSNR gain, dB) | 0 | +0.15 | +1.16 | +0.80 (no spinning) | **+1.77** |
| Real photos, blind σ (PSNR gain, dB) | 0 | +0.15 | +0.12 | +0.05 (no spinning) | +0.01 |

- **NLM is the best method.** Its lead over the runner-up is statistically significant for σ ≥ 0.05. Of the from-scratch methods, wavelet BayesShrink with cycle spinning does best on synthetic noise, and the local Wiener filter on real photos.
- **Real camera noise is not white.** In-camera processing makes it spatially correlated (spectral flatness 0.44, against 0.94 for white noise). The cameras have also removed most of the chroma noise.
- **The noise estimate is the main problem.** On real photos, the standard estimator (MAD of the finest wavelet subband) reports only about 17% of the true noise. So every blind filter does almost nothing. A flat-patch estimator recovers part of the gain (+0.5 to +0.7 dB). With the true noise level the same filters gain 0.8–1.8 dB.
- **Processing luma and chroma separately (YCbCr)** removes color blotches much better than per-RGB-channel filtering at high ISO: +1.3 to +2.6 dB on simulated camera noise.
- **The Anscombe transform** helps the adaptive filters on raw-like Poisson-Gaussian noise: up to +1.85 dB in linear light. It needs the unbiased inverse when few photons are collected.

## Run

Python 3.11+, no GPU.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run_all.py           # all experiments, about 5.5 min (--quick for a fast check)
.venv/bin/python -m pytest            # tests
PYTHONPATH=src .venv/bin/python -m denoise photo.jpg --method nlm   # denoise one photo
```

`run_all.py` downloads the Kodak images and the PolyU real photos into `data/` (not committed).

**Your own photos:** put JPG/PNG files into `data/real/`, then run `.venv/bin/python experiments/04_real_photos.py`. For a burst of one static scene, put the frames into `data/real/<scene>/`; their average then serves as the reference.

## What is where

- `src/denoise/`: the methods, noise models, metrics and data loading
- `experiments/`: `01` noise analysis, `02` synthetic benchmark, `03` parameter tuning, `04` real photos, `05` Anscombe transform
- `results/`: all generated tables (CSV) and figures
- `report/report.md`: the report
- `NOTES.md`: the decision log
