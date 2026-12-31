"""
Per-ring moments for CoM (compute.ring_moments / com_from_rings) and ring integrals done in blocks
of rings (large detectors).
"""
import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute import annular

NFR, NPY, NPX = 30, 14, 17
CENTER = (8.3, 6.1)


@pytest.fixture()
def data():
    return np.random.default_rng(5).random((NFR, NPY * NPX), dtype=np.float32)


@pytest.fixture()
def k():
    return compute.radial_index((NPY, NPX), CENTER, 1.5)


@pytest.mark.parametrize("ri, ro", [(0, 0), (0, 1), (0, 3), (2, 5), (1, 7)])
def test_com_from_rings_matches_center_of_mass(data, k, ri, ro):
    rings = compute.ring_integrals(data, k)
    mx, my = compute.ring_moments(data, k, CENTER)
    fx, fy = compute.com_from_rings(rings, mx, my, ri, ro)
    ex, ey = compute.center_of_mass(data, compute.annular_mask(k, ri, ro), CENTER)
    np.testing.assert_allclose(fx, ex, rtol=1e-4, atol=1e-5)
    np.testing.assert_allclose(fy, ey, rtol=1e-4, atol=1e-5)


def test_frames_without_counts_give_zero(k):
    d = np.zeros((3, NPY * NPX), np.float32)
    rings = compute.ring_integrals(d, k)
    fx, fy = compute.com_from_rings(rings, *compute.ring_moments(d, k, CENTER), 0, 4)
    assert np.all(fx == 0) and np.all(fy == 0)


def test_ring_moments_bytes(k):
    assert compute.ring_moments_bytes(NFR, k) == NFR * 2 * (int(k.max()) + 1) * 4


@pytest.mark.parametrize("block_bytes", [NPY * NPX * 4 * 1, NPY * NPX * 4 * 3])
def test_blocks_of_rings_give_the_same_results(data, k, monkeypatch, block_bytes):
    whole = compute.ring_integrals(data, k)
    mx0, my0 = compute.ring_moments(data, k, CENTER)
    monkeypatch.setattr(annular, "WEIGHT_BYTES", block_bytes)        # one or a few rings per block
    np.testing.assert_allclose(compute.ring_integrals(data, k), whole, rtol=1e-6)
    mx, my = compute.ring_moments(data, k, CENTER)
    # float32 sums in another order: compare to the size of the values (some partly cancel)
    np.testing.assert_allclose(mx, mx0, rtol=1e-5, atol=1e-5 * np.abs(mx0).max())
    np.testing.assert_allclose(my, my0, rtol=1e-5, atol=1e-5 * np.abs(my0).max())


def test_ring_integrals_match_the_one_hot_matrix(data, k):
    np.testing.assert_allclose(compute.ring_integrals(data, k), data @ compute.ring_matrix(k), rtol=1e-6)
