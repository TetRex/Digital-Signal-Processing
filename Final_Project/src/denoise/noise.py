"""Noise models and noise parameter estimation.

Models
------
* Additive white Gaussian noise (AWGN): ``y = x + n``, ``n ~ N(0, sigma^2)``,
  independent from pixel to pixel, so its power spectrum is flat ("white").
* Poisson-Gaussian sensor model (Foi et al., 2008): in the linear (raw)
  domain the photon count is Poisson distributed and the readout adds
  Gaussian noise, which gives a signal-dependent variance

      Var[y | x] = a * x + b,

  where ``a`` grows with the analog gain (ISO) and ``b`` collects read and
  quantization noise. Implemented as ``y = a * Poisson(x / a) + N(0, b)``.
* Chroma noise: independent Gaussian noise added in YCbCr, with a larger
  standard deviation in Cb/Cr than in Y. This mimics the colored blotches of
  high-ISO camera JPEGs, where demosaicing and color matrices amplify noise in
  the color-difference channels.

Estimation
----------
* :func:`estimate_sigma_mad` -- robust single-image estimate of white-noise
  sigma from the finest diagonal (HH) wavelet subband (Donoho & Johnstone,
  1994): most HH coefficients of a natural image are pure noise, and the
  median absolute value of N(0, sigma^2) is 0.6745 sigma.
* :func:`noise_level_curve` / :func:`fit_noise_level_function` -- noise
  variance as a function of brightness and its ``a * I + b`` fit.
"""

from __future__ import annotations

import numpy as np
import pywt

from .colorspace import rgb_to_ycbcr, ycbcr_to_rgb

# Illustrative Poisson-Gaussian parameters (0..1 linear scale). The signal-
# dependent part ``a`` scales with the gain g and the signal-independent part
# ``b`` with g^2 (read noise referred to the output). These are not calibrated
# to a particular camera.
ISO_PRESETS: dict[str, tuple[float, float]] = {
    "ISO800": (0.001, 4e-6),
    "ISO1600": (0.002, 1.6e-5),
    "ISO3200": (0.004, 6.4e-5),
    "ISO6400": (0.008, 2.56e-4),
    "ISO12800": (0.016, 1.024e-3),
}

MAD_TO_SIGMA = 0.6745  # median(|N(0, 1)|)


def make_rng(seed: int | np.random.Generator | None) -> np.random.Generator:
    """Return a NumPy generator; an existing generator is passed through."""
    if isinstance(seed, np.random.Generator):
        return seed
    return np.random.default_rng(seed)


def add_awgn(
    img: np.ndarray,
    sigma: float,
    seed: int | np.random.Generator | None = 0,
    clip: bool = False,
) -> np.ndarray:
    """Add white Gaussian noise of standard deviation ``sigma`` (0..1 scale).

    ``clip=False`` (default) keeps the noise exactly Gaussian, which is the
    usual convention for denoising benchmarks. ``clip=True`` mimics a real
    sensor/JPEG pipeline that saturates at 0 and 1.
    """
    rng = make_rng(seed)
    noisy = img + rng.normal(0.0, sigma, size=img.shape)
    return np.clip(noisy, 0.0, 1.0) if clip else noisy


def add_poisson_gaussian(
    img: np.ndarray,
    a: float,
    b: float,
    seed: int | np.random.Generator | None = 0,
    clip: bool = False,
) -> np.ndarray:
    """Poisson-Gaussian noise with ``E[y] = x`` and ``Var[y] = a * x + b``.

    ``img`` must be in the linear domain (no gamma), values in 0..1.
    """
    if a <= 0:
        raise ValueError("a must be positive")
    rng = make_rng(seed)
    x = np.clip(img, 0.0, None)
    photons = rng.poisson(x / a)
    noisy = a * photons + rng.normal(0.0, np.sqrt(b), size=img.shape)
    return np.clip(noisy, 0.0, 1.0) if clip else noisy


def add_chroma_noise(
    img: np.ndarray,
    sigma_luma: float,
    sigma_chroma: float,
    seed: int | np.random.Generator | None = 0,
    clip: bool = False,
) -> np.ndarray:
    """Add independent Gaussian noise in YCbCr: ``sigma_luma`` in Y, ``sigma_chroma`` in Cb and Cr."""
    rng = make_rng(seed)
    ycc = rgb_to_ycbcr(img)
    sigmas = np.array([sigma_luma, sigma_chroma, sigma_chroma])
    ycc = ycc + rng.normal(0.0, 1.0, size=ycc.shape) * sigmas
    noisy = ycbcr_to_rgb(ycc)
    return np.clip(noisy, 0.0, 1.0) if clip else noisy


def estimate_sigma_mad(img: np.ndarray, wavelet: str = "db2") -> float | np.ndarray:
    """Robust white-noise sigma estimate: ``sigma = median(|HH_1|) / 0.6745``.

    ``HH_1`` is the diagonal detail subband of a one-level orthonormal 2D DWT.
    For an RGB image the estimate is returned per channel (array of 3).
    The estimate is biased upwards on strongly textured images and on noise
    that is not white (e.g. after JPEG compression or demosaicing).
    """
    if img.ndim == 3:
        return np.array([estimate_sigma_mad(img[..., c], wavelet) for c in range(img.shape[2])])
    _, (_, _, hh) = pywt.dwt2(img, wavelet, mode="periodization")
    return float(np.median(np.abs(hh)) / MAD_TO_SIGMA)


def noise_level_curve(
    clean: np.ndarray,
    noisy: np.ndarray,
    n_bins: int = 16,
    min_count: int = 500,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Noise variance as a function of clean intensity.

    Pixels are binned by their clean value; for each bin with at least
    ``min_count`` pixels the variance of ``noisy - clean`` is computed.
    Returns ``(bin_centers, variances, counts)`` for the populated bins.
    """
    if clean.shape != noisy.shape:
        raise ValueError("clean and noisy must have the same shape")
    resid = (noisy - clean).ravel()
    clean = clean.ravel()
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(clean, edges) - 1, 0, n_bins - 1)
    centers, variances, counts = [], [], []
    for k in range(n_bins):
        sel = idx == k
        n = int(sel.sum())
        if n >= min_count:
            centers.append(float(clean[sel].mean()))
            variances.append(float(resid[sel].var()))
            counts.append(n)
    return np.array(centers), np.array(variances), np.array(counts)


def fit_noise_level_function(
    intensity: np.ndarray,
    variance: np.ndarray,
    weights: np.ndarray | None = None,
) -> tuple[float, float]:
    """Weighted least-squares fit of ``variance = a * intensity + b``; returns ``(a, b)``."""
    intensity = np.asarray(intensity, dtype=float)
    variance = np.asarray(variance, dtype=float)
    w = np.ones_like(intensity) if weights is None else np.sqrt(np.asarray(weights, dtype=float))
    design = np.stack([intensity, np.ones_like(intensity)], axis=1) * w[:, None]
    (a, b), *_ = np.linalg.lstsq(design, variance * w, rcond=None)
    return float(a), float(b)


# ---------------------------------------------------------------------------
# Single-image noise level function (no clean reference needed)
# ---------------------------------------------------------------------------

# Immerkaer (1996) operator: second differences cancel locally linear image
# structure; for white noise of std sigma the output has std 6 sigma.
_IMMERKAER = np.array([[1.0, -2.0, 1.0], [-2.0, 4.0, -2.0], [1.0, -2.0, 1.0]])


def estimate_nlf_patches(
    img: np.ndarray,
    patch: int = 16,
    n_bins: int = 10,
    select_fraction: float = 0.3,
    min_patches: int = 8,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Noise variance vs brightness from a single noisy (grayscale) image, using flat patches.

    1. High-pass the image with the Immerkaer operator (divided by 6), which
       removes smooth image structure and keeps noise with unit gain.
    2. Split into non-overlapping ``patch x patch`` tiles; per tile take the
       mean intensity and the variance of the high-pass residual.
    3. Bin tiles by mean intensity. Textured tiles have a larger residual
       variance, so in each bin only the ``select_fraction`` tiles with the
       lowest variance are kept ("flat patches") and their median is used.
    4. Selecting the lowest variances biases the estimate downwards even for
       pure noise; this is corrected with the chi-square quantile for
       ``patch^2`` degrees of freedom (approximate: neighboring residuals are
       correlated).

    Returns ``(bin_means, variances, n_tiles_used)``. The estimate is biased
    upwards when a bin contains no truly flat patches.
    """
    from scipy import ndimage, stats

    if img.ndim != 2:
        raise ValueError("expects a single-channel image")
    resid = ndimage.convolve(img, _IMMERKAER, mode="mirror") / 6.0
    h, w = (img.shape[0] // patch) * patch, (img.shape[1] // patch) * patch

    def tiles(a: np.ndarray) -> np.ndarray:
        return a[:h, :w].reshape(h // patch, patch, w // patch, patch).swapaxes(1, 2).reshape(-1, patch * patch)

    means = tiles(img).mean(axis=1)
    variances = tiles(resid).var(axis=1)
    dof = patch * patch
    correction = 1.0 / (stats.chi2.ppf(select_fraction / 2.0, dof) / dof)
    edges = np.linspace(means.min(), means.max(), n_bins + 1)
    idx = np.clip(np.digitize(means, edges) - 1, 0, n_bins - 1)
    out_mean, out_var, out_n = [], [], []
    for k in range(n_bins):
        sel = idx == k
        if sel.sum() < min_patches:
            continue
        v = variances[sel]
        keep = v <= np.quantile(v, select_fraction)
        out_mean.append(float(means[sel][keep].mean()))
        out_var.append(float(np.median(v[keep]) * correction))
        out_n.append(int(keep.sum()))
    return np.array(out_mean), np.array(out_var), np.array(out_n)


# ---------------------------------------------------------------------------
# Simulated camera pipeline (synthetic, with ground truth)
# ---------------------------------------------------------------------------

# Illustrative camera-to-sRGB color correction matrix (rows sum to 1). The
# negative off-diagonal terms are typical of real sensors; they amplify noise
# and mix it between channels, which produces chroma noise.
CAMERA_CCM = np.array(
    [
        [1.80, -0.65, -0.15],
        [-0.25, 1.55, -0.30],
        [0.05, -0.55, 1.50],
    ]
)


def _bayer_masks(shape: tuple[int, int]) -> np.ndarray:
    """RGGB Bayer masks, shape (H, W, 3)."""
    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
    r = (yy % 2 == 0) & (xx % 2 == 0)
    b = (yy % 2 == 1) & (xx % 2 == 1)
    g = ~(r | b)
    return np.stack([r, g, b], axis=-1).astype(float)


def demosaic_bilinear(mosaic: np.ndarray) -> np.ndarray:
    """Bilinear demosaicing of an RGGB mosaic (H, W) to RGB (H, W, 3)."""
    from scipy import ndimage

    masks = _bayer_masks(mosaic.shape)
    k_g = np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]]) / 4.0
    k_rb = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]]) / 4.0
    out = np.empty(mosaic.shape + (3,))
    for c, k in enumerate((k_rb, k_g, k_rb)):
        out[..., c] = ndimage.convolve(mosaic * masks[..., c], k, mode="mirror")
    return out


def jpeg_round_trip(img: np.ndarray, quality: int, subsampling: int = 0) -> np.ndarray:
    """Encode and decode an RGB 0..1 image as 8-bit JPEG in memory (Pillow).

    ``subsampling=0`` is 4:4:4 (no chroma subsampling). With 4:2:0 (``2``),
    the subsampling error of the image's own color detail would dominate the
    measured "chroma noise" (about 0.047 on kodim01), so 4:4:4 is the default.
    """
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(np.round(np.clip(img, 0, 1) * 255).astype(np.uint8)).save(
        buf, format="JPEG", quality=quality, subsampling=subsampling
    )
    buf.seek(0)
    return np.asarray(Image.open(buf), dtype=float) / 255.0


def simulate_camera_pipeline(
    img_srgb: np.ndarray,
    a: float,
    b: float,
    seed: int | np.random.Generator | None = 0,
    jpeg_quality: int | None = 90,
) -> tuple[np.ndarray, np.ndarray]:
    """Synthetic high-ISO camera image with a ground-truth reference.

    sRGB -> linear -> camera RGB (inverse CCM) -> RGGB mosaic ->
    Poisson-Gaussian noise -> bilinear demosaicing -> CCM -> sRGB gamma ->
    optional JPEG. The reference is the same pipeline without noise and
    without JPEG, so ``noisy - reference`` is the total pipeline noise.
    Returns ``(noisy, reference)``, both RGB on the 0..1 scale.
    """
    from .colorspace import linear_to_srgb, srgb_to_linear

    raw_rgb = np.clip(srgb_to_linear(img_srgb) @ np.linalg.inv(CAMERA_CCM).T, 0.0, 1.0)
    mosaic = (raw_rgb * _bayer_masks(raw_rgb.shape[:2])).sum(axis=-1)

    def develop(m: np.ndarray) -> np.ndarray:
        return linear_to_srgb(demosaic_bilinear(m) @ CAMERA_CCM.T)

    reference = develop(mosaic)
    noisy = develop(add_poisson_gaussian(mosaic, a, b, seed=seed))
    if jpeg_quality is not None:
        noisy = jpeg_round_trip(noisy, jpeg_quality)
    return noisy, reference


def estimate_sigma_flat(img: np.ndarray, patch: int = 16, fraction: float = 0.2) -> float | np.ndarray:
    """No-reference noise sigma from the flattest patches, robust to spatially correlated noise.

    Each non-overlapping ``patch x patch`` tile is fitted with a plane
    (least squares); the residual standard deviation (3 degrees of freedom
    removed) measures the noise in the tile at *all* spatial frequencies
    except the lowest. The estimate is the median over the ``fraction`` of
    tiles with the smallest residual (the flattest ones). Unlike the MAD of
    the finest HH subband, it does not assume white noise, so it is less
    biased on demosaiced / JPEG noise, whose power sits at low frequencies.
    It underestimates when the image has almost no flat area, and it cannot
    see noise that the camera has already removed from flat regions.
    For an RGB image the estimate is returned per channel.
    """
    if img.ndim == 3:
        return np.array([estimate_sigma_flat(img[..., c], patch, fraction) for c in range(img.shape[2])])
    h, w = (img.shape[0] // patch) * patch, (img.shape[1] // patch) * patch
    tiles = img[:h, :w].reshape(h // patch, patch, w // patch, patch).swapaxes(1, 2).reshape(-1, patch * patch)
    yy, xx = np.mgrid[0:patch, 0:patch]
    design = np.stack([np.ones(patch * patch), yy.ravel(), xx.ravel()], axis=1)
    coef, *_ = np.linalg.lstsq(design, tiles.T, rcond=None)
    resid_sd = (tiles - (design @ coef).T).std(axis=1, ddof=3)
    flat = resid_sd[resid_sd <= np.quantile(resid_sd, fraction)]
    return float(np.median(flat))
