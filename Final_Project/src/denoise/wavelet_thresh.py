"""Wavelet coefficient thresholding (thresholds and shrinkage implemented here).

Theory
------
An orthonormal wavelet transform maps white Gaussian noise of standard
deviation ``sigma`` to white Gaussian noise of the same ``sigma`` in every
detail subband, while a natural image is *sparse*: most of its energy sits in
a few large coefficients (edges) and in the coarse approximation. Shrinking
small detail coefficients towards zero therefore removes mostly noise.

Only the transform itself comes from PyWavelets (``wavedec2`` / ``waverec2``,
``mode="periodization"``, which keeps the transform orthonormal). The
thresholds and the shrinkage rules are implemented below:

* hard thresholding  ``eta_H(c) = c * 1{|c| > t}``  (keep or kill);
* soft thresholding  ``eta_S(c) = sign(c) max(|c| - t, 0)``  (kill and shrink);
* VisuShrink (Donoho & Johnstone, 1994): one universal threshold
  ``t = sigma sqrt(2 ln N)``, N = number of pixels. With high probability it
  removes all pure-noise coefficients, so it over-smooths;
* BayesShrink (Chang, Yu & Vetterli, 2000): per subband, assuming a
  Laplacian (generalized Gaussian) prior on the clean coefficients,
  ``t = sigma^2 / sigma_x`` with ``sigma_x^2 = max(mean(c^2) - sigma^2, 0)``.
  Subbands with little signal get a large threshold, rich subbands a small one.

The approximation subband is never thresholded. The noise ``sigma`` is the
MAD estimate on the finest HH subband unless it is given.

Cycle spinning (Coifman & Donoho, 1995): the DWT is not shift-invariant, so
thresholding creates blocky / ringing artifacts that depend on the alignment
of edges with the dyadic grid. Averaging the result over several circular
shifts of the input removes most of them.
"""

from __future__ import annotations

import numpy as np
import pywt

from .colorspace import process_rgb
from .noise import MAD_TO_SIGMA

MODE = "periodization"


def soft_threshold(c: np.ndarray, t: float) -> np.ndarray:
    """Soft thresholding: ``sign(c) * max(|c| - t, 0)``."""
    return np.sign(c) * np.maximum(np.abs(c) - t, 0.0)


def hard_threshold(c: np.ndarray, t: float) -> np.ndarray:
    """Hard thresholding: ``c * 1{|c| > t}``."""
    return c * (np.abs(c) > t)


def visushrink_threshold(sigma: float, n: int) -> float:
    """Universal threshold ``sigma * sqrt(2 ln n)``."""
    return float(sigma * np.sqrt(2.0 * np.log(n)))


def bayesshrink_threshold(coeffs: np.ndarray, sigma: float) -> float:
    """BayesShrink threshold ``sigma^2 / sigma_x`` for one detail subband.

    If the subband energy does not exceed the noise energy (``sigma_x = 0``),
    the threshold is set to ``max|c|`` so that the whole subband is removed.
    """
    sigma_x2 = max(float(np.mean(coeffs**2)) - sigma**2, 0.0)
    if sigma_x2 == 0.0:
        return float(np.max(np.abs(coeffs)))
    return float(sigma**2 / np.sqrt(sigma_x2))


def max_level(shape: tuple[int, int], wavelet: str) -> int:
    """Deepest useful decomposition level for this image size and wavelet."""
    return pywt.dwtn_max_level(shape, wavelet)


def _denoise_once(
    y: np.ndarray,
    wavelet: str,
    levels: int,
    rule: str,
    mode: str,
    noise_sigma: float | None,
    threshold_scale: float,
) -> np.ndarray:
    coeffs = pywt.wavedec2(y, wavelet, mode=MODE, level=levels)
    if noise_sigma is None:
        hh_finest = coeffs[-1][2]
        sigma = float(np.median(np.abs(hh_finest)) / MAD_TO_SIGMA)
    else:
        sigma = float(noise_sigma)
    shrink = soft_threshold if mode == "soft" else hard_threshold
    out = [coeffs[0]]  # approximation: untouched
    for details in coeffs[1:]:
        new_details = []
        for band in details:
            if rule == "visu":
                t = visushrink_threshold(sigma, y.size)
            elif rule == "bayes":
                t = bayesshrink_threshold(band, sigma)
            else:
                raise ValueError(f"unknown threshold rule {rule!r}")
            new_details.append(shrink(band, threshold_scale * t))
        out.append(tuple(new_details))
    rec = pywt.waverec2(out, wavelet, mode=MODE)
    return rec[: y.shape[0], : y.shape[1]]


def wavelet_denoise(
    img: np.ndarray,
    wavelet: str = "db4",
    levels: int = 3,
    rule: str = "bayes",
    mode: str = "soft",
    noise_sigma: float | None = None,
    threshold_scale: float = 1.0,
    cycle_spins: int = 1,
) -> np.ndarray:
    """Wavelet-thresholding denoiser.

    Parameters
    ----------
    img : (H, W) or (H, W, 3) array, 0..1 scale.
    wavelet : PyWavelets name, e.g. ``"haar"``, ``"db4"``, ``"sym8"``.
    levels : number of decomposition levels (capped at the maximum useful level).
    rule : ``"bayes"`` (BayesShrink, per subband) or ``"visu"`` (universal threshold).
    mode : ``"soft"`` or ``"hard"`` thresholding.
    noise_sigma : noise standard deviation; ``None`` = MAD estimate on the finest HH subband.
    threshold_scale : multiplies every threshold (1.0 = the textbook rule).
    cycle_spins : ``k`` > 1 averages over all ``k x k`` circular shifts (cycle spinning).
    """
    if mode not in ("soft", "hard"):
        raise ValueError(f"unknown thresholding mode {mode!r}")

    def one_channel(y: np.ndarray) -> np.ndarray:
        lv = max(1, min(levels, max_level(y.shape, wavelet)))
        if cycle_spins <= 1:
            return _denoise_once(y, wavelet, lv, rule, mode, noise_sigma, threshold_scale)
        # Estimate sigma once on the unshifted image so all shifts use the same value
        sigma = noise_sigma
        if sigma is None:
            _, (_, _, hh) = pywt.dwt2(y, wavelet, mode=MODE)
            sigma = float(np.median(np.abs(hh)) / MAD_TO_SIGMA)
        acc = np.zeros_like(y)
        for dy in range(cycle_spins):
            for dx in range(cycle_spins):
                shifted = np.roll(y, (dy, dx), axis=(0, 1))
                rec = _denoise_once(shifted, wavelet, lv, rule, mode, sigma, threshold_scale)
                acc += np.roll(rec, (-dy, -dx), axis=(0, 1))
        return acc / cycle_spins**2

    return process_rgb(np.asarray(img, dtype=float), one_channel)


def wavelet_round_trip(img: np.ndarray, wavelet: str = "db4", levels: int = 3) -> np.ndarray:
    """Decompose and reconstruct without thresholding (for the perfect-reconstruction test)."""
    coeffs = pywt.wavedec2(img, wavelet, mode=MODE, level=levels)
    return pywt.waverec2(coeffs, wavelet, mode=MODE)[: img.shape[0], : img.shape[1]]
