# Denoising High-ISO Photographs: Report

Digital Signal Processing course, Savonia UAS, December 2026.

All numbers come from `results/`, created by `python run_all.py`. Filters marked **\*** are written from scratch; the others are reference methods from libraries.

## 1. The problem

A camera sensor counts light particles (photons). The count is random, so every pixel is a little too bright or too dark: this is **noise**. At high ISO the camera amplifies a weak signal, and the noise is amplified with it. The camera then processes the image (color interpolation, color correction, brightness curve, its own noise reduction, JPEG compression), and each step changes how the noise looks.

**Goal:** find out how well classical filters remove this noise, and why each filter works or fails.

**Data:**

- **Synthetic:** 24 Kodak images with noise added on purpose. We know the clean image, so the result can be measured exactly. 8 images are used to tune the filter settings, 16 to test them.
- **Real:** 100 high-ISO photos (ISO 800-12800, five cameras) from the PolyU dataset [7]. Each comes with a clean reference made by averaging many shots of the same still scene.

**Quality measures:** PSNR (in dB, higher is better) and SSIM (0 to 1, higher is better).

## 2. What the noise looks like

**Noise models.** The simplest model is white Gaussian noise: every pixel gets an independent random error with the same strength σ. A more realistic sensor model says that the noise variance grows with brightness:

$$\mathrm{Var} = a \cdot I + b,$$

where $a$ grows with ISO (photon noise) and $b$ is the electronics noise. We also built a simple **simulated camera** that adds sensor noise and then does color interpolation, color correction, the brightness curve and JPEG compression, so that the effect of each step can be measured.

**Real noise is not white.** White noise has the same strength at all frequencies. Real camera noise is much stronger at low frequencies (Figure 1). It looks like soft blotches, not fine grain. The reason is the camera processing, which mixes each pixel's noise with its neighbors'. Spectral flatness (1 = white) is 0.94 for white noise, 0.77 for our simulated camera and only 0.44 for the real photos.

![Figure 1](figures/noise_spectrum_radial.png)
*Figure 1. Noise power vs spatial frequency. Flat = white noise. Real photos (purple) have most of their noise at low frequencies.*

**Noise depends on brightness.** On raw sensor data the variance follows $a \cdot I + b$, and our fit recovers $a$ within 1 % (Figure 2, left). After the camera's brightness curve (gamma) the picture changes: the noise is strongest in the shadows (Figure 2, middle). In the real JPEG photos it is strongest in the mid-tones.

![Figure 2](figures/noise_vs_brightness.png)
*Figure 2. Noise variance vs brightness. Left: raw sensor model. Middle: after the gamma curve. Right: estimate from a single noisy image.*

**Luma vs chroma.** Noise can affect brightness (luma, Y) or color (chroma, Cb/Cr). In our simulated camera the color correction makes color noise about 1.5 times stronger than brightness noise. In the real photos it is the other way around (0.43 times), because the cameras already removed most color noise.

**Estimating the noise level.** A filter must know how strong the noise is. The standard estimate (the MAD of the finest wavelet details) works on white noise. But it only sees fine-grained noise. On the real photos it reports only **17 %** of the true noise level (Figure 3). A second estimator we wrote, which measures the noise in the flattest image areas, does better (52 %) but is still too low. This turns out to be the key problem for real photos (Section 5).

![Figure 3](figures/real_noise_estimators.png)
*Figure 3. Real photos: estimated vs true noise level. Points should lie on the black line.*

## 3. The filters

**Gaussian blur \*.** Each pixel becomes a weighted average of its neighbors, with Gaussian weights $g[k] \propto e^{-k^2/2s^2}$. We implemented it three ways: as a direct 2D convolution, as two 1D convolutions, and with the FFT (convolution theorem: convolution in space = multiplication in frequency). All three give the same result (difference about $10^{-15}$). The FFT version takes the same time for any kernel size (Figure 4). The Gaussian blurs noise and edges equally, because it treats every part of the image the same.

![Figure 4](figures/conv_runtime.png)
*Figure 4. Left: runtime vs kernel size. Right: the three implementations agree.*

**Wiener filter \*.** The best *linear* filter in the mean-squared-error sense.

- *Local version:* in a small window it compares the local variance $v$ with the noise variance $\sigma_n^2$:
  $$\hat{x} = \mu + \frac{\max(0,\, v - \sigma_n^2)}{v}\,(y - \mu).$$
  In flat areas it averages (output ≈ local mean $\mu$); at edges it keeps the pixel.
- *Frequency version:* one gain per frequency for the whole image, $H(f) = P_s / (P_s + P_n)$, where $P_s$ and $P_n$ are the signal and noise power spectra.

**Wavelet thresholding \*.** The wavelet transform splits the image into coarse and fine details. Noise spreads over all detail coefficients, while the image needs only a few large ones. So small coefficients are set to zero (hard thresholding) or shrunk towards zero (soft thresholding). We wrote two threshold rules: VisuShrink (one threshold $\sigma\sqrt{2\ln N}$ for the whole image) and BayesShrink (a separate threshold $\sigma^2/\sigma_x$ for each detail band). *Cycle spinning* repeats the filter on shifted copies of the image and averages the results, which removes blocky artifacts.

**Reference methods.** *Median* (middle value of the window). *Bilateral* (averages only neighbors with a similar brightness, so edges stay sharp; we also wrote this one ourselves). *Non-local means, NLM* (averages pixels whose surroundings look alike, even far apart).

**Color.** A color image is filtered either channel by channel (R, G, B) or in **YCbCr**: brightness (Y) and color (Cb, Cr) separately, with stronger filtering on color.

**Anscombe transform.** For sensor noise that grows with brightness, the transform $z = \frac{2}{a}\sqrt{a\,y + \frac38 a^2 + b}$ makes the noise level the same everywhere. A normal filter is applied, and the result is transformed back. We used the *unbiased* inverse transform [5], because the simple algebraic inverse makes dark areas too dark.

**Settings.** Each filter's settings (blur size, window size, wavelet type, …) were tuned on the 8 tuning images for six noise levels (Figure 5). The optimal amount of smoothing grows with the noise. All results below are on the 16 test images or on the real photos.

![Figure 5](figures/tuning_optimal_params.png)
*Figure 5. Best setting of each filter vs noise level.*

## 4. Results on synthetic noise

*Table 1. PSNR (dB) on the 16 test images, white noise added to each color channel.*

| Filter | σ = 0.02 | σ = 0.05 | σ = 0.08 | σ = 0.12 | σ = 0.20 |
|---|---|---|---|---|---|
| Noisy input | 33.98 | 26.03 | 21.94 | 18.42 | 13.98 |
| Gaussian \* | 34.25 | 28.81 | 27.27 | 25.61 | 23.89 |
| Median | 29.21 | 27.67 | 25.99 | 24.22 | 22.76 |
| Wiener, local \* | 36.10 | 30.59 | 28.00 | 25.94 | 23.71 |
| Wiener, frequency \* | 35.15 | 30.11 | 27.94 | 26.30 | 24.48 |
| Bilateral | 36.09 | 30.89 | 28.12 | 26.22 | 24.09 |
| Wavelet (BayesShrink) \* | 35.53 | 30.08 | 27.68 | 25.86 | 23.97 |
| Wavelet + cycle spinning \* | 36.18 | 30.84 | 28.42 | 26.53 | 24.52 |
| NLM | **36.21** | **31.52** | **29.25** | **27.36** | **24.93** |

![Figure 6](figures/benchmark_psnr_ssim.png)
*Figure 6. PSNR and SSIM vs noise level (mean and 95 % confidence interval).*

- **NLM is the best filter** at every noise level. From σ = 0.05 upwards the difference to the second-best filter is statistically significant (Wilcoxon test, p < 0.01).
- **Best own filter:** wavelet thresholding with cycle spinning. Cycle spinning adds 0.6-0.8 dB, but takes about 13 times longer.
- **Wavelets:** BayesShrink with soft thresholding is clearly better than VisuShrink. VisuShrink removes so much detail that at low noise the result is worse than the noisy input. The type of wavelet matters little (sym8 ≈ db4, Haar about 0.4 dB worse).
- **Median** is the worst filter at low noise: it removes more image than noise.

**Method noise** (Figure 7) is what a filter removes: noisy minus filtered. A perfect filter removes only noise, so its method noise looks like random grain. The Gaussian's method noise shows all the edges of the image: it removes detail together with the noise. NLM's method noise contains the least image structure.

![Figure 7](figures/method_noise.png)
*Figure 7. Method noise of each filter. Visible edges = lost detail.*

**Global vs local Wiener** (Figure 8). The frequency-domain Wiener filter uses one gain per frequency for the whole image. It cannot treat a flat wall and a detailed fence differently, so it leaves noise in flat areas. The local version adapts: it smooths flat areas and keeps edges, but struggles in fine texture. On average over the test images the two are about equal.

![Figure 8](figures/wiener_weakness.png)
*Figure 8. Global vs local Wiener filter on one image.*

**Color** (Figure 9). On the simulated camera noise, filtering in YCbCr removes the color blotches much better than filtering R, G and B one by one: +1.3 to +2.6 dB at ISO 12800. But very strong color filtering also removes real color detail on very colorful images.

![Figure 9](figures/color_crops.png)
*Figure 9. Simulated ISO 12800 camera: RGB filtering leaves color blotches, YCbCr filtering removes them.*

**Anscombe transform** (Figure 10). On sensor noise that grows with brightness, transforming first helps the adaptive filters in almost every case: NLM gains up to +1.85 dB. It does not help the plain Gaussian, which cannot adapt anyway. Measured on the final gamma-corrected image, the gain is smaller, and in very dark images it turns negative.

![Figure 10](figures/anscombe_gain.png)
*Figure 10. Gain of the Anscombe transform over direct filtering. Left: raw (linear) values. Right: after the gamma curve.*

## 5. Results on real photos

The real noisy photos already score 35.97 dB, because the noise at these ISO settings is mild. We ran every filter with three ways of getting the noise level (Figure 11):

- **Standard estimate:** the filters barely do anything (gain ≤ 0.15 dB). The estimator sees only 17 % of the noise, so the filters treat the photos as almost clean.
- **Better estimate (flat areas):** gains of 0.5-0.7 dB.
- **True noise level** (taken from the reference): NLM +1.77 dB, local Wiener +1.16 dB, wavelet +0.80 dB. Almost every photo improves.

The median gains 0.78 dB in all cases, because it does not need a noise level.

![Figure 11](figures/real_benchmark.png)
*Figure 11. Improvement on 100 real photos for each filter and each way of getting the noise level.*

Figure 12 shows the noisiest photo. With the standard noise estimate, NLM leaves the photo unchanged. With the true noise level it smooths the wall and keeps the leaves sharp.

![Figure 12](figures/real_crops_NikonD800_10_100_6400_planandsofa_2.png)
*Figure 12. Nikon D800, ISO 6400. Top: 400×400 crop. Bottom: 4× zoom.*

Even with the true noise level, the filters remove mostly the fine-grained part of the noise. The low-frequency blotches remain, because to a small filter window they look like part of the image.

**Speed** (seconds per megapixel): Gaussian 0.06, local Wiener 0.12, wavelet 0.17, median 0.2-0.3, bilateral 0.3-0.5, NLM about 2, wavelet + cycle spinning 2.2.

## 6. Conclusions

1. **NLM gives the best results**, on synthetic and on real noise. It uses the fact that images repeat their own patterns.
2. **The best own filters** are wavelet BayesShrink with cycle spinning (synthetic noise) and the local Wiener filter (real photos; it is also very fast).
3. **Simple filters blur.** The Gaussian and the global Wiener filter treat edges and noise the same way. The median destroys fine detail.
4. **Noise vs sharpness:** stronger filtering removes more noise but also more detail. The right amount depends on the noise level.
5. **Real camera noise is harder than textbook noise.** It is blotchy (low-frequency), its level depends on brightness, and the camera has already processed it. The main practical problem is **estimating how strong the noise is**: with the right noise level the same filters gain 0.8-1.8 dB, with the standard estimate almost nothing (at most 0.15 dB).
6. **Filtering brightness and color separately** is the most effective way to remove color noise.

## Limitations

- **JPEG and in-camera processing:** the real photos are camera JPEGs, already processed and compressed. No RAW files were available, so the sensor-noise model and the Anscombe transform were tested on synthetic data only.
- **Reference images:** the real references are averages of many shots. They still contain a little noise, and the difference between a photo and its reference also includes JPEG compression differences.
- **Gamma:** filters were tuned on gamma-encoded images with uniform noise. Results measured before and after the gamma curve can rank the methods differently.
- **Small test images:** for speed, the synthetic tests use 256×256 crops. The settings were tuned on synthetic noise only, not on real photos.
- **Metrics:** PSNR and SSIM do not capture everything a viewer sees, for example blotchy leftover noise.
- **Simulated camera:** its color correction and ISO settings are made up, not measured from a real camera.

## References

1. Donoho, Johnstone. Ideal spatial adaptation by wavelet shrinkage. *Biometrika*, 1994.
2. Chang, Yu, Vetterli. Adaptive wavelet thresholding for image denoising and compression. *IEEE Trans. Image Processing*, 2000.
3. Lee. Digital image enhancement and noise filtering by use of local statistics. *IEEE Trans. PAMI*, 1980.
4. Buades, Coll, Morel. A non-local algorithm for image denoising. *CVPR*, 2005.
5. Mäkitalo, Foi. Optimal inversion of the generalized Anscombe transformation for Poisson-Gaussian noise. *IEEE Trans. Image Processing*, 2013.
6. Foi et al. Practical Poissonian-Gaussian noise modeling and fitting for single-image raw-data. *IEEE Trans. Image Processing*, 2008.
7. Xu et al. Real-world noisy image denoising: a new benchmark. arXiv:1804.02603, 2018. https://github.com/csjunxu/PolyU-Real-World-Noisy-Images-Dataset
8. Kodak Lossless True Color Image Suite. https://r0k.us/graphics/kodak/
9. Gonzalez, Woods. *Digital Image Processing*, 4th ed., 2018.
