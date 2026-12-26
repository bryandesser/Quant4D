"""Unit tests for callbacks.compute.disk_fit: centring a circle on a (weak, uneven) diffraction disk."""
import numpy as np
import pytest

from quant4d.callbacks.compute.disk_fit import detector_area, fit_disk

NY, NX = 120, 150                       # non-square, so x/y swaps show up
YY, XX = np.mgrid[0:NY, 0:NX].astype(float)
BEAM = (70.3, 61.6)


def disk(c, r, soft=0.7):
    return 0.5 * (1 - np.tanh((np.hypot(XX - c[0], YY - c[1]) - r) / soft))


def tilt(c, r, angle=0.6):
    """Brightness falling to a fifth across a disk."""
    u = ((XX - c[0]) * np.cos(angle) + (YY - c[1]) * np.sin(angle)) / r
    return np.clip(0.6 + 0.4 * u, 0.05, None)


def pattern(c, r, spot=50.0, beam=1e5, background=15.0, uneven=True, seed=0):
    s = disk(c, r) * (tilt(c, r) if uneven else 1)
    lam = beam * disk(BEAM, r) + spot * s + background
    return np.random.default_rng(seed).poisson(lam).astype(float)


def off(fit, c):
    return float(np.hypot(*(fit.center - np.asarray(c))))


@pytest.mark.parametrize("r", [3.0, 5.0, 8.0, 12.0])
@pytest.mark.parametrize("uneven", [False, True])
def test_weak_disk_next_to_a_strong_beam(r, uneven):
    c = (112.4, 33.7)
    fit = fit_disk(pattern(c, r, uneven=uneven), np.add(c, [0.5 * r, -0.4 * r]), r)
    assert fit.found and off(fit, c) < 0.8
    assert fit.radius == pytest.approx(r, abs=0.12 * r)


@pytest.mark.parametrize("factor", [1e-4, 1.0, 1e4])
def test_scale_does_not_matter(factor):
    c = (112.4, 33.7)
    fit = fit_disk(pattern(c, 6.0) * factor, np.add(c, 2), 6.0)
    assert fit.found and off(fit, c) < 0.8


def test_dark_subtracted_pattern_may_be_negative():
    c = (112.4, 33.7)
    fit = fit_disk(pattern(c, 6.0) - 40.0, np.add(c, 2), 6.0)
    assert fit.found and off(fit, c) < 0.8


def test_empty_background_is_refused():
    for seed in range(20):
        image = pattern((400, 400), 6.0, spot=0, seed=seed)
        assert not fit_disk(image, (112.0, 33.0), 6.0).found
    smooth = 100 * np.exp(-np.hypot(XX - BEAM[0], YY - BEAM[1]) / 25) + 1e5 * disk(BEAM, 6)
    assert not fit_disk(smooth, (112.0, 33.0), 6.0).found              # noise-free skirt of the beam
    assert not fit_disk(np.zeros((NY, NX)), (50, 50), 6.0).found
    assert not fit_disk(np.full((NY, NX), 7.0), (50, 50), 6.0).found


def test_dead_hot_and_nan_pixels_on_the_disk():
    c = (112.4, 33.7)
    clean = pattern(c, 5.0, spot=200)
    bad = clean.copy()
    bad[30, 113] = bad[31, 113] = bad[36, 108] = 0          # a pair and a single dead pixel
    bad[29, 110] = np.nan
    bad[38, 114] = 1e6
    fit = fit_disk(bad, np.add(c, 1.5), 5.0)
    assert fit.found and off(fit, c) < 0.8
    assert np.hypot(*(fit.center - fit_disk(clean, np.add(c, 1.5), 5.0).center)) < 0.4


def test_round_detector_edge_is_not_a_disk_edge():
    yy, xx = np.mgrid[0:NY, 0:NY]
    c, middle = (107.0, 36.0), (59.5, 59.5)
    lam = 60 + 200 * 0.5 * (1 - np.tanh((np.hypot(xx - c[0], yy - c[1]) - 6) / 0.7))
    image = np.random.default_rng(0).poisson(lam).astype(float)
    image[np.hypot(xx - middle[0], yy - middle[1]) > 56] = 0        # 3 px beyond the disk's centre
    area = detector_area(image)
    assert not area[0, 0] and area[60, 60] and 0.6 < area.mean() < 0.8
    fit = fit_disk(image, np.add(c, [-1.5, 1.0]), 6.0)
    assert fit.found and off(fit, c) < 1.0


def test_mostly_off_the_detector_is_refused():
    c = (NX + 1.0, 60.0)                                        # the centre is outside
    assert not fit_disk(pattern(c, 8.0, spot=200, uneven=False), (NX - 2.0, 60.0), 8.0).found


def test_sparse_zeros_are_data():
    image = np.random.default_rng(0).poisson(0.2, (NY, NX)).astype(float)
    assert detector_area(image).all()
    assert detector_area(np.random.default_rng(0).poisson(1.0, (NY, NX))).all()


def test_thresholded_background_is_data():
    c = (112.4, 33.7)
    image = np.maximum(pattern(c, 6.0, spot=200, background=60, uneven=False) - 120, 0)       # zero around the disks
    fit = fit_disk(image, np.add(c, 1.5), 6.0)
    assert fit.found and off(fit, c) < 0.8


def test_edge_of_the_pattern():
    c = (147.0, 60.0)                                           # about a third of the disk is outside
    fit = fit_disk(pattern(c, 8.0, spot=200, uneven=False), (145.0, 61.0), 8.0)
    assert fit.found and off(fit, c) < 0.8
    assert not fit_disk(pattern(c, 8.0), (400.0, 60.0), 8.0).found
    assert not fit_disk(pattern(c, 8.0), (-3.0, -3.0), 8.0).found


def test_bright_neighbour():
    c = (112.4, 33.7)
    lam = 50 * disk(c, 6) + 50000 * disk((112.4, 33.7 + 16), 6) + 10
    fit = fit_disk(np.random.default_rng(1).poisson(lam), np.add(c, [1, 2]), 6.0)
    assert fit.found and off(fit, c) < 0.8


@pytest.mark.parametrize("guess", [3.6, 5.0, 8.0, 14.0])
def test_adapt_finds_the_radius_from_a_poor_guess(guess):
    c = (112.4, 33.7)
    image = pattern(c, 8.0, spot=500, uneven=False)
    fit = fit_disk(image, np.add(c, 1), guess, adapt=True)
    assert fit.found and off(fit, c) < 0.5 and fit.radius == pytest.approx(8.0, abs=0.5)


def test_bad_input_is_refused():
    image = pattern((60, 60), 5.0)
    for near, radius in (((np.nan, 5), 5.0), ((60, 60), 0.0), ((60, 60), np.nan)):
        assert not fit_disk(image, near, radius).found
    assert not fit_disk(np.full((NY, NX), np.nan), (60, 60), 5.0).found


@pytest.mark.parametrize("adapt", [False, True])
def test_sparse_counts_without_a_disk_are_refused(adapt):
    for seed in range(15):              # most pixels zero: the median noise alone would be 0
        image = np.random.default_rng(seed).poisson(0.2, (96, 96))
        assert not fit_disk(image, (48, 48), 6.0, adapt=adapt).found


def test_sparse_disk_is_found():
    c = (62.4, 58.3)
    image = np.random.default_rng(0).poisson(0.1 + 2 * disk(c, 8.0))
    fit = fit_disk(image, np.add(c, 2), 8.0)
    assert fit.found and off(fit, c) < 1.0


@pytest.mark.parametrize("value", [0, -1, 2**32 - 1])
@pytest.mark.parametrize("width", [1, 2, 3])
def test_detector_gaps_are_left_out(value, width):
    c = (112.4, 33.7)
    for spot in (900, 0):
        for transpose in (False, True):
            image = pattern(c, 6.0, spot=spot, beam=0, background=300, uneven=False)
            image[:, 115:115 + width] = value
            point = np.add(c, [1, -1])
            fit = fit_disk(image.T if transpose else image, point[::-1] if transpose else point, 6.0)
            assert fit.found == bool(spot)
            if spot:
                assert off(fit, c[::-1] if transpose else c) < 0.8


def test_straight_edge_is_refused():
    level = np.where(XX < 112, 1000.0, 30.0)
    for seed in range(15):
        image = np.random.default_rng(seed).poisson(level)
        assert not fit_disk(image, (110.0 + seed % 5, 60.0), 6.0).found


@pytest.mark.parametrize("r", [30.0, 60.0])
def test_large_disk_is_centred_to_a_fraction_of_a_pixel(r):
    yy, xx = np.mgrid[0:200, 0:200]
    c = (101.3, 98.6)
    image = np.random.default_rng(0).poisson(20 + 1000.0 * (np.hypot(xx - c[0], yy - c[1]) < r))
    fit = fit_disk(image, np.add(c, [0.2 * r, -0.1 * r]), 1.1 * r)
    assert fit.found and off(fit, c) < 0.3 and fit.radius == pytest.approx(r, abs=0.5)
