"""Non-local means (reference method: ``skimage.restoration.denoise_nl_means``).

Principle (Buades, Coll & Morel, 2005): every pixel is replaced by a weighted
average of *all* pixels in a search window whose surrounding patch looks
similar, not only of its spatial neighbors:

    out(p) = sum_q w(p, q) y(q) / sum_q w(p, q),
    w(p, q) = exp(-max(||P(p) - P(q)||^2 - 2 sigma^2, 0) / h^2),

where ``P(p)`` is the patch around ``p`` and ``||.||^2`` is the mean squared
patch difference. Natural images are self-similar (repeated edges and
textures), so many independent noisy samples of the same underlying value
are averaged and edges are preserved. The cost is high (search window x
patch size per pixel), and repeated structures with low contrast can be
smeared together.
"""

from __future__ import annotations

import numpy as np
from skimage.restoration import denoise_nl_means

from .colorspace import process_rgb
from .noise import estimate_sigma_mad


def nlm_denoise(
    img: np.ndarray,
    h_factor: float = 0.8,
    patch_size: int = 5,
    patch_distance: int = 6,
    noise_sigma: float | None = None,
) -> np.ndarray:
    """Non-local means with filtering strength ``h = h_factor * sigma``.

    Each channel is filtered independently (same interface as the other
    methods). ``noise_sigma=None`` uses the MAD estimate of each channel.
    ``patch_distance`` is the search radius, so the search window is
    ``(2 * patch_distance + 1)^2`` pixels.
    """

    def one_channel(y: np.ndarray) -> np.ndarray:
        sigma = float(estimate_sigma_mad(y)) if noise_sigma is None else float(noise_sigma)
        return denoise_nl_means(
            y,
            h=h_factor * sigma,
            sigma=sigma,
            patch_size=patch_size,
            patch_distance=patch_distance,
            fast_mode=True,
        )

    return process_rgb(np.asarray(img, dtype=float), one_channel)
