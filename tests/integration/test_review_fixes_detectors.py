"""
Fixes from the 2026-12 review — detectors: the outer ring, iCoM (background, boundary, 180° of the
scan direction), images that stayed stale, Math masks that follow the masks they use, and line scans.
"""
import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent

from quant4d.callbacks import annularDetectorCallbacks as adc
from quant4d.callbacks import compute, state
from quant4d.callbacks import utils
from conftest import import_raw, make_dataset, set_mode

NFX, NFY, NPX, NPY = 14, 13, 24, 16


@pytest.fixture()
def win(loaded_app, qapp, sample_raw_file):
    """The loaded app with its dataset imported again: nothing left from an earlier test."""
    w = loaded_app
    import_raw(w, qapp, sample_raw_file, 6, 4, 24, 16)
    qapp.processEvents()
    return w


def drawn_mask(w):
    """The pixels between the circles drawn on the pattern."""
    ri, ro = sorted(np.where(np.asarray(w.A.adf.radius) < 1e-3, 0, w.A.adf.radius))
    yy, xx = np.mgrid[0:w.D.NPxY, 0:w.D.NPxX]
    r = np.hypot(xx - w.A.adf.center[0], yy - w.A.adf.center[1])
    return (r >= ri - 1e-9) & (r < ro - 1e-9)


def check(w):
    """The detector drawn, the radii shown, the mask and the images are one and the same."""
    mask = drawn_mask(w)
    assert 0 < mask.sum()
    np.testing.assert_array_equal(np.asarray(w.Fig.DiffractionMask.Image, bool), mask)
    ri, ro = w.AnnRi.value()
    np.testing.assert_allclose([w.AnnRi_NF.value(), w.AnnRo_NF.value()],
                               np.array([ri, ro]) * w.D.annWidth * w.DfPxR, atol=0.006)
    np.testing.assert_allclose(sorted(w.A.adf.radius), np.array([ri, ro]) * w.D.annWidth, atol=1e-5)
    data = np.asarray(w.Data, float)
    with np.errstate(all="ignore"):
        expected = data[:, mask.ravel()].sum(axis=1).reshape(w.Fig.Real.Image.shape)
    np.testing.assert_allclose(w.Fig.Real.Image, expected, rtol=1e-4)
    if w.DetrMode.currentData() == "CoMMod":
        fx, fy = compute.center_of_mass(w.Data, mask, w.B0)
        fx, fy = compute.rotate_field(fx, fy * (1 - 2 * w.ScanDirYFlip.isChecked()), w.ScanDir.value())
        np.testing.assert_allclose(w.Fig.CoMX.Image.ravel(), fx, atol=1e-4)
        np.testing.assert_allclose(w.Fig.CoMY.Image.ravel(), fy, atol=1e-4)


# ------------------------------------------------------------------------------------ rings (2)
def test_slider_counts_every_ring_and_the_full_range_takes_every_pixel(win, qapp):
    set_mode(win, qapp, "AnnMod")
    n = int(win.A.k.max()) + 1
    assert win.AnnRi.maximum() == n == adc.ringCount(win) == win.adfImages.shape[2]
    win.AnnRi.setValue((0, n))
    qapp.processEvents()
    check(win)
    assert np.asarray(win.Fig.DiffractionMask.Image, bool).all()
    total = win.Fig.Real.Image.copy()
    win.AnnRi.setValue((0, 5))
    inner = win.Fig.Real.Image.copy()
    win.AnnRi.setValue((5, n))
    np.testing.assert_allclose(inner + win.Fig.Real.Image, total, rtol=1e-5)        # no ring counted twice


def test_at_least_one_ring(win, qapp):
    set_mode(win, qapp, "AnnMod")
    n = win.AnnRi.maximum()
    ring = win.D.annWidth * win.DfPxR
    win.AnnRi.setValue((3, 6))
    win.AnnRo_NF.setValue(3 * ring)                 # the outer radius down on the inner one
    assert win.AnnRi.value() == (3, 4)
    check(win)
    win.AnnRi.setValue((3, 6))
    win.AnnRi_NF.setValue(6 * ring)                 # and the inner one up on the outer
    assert win.AnnRi.value() == (5, 6)
    check(win)
    for both, expected in ((0, (0, 1)), (n, (n - 1, n))):
        win.AnnRi.setValue((both, both))
        assert win.AnnRi.value() == expected
        check(win)


def test_ring_pair():
    assert adc.ringPair(2, 5, 9) == adc.ringPair(5, 2, 9) == (2, 5)
    assert adc.ringPair(4, 4, 9) == (4, 5) and adc.ringPair(4, 4, 9, inner_moved=True) == (3, 4)
    assert adc.ringPair(0, 0, 9, inner_moved=True) == (0, 1)
    assert adc.ringPair(12, 15, 9) == (8, 9) and adc.ringPair(-3, 20, 9) == (0, 9)


def _drag(w, start, *ends):
    fig = w.Fig.Diffraction
    fig.canvas.draw()
    p = [fig.ax.transData.transform(x) for x in (start, *ends)]
    send = fig.canvas.callbacks.process
    send("button_press_event", MouseEvent("button_press_event", fig.canvas, *p[0], button=1))
    for q in p[1:]:
        send("motion_notify_event", MouseEvent("motion_notify_event", fig.canvas, *q))
    send("button_release_event", MouseEvent("button_release_event", fig.canvas, *p[-1], button=1))


def test_dragged_circle_ends_on_the_detector_edge(win, qapp):
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((0, 4))
    qapp.processEvents()
    handle = np.asarray(win.A.adf.point.get_offsets(), float)[1]
    out = (handle - win.B0) / np.hypot(*(handle - win.B0))
    _drag(win, handle, handle + 0.7 * out * win.D.annWidth, handle + 2.3 * out * win.D.annWidth)
    assert win.AnnRi.value() == (0, 6)
    check(win)                                      # snapped: the circle stayed at 6.3 rings


@pytest.mark.parametrize("rungs", [1, 3])
def test_dpc_and_com_use_the_pixels_of_the_mask(win, qapp, monkeypatch, rungs):
    used = {}
    real = compute.segmented_dpc
    monkeypatch.setattr(compute, "segmented_dpc",
                        lambda data, w, device=None: used.update(dpc=np.asarray(w)[:, 2] != 0) or real(data, w, device))
    real_com = compute.center_of_mass
    monkeypatch.setattr(compute, "center_of_mass",
                        lambda data, mask, *a: used.update(com=np.asarray(mask, bool).ravel()) or real_com(data, mask, *a))
    monkeypatch.setattr(adc, "RING_MOMENTS_RAM_FRACTION", 0)
    compute.clear_cache()
    win.A.comMoments = None
    for mode in ("DPCMod", "CoMMod"):
        set_mode(win, qapp, mode)
        win.NRung.setValue(rungs)
        win.AnnRi.setValue((1, 5))
        qapp.processEvents()
        check(win)
    np.testing.assert_array_equal(used["dpc"], used["com"])
    np.testing.assert_array_equal(used["com"], drawn_mask(win).ravel())


# ------------------------------------------------------------------------------- stale images (5)
@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod", "DPCMod"])
def test_scale_edit_updates_the_detector_and_its_images(win, qapp, mode):
    set_mode(win, qapp, mode)
    win.AnnRi.setValue((1, 5))
    qapp.processEvents()
    for factor in (1.6, 0.5):
        win.mradPx.setValue(win.mradPx.value() * factor)
        qapp.processEvents()
        assert win.A.k.max() == compute.radial_index(win.A.k.shape, win.B0, win.D.annWidth).max()
        assert win.AnnRi.maximum() == win.A.k.max() + 1
        check(win)


@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod", "DPCMod"])
def test_ring_width_updates_the_detector_and_its_images(win, qapp, mode):
    set_mode(win, qapp, mode)
    win.AnnRi.setValue((0, win.AnnRi.maximum()))
    qapp.processEvents()
    for step in (win.AnnStep.value() * 1.7, win.AnnStep.value()):
        win.AnnStep.setValue(step)
        qapp.processEvents()
        assert win.AnnRi.value() == (0, win.A.k.max() + 1)      # out to the last ring, as before
        check(win)


@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod"])
def test_swap_byte_order_recomputes(app, qapp, monkeypatch, tmp_path, mode):
    from quant4d.callbacks import datasetOptCallbacks as opt
    path = tmp_path / "counts.raw"
    (make_dataset() * 200).astype("<u2").tofile(path)
    import_raw(app, qapp, path, 6, 4, 24, 16, dtype="u2")
    set_mode(app, qapp, mode)
    app.AnnRi.setValue((0, 5))
    before = app.Fig.Real.Image.copy()
    monkeypatch.setattr(opt, "notifDLG", lambda *a, **k: "Yes")
    app.SettingsWindow.SwapByteOrder.click()
    qapp.processEvents()
    assert not np.allclose(app.Fig.Real.Image, before)
    check(app)


def test_nans_set_to_zero_updates_the_image(win, qapp, monkeypatch):
    from quant4d.callbacks import datasetOptCallbacks as opt
    set_mode(win, qapp, "AnnMod")
    win.Data[3, 5 * 24 + 11] = np.nan
    compute.release_device_data()
    win.UpdateImages.trigger()
    assert np.isnan(win.Fig.Real.Image).any()
    monkeypatch.setattr(opt, "checkNaN", lambda *a, **k: "Set NaNs to 0")
    opt.checkDataNaN(win)
    assert np.isfinite(win.Fig.Real.Image).all()
    check(win)


def test_session_keeps_the_radii_ring_width_and_background(win, qapp):
    set_mode(win, qapp, "CoMMod")
    win.AnnStep.setValue(win.AnnStep.value() * 1.4)
    win.AnnRi.setValue((1, 4))
    combo = win.SettingsWindow.ICoMBackground
    combo.setCurrentIndex(combo.findData("mean"))
    saved = state.capture(win)
    assert saved["annular"]["icom_background"] == "mean"
    assert saved["annular"]["outer_px"] == pytest.approx(4 * win.D.annWidth)
    image = win.Fig.Real.Image.copy()
    win.AnnStep.setValue(win.AnnStep.value() * 0.6)
    win.AnnRi.setValue((2, 9))
    combo.setCurrentIndex(combo.findData("none"))
    state.apply(win, saved)
    qapp.processEvents()
    assert combo.currentData() == "mean" and win.AnnRi.value() == (1, 4)
    np.testing.assert_allclose(win.Fig.Real.Image, image, rtol=1e-5)
    check(win)
    del saved["annular"]["icom_background"]         # a session from before there was a choice
    state.apply(win, saved)
    assert combo.currentData() == "plane"


# --------------------------------------------------------------------------- Math masks follow (5)
@pytest.fixture()
def cust(win, qapp):
    set_mode(win, qapp, "CustMod")

    def new(button, formula=None):
        getattr(win, button).click()
        qapp.processEvents()
        m = list(win.A.Custom.values())[-1]
        if formula is not None:
            m.formula = formula
            from quant4d.callbacks import customDetectorCallbacks as cd
            cd._computeMask(win, m)
            win.UpdateImages.trigger()
        return m
    yield win, new
    while win.A.Custom:
        win.CDT.selectRow(0)
        win.CDDelMask.click()
        qapp.processEvents()


def test_math_masks_follow_the_masks_they_use(cust, qapp):
    from quant4d.callbacks import customDetectorCallbacks as cd
    win, new = cust
    a = new("CDNewCircle")
    b = new("CDNewMath", f"1-{a.id}")
    c = new("CDNewMath", f"{b.id}*2")
    before = b.mask.copy()
    win.CDT.selectRow(0)
    a.r1 += 2.0
    cd._computeMask(win, a)
    assert not np.array_equal(b.mask, before)
    np.testing.assert_allclose(b.mask, 1 - a.mask)
    np.testing.assert_allclose(c.mask, 2 * b.mask)              # through the other formula
    c.formula = a.id                                            # in dependency order, not that of the list
    b.formula = f"{c.id}+1"
    a.r1 -= 1.0
    cd._computeAll(win)
    np.testing.assert_allclose(b.mask, a.mask + 1)
    a.r1 += 1.0
    cd._computeMask(win, a)
    np.testing.assert_allclose(b.mask, a.mask + 1)


def test_math_mask_follows_a_drag(cust, qapp):
    win, new = cust
    a = new("CDNewCircle")
    b = new("CDNewMath", f"1-{a.id}")
    win.CDT.selectRow(0)
    qapp.processEvents()
    centre = np.asarray(a.handles[0].center, float).ravel()[:2]
    start = a.mask.copy()
    # by the centre point, which moves the aperture
    _drag(win, np.asarray(a.handles[0].point.get_offsets(), float)[0], centre + (2, 1), centre + (4, 1))
    assert not np.array_equal(a.mask, start)
    np.testing.assert_allclose(b.mask, 1 - a.mask)
    assert not any(art.get_animated() for m in (a, b) for art in m.artists)


def test_circular_formulas_and_deleted_masks(cust, qapp, monkeypatch):
    from quant4d.callbacks import customDetectorCallbacks as cd
    win, new = cust
    a = new("CDNewCircle")
    b = new("CDNewMath", f"1-{a.id}")
    c = new("CDNewMath", f"{b.id}+{a.id}")
    b.formula = f"{c.id}-{a.id}"                    # b and c use each other
    a.r1 += 1
    cd._computeMask(win, a)                         # ends
    cd._computeAll(win)
    b.formula = f"1-{a.id}"
    cd._computeMask(win, b)
    kept = b.mask.copy()
    told = []
    monkeypatch.setattr(cd, "_tell", lambda *args: told.append(args[2]))
    win.CDT.selectRow(0)
    win.CDDelMask.click()
    qapp.processEvents()
    assert a.id not in win.A.Custom and told        # said that the formula has lost its mask
    np.testing.assert_array_equal(b.mask, kept)
    b.formula = "1"
    c.formula = "1"


def test_session_with_a_math_mask_listed_before_its_masks(cust, qapp):
    win, new = cust
    a = new("CDNewCircle")
    b = new("CDNewMath", f"1-{a.id}")
    saved = state.capture(win)
    saved["custom"]["masks"].reverse()
    state.apply(win, saved)
    np.testing.assert_allclose(win.A.Custom[b.id].mask, 1 - win.A.Custom[a.id].mask)


# ------------------------------------------------------------------------------------- iCoM (3)
def _atoms(ny, nx, deg, spacing=6.7, sigma=1.3):
    """Potential of a turned lattice of atoms and its gradient."""
    y, x = np.mgrid[0:ny, 0:nx].astype(float)
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    phi, gx, gy = np.zeros((3, ny, nx))
    for i in range(-15, 16):
        for j in range(-15, 16):
            dx, dy = x - spacing * (i * c - j * s) - 3, y - spacing * (i * s + j * c) - 2
            g = np.exp(-(dx ** 2 + dy ** 2) / (2 * sigma ** 2))
            phi, gx, gy = phi + g, gx - dx / sigma ** 2 * g, gy - dy / sigma ** 2 * g
    return phi, gx, gy


@pytest.fixture()
def atoms_app(app, qapp, tmp_path):
    """Load a scan whose CoM is the gradient of an atomic potential, seen with a rotated, flipped scan
    (a thin phase object: the pattern's centre of mass is deflected towards the atoms) and descan."""
    def load(angle, flip, deg=11.0, descan=0.4):
        phi, gx, gy = _atoms(NFY * 2, NFX * 2, deg)
        scale = 0.35 / np.hypot(gx, gy).max()
        u, v = compute.rotate_field(gx * scale, gy * scale, -angle)
        v = -v if flip else v
        y, x = np.mgrid[0:NFY * 2, 0:NFX * 2].astype(float)
        u, v = u + descan * (x / x.max() - 0.5), v - descan * (y / y.max() - 0.5)
        yy, xx = np.mgrid[0:NPY, 0:NPX].astype(float)
        # a Gaussian disc: its centre of mass moves with it exactly
        data = np.exp(-((xx - 11.5 - u[..., None, None]) ** 2 + (yy - 7.5 - v[..., None, None]) ** 2) / 6)
        path = tmp_path / f"atoms_{angle:.0f}_{flip}.raw"
        data.astype("<f4").tofile(path)
        import_raw(app, qapp, path, NFX * 2, NFY * 2, NPX, NPY)
        app.A.tb.center = np.array([11.5, 7.5])
        app.A.tb.updateCircle.emit()
        qapp.processEvents()
        return phi
    return load


@pytest.mark.parametrize("angle, flip", [(37, False), (215, False), (120, True), (300, True)])
def test_first_visit_gives_bright_atoms(app, qapp, atoms_app, angle, flip):
    phi = atoms_app(angle, flip)
    set_mode(app, qapp, "CoMMod")
    app.AnnRi.setValue((0, app.AnnRi.maximum()))
    app.AutoCurl.click()
    qapp.processEvents()
    assert abs((app.ScanDir_NF.value() - angle + 180) % 360 - 180) < 2 and app.ScanDirYFlip.isChecked() == flip
    assert np.corrcoef(app.Fig.iCoM.Image.ravel(), phi.ravel())[0, 1] > 0.9
    assert app.ScanDirNote.text() == adc.NOTE_ASSUMED

    icom, comx = app.Fig.iCoM.Image.copy(), app.Fig.CoMX.Image.copy()
    app.ScanDir180.click()                              # the other one of the two
    qapp.processEvents()
    assert abs((app.ScanDir_NF.value() - angle) % 360 - 180) < 2
    np.testing.assert_allclose(app.Fig.iCoM.Image, -icom, atol=1e-5)
    np.testing.assert_allclose(app.Fig.CoMX.Image, -comx, atol=1e-5)
    app.ScanDir180.click()
    np.testing.assert_allclose(app.Fig.iCoM.Image, icom, atol=1e-5)


def test_background_is_taken_off_for_icom_only(app, qapp, atoms_app):
    phi = atoms_app(0, False)
    set_mode(app, qapp, "CoMMod")
    combo = app.SettingsWindow.ICoMBackground
    assert combo.currentData() == "plane"
    raw = {i: app.Fig[i].Image.copy() for i in ("CoMX", "CoMY", "CoMMag", "dCoM")}
    good = np.corrcoef(app.Fig.iCoM.Image.ravel(), phi.ravel())[0, 1]
    for name in ("mean", "none", "plane"):
        combo.setCurrentIndex(combo.findData(name))
        lo, hi = adc.bandpassLimits(app)
        expected = compute.fourier_bandpass(
            compute.integrate_field(app.Fig.CoMX.Image, app.Fig.CoMY.Image, name), lo, hi, boundary="mirror")
        np.testing.assert_allclose(app.Fig.iCoM.Image, expected)
        for i, image in raw.items():
            np.testing.assert_array_equal(app.Fig[i].Image, image)
        if name != "plane":
            assert np.corrcoef(app.Fig.iCoM.Image.ravel(), phi.ravel())[0, 1] < good - 0.2
    # nothing is filtered out by default
    np.testing.assert_allclose(app.Fig.iCoM.Image, compute.integrate_field(app.Fig.CoMX.Image, app.Fig.CoMY.Image, "plane"))


def test_ambiguous_half_turn_says_so(app, qapp, atoms_app, monkeypatch):
    atoms_app(20, False)
    monkeypatch.setattr(compute, "resolve_half_turn", lambda fx, fy, angle, flip, **k: (angle, 0.1))
    set_mode(app, qapp, "CoMMod")
    assert app.ScanDirNote.text() == adc.NOTE_AMBIGUOUS
    app.ScanDir_NF.setValue(100)
    assert app.ScanDirNote.text() == adc.NOTE_AUTO


# -------------------------------------------------------------------------------- line scans (6b)
@pytest.mark.filterwarnings("ignore::DeprecationWarning")     # (as an error, it hid the failure: numpy then kept the array)
def test_an_image_of_one_pixel_is_drawn(app, qapp, tmp_path):
    from quant4d.callbacks.plotting import plotImage
    path = tmp_path / "point.raw"
    make_dataset(1, 1).astype("<f4").tofile(path)
    import_raw(app, qapp, path, 1, 1, 24, 16)
    for value in (5.0, 0.5, -3.0, np.nan):          # (both display limits are the value itself)
        app.Fig.Real.Image = np.full((1, 1), value)
        plotImage(app, "Real")
        assert app.ImageAx.Real.get_array().shape == (1, 1)


@pytest.mark.parametrize("nfx, nfy", [(1, 9), (9, 1), (2, 7), (1, 1)])
def test_line_scans_enter_every_mode(app, qapp, tmp_path, monkeypatch, nfx, nfy):
    import sys
    raised, told = [], []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: raised.append(exc[1]))
    monkeypatch.setattr(utils, "notifDLG", lambda *a, **k: told.append(a) or "")
    path = tmp_path / "line.raw"
    make_dataset(nfx, nfy).astype("<f4").tofile(path)
    import_raw(app, qapp, path, nfx, nfy, 24, 16)
    for mode in ("AlignMod", "AnnMod", "CoMMod", "DPCMod", "VrApMod", "CustMod", "CoMMod", "AnnMod"):
        set_mode(app, qapp, mode)
        assert not raised, (mode, raised)
        assert app.isEnabled() and app.SettingsWindow.isEnabled()
        if mode == "CustMod":
            app.CDNewCircle.click()
        assert app.Fig.Real.Image.shape == (nfy, nfx) and np.isfinite(app.Fig.Real.Image).all()
        if mode in ("AnnMod", "CoMMod", "DPCMod"):
            app.AnnRi.setValue((0, 5))
            app.AutoCurl.click()
            check(app)
        if mode in ("CoMMod", "DPCMod"):
            for i in ("CoMX", "CoMY", "CoMMag", "iCoM", "dCoM"):
                assert app.Fig[i].Image.shape == (nfy, nfx) and np.isfinite(app.Fig[i].Image).all(), i
    assert not raised and not told


# ------------------------------------------------------------ radii over many changes; the bandpass filter
def _radii_px(win):
    return np.array(win.AnnRi.value()) * win.D.annWidth


def test_radii_come_back_with_the_beam_and_the_scale(win, qapp):
    """Rounding the radii to rings (or the pattern's edge) added up over the steps of a drag or an edit."""
    set_mode(win, qapp, "AnnMod")
    n = win.AnnRi.maximum()
    win.AnnRi.setValue((2, n - 1))
    before, scale = _radii_px(win), win.mradPx.value()
    x, y = win.TBX.value(), win.TBY.value()
    set_mode(win, qapp, "AlignMod")
    for bx, by in ((0, 0), (x / 2, y), (x, y)):             # nearer to and farther from the corners
        win.TBX.setValue(bx)
        win.TBY.setValue(by)
    np.testing.assert_allclose(_radii_px(win), before, atol=1e-6)
    set_mode(win, qapp, "AnnMod")
    for f in np.r_[np.linspace(1, 2, 21), np.linspace(2, 1, 21)]:
        win.mradPx.setValue(scale * f)
    np.testing.assert_allclose(_radii_px(win), before, atol=win.D.annWidth / 2 + 1e-6)
    win.AnnRi.setValue((0, win.AnnRi.maximum()))            # the user's choice of everything stays that
    set_mode(win, qapp, "AlignMod")
    win.TBX.setValue(0)
    assert win.AnnRi.value()[1] == win.AnnRi.maximum()


def test_a_session_bandpass_fits_a_scan_of_another_size(win, qapp):
    set_mode(win, qapp, "CoMMod")
    top = adc._bandpassMax(win)
    imp = state.capture(win)["dataset"]["import_"]
    nx = win.D.NFrX
    small = {**imp, "scan": [nx // 2, win.D.NFrY // 2], "scan_part": None}
    full = np.ceil(np.hypot(nx // 2 // 2, (win.D.NFrY // 2 // 2) * (nx // 2) / (win.D.NFrY // 2)))
    assert state._bandpass_here(win, (0, full), small) == (0, top)
    ratio = nx / (nx // 2)
    assert state._bandpass_here(win, (0.5, 1), small) == pytest.approx((0.5 * ratio, ratio))
    assert state._bandpass_here(win, (0.5, 1), imp) == (0.5, 1)
    win.D.ScanStep, win.D.ScanUnits = 1.0, "A"
    small = {**small, "scan_step": 1.0, "scan_units": "nm"}
    assert state._bandpass_here(win, (0.5, 1), small) == pytest.approx((0.05 * ratio, 0.1 * ratio))


def test_undo_after_swapping_the_scan_axes_keeps_every_frequency(app, qapp, tmp_path):
    from quant4d.callbacks import undo
    path = tmp_path / "s.raw"
    np.random.default_rng(0).random((80, 64), dtype="f4").tofile(path)
    import_raw(app, qapp, path, 4, 20, 8, 8)
    set_mode(app, qapp, "CoMMod")
    text, _ = undo._snapshot(app)
    app.D.NFrX, app.D.NFrY = 20, 4
    top = adc._bandpassMax(app)
    c = state.loads(text)
    assert state._bandpass_here(app, c["calibration"]["bandpass"], c["dataset"]["import_"]) == (0, top)


def test_ring_step_changed_outside_annular_mode_keeps_the_radii(win, qapp):
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((2, 6))
    before = _radii_px(win)
    set_mode(win, qapp, "AlignMod")
    win.AnnStep.setValue(win.AnnStep.value() * 2)
    a = state.capture(win)["annular"]
    assert (a["inner_px"], a["outer_px"]) == pytest.approx(tuple(before), abs=1e-6)


def test_moving_one_radius_keeps_what_was_asked_of_the_other(win, qapp):
    set_mode(win, qapp, "AlignMod")
    x, y = win.TBX.value(), win.TBY.value()
    win.TBX.setValue(0)
    win.TBY.setValue(0)
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((2, win.AnnRi.maximum() - 1))
    outer = _radii_px(win)[1]
    set_mode(win, qapp, "AlignMod")
    win.TBX.setValue(x)
    win.TBY.setValue(y)
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((3, win.AnnRi.value()[1]))
    set_mode(win, qapp, "AlignMod")
    win.TBX.setValue(0)
    win.TBY.setValue(0)
    assert _radii_px(win)[1] == pytest.approx(outer) and win.AnnRi.value()[0] == 3
