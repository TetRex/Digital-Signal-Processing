# Denoising High-ISO Photographs with Classical DSP

Final project for the Digital Signal Processing course (Savonia UAS, 2026).

Photos taken at high ISO are noisy. This project tests how well classical signal processing filters remove that noise, and explains why each filter works or fails.

## What was done

- **Noise analysis.** We measured how photo noise looks: its spectrum, how it depends on brightness, and how strong it is in brightness (luma) and in color (chroma).
- **Three filters written from scratch:**
  - Gaussian blur (computed directly and with the FFT);
  - Wiener filter (a local adaptive version and a global frequency-domain version);
  - wavelet thresholding (VisuShrink and BayesShrink).
- **Reference filters** from libraries: median, bilateral and non-local means (NLM).
- **Tests on two kinds of data:**
  - 16 clean Kodak images with artificial noise added;
  - 100 real high-ISO photos from five cameras (PolyU dataset). Each real photo comes with a clean reference made by averaging many shots of the same scene.

Every filter works "blind": it has to estimate the noise level from the noisy photo itself.

## Main results

**1. Non-local means is the best filter.** On artificial noise it has the highest PSNR at every noise level. Among our own filters, wavelet thresholding with cycle spinning is best.

![PSNR and SSIM vs noise level](report/figures/benchmark_psnr_ssim.png)

*Higher is better. The black dashed line is the noisy input.*

**2. Real camera noise is different from textbook noise.** Artificial noise is "white": all frequencies are equally strong. Real noise from camera JPEGs is concentrated at low frequencies, so it looks like soft blotches, not fine grain.

![Noise spectrum](report/figures/noise_spectrum_radial.png)

*Flat line = white noise. The purple line (real photos) falls steeply: most of the real noise power is at low frequencies.*

**3. On real photos, the hard part is estimating how much noise there is.** The standard noise estimator sees only about 17% of the real noise, so the filters think the photo is almost clean and barely change it. When the filters are told the true noise level, they work well. NLM then improves the photos by 1.8 dB on average.

![Results on real photos](report/figures/real_benchmark.png)

*Blue/orange: noise level estimated the standard way. Green: a better estimator. Red: true noise level.*

![Real photo before and after](report/figures/real_crops_NikonD800_10_100_6400_planandsofa_2.png)

*Nikon D800, ISO 6400. Third panel: NLM with the standard noise estimate, almost no change. Fourth panel: NLM with the true noise level, a smooth wall with sharp leaves.*

**4. Other findings**

- Filtering brightness and color separately (YCbCr) removes color blotches much better than filtering the R, G and B channels one by one.
- Simple filters like the Gaussian blur and the median remove image detail together with the noise.
- For raw sensor noise, the Anscombe transform (which makes the noise level the same everywhere) helps the adaptive filters by up to 1.85 dB.

All numbers and many more figures are in the report: [`report/report.md`](report/report.md).

## How to run

You need Python 3.11 or newer. No GPU is needed.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run_all.py      # runs everything in about 5-6 minutes
.venv/bin/python -m pytest       # runs the tests
```

`run_all.py` downloads the Kodak images and the real photos by itself. Results go to `results/`.

**Denoise your own photo:**

```bash
PYTHONPATH=src .venv/bin/python -m denoise my_photo.jpg --method nlm
```

**Test your own photos:** put them into `data/real/` and run `.venv/bin/python experiments/04_real_photos.py`. If you have several shots of the same still scene, put them together in a subfolder `data/real/<scene>/`. Their average is then used as the clean reference.

## Folders

| Folder | Content |
|---|---|
| `src/denoise/` | the filters, noise models and quality metrics |
| `experiments/` | one script per experiment (`01` noise analysis to `05` Anscombe transform) |
| `results/` | all generated tables and figures |
| `report/` | the full report |
| `tests/` | automatic tests |
| `NOTES.md` | decisions and project status |
