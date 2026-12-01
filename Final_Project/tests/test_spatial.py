import numpy as np
import pytest
from scipy import ndimage

from denoise.metrics import psnr
from denoise.spatial import (
    convolve1d_direct,
    convolve2d_direct,
    convolve2d_fft,
    convolve2d_separable,
    gaussian_denoise,
    gaussian_kernel_1d,
    gaussian_kernel_2d,
)

TOL = 1e-10


@pytest.mark.parametrize("sigma", [0.5, 1.0, 2.5, 6.0])
def test_gaussian_kernel_is_normalized_and_symmetric(sigma):
    g = gaussian_kernel_1d(sigma)
    assert g.size == 2 * int(np.ceil(3 * sigma)) + 1
    assert g.sum() == pytest.approx(1.0)
    np.testing.assert_allclose(g, g[::-1])
    assert gaussian_kernel_2d(sigma).sum() == pytest.approx(1.0)


@pytest.mark.parametrize("sigma", [0.8, 2.0, 5.0])
def test_fft_separable_and_direct_gaussian_agree(gray_image, sigma):
    img = gray_image[100:260, 50:250]  # non-square on purpose
    sep = gaussian_denoise(img, sigma, method="separable")
    fft = gaussian_denoise(img, sigma, method="fft")
    direct = gaussian_denoise(img, sigma, method="direct2d")
    assert np.max(np.abs(sep - fft)) < TOL
    assert np.max(np.abs(sep - direct)) < TOL


def test_fft_convolution_matches_direct_for_asymmetric_kernel():
    rng = np.random.default_rng(1)
    img = rng.random((37, 52))
    kernel = rng.random((5, 9))  # asymmetric: checks the kernel flip of true convolution
    np.testing.assert_allclose(convolve2d_fft(img, kernel), convolve2d_direct(img, kernel), atol=TOL)
    # Independent reference: scipy "reflect" is numpy's "symmetric" extension
    np.testing.assert_allclose(
        convolve2d_direct(img, kernel), ndimage.convolve(img, kernel, mode="reflect"), atol=TOL
    )


def test_separable_matches_outer_product_kernel():
    rng = np.random.default_rng(2)
    img = rng.random((40, 30))
    ky, kx = rng.random(7), rng.random(3)
    np.testing.assert_allclose(
        convolve2d_separable(img, ky, kx), convolve2d_direct(img, np.outer(ky, kx)), atol=TOL
    )


@pytest.mark.parametrize("axis", [0, 1])
def test_convolve1d_matches_scipy(axis):
    rng = np.random.default_rng(3)
    img = rng.random((25, 33))
    kernel = rng.random(7)
    np.testing.assert_allclose(
        convolve1d_direct(img, kernel, axis), ndimage.convolve1d(img, kernel, axis=axis, mode="reflect"), atol=TOL
    )


def test_even_kernel_is_rejected():
    with pytest.raises(ValueError):
        convolve2d_fft(np.zeros((8, 8)), np.ones((4, 3)))


def test_gaussian_zero_sigma_is_identity(color_image):
    np.testing.assert_array_equal(gaussian_denoise(color_image, 0.0), color_image)


def test_gaussian_preserves_constant_image():
    flat = np.full((32, 48), 0.37)
    np.testing.assert_allclose(gaussian_denoise(flat, 3.0, method="fft"), flat, atol=TOL)


def test_gaussian_color_shape_and_mild_damage_on_clean_image(color_image):
    out = gaussian_denoise(color_image, 0.5)
    assert out.shape == color_image.shape
    # A very small kernel on a noise-free image must not damage it much
    assert psnr(color_image, out) > 30.0


def test_gaussian_reduces_white_noise(gray_image):
    rng = np.random.default_rng(0)
    noisy = gray_image + rng.normal(0, 0.1, gray_image.shape)
    assert psnr(gray_image, gaussian_denoise(noisy, 1.0)) > psnr(gray_image, noisy) + 5.0
