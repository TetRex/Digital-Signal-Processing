import numpy as np
import pytest

from denoise.noise import ISO_PRESETS, add_poisson_gaussian
from denoise.vst import (
    estimate_poisson_gaussian,
    gat_denoise,
    gat_forward,
    gat_inverse_algebraic,
    gat_inverse_unbiased,
)


@pytest.mark.parametrize("iso", ["ISO800", "ISO3200", "ISO12800"])
@pytest.mark.parametrize("counts", [10, 30, 300])
def test_gat_stabilizes_variance_to_one(iso, counts):
    """Above about 10 photons (x / a) the transformed noise has unit variance within 5 %."""
    a, b = ISO_PRESETS[iso]
    y = add_poisson_gaussian(np.full(200_000, min(counts * a, 1.0)), a, b, seed=1)
    assert gat_forward(y, a, b).var() == pytest.approx(1.0, abs=0.05)


def test_gat_stabilization_degrades_at_very_low_counts():
    # Known limitation: at about 3 photons the variance is not stabilized as well (here about +7 %).
    a, b = ISO_PRESETS["ISO12800"]
    v = gat_forward(add_poisson_gaussian(np.full(200_000, 3 * a), a, b, seed=1), a, b).var()
    assert 1.03 < v < 1.15


def test_algebraic_inverse_is_exact_inverse():
    a, b = 0.01, 1e-4
    y = np.linspace(0, 1, 101)
    np.testing.assert_allclose(gat_inverse_algebraic(gat_forward(y, a, b), a, b), y, atol=1e-12)


@pytest.mark.parametrize("counts", [1.0, 3.0, 10.0, 50.0])
def test_unbiased_inverse_removes_the_bias(counts):
    """Monte Carlo: applying the inverse to E[f(y)] must give back x (the definition of an unbiased inverse)."""
    a, b = 0.01, 1e-6
    x = counts * a
    y = add_poisson_gaussian(np.full(400_000, x), a, b, seed=2)
    d = gat_forward(y, a, b).mean()
    unbiased, algebraic = gat_inverse_unbiased(d, a, b), gat_inverse_algebraic(d, a, b)
    assert unbiased == pytest.approx(x, rel=0.03, abs=0.03 * a)
    if counts <= 3:
        # at low counts the algebraic inverse is clearly biased (downwards)
        assert abs(algebraic - x) > 3 * abs(unbiased - x)


def test_estimate_poisson_gaussian_on_ramp():
    a, b = ISO_PRESETS["ISO6400"]
    ramp = np.tile(np.linspace(0.02, 0.98, 512), (512, 1))
    a_hat, b_hat = estimate_poisson_gaussian(add_poisson_gaussian(ramp, a, b, seed=3))
    assert a_hat == pytest.approx(a, rel=0.15)


def test_gat_denoise_identity_denoiser_round_trip():
    a, b = ISO_PRESETS["ISO3200"]
    y = np.random.default_rng(0).random((32, 32))
    out = gat_denoise(y, a, b, lambda z, s: z, inverse="algebraic")
    np.testing.assert_allclose(out, y, atol=1e-12)


def test_unbiased_inverse_is_finite_and_monotonic_for_small_inputs():
    a, b = ISO_PRESETS["ISO12800"]
    z = np.linspace(-1.0, 6.0, 701)
    x = gat_inverse_unbiased(z, a, b)
    assert np.all(np.isfinite(x)) and np.all(x >= 0)
    assert np.all(np.diff(x) >= -1e-12)
    assert x.max() < 1.0  # z = 6 is about 9 photons, far below full scale
