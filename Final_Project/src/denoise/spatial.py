"""Spatial-domain filters: Gaussian (direct and FFT convolution).

Gaussian filter
---------------
The kernel is a sampled, normalized Gaussian

    g[k] = exp(-k^2 / (2 s^2)) / sum_j exp(-j^2 / (2 s^2)),   |k| <= r = ceil(truncate * s),

and the 2D kernel is separable: ``G[i, j] = g[i] g[j]``. Its frequency
response is (approximately) again a Gaussian, exp(-2 pi^2 s^2 f^2), i.e. a
low-pass filter: it attenuates the high-frequency part of white noise but
blurs edges in the same way, because it does not adapt to the image.

Three implementations of the same linear filter are provided:

* ``direct2d``  -- direct 2D convolution, O(r^2) multiply-adds per pixel;
* ``separable`` -- two 1D convolutions (columns, then rows), O(r) per pixel;
* ``fft``       -- the convolution theorem, ``x * h = IDFT(DFT(x) DFT(h))``,
  O(log N) per pixel and independent of the kernel size.

All three use symmetric boundary extension (``d c b a | a b c d | d c b a``)
and zero-pad the DFT to the full linear-convolution length, so they compute
exactly the same result up to floating-point rounding.
"""

from __future__ import annotations

import numpy as np
from scipy import fft as sfft

from .colorspace import process_rgb

BOUNDARY = "symmetric"  # numpy name; equals scipy.ndimage mode="reflect"


def gaussian_kernel_1d(sigma: float, truncate: float = 3.0) -> np.ndarray:
    """Normalized 1D Gaussian kernel of length ``2 * ceil(truncate * sigma) + 1``.

    ``sigma <= 0`` returns the identity kernel ``[1.0]``.
    """
    if sigma <= 0:
        return np.array([1.0])
    radius = int(np.ceil(truncate * sigma))
    k = np.arange(-radius, radius + 1, dtype=float)
    g = np.exp(-(k**2) / (2.0 * sigma**2))
    return g / g.sum()


def gaussian_kernel_2d(sigma: float, truncate: float = 3.0) -> np.ndarray:
    """Separable 2D Gaussian kernel, the outer product of two 1D kernels (sums to 1)."""
    g = gaussian_kernel_1d(sigma, truncate)
    return np.outer(g, g)


def _check_odd(kernel: np.ndarray) -> tuple[int, ...]:
    if any(n % 2 == 0 for n in kernel.shape):
        raise ValueError(f"kernel sides must be odd, got shape {kernel.shape}")
    return tuple(n // 2 for n in kernel.shape)


def convolve1d_direct(img: np.ndarray, kernel: np.ndarray, axis: int) -> np.ndarray:
    """Direct 1D convolution of a 2D image along ``axis`` (output has the input size).

    ``out[n] = sum_k h[k] x[n - k]``, computed as a sum of shifted copies of
    the padded image (vectorized over pixels, looped over the taps).
    """
    (r,) = _check_odd(kernel)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, r)
    padded = np.pad(img, pad, mode=BOUNDARY)
    n = img.shape[axis]
    out = np.zeros_like(img, dtype=float)
    for k, h in enumerate(kernel):
        # x[n - (k - r)] sits at padded index n - k + 2r
        start = 2 * r - k
        sl = [slice(None), slice(None)]
        sl[axis] = slice(start, start + n)
        out += h * padded[tuple(sl)]
    return out


def convolve2d_direct(img: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Direct (non-separable) 2D convolution: ``out[m, n] = sum_ij h[i, j] x[m - i, n - j]``."""
    ry, rx = _check_odd(kernel)
    padded = np.pad(img, ((ry, ry), (rx, rx)), mode=BOUNDARY)
    h, w = img.shape
    out = np.zeros_like(img, dtype=float)
    for i in range(kernel.shape[0]):
        for j in range(kernel.shape[1]):
            y0, x0 = 2 * ry - i, 2 * rx - j
            out += kernel[i, j] * padded[y0 : y0 + h, x0 : x0 + w]
    return out


def convolve2d_separable(img: np.ndarray, kernel_y: np.ndarray, kernel_x: np.ndarray) -> np.ndarray:
    """Separable 2D convolution with ``outer(kernel_y, kernel_x)``: columns first, then rows."""
    return convolve1d_direct(convolve1d_direct(img, kernel_y, axis=0), kernel_x, axis=1)


def convolve2d_fft(img: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """2D convolution via the convolution theorem.

    The image is extended symmetrically by the kernel radius, both arrays are
    zero-padded to (at least) the full linear-convolution size so that the
    circular convolution of the DFT equals the linear one, and the central
    ("valid") part is cropped out.
    """
    ry, rx = _check_odd(kernel)
    padded = np.pad(img, ((ry, ry), (rx, rx)), mode=BOUNDARY)
    full = (padded.shape[0] + kernel.shape[0] - 1, padded.shape[1] + kernel.shape[1] - 1)
    shape = tuple(sfft.next_fast_len(n, real=True) for n in full)
    spectrum = sfft.rfft2(padded, s=shape) * sfft.rfft2(kernel, s=shape)
    conv = sfft.irfft2(spectrum, s=shape)
    h, w = img.shape
    return conv[2 * ry : 2 * ry + h, 2 * rx : 2 * rx + w]


def gaussian_denoise(
    img: np.ndarray,
    sigma: float = 1.0,
    method: str = "separable",
    truncate: float = 3.0,
) -> np.ndarray:
    """Gaussian low-pass filter, implemented from scratch.

    Parameters
    ----------
    img : (H, W) or (H, W, 3) array on the 0..1 scale.
    sigma : standard deviation of the kernel in pixels (``0`` = identity).
    method : ``"separable"`` (default), ``"fft"`` or ``"direct2d"``.
    truncate : kernel radius in units of ``sigma``.
    """
    if sigma <= 0:
        return np.array(img, dtype=float, copy=True)
    g = gaussian_kernel_1d(sigma, truncate)

    def one_channel(x: np.ndarray) -> np.ndarray:
        if method == "separable":
            return convolve2d_separable(x, g, g)
        if method == "fft":
            return convolve2d_fft(x, np.outer(g, g))
        if method == "direct2d":
            return convolve2d_direct(x, np.outer(g, g))
        raise ValueError(f"unknown method {method!r}")

    return process_rgb(np.asarray(img, dtype=float), one_channel)


# ---------------------------------------------------------------------------
# Nonlinear spatial filters
# ---------------------------------------------------------------------------


def median_denoise(img: np.ndarray, size: int = 3) -> np.ndarray:
    """Median filter over a ``size x size`` window (reference method: ``scipy.ndimage.median_filter``).

    The median is a nonlinear order statistic: it removes impulsive outliers
    and preserves step edges better than a linear low-pass filter of the same
    size, but it erases fine texture and lines thinner than half the window.
    """
    from scipy import ndimage

    return process_rgb(np.asarray(img, dtype=float), lambda x: ndimage.median_filter(x, size=size, mode="reflect"))


def bilateral_denoise(
    img: np.ndarray,
    sigma_s: float = 2.0,
    sigma_r: float = 0.1,
    truncate: float = 2.0,
) -> np.ndarray:
    """Bilateral filter (Tomasi & Manduchi, 1998), vectorized implementation written here.

        out(p) = sum_q w(p, q) y(q) / sum_q w(p, q),
        w(p, q) = exp(-|p - q|^2 / (2 sigma_s^2)) * exp(-(y(p) - y(q))^2 / (2 sigma_r^2)).

    The spatial weight is a Gaussian low-pass; the range weight switches off
    neighbors whose intensity differs by much more than ``sigma_r``, so edges
    are not averaged across. With ``sigma_r`` of a few noise sigmas, the
    filter smooths noise but keeps edges; texture with contrast below
    ``sigma_r`` is smoothed like noise. The loop runs over the window offsets;
    each step is vectorized over all pixels.

    Parameters
    ----------
    sigma_s : spatial standard deviation in pixels; window radius ``ceil(truncate * sigma_s)``.
    sigma_r : range (intensity) standard deviation, 0..1 scale.
    """
    radius = int(np.ceil(truncate * sigma_s))

    def one_channel(y: np.ndarray) -> np.ndarray:
        padded = np.pad(y, radius, mode=BOUNDARY)
        h, w = y.shape
        num = np.zeros_like(y)
        den = np.zeros_like(y)
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                w_s = np.exp(-(dy * dy + dx * dx) / (2.0 * sigma_s**2))
                if w_s < np.exp(-0.5 * truncate**2):
                    continue  # circular window
                q = padded[radius + dy : radius + dy + h, radius + dx : radius + dx + w]
                wgt = w_s * np.exp(-((q - y) ** 2) / (2.0 * sigma_r**2))
                num += wgt * q
                den += wgt
        return num / den

    return process_rgb(np.asarray(img, dtype=float), one_channel)
