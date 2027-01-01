"""Snap to Disk on custom Circle and Grid apertures, and the fitted double-click in Alignment mode."""
import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PyQt5 import QtWidgets as qtw

from conftest import set_mode
from quant4d.callbacks import customDetectorCallbacks as cd
from quant4d.callbacks.layout import diffraction_shape

R = 2.6


@pytest.fixture()
def cust(loaded_app, qapp):
    """Custom mode on a pattern with a strong beam and a weak disk; yields (window, beam, weak disk)."""
    w = loaded_app
    set_mode(w, qapp, "CustMod")
    ny, nx = diffraction_shape(w.D)
    yy, xx = np.mgrid[0:ny, 0:nx]
    beam, weak = np.array([nx * 0.35, ny * 0.45]), np.array([nx * 0.75 + 0.3, ny * 0.6 - 0.2])

    def disk(c):
        return 0.5 * (1 - np.tanh((np.hypot(xx - c[0], yy - c[1]) - R) / 0.4))
    old, radius = np.array(w.Fig.Diffraction.Image, copy=True), w.TBR.value()
    image = 1e4 * disk(beam) + 100 * disk(weak) + 10
    w.Fig.Diffraction.Image = image + np.random.default_rng(0).normal(0, 1, image.shape)
    w.TBR.blockSignals(True)
    w.TBR.setValue(R)
    w.TBR.blockSignals(False)
    yield w, beam, weak
    while w.A.Custom:
        w.CDT.selectRow(0)
        w.CDDelMask.click()
        qapp.processEvents()
    w.Fig.Diffraction.Image = old
    w.TBR.blockSignals(True)
    w.TBR.setValue(radius)
    w.TBR.blockSignals(False)
    set_mode(w, qapp, "AnnMod")


def _new(w, qapp, button, **geometry):
    getattr(w, button).click()
    qapp.processEvents()
    cmask = list(w.A.Custom.values())[-1]
    for name, value in geometry.items():
        setattr(cmask, name, value)
    cd._update(w, cmask)
    return cmask


def _right_click(w, xy):
    canvas = w.Fig.Diffraction.canvas
    w._apertureMenu = None
    x, y = w.Fig.Diffraction.ax.transData.transform(xy)
    canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", canvas, x, y, button=3))
    return w._apertureMenu


def test_circle_snaps_and_keeps_its_radius(cust, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, _, weak = cust
    cmask = _new(w, qapp, "CDNewCircle", p1=weak + [1.0, -0.8], r1=1.0)       # the fit uses the beam's radius
    mask = cmask.mask.copy()
    menu = _right_click(w, cmask.p1)
    assert [a.text() for a in menu.actions()] == ["Snap to Disk"]
    menu.actions()[0].trigger()
    qapp.processEvents()
    assert np.hypot(*(cmask.p1 - weak)) < 0.5
    assert cmask.r1 == 1.0
    np.testing.assert_allclose(cmask.handles[0].center, cmask.p1)
    assert not np.array_equal(cmask.mask, mask)
    assert w.statusBar.currentMessage().startswith("Snapped to disk: moved 1.")


def test_nothing_moves_without_a_disk(cust, qapp):
    w, beam, _ = cust
    ny, nx = diffraction_shape(w.D)
    w.Fig.Diffraction.Image = np.random.default_rng(1).normal(10, 1, (ny, nx))
    cmask = _new(w, qapp, "CDNewCircle", p1=np.array([nx / 2, ny / 2]))
    assert not cd.snapToDisk(w, cmask)
    np.testing.assert_array_equal(cmask.p1, [nx / 2, ny / 2])
    assert w.statusBar.currentMessage() == "No disk found here"


def test_grid_snaps_the_clicked_aperture_only(cust, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, beam, weak = cust
    p1 = beam + [0.6, 0.5]
    cmask = _new(w, qapp, "CDNewGrid", p1=p1.copy(), p2=weak + [-0.9, 0.7], r1=1.5)
    menu = _right_click(w, cmask.p2)
    menu.actions()[0].trigger()
    qapp.processEvents()
    assert np.hypot(*(cmask.p2 - weak)) < 0.5
    np.testing.assert_array_equal(cmask.p1, p1)
    assert cd.snapToDisk(w, cmask, 0) and np.hypot(*(cmask.p1 - beam)) < 0.5


def test_menu_only_on_a_shown_aperture(cust, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, beam, weak = cust
    cmask = _new(w, qapp, "CDNewCircle", p1=weak.copy(), r1=2.0)
    assert _right_click(w, beam) is None
    assert _right_click(w, weak) is not None
    cmask.shown = False
    cd._setVisible(w, cmask)
    assert _right_click(w, weak) is None


def test_the_centre_axis_keeps_its_own_menu(cust, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, _, _ = cust
    b0 = np.asarray(w.B0, float)
    _new(w, qapp, "CDNewCircle", p1=b0 + [0.5, 0.0], r1=2.0)
    assert _right_click(w, b0) is not None
    w.CDAxis.click()
    qapp.processEvents()
    w._axisMenu = None
    assert _right_click(w, b0) is None and w._axisMenu is not None


def test_overlapping_apertures_the_selected_one_answers(cust, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, _, weak = cust
    first = _new(w, qapp, "CDNewCircle", p1=weak + [0.8, 0.0], r1=2.0)
    second = _new(w, qapp, "CDNewCircle", p1=weak + [0.2, 0.0], r1=2.0)
    cd._fillMainTable(w, select=first.id)
    p = second.p1.copy()
    _right_click(w, weak).actions()[0].trigger()
    qapp.processEvents()
    assert np.hypot(*(first.p1 - weak)) < 0.5
    np.testing.assert_array_equal(second.p1, p)


def test_snap_can_be_undone(cust, qapp):
    from quant4d.callbacks.undo import record, undo
    w, _, weak = cust
    cmask = _new(w, qapp, "CDNewCircle", p1=weak + [1.0, -0.8], r1=2.0)
    start = cmask.p1.copy()
    record(w)
    assert cd.snapToDisk(w, cmask)
    undo(w)
    qapp.processEvents()
    np.testing.assert_allclose(list(w.A.Custom.values())[-1].p1, start, atol=1e-6)


def test_double_click_fits_a_weak_disk(cust, qapp, monkeypatch):
    import quant4d.callbacks.alignment as al
    w, _, weak = cust
    before = (w.TBX.value(), w.TBY.value(), w.TBR.value())
    image = w.Fig.Diffraction.Image
    monkeypatch.setattr(al, "_alignmentPattern", lambda self: image)
    monkeypatch.setattr(al, "_beamCandidates", lambda self, broad=False: (np.zeros((0, 2)), np.zeros(0)))
    monkeypatch.setattr(w.P, "TransBeamInit", 0)        # also during the first alignment
    try:
        w.TBR.blockSignals(True)
        w.TBR.setValue(2 * R)                           # auto-align took another radius
        w.TBR.blockSignals(False)
        assert al.autoAlign(w, near=weak + [1.0, 0.6])
        assert np.hypot(w.TBX.value() - weak[0], w.TBY.value() - weak[1]) < 0.5
        assert w.TBR.value() == pytest.approx(R, abs=0.5)
    finally:
        al._setBeam(w, *before)


def test_double_click_with_a_beam_radius_far_too_small(cust, monkeypatch):
    """The fit settles on the edge of a large disk; the detected circle leads to the disk."""
    import quant4d.callbacks.alignment as al
    w, _, _ = cust
    yy, xx = np.mgrid[0:128, 0:128]
    c = np.array([64.3, 63.6])
    image = np.random.default_rng(0).poisson(20 + 1000.0 * (np.hypot(xx - c[0], yy - c[1]) < 22))
    beam = []
    monkeypatch.setattr(al, "_alignmentPattern", lambda self: image)
    monkeypatch.setattr(al, "_beamCandidates", lambda self, broad=False: (c[None] + 0.4, np.array([21.6])))
    monkeypatch.setattr(al, "_setBeam", lambda self, x, y, r=None: beam.append((x, y, r)))
    for click in ([0.8, 0.0], [0.0, -0.8], [0.5, 0.5]):
        assert al.autoAlign(w, near=c + 22 * np.array(click))
        x, y, r = beam.pop()
        assert np.hypot(x - c[0], y - c[1]) < 0.5 and r == pytest.approx(22, abs=0.7)


# ---------------------------------------------------------------------- Fit Lattice
A, B = np.array([5.3, 0.5]), np.array([-0.7, 5.1])      # the test pattern is small


@pytest.fixture()
def lattice(cust):
    """The window with a lattice of weak disks about a point near the beam centre; yields (window, that point)."""
    w, _, _ = cust
    ny, nx = diffraction_shape(w.D)
    yy, xx = np.mgrid[0:ny, 0:nx]
    o = np.asarray(w.B0, float) + [0.4, -0.3]
    image = np.full((ny, nx), 10.0)
    for i in range(-6, 7):
        for j in range(-6, 7):
            c = o + i * A + j * B
            image += (1e4 if i == j == 0 else 100) * 0.5 * (1 - np.tanh((np.hypot(xx - c[0], yy - c[1]) - 1.6) / 0.4))
    w.Fig.Diffraction.Image = image + np.random.default_rng(0).normal(0, 1, image.shape)
    w.TBR.blockSignals(True)
    w.TBR.setValue(1.6)
    w.TBR.blockSignals(False)
    return w, o


@pytest.mark.parametrize("button", ["CDNewGrid", "CDNewGridNoCenter"])
def test_fit_lattice_from_the_menu(lattice, qapp, monkeypatch, button):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, o = lattice
    b0 = np.asarray(w.B0, float)
    cmask = _new(w, qapp, button, p1=o + A + [0.7, -0.6], p2=o + B + [-0.6, -0.7], r1=1.5)
    menu = _right_click(w, cmask.p1)
    assert [a.text() for a in menu.actions()] == ["Snap to Disk", "Fit Lattice"]
    menu.actions()[1].trigger()
    qapp.processEvents()
    assert qtw.QApplication.overrideCursor() is None
    np.testing.assert_allclose([cmask.p1 - b0, cmask.p2 - b0], [A, B], atol=0.25)     # about the beam centre
    assert cmask.r1 == 1.5 and cmask.axis is None
    np.testing.assert_allclose(cmask.handles[1].center, cmask.p2)
    message = w.statusBar.currentMessage()
    assert message.startswith("Lattice fitted: 5.") and message.endswith(" px off)")


def test_fit_lattice_moves_a_shown_axis(lattice, qapp):
    w, o = lattice
    cmask = _new(w, qapp, "CDNewGrid", p1=o + A + [0.7, -0.6], p2=o + B + [-0.6, -0.7], r1=1.5)
    w.CDAxis.click()
    qapp.processEvents()
    assert cd.fitLattice(w, cmask)
    np.testing.assert_allclose([cmask.axis, cmask.p1, cmask.p2], [o, o + A, o + B], atol=0.25)
    w.CDAxis.click()                                        # hidden again: locked
    kept = cmask.axis.copy()
    assert cd.fitLattice(w, cmask)
    np.testing.assert_array_equal(cmask.axis, kept)


def test_no_lattice_moves_nothing(lattice, qapp):
    w, o = lattice
    w.Fig.Diffraction.Image = np.random.default_rng(1).normal(10, 1, diffraction_shape(w.D))
    cmask = _new(w, qapp, "CDNewGrid", p1=o + A, p2=o + B)
    assert not cd.fitLattice(w, cmask)
    np.testing.assert_array_equal([cmask.p1, cmask.p2], [o + A, o + B])
    assert w.statusBar.currentMessage() == "No lattice found here"


def test_fit_lattice_can_be_undone(lattice, qapp):
    from quant4d.callbacks.undo import record, undo
    w, o = lattice
    cmask = _new(w, qapp, "CDNewGrid", p1=o + A + [0.7, -0.6], p2=o + B)
    start = cmask.p1.copy()
    record(w)
    assert cd.fitLattice(w, cmask)
    undo(w)
    qapp.processEvents()
    np.testing.assert_allclose(list(w.A.Custom.values())[-1].p1, start, atol=1e-6)


# ---------------------------------------------------------------------- Virtual Aperture mode
@pytest.fixture()
def vrap(cust, qapp):
    """The pattern of `cust` in Virtual Aperture mode."""
    w, beam, weak = cust
    saved = np.array(w.P.VrApXY, float), w.VrApR.value(), w.VrApSymm.currentIndex()
    image = w.Fig.Diffraction.Image
    set_mode(w, qapp, "VrApMod")
    w.Fig.Diffraction.Image = image
    yield w, weak
    if w.VrApMirror.isChecked():
        w.VrApMirror.click()
    w.VrApSymm.setCurrentIndex(saved[2])
    w.VrApR.setValue(saved[1])
    w.P.VrApXY = saved[0]
    qapp.processEvents()


def _place(w, qapp, xy, r):
    from quant4d.callbacks.state import _sender
    from quant4d.callbacks.virtualApertureCallbacks import virtualApertureCallbacks
    w.VrApR.setValue(r)
    w.P.VrApXY = np.asarray(xy, float)
    with _sender(w, w.VrApSymm):        # sender() outside a slot can be a deleted object: a crash on Windows
        virtualApertureCallbacks(w)
    qapp.processEvents()


def test_virtual_aperture_snaps_and_keeps_its_radius(vrap, qapp, monkeypatch):
    from quant4d.callbacks import compute
    from quant4d.callbacks.virtualApertureCallbacks import vrApToControls
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, weak = vrap
    w.VrApSymm.setCurrentIndex(w.VrApSymm.findData(2))
    _place(w, qapp, weak + [1.0, -0.8], 2.0)
    menu = _right_click(w, w.P.VrApXY)
    assert [a.text() for a in menu.actions()] == ["Snap to Disk"]
    menu.actions()[0].trigger()
    qapp.processEvents()
    w.computeThread.waitIdle()
    c = np.asarray(w.P.VrApXY)
    assert np.hypot(*(c - weak)) < 0.5
    np.testing.assert_allclose(w.A.VrAp.center, c)
    assert w.VrApR.value() == pytest.approx(2.0) and w.A.VrAp.radius[-1] == pytest.approx(2.0)
    np.testing.assert_allclose([w.VrApX_NF.value(), w.VrApY_NF.value()], vrApToControls(w, c), atol=2e-3)
    # the copy opposite follows, in the mask and so in the image
    mask = compute.circles_mask(diffraction_shape(w.D), [c, 2 * np.asarray(w.B0, float) - c], 2.0)
    np.testing.assert_array_equal(np.asarray(w.Fig.DiffractionMask.Image, bool), mask)
    expected = np.asarray(w.Data, float)[:, mask.ravel()].sum(axis=1)
    np.testing.assert_allclose(np.asarray(w.Fig.Real.Image, float).ravel(), expected, rtol=1e-4)
    assert w.statusBar.currentMessage().startswith("Snapped to disk: moved 1.")


def test_virtual_aperture_stays_without_a_disk(vrap, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, weak = vrap
    _place(w, qapp, weak, 2.0)
    w.Fig.Diffraction.Image = np.full_like(w.Fig.Diffraction.Image, 10.0)
    old = np.array(w.P.VrApXY)
    assert _right_click(w, old + [5.0, 0.0]) is None            # beside the aperture: no such menu
    _right_click(w, old).actions()[0].trigger()
    qapp.processEvents()
    np.testing.assert_array_equal(w.P.VrApXY, old)
    assert w.statusBar.currentMessage() == "No disk found here"


def test_no_custom_menu_for_a_virtual_aperture_after_leaving(vrap, qapp, monkeypatch):
    monkeypatch.setattr(qtw.QMenu, "popup", lambda *a, **k: None)
    w, weak = vrap
    _place(w, qapp, weak, 2.0)
    set_mode(w, qapp, "AnnMod")
    assert _right_click(w, weak) is None
