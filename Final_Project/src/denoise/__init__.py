"""Denoising of high-ISO photographs with classical DSP methods.

All functions work on floating-point images on the 0..1 intensity scale,
shaped (H, W) for grayscale or (H, W, 3) for RGB.
"""

__all__ = ["noise", "colorspace", "metrics", "spatial", "wiener", "wavelet_thresh", "nlm"]
