"""Wiener filtering: local adaptive (spatial) and global (frequency domain).

Theory
------
For ``y = x + n`` with signal and noise uncorrelated, the linear estimator of
``x`` that minimizes the mean squared error is the Wiener filter.

(a) Local adaptive Wiener filter (Lee, 1980; MATLAB ``wiener2``). Inside a
    small window the signal is modeled as a constant mean ``mu`` plus a
    zero-mean part with variance ``s2 = max(0, v - sigma_n^2)``, where ``v``
    is the local variance of ``y``. The scalar Wiener estimate is

        x_hat = mu + g (y - mu),   g = max(0, v - sigma_n^2) / v.

    In flat regions ``v ~ sigma_n^2`` so ``g ~ 0`` (output = local mean, strong
    smoothing); at edges and texture ``v >> sigma_n^2`` so ``g ~ 1`` (the pixel
    is kept). The filter is therefore spatially adaptive.

(b) Frequency-domain Wiener filter. Treating the whole image as one
    stationary process, the optimal filter is

        H(f) = P_s(f) / (P_s(f) + P_n(f)),

    applied as ``X_hat = H Y``. For white noise ``P_n`` is flat:
    ``E|N(f)|^2 = M sigma^2`` for an unnormalized DFT of ``M`` pixels.
    ``P_s`` is unknown and is estimated by spectral subtraction,
    ``P_s = max(0, smooth(|Y|^2) - P_n)``, where the periodogram is smoothed
    to reduce its variance. Because one global ``H`` is used for the whole
    image, the high frequencies of edges are attenuated exactly like the
    noise there: the filter cannot tell an edge from noise at the same
    frequency, and edges get blurred.
"""

from __future__ import annotations

import numpy as np
from scipy import fft as sfft
from scipy import ndimage

from .colorspace import process_rgb
from .noise import estimate_sigma_mad


def _noise_sigma(x: np.ndarray, noise_sigma: float | None) -> float:
    return float(estimate_sigma_mad(x)) if noise_sigma is None else float(noise_sigma)


def wiener_local(
    img: np.ndarray,
    window: int = 5,
    noise_sigma: float | None = None,
) -> np.ndarray:
    """Local adaptive Wiener filter (implemented here; box statistics via ``uniform_filter``).

    Parameters
    ----------
    img : (H, W) or (H, W, 3) array, 0..1 scale.
    window : side of the square window for the local mean and variance.
    noise_sigma : noise standard deviation; ``None`` = MAD estimate per channel.
    """

    def one_channel(y: np.ndarray) -> np.ndarray:
        var_n = _noise_sigma(y, noise_sigma) ** 2
        mu = ndimage.uniform_filter(y, size=window, mode="reflect")
        mean_sq = ndimage.uniform_filter(y * y, size=window, mode="reflect")
        var = np.maximum(mean_sq - mu * mu, 0.0)
        gain = np.where(var > 0, np.maximum(var - var_n, 0.0) / np.where(var > 0, var, 1.0), 0.0)
        return mu + gain * (y - mu)

    return process_rgb(np.asarray(img, dtype=float), one_channel)


def _mirror(y: np.ndarray) -> np.ndarray:
    """Symmetric extension to 2H x 2W: the periodic DFT model then sees no artificial edges."""
    h, w = y.shape
    return np.pad(y, ((0, h), (0, w)), mode="symmetric")


def _wiener_gain(spec: np.ndarray, sigma: float, psd_smoothing: float, p_s: np.ndarray | None = None) -> np.ndarray:
    """``H = P_s / (P_s + P_n)`` with ``P_n = M sigma^2`` and, unless given, ``P_s`` by spectral subtraction."""
    p_n = spec.size * sigma**2
    if p_s is None:
        periodogram = np.abs(spec) ** 2
        if psd_smoothing > 0:
            periodogram = ndimage.gaussian_filter(periodogram, psd_smoothing, mode="wrap")
        p_s = np.maximum(periodogram - p_n, 0.0)
    denom = p_s + p_n
    return np.divide(p_s, denom, out=np.zeros_like(denom), where=denom > 0)


def wiener_frequency(
    img: np.ndarray,
    noise_sigma: float | None = None,
    psd_smoothing: float = 2.0,
    clean: np.ndarray | None = None,
) -> np.ndarray:
    """Global frequency-domain Wiener filter with spectral-subtraction PSD estimate (implemented here).

    The image is mirrored to twice its size before the DFT (symmetric
    extension), which removes the artificial edges of the periodic DFT model.

    Parameters
    ----------
    img : (H, W) or (H, W, 3) array, 0..1 scale.
    noise_sigma : white-noise standard deviation; ``None`` = MAD estimate.
    psd_smoothing : standard deviation (in frequency bins) of the Gaussian
        used to smooth the periodogram before spectral subtraction.
    clean : optional noise-free image. If given, the true signal PSD
        ``|X|^2`` is used ("oracle" Wiener filter), which shows the best a
        single global linear filter can do.
    """
    img = np.asarray(img, dtype=float)

    def one_channel(y: np.ndarray, x: np.ndarray | None) -> np.ndarray:
        h, w = y.shape
        spec = sfft.fft2(_mirror(y))
        p_s = None if x is None else np.abs(sfft.fft2(_mirror(x))) ** 2
        gain = _wiener_gain(spec, _noise_sigma(y, noise_sigma), psd_smoothing, p_s)
        return np.real(sfft.ifft2(gain * spec))[:h, :w]

    if img.ndim == 2:
        return one_channel(img, clean)
    return np.stack(
        [one_channel(img[..., c], None if clean is None else clean[..., c]) for c in range(img.shape[2])],
        axis=-1,
    )


def wiener_frequency_gain(
    img: np.ndarray,
    noise_sigma: float | None = None,
    psd_smoothing: float = 2.0,
) -> np.ndarray:
    """Estimated gain ``H(f)`` of the mirrored 2H x 2W single-channel image, fft-shifted, for plotting."""
    y = np.asarray(img, dtype=float)
    if y.ndim != 2:
        raise ValueError("expects a single-channel image")
    spec = sfft.fft2(_mirror(y))
    return sfft.fftshift(_wiener_gain(spec, _noise_sigma(y, noise_sigma), psd_smoothing))
