"""The lattice fit behind "Fit Lattice", on simulated patterns."""
import numpy as np
import pytest

from quant4d.callbacks.compute import fit_lattice

O, A, B, R = np.array([63.3, 60.6]), np.array([18.2, 2.1]), np.array([-3.4, 19.3]), 6.0


def pattern(seed=0, beam=5e4, spot=200.0, absent=0.2, background=5.0):
    """Unevenly bright disks of random strength around the transmitted beam, some of them absent."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:128, 0:128].astype(float)
    image = np.full(xx.shape, background)
    for i in range(-6, 7):
        for j in range(-6, 7):
            c = O + i * A + j * B
            height = beam if i == j == 0 else spot * rng.uniform(0.2, 1.5) * (rng.random() > absent)
            uneven = np.clip(1 + rng.uniform(-0.6, 0.6) * (xx - c[0]) / R, 0, None)
            image += height * uneven * 0.5 * (1 - np.tanh((np.hypot(xx - c[0], yy - c[1]) - R) / 0.6))
    return rng.poisson(image).astype(float)


def check(fit, tol=0.12):
    assert fit.found
    np.testing.assert_allclose([fit.origin, fit.a, fit.b], [O, A, B], atol=tol)


@pytest.mark.parametrize("seed", range(3))
def test_a_rough_start_is_enough(seed):
    fit = fit_lattice(pattern(seed), O, O + A + [2, -2], O + B + [-2.5, 1], R)
    check(fit)
    assert 20 < len(fit.disks) <= fit.looked and fit.rms < 0.4
    ij, xy = fit.disks[:, :2], fit.disks[:, 2:]
    np.testing.assert_allclose(xy, O + ij @ np.array([A, B]), atol=1)


def test_the_beam_centre_may_be_off():
    start = O + [2.5, -2]
    check(fit_lattice(pattern(), start, start + A, start + B, R))


def test_most_disks_absent():
    check(fit_lattice(pattern(3, absent=0.7), O, O + A + [1, 1], O + B + [-1, 1], R))


def test_beam_stop_dead_lines_and_nan():
    image = pattern()
    image[56:66, :70] = 0
    image[30:32] = np.nan
    image[:, 100:102] = -1
    check(fit_lattice(image, O, O + A + [1, 1], O + B + [-1, 1], R))


def test_scale_does_not_matter():
    check(fit_lattice(pattern() * 1e-4, O, O + A + [1, 1], O + B + [-1, 1], R))


@pytest.mark.parametrize("background", [0.01, 20.0])
def test_no_lattice_around_the_beam_alone(background):
    fit = fit_lattice(pattern(spot=0, background=background), O, O + A, O + B, R)
    assert not fit.found
    np.testing.assert_allclose([fit.origin, fit.a, fit.b], [O, A, B])


def test_vectors_a_fraction_of_the_true_ones_are_refused():
    assert not fit_lattice(pattern(absent=0), O, O + A / 2, O + B / 2, R).found


def test_impossible_starts_are_refused():
    image = pattern()
    for p1, p2 in ((O + A, O + 2 * A), (O, O + B), (O + [1, 0], O + [0, 1]), (O + [np.nan, 0], O + B)):
        assert not fit_lattice(image, O, p1, p2, R).found
    assert not fit_lattice(image, O, O + A, O + B, 0).found
    assert not fit_lattice(image, O + 500, O + 500 + A, O + 500 + B, R).found
    assert not fit_lattice(image[0], O, O + A, O + B, R).found


@pytest.mark.parametrize("seed", range(5))
def test_a_diffuse_ring_is_no_lattice(seed):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:128, 0:128]
    d = np.hypot(xx - O[0], yy - O[1])
    image = rng.poisson(5e4 * 0.5 * (1 - np.tanh((d - 8) / 0.6)) + 150 * np.exp(-(d - 25) ** 2 / 32) + 5)
    for turn in np.radians([10, 40, 70]):
        p1, p2 = (O + 25 * np.array([np.cos(t), np.sin(t)]) for t in (turn, turn + np.pi / 3))
        assert not fit_lattice(image, O, p1, p2, 8).found


@pytest.mark.parametrize("angle", range(0, 360, 60))
def test_close_disks_from_a_start_most_of_a_radius_off(angle):
    """The errors of the two points add up at a + b and a - b, beyond half the spacing."""
    a, b, r = np.array([25, 1]), np.array([-1, 25]), 10
    yy, xx = np.mgrid[0:128, 0:128]
    image = np.full(xx.shape, 5.0)
    for i in range(-3, 4):
        for j in range(-3, 4):
            c = O + i * a + j * b
            image += (5e4 if i == j == 0 else 300) * 0.5 * (1 - np.tanh((np.hypot(xx - c[0], yy - c[1]) - r) / 0.6))
    off = 0.8 * r * np.array([np.cos(np.radians(angle)), np.sin(np.radians(angle))])
    fit = fit_lattice(np.random.default_rng(0).poisson(image), O, O + a + off, O + b - off, r)
    assert fit.found
    np.testing.assert_allclose([fit.a, fit.b], [a, b], atol=0.1)
