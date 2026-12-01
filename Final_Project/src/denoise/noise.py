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
