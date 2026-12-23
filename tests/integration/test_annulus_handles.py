"""
The annular detector's ring handles (regression, 2026-12-12).

* Dragging the outer ring used to move the inner one in by a ring each time, down to 0: the ring
  numbers were truncated from the drawn radii (2.9999 rings became ring 2).
* A ring at radius 0 (CoM/DPC start there) had its handle exactly on the centre; the next redraw
  divided by its distance from the centre, the handle became NaN and vanished.
"""
import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent

from conftest import set_mode

pytestmark = pytest.mark.ui


def _mouse(win, name, x, y):
    ax, canvas = win.Fig.Diffraction.ax, win.Fig.Diffraction.canvas
    px, py = ax.transData.transform((x, y))
    MouseEvent(name, canvas, px, py, button=1)._process()


@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod", "DPCMod"])
def test_dragging_the_outer_ring_keeps_the_inner_one(loaded_app, qapp, mode):
    win = loaded_app
    set_mode(win, qapp, mode)
    win.AnnRi.setValue((3, 8))
    qapp.processEvents()
    adf = win.A.adf
    win.Fig.Diffraction.canvas.draw()
    for _ in range(3):                                        # several drags in a row
        x, y = adf.point.get_offsets()[-1]
        _mouse(win, "button_press_event", x, y)
        _mouse(win, "motion_notify_event", x + 0.6, y)
        _mouse(win, "button_release_event", x + 0.6, y)
        qapp.processEvents()
        assert win.AnnRi.value()[0] == 3, "the inner ring moved"
    assert win.AnnRi.value()[1] >= 9                          # the outer one did move


@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod"])
def test_inner_handle_survives_radius_zero(loaded_app, qapp, mode):
    win = loaded_app
    set_mode(win, qapp, mode)
    adf = win.A.adf
    for inner in (0, 0, 4, 0, 2):                             # through radius 0 (twice in a row) and back
        win.AnnRi.setValue((inner, 8))
        qapp.processEvents()
        pts = adf.point.get_offsets()
        assert np.isfinite(pts).all(), f"a handle became NaN at inner ring {inner}"
        distance = np.linalg.norm(pts[0] - adf.center)
        assert distance == pytest.approx(max(inner, 0) * win.D.annWidth, abs=1e-5)
    assert adf.point.get_visible()


def test_handle_direction_is_kept_through_the_centre(loaded_app, qapp):
    """A handle that passes through radius 0 comes back out on its old side, not at random."""
    win = loaded_app
    set_mode(win, qapp, "AnnMod")
    adf = win.A.adf
    win.AnnRi.setValue((4, 8))
    qapp.processEvents()
    before = adf.point.get_offsets()[0] - adf.center
    win.AnnRi.setValue((0, 8))
    qapp.processEvents()
    win.AnnRi.setValue((4, 8))
    qapp.processEvents()
    after = adf.point.get_offsets()[0] - adf.center
    np.testing.assert_allclose(after, before, atol=1e-6)


def test_handle_created_at_the_centre_comes_back_out_to_the_right(loaded_app, qapp):
    """Created with inner radius 0 (a first visit to CoM/DPC), the inner handle sits exactly on the
    centre; giving the ring a radius must put it back on a circle (to the right, where it started),
    not at NaN or in a direction made of rounding noise."""
    from quant4d.annotationsClasses.interactiveAnnulus import InteractiveAnnulus
    win = loaded_app
    ax = win.Fig.Diffraction.ax
    centre = np.array([14.7, 6.88])
    ann = InteractiveAnnulus(ax, centre, 0.0, 6.0, color="c")
    try:
        for r in (3.0, 0.0, 2.0):
            ann.radius = np.array([r, 6.0])
            ann.redraw()
            pts = ann.point.get_offsets()
            assert np.isfinite(pts).all()
            np.testing.assert_allclose(pts[0], centre + [r, 0.0], atol=1e-6)
    finally:
        ann.remove()
