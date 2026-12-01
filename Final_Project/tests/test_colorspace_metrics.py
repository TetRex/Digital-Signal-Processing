import numpy as np
import pytest

from denoise.colorspace import (
    linear_to_srgb,
    process_rgb,
    process_ycbcr,
    rgb_to_gray,
    rgb_to_ycbcr,
    srgb_to_linear,
    ycbcr_to_rgb,
)
from denoise.metrics import method_noise, psnr, ssim


def test_ycbcr_round_trip(color_image):
    np.testing.assert_allclose(ycbcr_to_rgb(rgb_to_ycbcr(color_image)), color_image, atol=1e-12)


def test_ycbcr_of_gray_and_white():
    gray = np.full((2, 2, 3), 0.4)
    ycc = rgb_to_ycbcr(gray)
    np.testing.assert_allclose(ycc[..., 0], 0.4, atol=1e-6)
    np.testing.assert_allclose(ycc[..., 1:], 0.5, atol=1e-6)
    np.testing.assert_allclose(rgb_to_gray(np.ones((1, 1, 3))), 1.0)


def test_identity_processing_keeps_image(color_image):
    identity = lambda x: x  # noqa: E731
    np.testing.assert_allclose(process_ycbcr(color_image, identity, identity), color_image, atol=1e-12)
    np.testing.assert_allclose(process_ycbcr(color_image, None, None), color_image, atol=1e-12)
    np.testing.assert_array_equal(process_rgb(color_image, identity), color_image)


def test_srgb_round_trip():
    x = np.linspace(0, 1, 1001)
    np.testing.assert_allclose(linear_to_srgb(srgb_to_linear(x)), x, atol=1e-12)


def test_psnr_of_identical_images_is_inf_and_ssim_is_one(color_image, gray_image):
    assert psnr(gray_image, gray_image) == float("inf")
    assert ssim(gray_image, gray_image) == pytest.approx(1.0)
    assert psnr(color_image, color_image.copy()) == float("inf")
    assert ssim(color_image, color_image.copy()) == pytest.approx(1.0)


def test_psnr_known_value():
    ref = np.zeros((10, 10))
    assert psnr(ref, ref + 0.1) == pytest.approx(20.0)


def test_metrics_drop_with_noise(gray_image):
    rng = np.random.default_rng(0)
    noisy = gray_image + rng.normal(0, 0.1, gray_image.shape)
    assert psnr(gray_image, noisy) == pytest.approx(20.0, abs=0.1)
    assert ssim(gray_image, noisy) < 0.5
    np.testing.assert_allclose(method_noise(noisy, gray_image), noisy - gray_image)


def test_shape_mismatch_raises(gray_image):
    with pytest.raises(ValueError):
        psnr(gray_image, gray_image[:-1])
