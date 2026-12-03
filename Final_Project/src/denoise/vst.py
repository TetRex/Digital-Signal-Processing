"""Generalized Anscombe transform (GAT) for Poisson-Gaussian noise.

Model (linear domain): ``y = a * P + n``, ``P ~ Poisson(x / a)``, ``n ~ N(0, b)``,
so ``E[y] = x`` and ``Var[y] = a x + b`` (see ``noise.py``).

Forward transform (Murtagh, Starck & Bijaoui, 1995):

    z = f(y) = (2 / a) * sqrt(a y + 3/8 a^2 + b)

By the delta method, ``Var[f(y)] ~ f'(x)^2 Var[y] = (a x + b) / (a x + 3/8 a^2 + b) ~ 1``:
the noise becomes approximately Gaussian with unit variance, independent of
the signal level, so a denoiser designed for white Gaussian noise of known
sigma can be used in the transformed domain.

Inverse transforms (back to intensities):

* algebraic: ``y = ((a z / 2)^2 - 3/8 a^2 - b) / a``. Biased, because
  ``f`` is nonlinear: the denoised ``z`` estimates ``E[f(y)]``, not ``f(E[y])``.
* closed-form approximation of the exact unbiased inverse (Makitalo & Foi,
  2011, 2013). With ``s = sqrt(b) / a`` (the transform equals the standard
  GAT of ``y / a`` with Gaussian std ``s``):

      I(D) = 1/4 D^2 + 1/4 sqrt(3/2) D^-1 - 11/8 D^-2 + 5/8 sqrt(3/2) D^-3 - 1/8 - s^2,
      x = a * max(I(D), 0),   and x = 0 for D <= 2 sqrt(3/8) (the value at x = 0).

Implemented here from the formulas; the unbiasedness is checked numerically in
the tests (Monte Carlo).
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .noise import estimate_nlf_patches, fit_noise_level_function

SQRT_3_2 = np.sqrt(1.5)
D_MIN = 2.0 * np.sqrt(0.375)  # E[f(y)] of the standard Anscombe transform at x = 0


def gat_forward(y: np.ndarray, a: float, b: float) -> np.ndarray:
    """Generalized Anscombe transform; the output has approximately unit noise variance."""
    return (2.0 / a) * np.sqrt(np.maximum(a * y + 0.375 * a * a + b, 0.0))


def gat_inverse_algebraic(z: np.ndarray, a: float, b: float) -> np.ndarray:
    """Direct algebraic inverse of :func:`gat_forward` (biased at low counts)."""
    return ((a * z / 2.0) ** 2 - 0.375 * a * a - b) / a


def gat_inverse_unbiased(z: np.ndarray, a: float, b: float) -> np.ndarray:
    """Closed-form approximation of the exact unbiased inverse (Makitalo & Foi)."""
    s2 = b / (a * a)
    z = np.asarray(z, dtype=float)
    # E[f(y)] >= f(0) = 2 sqrt(3/8) for x = 0, and the exact unbiased inverse maps that lower end to 0.
    # Below it the D^-2 and D^-3 terms of the closed form explode, so such values (which a denoiser can
    # produce in dark regions) are mapped to 0.
    d = np.maximum(z, D_MIN)
    i = 0.25 * d**2 + 0.25 * SQRT_3_2 / d - 1.375 / d**2 + 0.625 * SQRT_3_2 / d**3 - 0.125 - s2
    return a * np.where(z > D_MIN, np.maximum(i, 0.0), 0.0)


def estimate_poisson_gaussian(img: np.ndarray) -> tuple[float, float]:
    """Blind estimate of ``(a, b)`` for one channel from flat patches (``noise.estimate_nlf_patches``)."""
    m, v, n = estimate_nlf_patches(img)
    if len(m) < 2:
        raise ValueError("not enough flat patches to estimate the noise level function")
    a, b = fit_noise_level_function(m, v, n)
    return max(a, 1e-6), max(b, 0.0)


def gat_denoise(
    y: np.ndarray,
    a: float,
    b: float,
    denoiser: Callable[[np.ndarray, float], np.ndarray],
    inverse: str = "unbiased",
) -> np.ndarray:
    """Variance-stabilized denoising of one channel: GAT -> Gaussian denoiser -> inverse GAT.

    The transformed image is divided by ``f(1)`` so that it lies roughly in
    0..1 like the other images; its noise std is then ``1 / f(1)``, which is
    passed to ``denoiser(img, noise_sigma)``.
    """
    z = gat_forward(y, a, b)
    scale = float(gat_forward(np.array(1.0), a, b))
    z_hat = denoiser(z / scale, 1.0 / scale) * scale
    if inverse == "unbiased":
        return gat_inverse_unbiased(z_hat, a, b)
    if inverse == "algebraic":
        return gat_inverse_algebraic(z_hat, a, b)
    raise ValueError(f"unknown inverse {inverse!r}")
