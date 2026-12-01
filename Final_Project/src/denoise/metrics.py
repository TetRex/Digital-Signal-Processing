"""Quality metrics, runtime measurement and residual diagnostics.

* PSNR = 10 log10(R^2 / MSE) in dB, with R = 1 for 0..1 images. Implemented
  here; identical images give ``inf``.
* SSIM (Wang et al., 2004) compares local means, variances and covariance in
  a sliding Gaussian window. The reference implementation from scikit-image
  is used (``gaussian_weights=True``, sigma 1.5, as in the original paper).
* Method noise (Buades et al., 2005): ``noisy - denoised``. An ideal denoiser
  removes only noise, so the residual should look like white noise with no
  image structure in it.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import numpy as np
from skimage.metrics import structural_similarity

from .noise import estimate_sigma_mad


def mse(reference: np.ndarray, test: np.ndarray) -> float:
    """Mean squared error between two images of the same shape."""
    if reference.shape != test.shape:
        raise ValueError(f"shape mismatch: {reference.shape} vs {test.shape}")
    diff = np.asarray(reference, dtype=float) - np.asarray(test, dtype=float)
    return float(np.mean(diff**2))


def psnr(reference: np.ndarray, test: np.ndarray, data_range: float = 1.0) -> float:
    """Peak signal-to-noise ratio in dB; ``inf`` for identical images."""
    err = mse(reference, test)
    if err == 0.0:
        return float("inf")
    return float(10.0 * np.log10(data_range**2 / err))


def ssim(reference: np.ndarray, test: np.ndarray, data_range: float = 1.0) -> float:
    """Structural similarity index (mean SSIM over the image, averaged over color channels)."""
    if reference.shape != test.shape:
        raise ValueError(f"shape mismatch: {reference.shape} vs {test.shape}")
    channel_axis = -1 if reference.ndim == 3 else None
    return float(
        structural_similarity(
            np.asarray(reference, dtype=float),
            np.asarray(test, dtype=float),
            data_range=data_range,
            channel_axis=channel_axis,
            gaussian_weights=True,
            sigma=1.5,
            use_sample_covariance=False,
        )
    )


def timed(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> tuple[Any, float]:
    """Run ``fn(*args, **kwargs)`` and return ``(result, wall-clock seconds)``."""
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start


def method_noise(noisy: np.ndarray, denoised: np.ndarray) -> np.ndarray:
    """Residual removed by the denoiser: ``noisy - denoised``."""
    return np.asarray(noisy, dtype=float) - np.asarray(denoised, dtype=float)


def residual_sigma(img: np.ndarray) -> float:
    """No-reference noise level: MAD sigma estimate, averaged over channels for RGB."""
    return float(np.mean(estimate_sigma_mad(img)))
