import numpy as np
import pytest

from denoise.colorspace import rgb_to_ycbcr
from denoise.noise import (
    ISO_PRESETS,
    add_awgn,
    add_chroma_noise,
    add_poisson_gaussian,
    estimate_sigma_mad,
    fit_noise_level_function,
    noise_level_curve,
)


def _piecewise_smooth_image(size: int = 256) -> np.ndarray:
    """Synthetic noise-free test image: a smooth gradient, a disk and a rectangle."""
    y, x = np.mgrid[0:size, 0:size] / size
    img = 0.2 + 0.4 * x + 0.1 * np.sin(4 * np.pi * y)
    img[(x - 0.35) ** 2 + (y - 0.4) ** 2 < 0.04] = 0.85
    img[(x > 0.6) & (x < 0.9) & (y > 0.55) & (y < 0.8)] = 0.1
    return img


@pytest.mark.parametrize("sigma", [0.02, 0.05, 0.08, 0.12, 0.16, 0.20])
def test_mad_sigma_estimate_within_10_percent_on_synthetic_image(sigma):
    noisy = add_awgn(_piecewise_smooth_image(), sigma, seed=0)
    assert estimate_sigma_mad(noisy) == pytest.approx(sigma, rel=0.10)


@pytest.mark.parametrize("sigma", [0.05, 0.08, 0.12, 0.16, 0.20])
def test_mad_sigma_estimate_within_10_percent_on_photo(gray_image, sigma):
    noisy = add_awgn(gray_image, sigma, seed=0)
    assert estimate_sigma_mad(noisy) == pytest.approx(sigma, rel=0.10)


def test_mad_sigma_estimate_is_biased_upwards_at_low_noise_on_textured_photo(gray_image):
    # Known limitation: texture and the photo's own noise leak into the HH subband.
    # At sigma = 0.02 the estimate on "camera" is about 25 % too high.
    est = estimate_sigma_mad(add_awgn(gray_image, 0.02, seed=0))
    assert 0.02 < est < 0.02 * 1.35


def test_mad_sigma_estimate_per_channel(color_image):
    noisy = add_awgn(color_image, 0.05, seed=0)
    est = estimate_sigma_mad(noisy)
    assert est.shape == (3,)
    np.testing.assert_allclose(est, 0.05, rtol=0.10)


def test_awgn_statistics():
    noise = add_awgn(np.zeros((400, 400)), 0.08, seed=1)
    assert noise.mean() == pytest.approx(0.0, abs=1e-3)
    assert noise.std() == pytest.approx(0.08, rel=0.01)


def test_awgn_clip_keeps_range(gray_image):
    noisy = add_awgn(gray_image, 0.2, seed=0, clip=True)
    assert noisy.min() >= 0.0 and noisy.max() <= 1.0


@pytest.mark.parametrize("level", [0.05, 0.2, 0.5, 0.9])
def test_poisson_gaussian_mean_and_variance(level):
    a, b = ISO_PRESETS["ISO3200"]
    noisy = add_poisson_gaussian(np.full((500, 500), level), a, b, seed=2)
    assert noisy.mean() == pytest.approx(level, rel=0.01)
    assert noisy.var() == pytest.approx(a * level + b, rel=0.03)


def test_noise_level_function_fit_recovers_parameters():
    a, b = ISO_PRESETS["ISO6400"]
    ramp = np.tile(np.linspace(0.0, 1.0, 1000), (300, 1))
    noisy = add_poisson_gaussian(ramp, a, b, seed=3)
    centers, variances, counts = noise_level_curve(ramp, noisy, n_bins=20)
    a_hat, b_hat = fit_noise_level_function(centers, variances, counts)
    assert a_hat == pytest.approx(a, rel=0.05)
    assert b_hat == pytest.approx(b, rel=0.25)


def test_chroma_noise_has_requested_sigmas(color_image):
    noisy = add_chroma_noise(color_image, sigma_luma=0.02, sigma_chroma=0.08, seed=4)
    resid = rgb_to_ycbcr(noisy) - rgb_to_ycbcr(color_image)
    np.testing.assert_allclose(resid.reshape(-1, 3).std(axis=0), [0.02, 0.08, 0.08], rtol=0.02)


@pytest.mark.parametrize(
    "make",
    [
        lambda img, s: add_awgn(img, 0.1, seed=s),
        lambda img, s: add_poisson_gaussian(img, 0.01, 1e-4, seed=s),
        lambda img, s: add_chroma_noise(img, 0.02, 0.08, seed=s),
    ],
)
def test_noise_is_reproducible_with_seed(color_image, make):
    np.testing.assert_array_equal(make(color_image, 7), make(color_image, 7))
    assert not np.array_equal(make(color_image, 7), make(color_image, 8))


# ---------------------------------------------------------------- single-image NLF, camera pipeline, data


def test_nlf_from_flat_patches_on_flat_ramp():
    from denoise.noise import estimate_nlf_patches

    a, b = ISO_PRESETS["ISO3200"]
    ramp = np.tile(np.linspace(0.05, 0.95, 512), (512, 1))
    m, v, _ = estimate_nlf_patches(add_poisson_gaussian(ramp, a, b, seed=5))
    np.testing.assert_allclose(v, a * m + b, rtol=0.15)


def test_demosaic_preserves_constant_color():
    from denoise.noise import _bayer_masks, demosaic_bilinear

    color = np.array([0.2, 0.5, 0.7])
    mosaic = (np.ones((32, 32, 3)) * color * _bayer_masks((32, 32))).sum(axis=-1)
    np.testing.assert_allclose(demosaic_bilinear(mosaic), np.ones((32, 32, 3)) * color, atol=1e-12)


def test_camera_pipeline_shapes_and_chroma_noise(color_image):
    from denoise.noise import simulate_camera_pipeline

    noisy, ref = simulate_camera_pipeline(color_image, *ISO_PRESETS["ISO3200"], seed=0, jpeg_quality=None)
    assert noisy.shape == ref.shape == color_image.shape
    resid = (rgb_to_ycbcr(noisy) - rgb_to_ycbcr(ref)).reshape(-1, 3).std(axis=0)
    assert resid[1] > resid[0] and resid[2] > resid[0]  # color matrix amplifies chroma noise
    again, _ = simulate_camera_pipeline(color_image, *ISO_PRESETS["ISO3200"], seed=0, jpeg_quality=None)
    np.testing.assert_array_equal(noisy, again)


def test_list_real_photos(tmp_path):
    from PIL import Image

    from denoise.datasets import list_real_photos, load_photo, pseudo_ground_truth

    img = Image.fromarray(np.full((8, 8, 3), 128, dtype=np.uint8))
    img.save(tmp_path / "single.jpg")
    (tmp_path / "burst").mkdir()
    for i in range(3):
        img.save(tmp_path / "burst" / f"f{i}.png")
    (tmp_path / "pair").mkdir()
    img.save(tmp_path / "pair" / "shot_real.jpg")
    img.save(tmp_path / "pair" / "shot_mean.jpg")
    (tmp_path / "lonely").mkdir()
    img.save(tmp_path / "lonely" / "one.jpg")  # one frame, no reference: not a scene
    (tmp_path / "notes.txt").write_text("ignored")
    singles, scenes = list_real_photos(tmp_path)
    assert [p.name for p in singles] == ["single.jpg"]
    assert sorted(scenes) == ["burst", "pair"]
    assert len(scenes["burst"]["frames"]) == 3 and scenes["burst"]["reference"] is None
    assert [p.name for p in scenes["pair"]["frames"]] == ["shot_real.jpg"]
    assert scenes["pair"]["reference"].name == "shot_mean.jpg"
    loaded = load_photo(scenes["burst"]["frames"][0])
    assert loaded.shape == (8, 8, 3) and abs(loaded.mean() - 128 / 255) < 1e-9
    assert list_real_photos(tmp_path / "missing") == ([], {})


def test_leave_one_out_pseudo_ground_truth():
    from denoise.datasets import pseudo_ground_truth

    rng = np.random.default_rng(0)
    clean = np.full((64, 64), 0.5)
    frames = [clean + rng.normal(0, 0.1, clean.shape) for _ in range(17)]
    ref = pseudo_ground_truth(frames, 0)
    np.testing.assert_allclose(ref, np.mean(frames[1:], axis=0))
    # noise of the average of N - 1 = 16 frames: 0.1 / 4
    assert (ref - clean).std() == pytest.approx(0.1 / 4, rel=0.05)
    assert abs(np.corrcoef((ref - clean).ravel(), (frames[0] - clean).ravel())[0, 1]) < 0.05


def test_parse_polyu_name():
    from denoise.datasets import parse_polyu_name

    info = parse_polyu_name("Canon5D2_5_160_3200_chair_11")
    assert info["camera"] == "Canon5D2" and info["iso"] == 3200 and info["subject"] == "chair"


@pytest.mark.parametrize("sigma", [0.02, 0.05, 0.1])
def test_flat_patch_sigma_estimate_on_white_noise(color_image, sigma):
    from denoise.noise import estimate_sigma_flat

    est = estimate_sigma_flat(add_awgn(color_image, sigma, seed=0))
    np.testing.assert_allclose(est, sigma, rtol=0.15)


def test_flat_patch_estimate_sees_correlated_noise_better_than_mad(color_image):
    from denoise.noise import estimate_sigma_flat, simulate_camera_pipeline

    noisy, ref = simulate_camera_pipeline(color_image, *ISO_PRESETS["ISO3200"], seed=0, jpeg_quality=None)
    true = (noisy - ref).reshape(-1, 3).std(axis=0)
    flat, mad = estimate_sigma_flat(noisy), estimate_sigma_mad(noisy)
    assert np.all(np.abs(flat / true - 1) < np.abs(mad / true - 1))
