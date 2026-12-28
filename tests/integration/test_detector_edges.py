"""The annular detector is inner <= r < outer: it ends at the circles drawn (up to 1.5.0 the annular and
CoM detectors also counted the ring outside the outer circle)."""

import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.annularDetectorCallbacks import ringPair


@pytest.fixture()
def win(loaded_app, qapp):
    set_mode(loaded_app, qapp, "AnnMod")
    return loaded_app


def set_mode(w, qapp, mode):
    w.DetrMode.setCurrentIndex(w.DetrMode.findData(mode))
    qapp.processEvents()


def set_radii(w, qapp, ri, ro):
    w.AnnRi.setValue((ri, ro))
    qapp.processEvents()


def inside(w, ri, ro):
    """Pixels between the two radii, from their distance to the beam centre."""
    yy, xx = np.mgrid[0:w.D.NPxY, 0:w.D.NPxX]
    r = np.hypot(xx - w.B0[0], yy - w.B0[1]) / w.D.annWidth
    return (r >= ri) & (r < ro)


def test_detector_ends_at_the_drawn_circles(win, qapp):
    for ri, ro in ((0, 3), (2, 5), (3, 4)):
        set_radii(win, qapp, ri, ro)
        assert np.allclose(win.A.adf.radius, np.array([ri, ro]) * win.D.annWidth, atol=1e-6)
        mask = inside(win, ri, ro)
        assert np.array_equal(win.Fig.DiffractionMask.Image.astype(bool), mask)
        expected = win.Data[:, mask.ravel()].sum(axis=1).reshape(win.D.NFrY, win.D.NFrX)
        assert np.allclose(win.Fig.Real.Image, expected, rtol=1e-5)


def test_detectors_that_share_a_radius_tile_the_pattern(win, qapp):
    set_radii(win, qapp, 0, 3)
    bright, bright_mask = win.Fig.Real.Image.copy(), win.Fig.DiffractionMask.Image.astype(int)
    set_radii(win, qapp, 3, win.AnnRi.maximum())            # up to the farthest corner
    assert np.all(bright_mask + win.Fig.DiffractionMask.Image.astype(int) == 1)
    total = win.Data.sum(axis=1).reshape(win.D.NFrY, win.D.NFrX)
    assert np.allclose(bright + win.Fig.Real.Image, total, rtol=1e-5)


@pytest.mark.parametrize("mode", ["CoMMod", "DPCMod"])
def test_com_and_dpc_use_the_same_pixels(win, qapp, mode):
    set_mode(win, qapp, mode)
    set_radii(win, qapp, 0, 4)
    mask = inside(win, 0, 4)
    assert np.array_equal(win.Fig.DiffractionMask.Image.astype(bool), mask)
    if mode == "CoMMod":
        x, y = compute.center_of_mass(win.Data, mask, win.B0)
        assert np.allclose(win.Fig.CoMMag.Image.ravel(), np.hypot(x, y).ravel(), atol=1e-3)


def test_radii_stay_one_ring_apart(win, qapp):
    ring = win.D.annWidth * win.DfPxR
    set_radii(win, qapp, 2, 4)
    win.AnnRi_NF.setValue(4 * ring)                         # inner onto outer: the inner one gives way
    qapp.processEvents()
    assert win.AnnRi.value() == (3, 4)
    win.AnnRo_NF.setValue(3 * ring)                         # outer onto inner: the outer one does
    qapp.processEvents()
    assert win.AnnRi.value() == (3, 4)
    assert win.AnnRo_NF.value() == pytest.approx(4 * ring, abs=0.01)
    set_radii(win, qapp, 4, 4)
    assert np.diff(win.AnnRi.value())[0] == 1 and win.Fig.DiffractionMask.Image.any()


def test_ring_pair():
    assert ringPair(2, 5, 9) == (2, 5)
    assert ringPair(5, 2, 9) == (2, 5)
    assert ringPair(4, 4, 9) == (4, 5)
    assert ringPair(4, 4, 9, inner_moved=True) == (3, 4)
    assert ringPair(0, 0, 9, inner_moved=True) == (0, 1)
    assert ringPair(9, 9, 9) == (8, 9)
    assert ringPair(-3, 50, 9) == (0, 9)
