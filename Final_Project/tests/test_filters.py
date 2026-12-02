import numpy as np
import pytest

from denoise.metrics import psnr
from denoise.noise import add_awgn
from denoise.nlm import nlm_denoise
from denoise.spatial import bilateral_denoise, gaussian_denoise, median_denoise
from denoise.wavelet_thresh import (
    bayesshrink_threshold,
    hard_threshold,
    soft_threshold,
    visushrink_threshold,
    wavelet_denoise,
    wavelet_round_trip,
)
from denoise.wiener import wiener_frequency, wiener_local

# ---------------------------------------------------------------- wavelets


@pytest.mark.filterwarnings("ignore:Level value")  # deep levels on small images are tested on purpose
@pytest.mark.parametrize("wavelet", ["haar", "db4", "sym8"])
@pytest.mark.parametrize("levels", [1, 2, 4])
@pytest.mark.parametrize("shape", [(256, 256), (97, 130)])
def test_wavelet_perfect_reconstruction(wavelet, levels, shape):
    img = np.random.default_rng(0).random(shape)
    np.testing.assert_allclose(wavelet_round_trip(img, wavelet, levels), img, atol=1e-10)


def test_soft_and_hard_thresholding():
    c = np.array([-3.0, -1.0, -0.5, 0.0, 0.5, 1.0, 3.0])
    np.testing.assert_allclose(soft_threshold(c, 1.0), [-2, 0, 0, 0, 0, 0, 2])
    np.testing.assert_allclose(hard_threshold(c, 1.0), [-3, 0, 0, 0, 0, 0, 3])


def test_threshold_rules():
    assert visushrink_threshold(0.1, 65536) == pytest.approx(0.1 * np.sqrt(2 * np.log(65536)))
    rng = np.random.default_rng(1)
    noise_only = rng.normal(0, 0.1, 10000) * 0.9  # energy below the noise level
    assert bayesshrink_threshold(noise_only, 0.1) == pytest.approx(np.abs(noise_only).max())
    signal = rng.laplace(0, 0.3, 10000) + rng.normal(0, 0.1, 10000)
    sigma_x = np.sqrt(np.mean(signal**2) - 0.01)
    assert bayesshrink_threshold(signal, 0.1) == pytest.approx(0.01 / sigma_x)


@pytest.mark.parametrize("rule", ["bayes", "visu"])
@pytest.mark.parametrize("mode", ["soft", "hard"])
def test_wavelet_denoise_reduces_noise(gray_image, rule, mode):
    x = gray_image[128:384, 128:384]
    y = add_awgn(x, 0.1, seed=0)
    assert psnr(x, wavelet_denoise(y, rule=rule, mode=mode)) > psnr(x, y)


def test_cycle_spinning_improves_bayesshrink(gray_image):
    x = gray_image[128:384, 128:384]
    y = add_awgn(x, 0.08, seed=0)
    assert psnr(x, wavelet_denoise(y, cycle_spins=4)) > psnr(x, wavelet_denoise(y)) + 0.3


# ---------------------------------------------------------------- Wiener


def test_local_wiener_smooths_flat_region_and_keeps_edge():
    x = np.zeros((64, 64))
    x[:, 32:] = 1.0
    y = add_awgn(x, 0.05, seed=0)
    out = wiener_local(y, window=5, noise_sigma=0.05)
    # Flat region: noise strongly reduced
    assert out[:, 4:24].std() < 0.5 * y[:, 4:24].std()
    # Edge: the step is kept (local variance >> noise variance near the edge)
    assert out[:, 33].mean() > 0.9 and out[:, 30].mean() < 0.1


def test_frequency_wiener_oracle_is_upper_bound(gray_image):
    x = gray_image[128:384, 128:384]
    y = add_awgn(x, 0.08, seed=0)
    assert psnr(x, wiener_frequency(y, clean=x)) > psnr(x, wiener_frequency(y)) > psnr(x, y)


# ---------------------------------------------------------------- reference methods


def test_bilateral_preserves_constant_and_edge():
    flat = np.full((20, 20), 0.3)
    np.testing.assert_allclose(bilateral_denoise(flat, 2.0, 0.1), flat, atol=1e-12)
    step = np.zeros((40, 40))
    step[:, 20:] = 1.0
    out_b = bilateral_denoise(step, sigma_s=3.0, sigma_r=0.1)
    out_g = gaussian_denoise(step, 3.0)
    assert np.abs(out_b - step).max() < 1e-6 < np.abs(out_g - step).max()


@pytest.mark.parametrize(
    "fn",
    [
        lambda y: median_denoise(y, 3),
        lambda y: bilateral_denoise(y, 2.0, 0.2),
        lambda y: nlm_denoise(y),
    ],
)
def test_reference_methods_reduce_noise(gray_image, fn):
    x = gray_image[128:384, 128:384]
    y = add_awgn(x, 0.1, seed=0)
    assert psnr(x, fn(y)) > psnr(x, y) + 3.0


# ---------------------------------------------------------------- zero noise

ZERO_NOISE_EXACT = {
    "wiener_local": lambda y: wiener_local(y, noise_sigma=0.0),
    "wiener_frequency": lambda y: wiener_frequency(y, noise_sigma=0.0),
    "wavelet_bayes": lambda y: wavelet_denoise(y, noise_sigma=0.0),
    "wavelet_visu_cs": lambda y: wavelet_denoise(y, rule="visu", noise_sigma=0.0, cycle_spins=2),
    "gaussian_s0": lambda y: gaussian_denoise(y, 0.0),
}


@pytest.mark.parametrize("name", sorted(ZERO_NOISE_EXACT))
def test_sigma_zero_leaves_image_unchanged(color_image, name):
    """With noise sigma = 0 the adaptive filters must be the identity (tolerance 1e-12)."""
    assert np.abs(ZERO_NOISE_EXACT[name](color_image) - color_image).max() < 1e-12


# Blind mode: sigma is estimated from a noise-free image. The MAD estimate is
# small but not zero (texture), so some smoothing happens. Stated tolerances:
BLIND_MIN_PSNR = {
    "wiener_local": (wiener_local, 40.0),
    "wiener_frequency": (wiener_frequency, 40.0),
    "wavelet_bayes": (wavelet_denoise, 40.0),
    "wavelet_visu": (lambda y: wavelet_denoise(y, rule="visu"), 30.0),
    "nlm": (nlm_denoise, 40.0),
    "median3": (lambda y: median_denoise(y, 3), 30.0),
    "bilateral": (lambda y: bilateral_denoise(y, 2.0, 0.05), 35.0),
}


@pytest.mark.parametrize("name", sorted(BLIND_MIN_PSNR))
def test_blind_filters_do_not_damage_clean_image(color_image, name):
    fn, min_psnr = BLIND_MIN_PSNR[name]
    assert psnr(color_image, fn(color_image)) > min_psnr


def test_denoisers_are_deterministic(color_image):
    y = add_awgn(color_image, 0.1, seed=3)
    for fn in (wiener_local, wiener_frequency, wavelet_denoise, nlm_denoise):
        np.testing.assert_array_equal(fn(y), fn(y))
