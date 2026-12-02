import inspect

import numpy as np
import pytest

from denoise.methods import METHODS, denoise_rgb, denoise_ycbcr, lookup_params
from denoise.metrics import psnr
from denoise.noise import add_awgn


def test_uses_sigma_flag_matches_signature():
    for m in METHODS.values():
        assert m.uses_sigma == ("noise_sigma" in inspect.signature(m.fn).parameters), m.name


def test_every_grid_entry_runs(gray_image):
    y = add_awgn(gray_image[:64, :64], 0.05, seed=0)
    for m in METHODS.values():
        out = m.fn(y, **m.param_sets()[0])
        assert out.shape == y.shape and np.isfinite(out).all(), m.name


def test_lookup_params_nearest_on_log_scale():
    tuned = {"0.02": {"p": 1}, "0.05": {"p": 2}, "0.2": {"p": 3}}
    assert lookup_params(tuned, 0.001) == {"p": 1}
    assert lookup_params(tuned, 0.031) == {"p": 1}  # log-midpoint of 0.02 and 0.05 is 0.0316
    assert lookup_params(tuned, 0.033) == {"p": 2}
    assert lookup_params(tuned, 1.0) == {"p": 3}
    # the returned dict is a copy
    lookup_params(tuned, 0.05)["p"] = 99
    assert tuned["0.05"] == {"p": 2}


@pytest.mark.parametrize("name", ["gaussian", "wavelet", "nlm"])
def test_rgb_and_ycbcr_modes_reduce_noise(color_image, name):
    m = METHODS[name]
    tuned = {"0.05": m.param_sets()[len(m.param_sets()) // 2]}
    y = add_awgn(color_image, 0.08, seed=1)
    assert psnr(color_image, denoise_rgb(y, m, tuned["0.05"])) > psnr(color_image, y)
    assert psnr(color_image, denoise_ycbcr(y, m, tuned, chroma_factor=2.0)) > psnr(color_image, y)
