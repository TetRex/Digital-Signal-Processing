"""Color space conversions and separate luma / chroma processing.

YCbCr here is the full-range ITU-R BT.601 variant used by JPEG/JFIF, on the
0..1 scale, with Cb and Cr centered at 0.5:

    Y  =  0.299    R + 0.587    G + 0.114    B
    Cb = -0.168736 R - 0.331264 G + 0.5      B + 0.5
    Cr =  0.5      R - 0.418688 G - 0.081312 B + 0.5

The transform is linear, so white RGB noise with standard deviation s maps to
noise with standard deviation s * ||row|| in each YCbCr channel (0.668 s in Y,
0.622 s in Cb, 0.657 s in Cr), but the three channels become correlated.

The human visual system resolves fine detail mostly in luma and much less in
chroma (the reason JPEG subsamples Cb/Cr), so chroma can be smoothed much more
aggressively than luma without a visible loss of sharpness.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

# Rows: Y, Cb, Cr. Columns: R, G, B.
RGB_TO_YCBCR = np.array(
    [
        [0.299, 0.587, 0.114],
        [-0.168736, -0.331264, 0.5],
        [0.5, -0.418688, -0.081312],
    ]
)
YCBCR_OFFSET = np.array([0.0, 0.5, 0.5])
YCBCR_TO_RGB = np.linalg.inv(RGB_TO_YCBCR)

Denoiser = Callable[[np.ndarray], np.ndarray]


def _check_rgb(img: np.ndarray) -> None:
    if img.ndim != 3 or img.shape[2] != 3:
        raise ValueError(f"expected an (H, W, 3) RGB image, got shape {img.shape}")


def rgb_to_ycbcr(img: np.ndarray) -> np.ndarray:
    """Convert an RGB image (0..1) to full-range BT.601 YCbCr (0..1, chroma centered at 0.5)."""
    _check_rgb(img)
    return img @ RGB_TO_YCBCR.T + YCBCR_OFFSET


def ycbcr_to_rgb(img: np.ndarray) -> np.ndarray:
    """Inverse of :func:`rgb_to_ycbcr`. No clipping is applied."""
    _check_rgb(img)
    return (img - YCBCR_OFFSET) @ YCBCR_TO_RGB.T


def rgb_to_gray(img: np.ndarray) -> np.ndarray:
    """Luma (the Y channel of BT.601) of an RGB image; a 2D input is returned unchanged."""
    if img.ndim == 2:
        return img
    _check_rgb(img)
    return img @ RGB_TO_YCBCR[0]


def process_rgb(img: np.ndarray, fn: Denoiser) -> np.ndarray:
    """Apply a single-channel denoiser to R, G and B independently (the baseline)."""
    if img.ndim == 2:
        return fn(img)
    _check_rgb(img)
    return np.stack([fn(img[..., c]) for c in range(3)], axis=-1)


def process_ycbcr(
    img: np.ndarray,
    luma_fn: Denoiser | None,
    chroma_fn: Denoiser | None,
) -> np.ndarray:
    """Denoise in YCbCr: ``luma_fn`` on Y, ``chroma_fn`` on Cb and on Cr, then back to RGB.

    Passing ``None`` leaves that component untouched. Typical use is a gentle
    luma denoiser (to keep detail) and a strong chroma denoiser (to remove the
    colored blotches typical of high-ISO images).
    """
    _check_rgb(img)
    ycc = rgb_to_ycbcr(img)
    out = ycc.copy()
    if luma_fn is not None:
        out[..., 0] = luma_fn(ycc[..., 0])
    if chroma_fn is not None:
        out[..., 1] = chroma_fn(ycc[..., 1])
        out[..., 2] = chroma_fn(ycc[..., 2])
    return ycbcr_to_rgb(out)


def srgb_to_linear(img: np.ndarray) -> np.ndarray:
    """Undo the sRGB transfer curve (IEC 61966-2-1): encoded 0..1 values to linear light."""
    img = np.clip(img, 0.0, 1.0)
    return np.where(img <= 0.04045, img / 12.92, ((img + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(img: np.ndarray) -> np.ndarray:
    """Apply the sRGB transfer curve: linear 0..1 values to encoded 0..1 values."""
    img = np.clip(img, 0.0, 1.0)
    return np.where(img <= 0.0031308, 12.92 * img, 1.055 * img ** (1 / 2.4) - 0.055)
