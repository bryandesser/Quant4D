"""
Fitting the transmitted beam's position over the scan (compute.fit_beam) and detectors that follow it
(compute.follow_*).  Simulated scans with a known beam position; the followed detectors are compared with
a calculation frame by frame.
"""
import json
import tracemalloc

import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute import backend, beam

DEVICES = [None]
try:
    import torch
    DEVICES += ["cpu"] + (["cuda:0"] if torch.cuda.is_available() else [])
except (ImportError, OSError):
    pass


# ---------------------------------------------------------------------------
# Simulated scans
# ---------------------------------------------------------------------------
def simulate(scan=(32, 32), det=(48, 52), radius=6.0, dose=100.0, background=0.3, slope_x=(2.0, 0.6),
             slope_y=(-0.8, 1.6), curve=0.0, deflection=0.0, vacuum=0, seed=0):
    """``(data, offsets)``: Poisson patterns of a soft disc on a broad background whose centre moves by
    ``slope_x`` (along the scan's columns, rows) in x and ``slope_y`` in y over the whole scan."""
    rng = np.random.default_rng(seed)
    (ny, nx), (npy, npx) = scan, det
    ry, rx = np.mgrid[0:ny, 0:nx]
    u, v = rx / max(nx - 1, 1) - 0.5, ry / max(ny - 1, 1) - 0.5
    off = np.stack([slope_x[0] * u + slope_x[1] * v + curve * 2 * u * u,
                    slope_y[0] * u + slope_y[1] * v + curve * 2 * v * v], axis=-1)
    off -= off.mean(axis=(0, 1))
    atoms = deflection * np.stack([np.sin(2 * np.pi * rx / 7.3), np.sin(2 * np.pi * ry / 7.3)], axis=-1)
    atoms[rx < vacuum] = 0
    c = (off + atoms).reshape(-1, 2) + (npx / 2 - 0.3, npy / 2 + 0.2)
    data = np.empty((ny * nx, npy * npx), np.float32)
    yy, xx = np.mgrid[0:npy, 0:npx]
    for f in range(ny * nx):
        r = np.hypot(xx - c[f, 0], yy - c[f, 1])
        disc, broad = np.clip((radius - r) / 1.2 + 0.5, 0, 1), np.exp(-r ** 2 / (2 * (1.7 * radius) ** 2))
        data[f] = (dose * ((1 - background) * disc / disc.sum() + background * broad / broad.sum())).ravel()
    return rng.poisson(data).astype(np.float32), off.reshape(-1, 2)


def rms(offsets):
    return float(np.sqrt((np.asarray(offsets) ** 2).sum(axis=-1).mean()))


SCAN, DET, RADIUS = (32, 32), (48, 52), 6.0


@pytest.fixture(scope="module")
def ordinary():
    return simulate(deflection=0.3)


# ---------------------------------------------------------------------------
# The fit
# ---------------------------------------------------------------------------
def test_known_descan_is_recovered(ordinary):
    data, off = ordinary
    fit = compute.fit_beam(data, SCAN, DET, RADIUS)
    assert fit.good and not fit.curved and fit.bad_pixels == 0
    assert rms(fit.offsets() - off) < 0.05
    assert fit.movement == pytest.approx(rms(off), abs=0.05)
    assert rms(fit.offsets() - off) < 3 * fit.uncertainty
    np.testing.assert_allclose(fit.center, (DET[1] / 2 - 0.3, DET[0] / 2 + 0.2), atol=0.05)
    np.testing.assert_allclose(fit.offsets().mean(axis=0), 0, atol=1e-12)
    # the maps line up with the blocks
    shape = (len(fit.edges_y) - 1, len(fit.edges_x) - 1)
    assert fit.measured.shape == fit.residual.shape == shape + (2,) and fit.used.shape == shape
    assert fit.edges_y[0] == fit.edges_x[0] == 0 and (fit.edges_y[-1], fit.edges_x[-1]) == SCAN
    assert np.nanstd(fit.residual) < 0.3


def test_low_signal_uses_larger_blocks():
    """About one electron per pattern: single patterns say nothing, blocks of them do."""
    data, off = simulate(scan=(64, 64), dose=1.0, seed=1)
    fit = compute.fit_beam(data, (64, 64), DET, RADIUS)
    assert fit.good and min(fit.block) >= 8
    assert rms(fit.offsets() - off) < rms(off) / 3


@pytest.mark.parametrize("seed", range(4))
def test_too_little_signal_is_not_accepted(seed):
    data, _ = simulate(scan=(16, 16), dose=0.3, seed=seed)
    assert not compute.fit_beam(data, (16, 16), DET, RADIUS).good


def test_no_descan_is_not_accepted():
    data, _ = simulate(scan=(48, 48), slope_x=(0, 0), slope_y=(0, 0), dose=300, deflection=0.3)
    fit = compute.fit_beam(data, (48, 48), DET, RADIUS)
    assert fit.status == "still" and "hardly" in fit.message


@pytest.mark.parametrize("make", [
    lambda rng, shape: np.zeros(shape, np.float32),
    lambda rng, shape: np.full(shape, 7, np.uint16),
    lambda rng, shape: rng.normal(size=shape).astype(np.float32),
    lambda rng, shape: np.full(shape, np.nan, np.float32),
], ids=["zero", "flat", "noise", "nan"])
def test_data_without_a_beam_are_declined(make):
    data = make(np.random.default_rng(0), (256, DET[0] * DET[1]))
    fit = compute.fit_beam(data, (16, 16), DET, RADIUS)
    assert fit.status == "poor" and fit.message


@pytest.mark.parametrize("gain, offset", [(1.0, -3.0), (1e-6, 0.0), (250.0, 1e4)])
def test_units_and_offset_of_the_data_do_not_matter(ordinary, gain, offset):
    data, _ = ordinary
    expected = compute.fit_beam(data, SCAN, DET, RADIUS)
    fit = compute.fit_beam(data * np.float32(gain) + np.float32(offset), SCAN, DET, RADIUS)
    assert fit.good and fit.block == expected.block
    np.testing.assert_allclose(fit.offsets(), expected.offsets(), atol=2e-3)


@pytest.mark.parametrize("dtype", [np.uint8, ">u2", np.int32, np.float64])
def test_every_kind_of_number(ordinary, dtype):
    data, _ = ordinary
    fit = compute.fit_beam(data.astype(dtype), SCAN, DET, RADIUS)
    np.testing.assert_allclose(fit.offsets(), compute.fit_beam(data, SCAN, DET, RADIUS).offsets(), atol=1e-4)


def test_bad_pixels_are_replaced(ordinary):
    data, off = ordinary
    data = data.copy()
    cy, cx = DET[0] // 2, DET[1] // 2
    for y, x in ((cy, cx + 5), (cy + 2, cx + 5), (cy - 14, cx + 3)):         # two on the edge of the disc
        data[:, y * DET[1] + x] += 5
    data[:, (cy - 1) * DET[1] + cx + 3] = np.nan
    fit = compute.fit_beam(data, SCAN, DET, RADIUS)
    assert fit.good and fit.bad_pixels == 4
    assert rms(fit.offsets() - off) < 0.06


def test_a_few_lost_patterns_do_not_matter(ordinary):
    data, off = ordinary
    data = data.reshape(*SCAN, *DET).copy()
    data[2:9, 3:12] = np.roll(data[2:9, 3:12], 5, axis=-1)        # the beam jumps for a while
    data[20:23, 20:30] = 0
    fit = compute.fit_beam(data.reshape(-1, DET[0] * DET[1]), SCAN, DET, RADIUS)
    assert fit.good and rms(fit.offsets() - off) < 0.08
    assert not fit.used.all()


def test_curved_descan():
    data, off = simulate(curve=3.0, seed=2)
    plane = compute.fit_beam(data, SCAN, DET, RADIUS)
    assert plane.curved
    parabola = compute.fit_beam(data, SCAN, DET, RADIUS, model="parabola")
    assert parabola.good and not parabola.curved
    assert rms(parabola.offsets() - off) < 0.06 < rms(plane.offsets() - off)


# -- positions that are no descan -------------------------------------------------
def _discs(centers, weights=1.0, radius=RADIUS, det=DET):
    """Discs of the relative intensity *weights* at *centers* ``(n_frames, 2)``."""
    y, x = np.mgrid[:det[0], :det[1]]
    centers = np.asarray(centers, float)
    r = np.sqrt((x - centers[:, 0, None, None]) ** 2 + (y - centers[:, 1, None, None]) ** 2)
    return np.clip(radius - r + 0.5, 0, 1) * np.reshape(weights, (-1, 1, 1))


def _counts(images, dose=100.0, seed=0):
    images = images * dose / images.sum(axis=(1, 2)).mean()
    return np.random.default_rng(seed).poisson(images).reshape(len(images), -1).astype(np.float32)


@pytest.mark.parametrize("model", ["plane", "parabola"])
@pytest.mark.parametrize("distance, boundary, direct", [(8, 0.25, 0), (10, 0.5, 0.3), (14, 0.5, 0.3), (14, 0.25, 0)])
def test_a_bragg_disc_is_no_descan(model, distance, boundary, direct):
    """In part of the scan a Bragg disc is brighter than the direct beam: the position jumps."""
    grain = np.tile(np.arange(32) > boundary * 32, 32)
    beam = np.tile((25.7, 24.2), (1024, 1))
    images = _discs(beam, np.where(grain, direct, 1.0)) + _discs(beam + (distance, 3), grain)
    fit = compute.fit_beam(_counts(images), SCAN, DET, RADIUS, model=model)
    assert not fit.good, fit.message


@pytest.mark.parametrize("model, most", [("plane", 0), ("parabola", 3)])
def test_grains_are_no_descan(model, most):
    """Grains that shift the disc's intensity by about 0.4 px each: the surface is not known well."""
    accepted = 0
    y, x = np.mgrid[:DET[0], :DET[1]]
    ry, rx = np.mgrid[:32, :32]
    for seed in range(12):
        rng = np.random.default_rng(seed)
        sites = rng.random((5, 2)) * 32
        grain = np.argmin((ry[..., None] - sites[:, 0]) ** 2 + (rx[..., None] - sites[:, 1]) ** 2, axis=-1).ravel()
        g = rng.normal(0, 0.3, (5, 2))
        tilt = np.clip(1 + (g[:, 0, None, None] * (x - 25.7) + g[:, 1, None, None] * (y - 24.2)) / RADIUS, 0, 3)
        images = _discs(np.tile((25.7, 24.2), (5, 1))) * tilt
        accepted += compute.fit_beam(_counts(images[grain], seed=seed), SCAN, DET, RADIUS, model=model).good
    assert accepted <= most


# -- the detector -------------------------------------------------------------
@pytest.fixture(scope="module")
def on_background():
    """``(data, offsets)`` of a disc with some counts everywhere, as on a real detector."""
    _, off = simulate(slope_x=(1.5, 0.3), slope_y=(-0.4, 0.8))
    images = _discs(off + (25.7, 24.2)) * 20 + 1.0
    return np.random.default_rng(1).poisson(images).astype(np.float32), off


@pytest.mark.parametrize("where, value", [
    (np.s_[:, 22:24, 29:31], 200.0), (np.s_[:, 22:25, 34:37], 50.0), (np.s_[:, :, 28], 100.0), (np.s_[:, 27], 0.0),
    (np.s_[:, :, 24:26], 0.0), (np.s_[:, :24, 31], 0.0), (np.s_[:, :, 22:24], np.nan)],
    ids=["hot 2x2", "warm 3x3", "hot column", "dead row", "two dead columns", "half a dead column", "NaN columns"])
def test_defects_of_the_detector_are_bridged(on_background, where, value):
    data, off = on_background
    data = data.copy()
    if value > 0:
        data[where] += value
    else:
        data[where] = value
    fit = compute.fit_beam(data.reshape(len(data), -1), SCAN, DET, RADIUS)
    assert fit.good and fit.bad_pixels >= 4, (fit.message, fit.bad_pixels)
    assert rms(fit.offsets() - off) < max(0.05, 2.5 * fit.uncertainty) and fit.uncertainty < 0.2


@pytest.mark.parametrize("background", [0.0, 1.0])
@pytest.mark.parametrize("where, says", [
    (np.s_[:, :, 24:28], "gap in the detector"), (np.s_[:, 28:], "hidden"), (np.s_[:, :, 29:35], ("gap", "hidden"))],
    ids=["gap in the middle", "beam stop", "gap at the edge"])
def test_a_beam_partly_hidden_is_declined(on_background, where, says, background):
    data = np.maximum(on_background[0] - (1 - background) * 8, 0)
    data[where] = 0
    fit = compute.fit_beam(data.reshape(len(data), -1), SCAN, DET, RADIUS)
    assert fit.status == "poor" and any(s in fit.message for s in np.atleast_1d(says)), fit.message


def test_the_beam_radius_matters():
    """A disc on diffuse background that does not move: with the wrong radius the movement is measured too
    small.  That is part of the uncertainty, or the fit is declined."""
    _, off = simulate(slope_x=(1.5, 0.3), slope_y=(-0.4, 0.8))
    y, x = np.mgrid[:DET[0], :DET[1]]
    images = _discs(off + (25.7, 24.2)) * 20 + 4 * np.exp(-np.hypot(x - 25.7, y - 24.2) / 12)
    data = np.random.default_rng(2).poisson(images).reshape(len(images), -1).astype(np.float32)
    right = compute.fit_beam(data, SCAN, DET, RADIUS)
    assert right.good and rms(right.offsets() - off) < 0.06
    for radius in (4.0, 9.0, 12.0, 20.0):
        fit = compute.fit_beam(data, SCAN, DET, radius)
        assert not fit.good or rms(fit.offsets() - off) < 2.5 * fit.uncertainty, (radius, fit.message)
    assert "set the radius first" in fit.message


# -- vacuum area ------------------------------------------------------------
def _columns(n, scan=SCAN):
    return np.broadcast_to(np.arange(scan[1]) < n, scan)


def test_a_vacuum_area_is_extrapolated():
    """The specimen deflects the whole beam (a real field); only the vacuum shows the descan alone."""
    data, off = simulate(vacuum=12, seed=3)
    frames = data.reshape(*SCAN, *DET).copy()
    for x in range(12, 32):                                              # the field: 3 px in y
        frames[:, x] = np.roll(frames[:, x], round(3 * (x - 12) / 20), axis=1)
    data = frames.reshape(data.shape)
    whole = compute.fit_beam(data, SCAN, DET, RADIUS)
    fit = compute.fit_beam(data, SCAN, DET, RADIUS, region=_columns(12))
    assert fit.good and rms(fit.offsets() - off) < 0.2
    assert rms(whole.offsets() - off) > 0.6                              # takes the field for descan
    assert fit.edges_x[-1] == 12                                         # the blocks fill the area only


def test_the_uncertainty_is_that_of_the_extrapolation():
    data, _ = simulate()
    whole = compute.fit_beam(data, SCAN, DET, RADIUS)
    part = compute.fit_beam(data, SCAN, DET, RADIUS, region=_columns(10))
    assert part.uncertainty > 3 * whole.uncertainty


def test_an_area_must_be_known_better():
    """At low signal a narrow vacuum area gave fits that were accepted and wrong."""
    for seed in range(8):
        data, off = simulate(dose=3.0, seed=seed, slope_x=(0.6, 0.1), slope_y=(-0.1, 0.5))
        fit = compute.fit_beam(data, SCAN, DET, RADIUS, region=_columns(10))
        assert not fit.good or rms(fit.offsets() - off) < 2 * fit.uncertainty
        assert not fit.good or fit.uncertainty <= fit.movement / 5


def test_a_region_of_any_shape(ordinary):
    data, off = ordinary
    ry, rx = np.mgrid[0:32, 0:32]
    fit = compute.fit_beam(data, SCAN, DET, RADIUS, region=np.hypot(ry - 14, rx - 15) < 12)
    assert fit.good and rms(fit.offsets() - off) < 0.12


def test_areas_too_narrow_are_declined(ordinary):
    data, _ = ordinary
    for kw in (dict(region=_columns(2)), dict(region=_columns(5), model="parabola"),
               dict(region=np.zeros(SCAN, bool))):
        fit = compute.fit_beam(data, SCAN, DET, RADIUS, **kw)
        assert fit.status == "poor" and fit.coef is None and "area" in fit.message
    with pytest.raises(ValueError):
        fit.offsets()


# -- shapes of the scan -----------------------------------------------------
@pytest.mark.parametrize("scan", [(1, 128), (128, 1), (6, 48), (40, 12), (9, 9)])
def test_small_and_uneven_scans(scan):
    data, off = simulate(scan=scan, dose=1000, seed=4)
    fit = compute.fit_beam(data, scan, DET, RADIUS)
    assert fit.good, fit.message
    assert rms(fit.offsets() - off) < 0.15


def test_no_slope_along_two_rows():
    data, _ = simulate(scan=(2, 64), dose=1000)
    fit = compute.fit_beam(data, (2, 64), DET, RADIUS)
    assert fit.good
    assert np.all(fit.coef[[2, 3, 4, 5]] == 0)


@pytest.mark.parametrize("scan", [(1, 1), (1, 3), (2, 2), (3, 3), (1, 5)])
def test_scans_too_small_are_declined(scan):
    data, _ = simulate(scan=scan, dose=1000)
    assert compute.fit_beam(data, scan, DET, RADIUS).status == "poor"


@pytest.mark.parametrize("radius", [0, float("nan"), 30])
def test_impossible_radius_is_declined(ordinary, radius):
    assert compute.fit_beam(ordinary[0], SCAN, DET, radius).status == "poor"


# -- options ----------------------------------------------------------------
@pytest.mark.parametrize("block", [1, 3, 8])
def test_block_size_by_hand(ordinary, block):
    data, off = ordinary
    fit = compute.fit_beam(data, SCAN, DET, RADIUS, block=block)
    assert fit.good and rms(fit.offsets() - off) < 0.06
    assert max(fit.block) == block


def test_large_block_sums_are_bounded(ordinary, monkeypatch):
    """Patterns too large to hold a full-size sum per block: the bad pixels take a pass of their own; blocks
    too many to hold at all are made larger."""
    data, off = ordinary
    big = np.repeat(np.repeat(data.reshape(-1, *DET), 3, axis=1), 3, axis=2)      # radius 18: 2 x 2 bins
    det = (DET[0] * 3, DET[1] * 3)
    big = big.reshape(len(big), -1)
    big[:, 60 * det[1] + 90] += 20
    big[:, 72 * det[1] + 95] = np.nan
    one_pass = compute.fit_beam(big, SCAN, det, 18.0, block=4)
    monkeypatch.setattr(beam, "MAX_SUM_BYTES", 2 * 8 * 8 * det[0] * det[1])         # room for the binned sums
    two_passes = compute.fit_beam(big, SCAN, det, 18.0, block=4)
    assert two_passes.block == (4, 4) and two_passes.bad_pixels == one_pass.bad_pixels == 2
    np.testing.assert_allclose(two_passes.offsets(), one_pass.offsets(), atol=1e-4)
    assert two_passes.good and rms(two_passes.offsets() / 3 - off) < 0.08
    monkeypatch.setattr(beam, "MAX_SUM_BYTES", 2 * 16 * DET[0] * DET[1] * 4)
    assert compute.fit_beam(data, SCAN, DET, RADIUS, block=1).block == (8, 8)


def test_memory_for_large_patterns(tmp_path, monkeypatch):
    """The sums are held unbinned for a few columns of blocks at a time, not for the whole width of the scan."""
    scan, det = (8, 48), (512, 512)
    y, x = np.mgrid[:det[0], :det[1]]
    data = np.memmap(tmp_path / "d.raw", np.uint8, "w+", shape=(scan[0] * scan[1], det[0] * det[1]))
    for f in range(len(data)):
        data[f] = (10 * (np.hypot(x - 256 - 4 * (f % 48) / 47, y - 254) < 60)).ravel()
    monkeypatch.setattr(beam, "MAX_SUM_BYTES", 32 * 1024 ** 2)
    tracemalloc.start()
    try:
        fit = compute.fit_beam(data, scan, det, 60.0)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert fit.good, fit.message                    # (one row of blocks, unbinned, is 67 MB and more)
    assert peak < 50 * 1024 ** 2


def test_progress_and_stopping(ordinary):
    seen = []
    compute.fit_beam(ordinary[0], SCAN, DET, RADIUS, progress=seen.append)
    assert seen == sorted(seen) and seen[-1] == 1 and len(seen) > 4

    class Stop(Exception):
        pass

    def stop(fraction):
        raise Stop

    with pytest.raises(Stop):
        compute.fit_beam(ordinary[0], SCAN, DET, RADIUS, progress=stop)


def test_wrong_arguments(ordinary):
    with pytest.raises(ValueError, match="model"):
        compute.fit_beam(ordinary[0], SCAN, DET, RADIUS, model="cubic")
    with pytest.raises(ValueError, match="shape"):
        compute.fit_beam(ordinary[0], (31, 32), DET, RADIUS)


def test_a_fit_survives_json(ordinary):
    fit = compute.fit_beam(ordinary[0], SCAN, DET, RADIUS)
    back = compute.BeamFit.from_dict(json.loads(json.dumps(fit.to_dict())))
    np.testing.assert_array_equal(back.offsets(), fit.offsets())
    assert back.path().key == fit.path().key and back.good and back.scan == fit.scan
    declined = compute.fit_beam(ordinary[0], SCAN, DET, 0)
    assert compute.BeamFit.from_dict(json.loads(json.dumps(declined.to_dict()))).coef is None


@pytest.mark.parametrize("device", DEVICES[1:])
def test_the_fit_on_a_device(ordinary, device):
    data = ordinary[0].astype(np.uint16)
    compute.release_device_data()
    try:
        fit = compute.fit_beam(data, SCAN, DET, RADIUS, device=device)
        assert compute.device_data_info() is not None
    finally:
        compute.release_device_data()
    np.testing.assert_allclose(fit.offsets(), compute.fit_beam(data, SCAN, DET, RADIUS).offsets(), atol=1e-4)


# ---------------------------------------------------------------------------
# Following
# ---------------------------------------------------------------------------
NY, NX, SHAPE = 9, 11, (20, 26)
CENTER = np.array([12.3, 9.6])
WIDTH = 1.5


@pytest.fixture(params=DEVICES, ids=str)
def device(request):
    compute.release_device_data()
    yield request.param
    compute.release_device_data()


@pytest.fixture(params=[np.float32, np.uint16, np.float64], ids=["float32", "uint16", "float64"])
def patterns(request):
    data = np.random.default_rng(5).integers(0, 50, (NY * NX, SHAPE[0] * SHAPE[1])).astype(request.param)
    data[17] = 0                                                          # a frame without counts
    return data


@pytest.fixture()
def path():
    ry, rx = np.mgrid[0:NY, 0:NX]
    u, v = rx / (NX - 1) - 0.5, ry / (NY - 1) - 0.5
    off = np.stack([2 * u + 0.4 * v, -0.3 * u + v + u * u], axis=-1)
    return compute.BeamPath((off - off.mean(axis=(0, 1))).reshape(-1, 2), 0.25)


def annulus(ri, ro):
    return lambda c: compute.annular_mask(compute.radial_index(SHAPE, c, WIDTH), ri, ro)


def frame_by_frame(data, path, calculate):
    """``calculate(one frame, centre of its group, exact centre)`` for every frame."""
    return [np.array(calculate(data[f:f + 1].astype(np.float64), CENTER + path.shifts[g], CENTER + path.offsets[f]))
            for f, g in enumerate(path.groups)]


def ring_parts(center, n):
    """The part of every pixel in each of *n* rings, ``(n_pixels, n)``: one pixel wide across the circle between."""
    y, x = np.mgrid[:SHAPE[0], :SHAPE[1]]
    r = np.hypot(x - center[0], y - center[1]).ravel()
    beyond = np.array([np.clip(r - k * WIDTH + 0.5, 0, 1) for k in range(1, n)])
    beyond = np.concatenate([np.ones((1, r.size)), beyond, np.zeros((1, r.size))])
    return (beyond[:-1] - beyond[1:]).T


def test_groups_are_within_half_a_step(path):
    assert 10 < len(path.shifts) < NY * NX
    assert np.abs(path.remainder).max() <= path.step / 2 + 1e-12
    np.testing.assert_allclose(path.shifts[path.groups] + path.remainder, path.offsets)
    np.testing.assert_allclose(path.shifts / path.step, np.round(path.shifts / path.step))
    assert hash(path.key) != hash(compute.BeamPath(path.offsets + 1e-3).key)
    with pytest.raises(ValueError):
        compute.BeamPath([[0, np.nan]])


def test_followed_rings(patterns, path, device):
    rings = compute.follow_ring_integrals(patterns, SHAPE, CENTER, WIDTH, path, device)
    n = compute.follow_ring_count(SHAPE, CENTER, WIDTH, path)
    assert rings.shape == (NY * NX, n)
    assert n == 1 + max(compute.radial_index(SHAPE, CENTER + s, WIDTH).max() for s in path.shifts)

    def one(frame, group_center, _):
        return frame[0] @ ring_parts(group_center, n)
    np.testing.assert_allclose(rings.sum(axis=1), patterns.sum(axis=1), rtol=1e-6)         # every pixel once
    np.testing.assert_allclose(rings, frame_by_frame(patterns, path, one), rtol=1e-6)


def test_followed_moments_and_com(patterns, path, device):
    """Pixels of the group's detector, coordinates from the exact beam position; the same from the rings."""
    mx, my = compute.follow_ring_moments(patterns, SHAPE, CENTER, WIDTH, path, device)
    rings = compute.follow_ring_integrals(patterns, SHAPE, CENTER, WIDTH, path, device)
    assert mx.shape == my.shape == rings.shape and mx.dtype == np.float32

    y, x = (g.ravel() for g in np.mgrid[:SHAPE[0], :SHAPE[1]])
    n = rings.shape[1]

    def moments(frame, group_center, exact):
        return [(frame[0] * (v - at)) @ ring_parts(group_center, n) for v, at in zip((x, y), exact)]
    expected = np.array(frame_by_frame(patterns, path, moments))
    np.testing.assert_allclose(np.stack([mx, my], 1), expected, atol=1e-5 * np.abs(expected).max())

    for ri, ro in ((0, 3), (2, 6), (4, 4)):
        def com(frame, group_center, exact):
            w = frame[0] * ring_parts(group_center, n)[:, ri:max(ro, ri + 1)].sum(axis=1)
            return [w @ (v - at) / max(w.sum(), 1e-9) for v, at in zip((x, y), exact)]
        expected = np.array(frame_by_frame(patterns, path, com))
        detector = compute.follow_annulus(SHAPE, WIDTH, ri, ro, n)
        got = compute.follow_center_of_mass(patterns, detector, CENTER, path, device)
        np.testing.assert_allclose(np.stack(got, 1), expected, atol=2e-5)
        got = compute.com_from_rings(rings, mx, my, ri, ro)
        np.testing.assert_allclose(np.stack(got, 1), expected, atol=2e-5)
        assert got[0][17] == got[1][17] == 0


def test_followed_masks(patterns, path, device):
    mask = np.random.default_rng(6).random(SHAPE).astype(np.float32)
    aperture = compute.circle_mask(SHAPE, CENTER + (4, -2), 3)

    def one(frame, group_center, _):
        s = group_center - CENTER
        return np.sum(frame.reshape(SHAPE) * compute.shift_mask(mask, *s))
    np.testing.assert_allclose(compute.follow_masked_sum(patterns, mask, CENTER, path, device),
                               np.ravel(frame_by_frame(patterns, path, one)), rtol=1e-5)

    def several(frame, group_center, _):
        s, frame = group_center - CENTER, frame.reshape(SHAPE)
        return [np.sum(frame * compute.shift_mask(aperture, *s)), np.sum(frame * annulus(1, 4)(group_center))]
    np.testing.assert_allclose(
        compute.follow_project(patterns, [aperture, annulus(1, 4)], SHAPE, CENTER, path, device),
        frame_by_frame(patterns, path, several), rtol=1e-5)


def test_followed_dpc(patterns, path, device):
    args = 1 * WIDTH, 5 * WIDTH, 4, 2, 15.0
    mask = annulus(1, 5)(CENTER)
    images = compute.segment_weights(mask, CENTER, *args).reshape(*SHAPE, 3)

    def one(frame, group_center, exact):                    # the segments moved as an image
        s = group_center - CENTER
        weights = np.stack([compute.shift_mask(images[..., i], *s).ravel() for i in range(3)], axis=1)
        d = np.ravel(compute.segmented_dpc(frame, weights))
        return d - (exact - group_center) if frame.any() else d
    x, y = compute.follow_dpc(patterns, mask, CENTER, *args, path, device)
    np.testing.assert_allclose(np.stack([x, y], 1), frame_by_frame(patterns, path, one), atol=2e-5)


def test_nothing_moved_gives_identical_results(patterns, device):
    still = compute.BeamPath(np.zeros((NY * NX, 2)))
    k = compute.radial_index(SHAPE, CENTER, WIDTH)
    mask = compute.annular_mask(k, 1, 5)
    same = np.testing.assert_array_equal
    assert still.is_still
    assert compute.follow_ring_count(SHAPE, CENTER, WIDTH) == compute.follow_ring_count(
        SHAPE, CENTER, WIDTH, still) == k.max() + 1
    same(compute.follow_ring_integrals(patterns, SHAPE, CENTER, WIDTH, still, device),
         compute.ring_integrals(patterns, k, device))
    same(compute.follow_ring_moments(patterns, SHAPE, CENTER, WIDTH, still, device),
         compute.ring_moments(patterns, k, CENTER, device))
    for detector in (mask, annulus(1, 5)):
        same(compute.follow_center_of_mass(patterns, detector, CENTER, still, device),
             compute.center_of_mass(patterns, mask, CENTER, device))
        same(compute.follow_masked_sum(patterns, detector, CENTER, still, device),
             compute.masked_sum(patterns, mask, device))
    args = 1 * WIDTH, 5 * WIDTH, 4, 1, 0.0
    same(compute.follow_dpc(patterns, mask, CENTER, *args, still, device),
         compute.segmented_dpc(patterns, compute.segment_weights(mask, CENTER, *args), device))


def test_following_removes_the_descan(ordinary):
    """The point of it all: bright field and centre of mass as if the beam had stood still."""
    data, off = ordinary
    fit = compute.fit_beam(data, SCAN, DET, RADIUS)
    b0, path = fit.center, fit.path()

    def disc(c):
        return compute.annular_mask(compute.radial_index(DET, c, 1.0), 0, 7)
    followed = compute.follow_center_of_mass(data, disc, b0, path)
    fixed = compute.center_of_mass(data, disc(b0), b0)
    for i in (0, 1):
        assert abs(np.corrcoef(off[:, i], followed[i])[0, 1]) < 0.15 < 0.6 < np.corrcoef(off[:, i], fixed[i])[0, 1]


@pytest.mark.parametrize("slope", [0.15, 0.3, 1.5])
def test_following_adds_no_steps_of_its_own(slope):
    """An evenly bright disc in vacuum: the pixels on a detector's edge must not come and go one by one.  (With
    segments of whole pixels the DPC field became worse than without a fit, for movements below 0.4 px.)"""
    det, radius = (44, 46), 8.0
    ry, rx = np.mgrid[0:20, 0:24]
    off = np.stack([slope * (rx / 11.5 - 1), 0.6 * slope * (ry / 9.5 - 1)], axis=-1).reshape(-1, 2)
    center = np.array([22.2, 21.4])
    y, x = np.mgrid[:det[0], :det[1]]
    data = np.array([1000 * np.clip(radius - np.hypot(x - a, y - b) + 0.5, 0, 1).ravel() for a, b in center + off], np.float32)
    path = compute.BeamPath(off, 0.125)
    n = compute.follow_ring_count(det, center, 1.0, path)

    def spread(field):
        return np.sqrt(np.var(field, axis=1).sum())
    for ri, ro, most in ((0, 16, 0.01), (4, 8, 0.04), (0, 6, 0.06)):
        mask = compute.annular_mask(compute.radial_index(det, center, 1.0), ri, ro)
        args = ri, ro, 4, 1, 0.0
        assert spread(compute.follow_dpc(data, mask, center, *args, path)) < most
        detector = compute.follow_annulus(det, 1.0, ri, ro, n)
        assert spread(compute.follow_center_of_mass(data, detector, center, path)) < most
        image = compute.follow_masked_sum(data, detector, center, path)
        assert image.std() / image.mean() < 0.005
    aperture = compute.smooth_edges(lambda c: compute.circles_mask(det, [c + (6.3, 2)], 3.0))
    image = compute.follow_masked_sum(data, aperture, center, path)
    assert image.std() / image.mean() < 0.015


def test_smooth_edges():
    calls = []

    def disc(center):
        calls.append(tuple(center))
        return compute.circle_mask((20, 20), center, 5.0)
    smooth = compute.smooth_edges(disc)
    mask = smooth((9.6, 10.1))
    assert mask.sum() == pytest.approx(np.pi * 25, rel=0.02) and 0 < np.count_nonzero((mask > 0) & (mask < 1)) < 45
    assert len(calls) == 16
    smooth(np.array([9.85, 10.1]))                                        # shares three quarters of the positions
    assert len(calls) == 20
    image = compute.smooth_edges(lambda c: compute.shift_mask(np.eye(8), *np.round(c)))      # whole pixels: as shift_mask
    np.testing.assert_allclose(image((0.25, -0.5)), compute.shift_mask(np.eye(8), 0.25, -0.5), atol=1e-6)


# -- the data are neither copied nor uploaded again ---------------------------
@pytest.mark.parametrize("dtype", [np.uint16, np.float32])
def test_a_memory_map_is_not_copied(tmp_path, monkeypatch, dtype):
    monkeypatch.setattr(backend, "GROUP_CACHE_BYTES", 2 * 1024 ** 2)        # (a fixed amount, however large the data)
    scan, det = (64, 64), (48, 52)
    data = np.memmap(tmp_path / "d.raw", dtype=dtype, mode="w+", shape=(64 * 64, det[0] * det[1]))
    small, off = simulate(scan=(16, 16), dose=200)
    data[:] = np.repeat(np.repeat(small.reshape(16, 16, -1), 4, axis=0), 4, axis=1).reshape(data.shape)
    data.flush()
    data = np.memmap(tmp_path / "d.raw", dtype=dtype, mode="r", shape=data.shape)
    whole = np.array(data)
    tracemalloc.start()
    try:
        fit = compute.fit_beam(data, scan, det, RADIUS)
        fit_peak = tracemalloc.get_traced_memory()[1]
        assert fit.good
        tracemalloc.reset_peak()
        path = fit.path()
        rings = compute.follow_ring_integrals(data, det, fit.center, 1.0, path)
        com = compute.follow_center_of_mass(data, np.ones(det, bool), fit.center, path)
        follow_peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    blocks = 2 * 16 * 16 * det[0] * det[1] * 4                              # what the fit has to hold
    assert fit_peak < 4 * blocks
    assert follow_peak < whole.nbytes / 2
    np.testing.assert_array_equal(rings, compute.follow_ring_integrals(whole, det, fit.center, 1.0, path))
    np.testing.assert_array_equal(com, compute.follow_center_of_mass(whole, np.ones(det, bool), fit.center, path))


@pytest.mark.skipif(len(DEVICES) == 1, reason="needs torch")
@pytest.mark.parametrize("native", [True, False])
def test_the_device_copy_is_used_for_every_group(path, monkeypatch, native):
    monkeypatch.setattr(backend, "RESIDENT_NATIVE_INTEGERS", native)
    data = np.random.default_rng(7).integers(0, 65536, (NY * NX, SHAPE[0] * SHAPE[1])).astype(np.uint16)
    compute.release_device_data()
    try:
        x = compute.follow_center_of_mass(data, annulus(0, 5), CENTER, path, "cpu")
        held = backend._resident.tensor
        rings = compute.follow_ring_integrals(data, SHAPE, CENTER, WIDTH, path, "cpu")
        assert held is not None and backend._resident.tensor is held
    finally:
        compute.release_device_data()
    np.testing.assert_allclose(x, compute.follow_center_of_mass(data, annulus(0, 5), CENTER, path), atol=2e-5)
    np.testing.assert_allclose(rings, compute.follow_ring_integrals(data, SHAPE, CENTER, WIDTH, path), rtol=1e-6)


def test_the_weights_kept_are_bounded(path, patterns, monkeypatch):
    expected = compute.follow_center_of_mass(patterns, annulus(0, 5), CENTER, path)
    monkeypatch.setattr(backend, "GROUP_CACHE_BYTES", 1)                      # one group at a time
    np.testing.assert_array_equal(compute.follow_center_of_mass(patterns, annulus(0, 5), CENTER, path), expected)


# -- moving a mask ------------------------------------------------------------
def test_shift_mask():
    mask = np.zeros((7, 8))
    mask[3, 4] = 1
    assert compute.shift_mask(mask, 0, 0) is mask
    np.testing.assert_array_equal(np.argwhere(compute.shift_mask(mask, -2, 1)), [[4, 2]])
    moved = compute.shift_mask(mask.astype(bool), 0.25, -0.5)
    np.testing.assert_allclose(moved[2:4, 4:6], [[0.375, 0.125], [0.375, 0.125]])
    assert moved.sum() == pytest.approx(1)
    np.testing.assert_array_equal(compute.shift_mask(np.ones((4, 5)), 1.75, -9), np.ones((4, 5)))   # edge values
