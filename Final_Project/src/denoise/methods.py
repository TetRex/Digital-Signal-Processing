"""Registry of the denoising methods used in the experiments.

Every method is a single-channel function ``fn(img2d, **params) -> img2d``
that estimates the noise sigma itself when it needs one (blind operation, as
on a real photo). Color images are handled by :func:`denoise_rgb` (each RGB
channel independently) or :func:`denoise_ycbcr` (Y and Cb/Cr separately, each
with parameters chosen for its own estimated noise level).

Parameters are tuned per noise level on the validation set (experiment 03)
and stored as ``{method: {sigma: params}}``. At test time the parameters are
looked up with the *estimated* sigma (nearest tuned level on a log scale).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .colorspace import rgb_to_ycbcr, ycbcr_to_rgb
from .nlm import nlm_denoise
from .noise import estimate_sigma_mad
from .spatial import bilateral_denoise, gaussian_denoise, median_denoise
from .wavelet_thresh import wavelet_denoise
from .wiener import wiener_frequency, wiener_local


def _bilateral_blind(
    img: np.ndarray, sigma_s: float = 2.0, sigma_r_factor: float = 2.0, noise_sigma: float | None = None
) -> np.ndarray:
    """Bilateral filter with the range sigma set to ``sigma_r_factor`` x the (estimated) noise sigma."""
    sigma = float(estimate_sigma_mad(img)) if noise_sigma is None else float(noise_sigma)
    return bilateral_denoise(img, sigma_s=sigma_s, sigma_r=max(sigma_r_factor * sigma, 1e-6))


@dataclass(frozen=True)
class Method:
    name: str
    label: str
    fn: Callable[..., np.ndarray]
    implementation: str  # "from scratch", "own, reference" or "library, reference"
    grid: dict[str, list[Any]] = field(default_factory=dict)
    uses_sigma: bool = True  # accepts ``noise_sigma=`` (otherwise its strength comes only from the parameters)

    def param_sets(self) -> list[dict[str, Any]]:
        keys = list(self.grid)
        return [dict(zip(keys, values)) for values in product(*(self.grid[k] for k in keys))]


METHODS: dict[str, Method] = {
    m.name: m
    for m in [
        Method("gaussian", "Gaussian", gaussian_denoise, "from scratch",
               {"sigma": [0.0, 0.35, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0]}, uses_sigma=False),
        Method("wiener_local", "Wiener (local)", wiener_local, "from scratch",
               {"window": [3, 5, 7, 9, 11, 15]}),
        Method("wiener_freq", "Wiener (frequency)", wiener_frequency, "from scratch",
               {"psd_smoothing": [0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]}),
        Method("wavelet", "Wavelet thresholding", wavelet_denoise, "from scratch",
               {"wavelet": ["haar", "db4", "sym8"], "levels": [1, 2, 3, 4, 5],
                "rule": ["visu", "bayes"], "mode": ["soft", "hard"]}),
        Method("median", "Median", median_denoise, "library, reference",
               {"size": [3, 5, 7, 9]}, uses_sigma=False),
        Method("bilateral", "Bilateral", _bilateral_blind, "own, reference",
               {"sigma_s": [1.0, 1.5, 2.0, 3.0], "sigma_r_factor": [1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0]}),
        Method("nlm", "Non-local means", nlm_denoise, "library, reference",
               {"h_factor": [0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2]}),
    ]
}


def denoise_rgb(img: np.ndarray, method: Method, params: dict[str, Any]) -> np.ndarray:
    """Apply a method to each RGB channel independently with the same parameters."""
    return np.stack([method.fn(img[..., c], **params) for c in range(img.shape[2])], axis=-1)


def denoise_ycbcr(
    img: np.ndarray,
    method: Method,
    tuned: dict[str, dict[str, Any]],
    chroma_factor: float = 1.0,
    sigmas: list[float] | np.ndarray | None = None,
) -> np.ndarray:
    """Denoise Y, Cb and Cr separately, each with its own estimated noise sigma.

    ``sigmas`` (Y, Cb, Cr) replaces the MAD estimates, e.g. with another
    estimator or with the true noise level ("oracle").

    For Cb and Cr the estimated sigma is multiplied by ``chroma_factor``
    before it is used, both to look up the tuned parameters and as the noise
    sigma given to the method. Values above 1 make the chroma filter more
    aggressive than the luma filter.
    """
    ycc = rgb_to_ycbcr(img)
    out = np.empty_like(ycc)
    for c in range(3):
        s0 = float(estimate_sigma_mad(ycc[..., c])) if sigmas is None else float(sigmas[c])
        s = s0 * (chroma_factor if c > 0 else 1.0)
        params = lookup_params(tuned, s)
        if method.uses_sigma:
            params["noise_sigma"] = s
        out[..., c] = method.fn(ycc[..., c], **params)
    return ycbcr_to_rgb(out)


def lookup_params(tuned: dict[str, dict[str, Any]], sigma: float) -> dict[str, Any]:
    """Parameters tuned for the noise level nearest to ``sigma`` on a log scale."""
    levels = np.array([float(k) for k in tuned])
    key = list(tuned)[int(np.argmin(np.abs(np.log(levels) - np.log(max(sigma, 1e-4)))))]
    return dict(tuned[key])


def load_tuned(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    return json.loads(Path(path).read_text())


def save_tuned(tuned: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(tuned, indent=2, sort_keys=True))
