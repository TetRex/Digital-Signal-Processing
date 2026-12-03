# Denoising High-ISO Photographs with Classical DSP Methods

Final project, Digital Signal Processing (Savonia UAS), December 2026.

Every number in this report comes from a file in `results/`, produced by `python run_all.py` (fixed random seeds; the full run takes 323 s on an 8-core laptop). Methods marked **\*** are implemented from scratch in `src/denoise/`; the others are reference methods.

## 1. Introduction

A camera sensor counts photons. The count in a pixel is a Poisson random variable, so its standard deviation grows like the square root of the signal: this is **shot noise**. The readout electronics add signal-independent **read noise**. Raising the ISO setting amplifies the signal after it is collected; in a dark scene at high ISO few photons are collected, and both noise sources are amplified together with the signal. The camera then demosaics the Bayer mosaic, applies a color matrix, a tone curve (gamma), its own noise reduction and JPEG compression, and every step changes the noise: it becomes spatially correlated, colored, and its strength depends on the brightness in a nonlinear way.

The problem studied here: how well do classical DSP denoisers (linear filters, adaptive Wiener filters, wavelet shrinkage, and nonlinear reference methods) remove this noise, and **why** does each one work or fail? The study has four parts: a noise model and analysis (Section 2), the methods (Section 3), a synthetic benchmark with ground truth (Section 4) and real high-ISO photographs (Section 5).

## 2. Noise model and noise analysis

**Models** (`src/denoise/noise.py`). (1) Additive white Gaussian noise (AWGN) with standard deviation σ on the 0..1 scale. (2) The Poisson-Gaussian sensor model in the linear domain, $y = a\,P + n$ with $P \sim \mathrm{Poisson}(x/a)$, $n \sim N(0, b)$, so

$$\mathrm{E}[y] = x, \qquad \mathrm{Var}[y] = a\,x + b,$$

where $a$ grows with the gain (ISO) and $b$ collects read noise. The presets ISO800 to ISO12800 scale $a$ with the gain and $b$ with its square; they are illustrative, not calibrated to a camera. (3) Chroma noise: independent noise in Cb/Cr with a larger σ than in Y. (4) A **simulated camera pipeline** with ground truth: sRGB → linear → inverse color matrix → RGGB mosaic → Poisson-Gaussian noise → bilinear demosaicing → color matrix → sRGB gamma → JPEG (quality 90, 4:4:4). It is synthetic and is always labeled so.

**Real photographs.** 100 crops (512×512) of the PolyU Real-World Noisy Images dataset [13]: in-camera JPEGs from five cameras (Canon 5D Mark II, 80D, 600D, Nikon D800, Sony A7 II) at ISO 800-12800. Each comes with a "mean" image, the average of many shots of the same static scene, which serves as a pseudo ground truth. The files are downloaded by `experiments/download_real_photos.py` and are not part of the repository.

**Spectrum.** Figure 1 shows the 2D power spectrum of the noise (noisy − clean, luma) and Figure 2 its radial profile. AWGN and Poisson-Gaussian noise are white: the spectrum is flat, the spectral flatness (geometric/arithmetic mean of the PSD) is 0.938 and 0.936 (the ceiling for 8 averaged periodograms), and the lag-1 correlation is −0.002 and 0.000. Camera noise is not white. Demosaicing interpolates noise from neighboring pixels, a low-pass operation: the simulated pipeline has flatness 0.654 (0.765 after JPEG) and lag-1 correlation 0.382 (0.307). The **real photos are even further from white**: flatness 0.440, lag-1 correlation 0.566, and the noise power falls by about two orders of magnitude from low to high frequencies (`results/noise_spectrum_stats.csv`). Real high-ISO noise is "blotchy", which matters for every method below.

![Figure 1](figures/noise_spectrum_2d.png)
*Figure 1. Top: 64×64 crops of the noise residual (±3σ). Bottom: 2D power spectrum normalized by its mean (dB), averaged over 256×256 tiles; axes in cycles/pixel.*

![Figure 2](figures/noise_spectrum_radial.png)
*Figure 2. Radial profile of the luma noise PSD divided by its mean. White noise is the flat dashed line. Real photos: 100 PolyU images (noisy − reference), 400 tiles.*

**Noise vs brightness.** For synthetic Poisson-Gaussian noise, fitting $a\,I + b$ to the variance of `noisy − clean` binned by the clean intensity recovers $a$ within 0.6 % and $b$ within 14 % (`results/nlf_fit.csv`; Figure 3, left). After sRGB gamma encoding (Figure 3, middle) the relation reverses: the variance peaks in the shadows and falls towards the highlights, because the slope of the gamma curve is large near black. A no-reference estimate from flat patches (Immerkær high-pass, the 30 % flattest 16×16 tiles per brightness bin, chi-square correction) gives $a$ within 12 % on kodim02-04 but fails on the strongly textured kodim01 ($a$ +91 %, negative $b$): texture is mistaken for noise. In the **real in-camera JPEGs** (Figure 4) the variance peaks in the mid-tones (reference luma about 0.3-0.55) and falls in both shadows and highlights; it grows with ISO. The tone curve and the camera's own noise reduction have reshaped the noise level function, so the physical $a\,I + b$ law does not hold any more in the JPEG domain.

![Figure 3](figures/noise_vs_brightness.png)
*Figure 3. Left: synthetic Poisson-Gaussian noise in the linear domain with the fitted line $a\,I+b$. Middle: the same noise after sRGB encoding. Right: single-image estimate from flat patches (ISO3200) vs the true line.*

![Figure 4](figures/real_noise_vs_brightness.png)
*Figure 4. Real photos: variance of (noisy − reference) luma vs reference luma, grouped by ISO (number of images in the legend).*

**Luma vs chroma** (`results/luma_chroma_sigma.csv`, Figure 5). AWGN added per RGB channel gives about equal σ in Y, Cb and Cr (chroma/luma ratio 0.96). In the simulated pipeline the color matrix, whose negative off-diagonal terms amplify and mix channel noise, raises the ratio to about 1.5 at all ISO settings: this is the colored "confetti" of an unprocessed high-ISO image. In the real JPEGs the ratio is **0.43** (σ_Y = 0.0138, σ_Cb = 0.0062, σ_Cr = 0.0056): the cameras have already removed most of the chroma noise.

![Figure 5](figures/luma_chroma_sigma.png)
*Figure 5. Noise standard deviation in Y, Cb and Cr for each noise source (true residual std; real photos: noisy − reference).*

**Estimating σ from one image.** The robust estimator $\hat\sigma = \mathrm{median}(|HH_1|)/0.6745$ uses the finest diagonal wavelet subband, where a natural image has few large coefficients [1]. On AWGN its mean error on the Kodak validation crops is 6 % or less for σ ≥ 0.08 (at most 12 % on a single image), but it overestimates small noise because texture leaks into $HH_1$: +37 % on average at σ = 0.02 (range +13 % to +67 %), +11 % at σ = 0.05 (Figure 6). The opposite happens for correlated noise: the finest subband contains only the high-frequency part of the noise, so the estimate is too low. On the simulated pipeline it returns 0.37-0.65 of the true σ, while a second estimator implemented for this project (residual std after a plane fit in the 20 % flattest 16×16 patches, which sees all frequencies except the lowest) returns 0.87-1.18 (`results/pipeline_estimators.csv`). On the **real photos both fail** (Figure 7): the median ratio estimate/true is 0.17 (MAD) and 0.52 (flat patches) in Y, and 0.03-0.05 in Cb/Cr, because in-camera noise reduction has smoothed exactly the flat regions both estimators rely on, and part of (noisy − reference) is JPEG error near edges rather than noise.

![Figure 6](figures/mad_check.png)
*Figure 6. MAD estimate vs true σ (AWGN) on the 8 validation images; gray band ±10 %.*

![Figure 7](figures/real_noise_estimators.png)
*Figure 7. Real photos: no-reference σ estimates vs the true σ (std of noisy − reference).*

## 3. Methods

All methods have the interface `denoise(img, **params) -> img` and work on 0..1 float images; color images are processed per RGB channel or in YCbCr (Section 3.6).

### 3.1 Gaussian filter \* (`spatial.py`)

Kernel $g[k] = e^{-k^2/2s^2}/\sum_j e^{-j^2/2s^2}$, $|k| \le \lceil 3s \rceil$; the 2D kernel is separable, $G = g\,g^T$. Implemented three ways with symmetric boundary extension: direct 2D convolution ($O(k^2)$ per pixel), two 1D convolutions ($O(k)$), and the convolution theorem $x * h = \mathrm{IDFT}(\mathrm{DFT}(x)\,\mathrm{DFT}(h))$ with zero padding to the full linear-convolution size ($O(\log N)$, independent of $k$). The three agree to about $10^{-15}$ (test tolerance $10^{-10}$). On a 512×512 image (Figure 8) direct 2D grows from 3.6 ms ($k = 5$) to 133 ms ($k = 31$), separable from 1.5 ms to 27 ms ($k = 103$), and FFT stays at 3.0-6.1 ms; FFT is faster than separable from $k \approx 11$-13 (`results/conv_runtime.csv`). The Gaussian is a fixed low-pass filter with frequency response $\approx e^{-2\pi^2 s^2 f^2}$: it attenuates noise and edges at the same frequencies equally.

![Figure 8](figures/conv_runtime.png)
*Figure 8. Left: runtime vs kernel side (log scale). Right: maximum difference between the implementations.*

### 3.2 Wiener filters \* (`wiener.py`)

For $y = x + n$ the linear minimum-MSE estimator is the Wiener filter. **(a) Local adaptive** (Lee [4]): in a window, local mean $\mu$ and variance $v$ (box filter), and

$$\hat{x} = \mu + \frac{\max(0,\, v - \sigma_n^2)}{v}\,(y - \mu).$$

In flat regions $v \approx \sigma_n^2$, the gain is about 0 and the output is the local mean; at edges $v \gg \sigma_n^2$ and the pixel is kept. **(b) Frequency domain**: $H(f) = P_s(f)/(P_s(f) + P_n(f))$ with $P_n = M\sigma^2$ for white noise and $P_s$ estimated by spectral subtraction, $P_s = \max(0, \mathrm{smooth}(|Y|^2) - P_n)$; the image is mirrored to 2H×2W to avoid the artificial edges of the periodic DFT. An "oracle" variant uses the true $|X|^2$.

### 3.3 Wavelet thresholding \* (`wavelet_thresh.py`)

An orthonormal DWT keeps white noise white with the same σ in every subband, while a natural image is sparse. PyWavelets provides only `wavedec2`/`waverec2` (periodization mode); thresholds and shrinkage are implemented: hard $c\,\mathbb{1}\{|c|>t\}$ and soft $\mathrm{sign}(c)\max(|c|-t,0)$; **VisuShrink** $t = \sigma\sqrt{2\ln N}$ [1]; **BayesShrink** $t = \sigma^2/\hat\sigma_x$ per subband with $\hat\sigma_x^2 = \max(\overline{c^2} - \sigma^2, 0)$ [2]. σ is the MAD estimate on $HH_1$. **Cycle spinning** [3] averages the result over the 4×4 circular shifts, which removes the shift-variance artifacts of the decimated DWT.

### 3.4 Reference methods

**Median** (`scipy.ndimage`): order statistic, robust to outliers, removes thin structures. **Bilateral** (own vectorized implementation [5]): weights $e^{-|p-q|^2/2\sigma_s^2}\,e^{-(y_p-y_q)^2/2\sigma_r^2}$; neighbors that differ by much more than $\sigma_r$ do not contribute, so edges are kept; $\sigma_r$ is set as a multiple of the estimated noise σ. **Non-local means** (`skimage.restoration`, [6]): each pixel becomes a weighted mean of pixels in a 13×13 search window whose 5×5 patches look similar, $w = \exp(-\max(d^2 - 2\sigma^2, 0)/h^2)$. Natural images repeat their structures, so many independent noisy samples of the same value are averaged without crossing edges.

### 3.5 Generalized Anscombe transform (`vst.py`)

For Poisson-Gaussian noise, $z = \frac{2}{a}\sqrt{a\,y + \frac{3}{8}a^2 + b}$ has approximately unit variance at every intensity [9], so a Gaussian denoiser with σ = 1 can be used and the result transformed back. The algebraic inverse is biased because $\mathrm{E}[f(y)] \ne f(\mathrm{E}[y])$; the closed-form approximation of the exact unbiased inverse [8] is

$$I(D) = \tfrac14 D^2 + \tfrac14\sqrt{\tfrac32}\,D^{-1} - \tfrac{11}{8} D^{-2} + \tfrac58\sqrt{\tfrac32}\,D^{-3} - \tfrac18 - \tfrac{b}{a^2}, \qquad \hat x = a\max(I(D), 0),$$

with $\hat x = 0$ for $D \le 2\sqrt{3/8}$ (the value at $x = 0$; below it the $D^{-2}$, $D^{-3}$ terms explode, which a first version of the code did). A Monte Carlo test verifies the unbiasedness at 1-50 photons, and Figure 16 shows the stabilization: $\mathrm{Var}[f(y)] \approx 1$ except at a few photons, where it rises to about 1.1-1.2.

### 3.6 Color, parameters and blind operation

**YCbCr mode**: Y, Cb and Cr (BT.601 full range) are denoised separately, each with its own estimated σ; for Cb/Cr the σ is multiplied by a chroma factor $k$ (more aggressive chroma filtering), chosen on the validation set. **Tuning** (experiment 03): a grid per method (Gaussian kernel σ, Wiener window, PSD smoothing, wavelet × levels × rule × mode, median size, bilateral $\sigma_s$ and $\sigma_r/\sigma$, NLM $h/\sigma$; 123 parameter sets) on the validation set kodim01-08, 6 noise levels; the best mean PSNR is kept per noise level. All results in Sections 4-5 are on the **test set** kodim09-24 (256×256 central crops) or on real photos, and every method is **blind**: σ is estimated from the noisy image and the tuned parameters are looked up with that estimate.

## 4. Synthetic experiments

**Tuning** (`results/tuning_grid.csv`, Figures 9-10). The optimal Gaussian kernel grows from 0.35 px (σ = 0.02) to 1.5 px (σ = 0.2), the local Wiener window from 3 to 9, the bilateral $\sigma_r$ from 1.5σ to 4σ, the median from 3 to 7. NLM prefers $h = 0.6\sigma$ (0.4σ at σ = 0.02, compensating for the overestimated σ there). For wavelets one configuration wins at every level: **sym8, 4 levels, BayesShrink, soft**. db4 is within 0.1 dB of sym8, Haar 0.34-0.50 dB worse; one level is clearly too few (−4.5 dB at σ = 0.2), and beyond 3-4 levels nothing changes. Soft thresholding beats hard by 0.9-2.0 dB for BayesShrink; VisuShrink is 1.5-2.3 dB worse than BayesShrink for σ ≥ 0.08 and even worse than the noisy input at σ = 0.02 (31.31 dB with hard and 29.95 dB with soft thresholding vs 33.98 dB), because its universal threshold of about 4.7σ also kills and shrinks the image detail.

![Figure 9](figures/wavelet_comparison.png)
*Figure 9. Left: validation PSNR vs number of levels for three wavelets (BayesShrink, soft). Right: threshold rule and shrinkage, best wavelet and level per point.*

![Figure 10](figures/tuning_optimal_params.png)
*Figure 10. Optimal parameter vs noise level (validation set, AWGN).*

**Benchmark** (AWGN per RGB channel, 16 test images; Table 1, Figure 11, `results/benchmark_awgn_table.csv`).

*Table 1. PSNR (dB) / SSIM, mean ± standard deviation over the 16 test images.*

| Method | σ = 0.02 | σ = 0.05 | σ = 0.08 | σ = 0.12 | σ = 0.20 |
|---|---|---|---|---|---|
| Noisy input | 33.98 / 0.870 | 26.03 / 0.588 | 21.94 / 0.414 | 18.42 / 0.282 | 13.98 / 0.156 |
| Gaussian \* | 34.25 ± 0.95 / 0.880 | 28.81 ± 1.11 / 0.716 | 27.27 ± 1.53 / 0.689 | 25.61 ± 1.70 / 0.620 | 23.89 ± 1.81 / 0.547 |
| Median | 29.21 ± 3.39 / 0.826 | 27.67 ± 2.48 / 0.727 | 25.99 ± 1.77 / 0.615 | 24.22 ± 2.30 / 0.543 | 22.76 ± 2.06 / 0.469 |
| Wiener local \* | 36.10 ± 1.81 / 0.926 | 30.59 ± 1.62 / 0.822 | 28.00 ± 1.56 / 0.730 | 25.94 ± 1.67 / 0.653 | 23.71 ± 1.74 / 0.543 |
| Wiener frequency \* | 35.15 ± 1.53 / 0.918 | 30.11 ± 1.70 / 0.806 | 27.94 ± 1.82 / 0.728 | 26.30 ± 1.87 / 0.658 | 24.48 ± 1.87 / 0.573 |
| Bilateral | 36.09 ± 1.76 / 0.928 | 30.89 ± 1.56 / 0.825 | 28.12 ± 1.30 / 0.714 | 26.22 ± 1.59 / 0.642 | 24.09 ± 1.76 / 0.555 |
| Wavelet BayesShrink \* | 35.53 ± 1.49 / 0.922 | 30.08 ± 1.58 / 0.801 | 27.68 ± 1.73 / 0.722 | 25.86 ± 1.87 / 0.653 | 23.97 ± 1.91 / 0.577 |
| Wavelet + cycle spinning \* | 36.18 ± 1.46 / 0.931 | 30.84 ± 1.64 / 0.828 | 28.42 ± 1.76 / 0.759 | 26.53 ± 1.88 / 0.694 | 24.52 ± 1.90 / **0.616** |
| NLM | **36.21** ± 2.25 / 0.928 | **31.52** ± 2.20 / **0.845** | **29.25** ± 2.12 / **0.779** | **27.36** ± 2.02 / **0.704** | **24.93** ± 1.82 / 0.578 |

NLM has the best PSNR at every noise level. A paired Wilcoxon signed-rank test against the runner-up (`results/benchmark_significance.csv`) shows that the difference is significant for σ ≥ 0.05 (p ≤ 0.0063; NLM better on 14-16 of 16 images, by 0.41-0.83 dB) but not at σ = 0.02 (+0.03 dB, p = 0.74). The best from-scratch method is wavelet thresholding with cycle spinning, which adds 0.6-0.8 dB to plain BayesShrink at about 13× its runtime and has the best SSIM at σ = 0.2. The median is the worst method at low noise: at σ = 0.02 it removes more image than noise (29.21 vs 33.98 dB). At σ ≥ 0.12 the global frequency-domain Wiener filter beats the local one.

![Figure 11](figures/benchmark_psnr_ssim.png)
*Figure 11. PSNR and SSIM vs σ (mean and 95 % confidence interval over 16 test images) and PSNR gain over the noisy input.*

**Method noise** (Figure 12). The residual `noisy − denoised` of a perfect denoiser is white noise. Its correlation with the clean image's detail (luma minus its Gaussian blur) measures how much structure a method removes (`results/benchmark_awgn_summary.csv`, σ = 0.08): NLM 0.33, local Wiener 0.39, bilateral 0.46, wavelet 0.46, wavelet + cycle spinning 0.48, median 0.51, frequency Wiener 0.52, Gaussian 0.57. The Gaussian residual shows all edges of the image: a non-adaptive low-pass filter cannot separate an edge from noise at the same frequency. NLM's residual is closest to noise.

![Figure 12](figures/method_noise.png)
*Figure 12. Method noise on kodim21, σ = 0.08 (luma, ±3σ); r = correlation with the image detail.*

**Global vs local Wiener** (Figure 13, kodim19, σ = 0.08). The estimated global gain $H(f)$ is a cross-shaped low-pass: it keeps the frequencies along the horizontal and vertical axes, where the image's straight edges concentrate their energy, and suppresses everything else equally in the whole image. With the estimated PSD it reaches 27.53 dB, with the true PSD (oracle) 28.91 dB: even a perfect PSD estimate cannot exceed what a single linear, shift-invariant filter can do. The local filter (26.26 dB on this image) smooths flat areas more (its gain map is near 0 there) but loses in fine texture (fence, grass), where the local variance of texture and noise are similar; the error-difference map shows both effects. Averaged over the test set the two are equal at σ = 0.08.

![Figure 13](figures/wiener_weakness.png)
*Figure 13. Top: noisy image and the three Wiener results. Bottom: estimated global gain H(f), local gain map, profile across an edge, and smoothed error difference (red: global filter worse).*

**Color** (simulated camera pipeline, `results/benchmark_color.csv`, Figures 14-15). Filtering per RGB channel gains only 0.4-1.6 dB here, because the MAD σ is only 0.37-0.65 of the true σ of this correlated noise (Section 2) and the filters are tuned for white noise. The YCbCr mode is better for every method at ISO12800 (+1.3 to +2.6 dB, e.g. NLM 21.70 vs 19.34 dB, wavelet 22.04 vs 19.45 dB). At ISO3200 it is better for local Wiener, bilateral and NLM (+0.9 to +1.5 dB, $k = 2$) but slightly worse on average for Gaussian ($k = 8$) and wavelet ($k = 4$), with a large spread (std 2.3-2.5 dB): colorful, detailed images such as kodim11 and kodim13 lose up to 4 dB because strong chroma smoothing removes real color detail. A single chroma factor does not fit all noise levels.

![Figure 14](figures/benchmark_color.png)
*Figure 14. Simulated camera pipeline: RGB per channel vs YCbCr (mean, 95 % CI over 16 test images).*

![Figure 15](figures/color_crops.png)
*Figure 15. kodim23, simulated ISO12800: per-channel RGB filtering leaves the color blotches; YCbCr removes most of them.*

**Variance stabilization** (experiment 05, `results/anscombe_summary.csv`, Figures 16-17). On Poisson-Gaussian noise in the linear domain, Anscombe → filter → unbiased inverse beats filtering directly with one global σ for local Wiener, wavelet, bilateral and NLM in all four conditions; for NLM the gain is +0.79, +1.31 and +1.85 dB at ISO800, 3200 and 12800 and +0.87 dB in the dark condition (exposure ×0.2 at ISO12800). It does not help the Gaussian filter (−0.83 dB at ISO12800), which has no σ to adapt. The unbiased inverse is never worse than the algebraic one; the difference is negligible at ISO800 and 0.6-0.9 dB in the dark condition, where the algebraic inverse is biased by up to −28 % at less than one photon (Figure 16, right). With $(a, b)$ estimated blindly from flat patches the result is close to the known-parameter case at ISO3200-12800 but worse at ISO800, where texture inflates the estimate of $a$ (median +41 %, up to 15× on single images). Measured **after sRGB encoding**, the gain shrinks or reverses: NLM +1.68 dB at ISO800 but −1.05 dB in the dark condition. The linear-domain MSE that the Wiener-type filters minimize is not the error a viewer sees, since gamma magnifies errors in the shadows.

![Figure 16](figures/anscombe_stabilization.png)
*Figure 16. Left: noise variance before (normalized) and after the GAT vs intensity. Right: bias of the algebraic and the closed-form unbiased inverse applied to an ideal denoiser output E[f(y)] (Monte Carlo).*

![Figure 17](figures/anscombe_gain.png)
*Figure 17. PSNR gain of GAT + unbiased inverse over direct filtering, linear domain (left) and after sRGB encoding (right).*

## 5. Real photographs

The 100 PolyU crops are evaluated against their pseudo ground truth (`results/real_summary.csv`, Figure 18). The noisy inputs already score 35.97 ± 2.14 dB (SSIM 0.913): in-camera JPEG noise at these ISO settings is mild (true σ_Y 0.0066-0.0227). Each method is run with four sources of σ. With the **blind MAD estimate** (RGB or YCbCr) all methods are nearly inactive: the gain is at most 0.15 dB, because the estimator reports 17 % of the true σ_Y and the parameters looked up for that σ hardly filter at all. With the **flat-patch estimate** the gains are 0.47-0.74 dB (SSIM up to 0.941). With the **true σ** (oracle, the upper bound of better noise estimation) NLM gains **1.77 ± 0.18 dB** (SSIM 0.963), local Wiener 1.16, frequency Wiener 1.10, bilateral 0.87, wavelet 0.80 dB; every σ-based variant improves at least 99 of the 100 images (Wilcoxon p < 10⁻⁴). The median gains 0.78 dB in every variant (it needs no σ) and improves 87-88 images. The Gaussian gains 0.15 dB in every variant: all σ values are closest to the smallest tuned noise level (0.02), so it always uses the 0.35 px kernel.

![Figure 18](figures/real_benchmark.png)
*Figure 18. Real photos: mean PSNR and SSIM gain over the noisy input for each method and σ source (95 % CI; 100 images).*

Figure 19 shows the noisiest image (Nikon D800, ISO 6400, true σ_Y = 0.0219). With the blind MAD σ, NLM returns the input almost unchanged (32.35 vs 32.33 dB); with the true σ it smooths the wall and the leaves without visible loss of edges (33.01 dB, SSIM 0.923 → 0.953). Figure 20 explains the limited gains: the power spectrum of the method noise lies far below that of the true noise at low frequencies. The filters remove mid and high frequencies, but most of the real noise power is below about 0.1 cycles/pixel, where it is indistinguishable from image content for local filters with small windows.

![Figure 19](figures/real_crops_NikonD800_10_100_6400_planandsofa_2.png)
*Figure 19. Real photo, central 400×400 crop and 4× zoom (yellow box); PSNR/SSIM vs the reference.*

![Figure 20](figures/real_residual_spectrum.png)
*Figure 20. Radial PSD of the method noise (noisy − denoised) vs the true noise (noisy − reference), 30 real images.*

Runtime per megapixel (single process, `results/runtime.csv` on 256×256 and `results/real_runtime.csv` on 512×512): Gaussian 0.05-0.08 s, local Wiener 0.11-0.13 s, wavelet 0.17-0.19 s, median 0.19-0.32 s, bilateral 0.27-0.48 s, NLM 1.9-2.6 s, wavelet + cycle spinning 2.2 s. The frequency-domain Wiener costs 0.67 s/MP with the parameters for mid noise and 2.2 s/MP for real photos, where the tuned PSD smoothing at low σ is 32 frequency bins.

## 6. Conclusions

1. **Best method.** Non-local means is the best method in this study on synthetic white noise (significant for σ ≥ 0.05) and on real photos with a correct σ (+1.77 dB). It exploits self-similarity instead of only local smoothness, and its method noise contains the least image structure. Among the from-scratch methods, wavelet BayesShrink with cycle spinning is best on white noise, and the local adaptive Wiener filter is best on real photos and fastest after the Gaussian (0.11 s/MP).
2. **When the simple methods work.** The Gaussian filter and the global Wiener filter are linear and shift-invariant: they remove noise and edges at the same frequencies (Figures 12, 13). They are only competitive at high σ, where everything is blurred anyway. The median destroys detail at low noise. VisuShrink is too conservative for images; BayesShrink adapts the threshold per subband and is 1.5-2.3 dB better.
3. **Noise vs sharpness.** Every parameter trades residual noise against lost detail: the optimal Gaussian kernel, Wiener window and bilateral range all grow with σ (Figure 10), and the chroma factor that removes color blotches also removes real color detail on colorful images.
4. **Real noise is the hard part.** Real high-ISO JPEG noise is correlated (spectral flatness 0.44), its level depends on brightness in a non-physical way after the tone curve, and the cameras have already removed most chroma noise. The decisive problem in practice is **estimating σ**: the classical MAD estimator reports 17 % of the true luma σ, so every blind method is almost inactive. A flat-patch estimator recovers part of the gain; with the true σ the same filters gain 0.8-1.8 dB. Low-frequency noise remains (Figure 20).
5. **Variance stabilization** helps adaptive filters on signal-dependent raw noise (up to +1.85 dB in the linear domain) and needs the unbiased inverse at low counts, but the improvement measured in linear light does not carry over to the gamma-encoded image in dark scenes.

**Limitations.**

- **JPEG compression and in-camera processing.** The real photos are in-camera JPEGs: demosaicing, noise reduction, sharpening, tone curve and compression have already changed the noise, and (noisy − reference) contains compression differences as well as noise. The Poisson-Gaussian model and the Anscombe transform apply to raw data; no RAW files were available, so experiment 05 is synthetic.
- **Pseudo ground truth.** The PolyU references are averages of many JPEG shots: they still contain residual noise and averaging effects, and a method can be penalized for differing from them. The noisy JPEGs are also strongly compressed (small files), and only 4 of the 100 images are ISO12800.
- **Nonlinear gamma.** Methods were tuned on AWGN in the gamma-encoded domain and applied to the real (gamma-encoded) photos, where noise depends on brightness. Linear-domain and sRGB-domain PSNR rank the Anscombe variants differently (Section 4).
- **Small images and one parameter set per noise level.** The synthetic benchmark uses 256×256 central crops of 16 test images (8 for tuning) for runtime reasons; parameters were tuned on synthetic AWGN only and were not re-tuned for real noise. The chroma factor was chosen on simulated pipeline noise.
- **Metrics.** PSNR and SSIM do not capture all visual effects (e.g. blotchy low-frequency residuals, color shifts).
- **Simulated camera pipeline.** Its color matrix and ISO presets are illustrative, not calibrated to a real camera. Runtimes come from one laptop.

## 7. References

1. D. L. Donoho, I. M. Johnstone. Ideal spatial adaptation by wavelet shrinkage. *Biometrika* 81(3), 1994.
2. S. G. Chang, B. Yu, M. Vetterli. Adaptive wavelet thresholding for image denoising and compression. *IEEE Trans. Image Processing* 9(9), 2000.
3. R. R. Coifman, D. L. Donoho. Translation-invariant de-noising. In *Wavelets and Statistics*, Springer, 1995.
4. J.-S. Lee. Digital image enhancement and noise filtering by use of local statistics. *IEEE Trans. PAMI* 2(2), 1980.
5. C. Tomasi, R. Manduchi. Bilateral filtering for gray and color images. *ICCV*, 1998.
6. A. Buades, B. Coll, J.-M. Morel. A non-local algorithm for image denoising. *CVPR*, 2005 (method noise: A review of image denoising algorithms, with a new one, *Multiscale Modeling & Simulation* 4(2), 2005).
7. A. Foi, M. Trimeche, V. Katkovnik, K. Egiazarian. Practical Poissonian-Gaussian noise modeling and fitting for single-image raw-data. *IEEE Trans. Image Processing* 17(10), 2008.
8. M. Mäkitalo, A. Foi. Optimal inversion of the generalized Anscombe transformation for Poisson-Gaussian noise. *IEEE Trans. Image Processing* 22(1), 2013.
9. F. Murtagh, J.-L. Starck, A. Bijaoui. Image restoration with noise suppression using a multiresolution support. *Astronomy and Astrophysics Supplement Series* 112, 1995.
10. Z. Wang, A. C. Bovik, H. R. Sheikh, E. P. Simoncelli. Image quality assessment: from error visibility to structural similarity. *IEEE Trans. Image Processing* 13(4), 2004.
11. J. Immerkær. Fast noise variance estimation. *Computer Vision and Image Understanding* 64(2), 1996.
12. Kodak Lossless True Color Image Suite, https://r0k.us/graphics/kodak/.
13. J. Xu, H. Li, Z. Liang, D. Zhang, L. Zhang. Real-world noisy image denoising: a new benchmark. arXiv:1804.02603, 2018. Dataset: https://github.com/csjunxu/PolyU-Real-World-Noisy-Images-Dataset.
14. R. C. Gonzalez, R. E. Woods. *Digital Image Processing*, 4th ed., Pearson, 2018 (Wiener filtering, convolution theorem).
