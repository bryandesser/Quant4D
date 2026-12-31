"""Fit beam position (Alignment mode, callbacks.beam_fit): every detector follows the beam, a fit that
is not good enough is not used, and off means off."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from conftest import import_raw, set_mode, wait_until

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from test_beam import simulate  # noqa: E402

from quant4d.callbacks import beam_fit, compute, session  # noqa: E402
from quant4d.callbacks import batch as bt  # noqa: E402
from quant4d.callbacks import state as st  # noqa: E402
from quant4d.callbacks import undo  # noqa: E402

pytestmark = pytest.mark.ui

SCAN, DET, RADIUS = (24, 30), (40, 44), 6.0             # (rows, columns); no two sizes alike


def _write(path, **kw):
    data, offsets = simulate(**{**dict(scan=SCAN, det=DET, radius=RADIUS, dose=200.0, deflection=0.3), **kw})
    data.astype("<f4").tofile(path)
    return data, offsets


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("beam")
    made = {"moving": {}, "other": dict(slope_x=(-1.5, 0.4), slope_y=(0.5, 2.0), seed=3), "low": dict(dose=8.0),
            "noise": dict(dose=0.05), "still": dict(slope_x=(0, 0), slope_y=(0, 0), deflection=0.0)}
    return {name: (folder / f"{name}.raw", *_write(folder / f"{name}.raw", **kw)) for name, kw in made.items()}


def _open(win, qapp, path):
    import_raw(win, qapp, path, SCAN[1], SCAN[0], DET[1], DET[0])
    _align(win)


def _align(win):
    win.TBR.setValue(RADIUS)
    win.TBX.setValue(DET[1] / 2 - 0.3)
    win.TBY.setValue(DET[0] / 2 + 0.2)


@pytest.fixture()
def win(app, qapp, files):
    _open(app, qapp, files["moving"][0])
    yield app


def _tick(win, qapp, on=True):
    if win.BeamFit.isChecked() != on:
        win.BeamFit.click()
    qapp.processEvents()


def _background(win):
    return win.SettingsWindow.ICoMBackground.currentData()


def _fieldImages(win):
    return [np.array(win.Fig[i].Image) for i in ("CoMX", "CoMY", "iCoM", "dCoM")]


def _images(win, qapp):
    """Every image of every mode.  (The first visit to CoM resets the inner radius.)"""
    set_mode(win, qapp, "CoMMod")
    out = {}
    for mode in ("AnnMod", "VrApMod", "CoMMod", "DPCMod"):
        set_mode(win, qapp, mode)
        out[mode] = np.array(win.Fig.Real.Image)
        if mode in ("CoMMod", "DPCMod"):
            for name, image in zip(("CoMX", "CoMY", "iCoM", "dCoM"), _fieldImages(win)):
                out[mode, name] = image
    return out


def _same(a, b):
    """The CoM comes from one pass over the data or, once there, from the per-ring moments: those two
    differ in the last digits."""
    assert a.keys() == b.keys()
    for key in a:
        if "CoMMod" in key:
            _close([a[key]], [b[key]])
        else:
            np.testing.assert_array_equal(a[key], b[key], err_msg=str(key))


def _close(a, b):
    for x, y in zip(a, b):
        np.testing.assert_allclose(x, y, atol=1e-5 * np.abs(y).max())


# ---------------------------------------------------------------------------
# Off
# ---------------------------------------------------------------------------
def test_off_by_default_and_nothing_follows(win, qapp):
    assert not win.BeamFit.isChecked() and win.P.BeamFit is None and beam_fit.beamPath(win) is None
    assert _background(win) == "plane"
    set_mode(win, qapp, "AnnMod")
    ri, ro = win.AnnRi.value()
    k = compute.radial_index(DET, win.B0, win.D.annWidth)
    rings = compute.ring_integrals(win.Data, k, None).reshape(*SCAN, -1)
    np.testing.assert_array_equal(win.adfImages, rings)
    np.testing.assert_array_equal(np.asarray(win.Fig.Real.Image), rings[..., int(ri):int(ro)].sum(-1))
    assert "beam_fit" not in st.capture(win)["calibration"]
    assert "qx0" not in win.calibration()


def test_images_are_the_same_after_on_and_off(win, qapp):
    before = _images(win, qapp)
    _tick(win, qapp)
    on = _images(win, qapp)
    for key in ("AnnMod", "VrApMod", ("CoMMod", "CoMX"), ("DPCMod", "CoMX")):
        assert not np.array_equal(before[key], on[key]), key
    _tick(win, qapp, False)
    assert _background(win) == "plane" and "Off" in win.BeamFitNote.text()
    _same(before, _images(win, qapp))


# ---------------------------------------------------------------------------
# On: every mode against a loop over the frames
# ---------------------------------------------------------------------------
@pytest.fixture()
def on(win, qapp, files):
    _tick(win, qapp)
    fit = win.P.BeamFit.fit
    assert fit.good and win.BeamFit.isChecked()
    assert np.sqrt(((fit.offsets() - files["moving"][2]) ** 2).sum(-1).mean()) < 0.06
    return win


def _centres(win):
    """The detector's centre and the exact beam position at every frame."""
    path = win.P.BeamFit.path
    return [(np.asarray(win.B0) + path.shifts[g], np.asarray(win.B0) + o) for g, o in zip(path.groups, path.offsets)]


def _annulus(win, centre):
    """The rings in use about *centre*; pixels on a circle count in part."""
    (ri, ro), w = win.AnnRi.value(), float(win.D.annWidth)
    y, x = np.mgrid[:DET[0], :DET[1]]
    r = np.hypot(x - centre[0], y - centre[1])

    def beyond(ring):
        return np.clip((r - ring * w) / min(w, 1) + 0.5, 0, 1)
    last = win.adfImages.shape[-1]
    return (beyond(int(ri)) if ri > 0 else 1.0) - (beyond(int(ro)) if ro < last else 0.0)


def _smooth(mask, centre):
    """The mean of ``mask(centre)`` over 4 x 4 positions within a pixel."""
    sub = (np.arange(4) - 1.5) / 4
    return np.mean([np.asarray(mask(np.array([centre[0] + i, centre[1] + j])), float) for j in sub for i in sub], axis=0)


def test_says_what_was_measured(on):
    assert on.BeamFitNote.text().startswith("Movement ") and "known to" in on.BeamFitNote.text()
    assert on.StatusSummary.text().startswith("Beam position fitted")
    assert _background(on) == "mean"
    assert "cannot tell them apart" in on.BeamFit.toolTip()


def test_annular(on, qapp):
    set_mode(on, qapp, "AnnMod")
    on.AnnRi.setValue((0, 3))
    qapp.processEvents()
    expected = [(frame.reshape(DET) * _annulus(on, c)).sum() for frame, (c, _) in zip(on.Data, _centres(on))]
    np.testing.assert_allclose(np.ravel(on.Fig.Real.Image), expected, rtol=1e-5)


@pytest.mark.parametrize("moments", [True, False])
def test_com(on, qapp, files, moments, monkeypatch):
    if not moments:                     # a detector too large for the per-ring moments
        monkeypatch.setattr(compute, "ring_moments_bytes", lambda *a: 1 << 60)
    set_mode(on, qapp, "CoMMod")
    on.AnnRi.setValue((0, on.P.NRings // 2))
    qapp.processEvents()
    y, x = np.mgrid[:DET[0], :DET[1]]
    expected = []
    for frame, (c, exact) in zip(on.Data, _centres(on)):
        w = frame.reshape(DET) * _annulus(on, c)
        expected.append([(w * (x - exact[0])).sum() / w.sum(), (w * (y - exact[1])).sum() / w.sum()])
    expected = np.array(expected)
    got = np.stack([np.ravel(on.Fig.CoMX.Image), np.ravel(on.Fig.CoMY.Image)], -1)
    turned = np.stack(compute.rotate_field(expected[:, 0], expected[:, 1] * (-1 if on.ScanDirYFlip.isChecked() else 1),
                                           on.ScanDir.value()), -1)
    np.testing.assert_allclose(got, turned, atol=2e-4)
    # the movement of the beam is gone from the field, not merely smaller
    offsets = files["moving"][2]
    assert max(abs(np.corrcoef(offsets[:, i], expected[:, i])[0, 1]) for i in (0, 1)) < 0.2


def test_dpc(on, qapp):
    set_mode(on, qapp, "DPCMod")
    ri, ro = (int(v) for v in on.AnnRi.value())
    width = float(on.D.annWidth)
    still = compute.segment_weights(compute.annular_mask(compute.radial_index(DET, on.B0, width), ri, ro), on.B0,
                                    ri * width, ro * width, on.NSeg.value(), on.NRung.value(), on.DetRot.value())
    expected = []
    for frame, (c, exact) in zip(on.Data, _centres(on)):    # the segments move as an image
        w = np.stack([compute.shift_mask(m, *(c - on.B0)).ravel() for m in still.T.reshape(3, *DET)], axis=1)
        expected.append(np.ravel(compute.segmented_dpc(frame[None], w)) - (exact - c))
    x, y = np.array(expected).T
    x, y = compute.rotate_field(x, y * (-1 if on.ScanDirYFlip.isChecked() else 1), on.ScanDir.value())
    np.testing.assert_allclose(np.ravel(on.Fig.CoMX.Image), x, atol=2e-4)
    np.testing.assert_allclose(np.ravel(on.Fig.CoMY.Image), y, atol=2e-4)


@pytest.mark.parametrize("invert", [False, True])
def test_virtual_aperture(on, qapp, invert):
    set_mode(on, qapp, "VrApMod")
    if on.VrApInvert.isChecked() != invert:
        on.VrApInvert.click()
    qapp.processEvents()
    centre, r = np.asarray(on.P.VrApXY, float), float(on.VrApR.value())
    assert r > 0
    expected = []
    for frame, (c, _) in zip(on.Data, _centres(on)):
        mask = _smooth(lambda at: compute.circles_mask(DET, [centre + (at - on.B0)], r), c)
        expected.append((frame.reshape(DET) * (1 - mask if invert else mask)).sum())
    np.testing.assert_allclose(np.ravel(on.Fig.Real.Image), expected, rtol=1e-5)


@pytest.mark.parametrize("mode", ["Union", "Color Mix"])
def test_custom_detectors(on, qapp, mode):
    from quant4d.callbacks.compute import custom as cm
    set_mode(on, qapp, "CustMod")
    on.CDInterMask.setCurrentText(mode)
    on.CDNewCircle.click()
    qapp.processEvents()
    c = list(on.A.Custom.values())[-1]
    p, r = np.asarray(c.p1, float), float(c.r1)
    b0 = np.asarray(on.B0)
    expected = [(frame.reshape(DET) * _smooth(lambda at: cm.circle_detector(DET, p + at - b0, r, at, c.mirrored, c.intra),
                                              centre)).sum() for frame, (centre, _) in zip(on.Data, _centres(on))]
    np.testing.assert_allclose(np.ravel(on.Fig.Real.Image), np.array(expected) * c.weight, rtol=1e-5)
    on.CDInvert.click()
    qapp.processEvents()
    inverted = np.ravel(on.Fig.Real.Image)
    np.testing.assert_allclose(inverted, on.Data.sum(axis=1) - expected, rtol=1e-4)


def test_color_mix_follows(on, qapp):
    """Two masks in pure colours: each colour channel is the image of its own mask."""
    from quant4d.callbacks.compute import custom as cm
    set_mode(on, qapp, "CustMod")
    on.CDInterMask.setCurrentText("Color Mix")
    for _ in range(2):
        on.CDNewCircle.click()
        qapp.processEvents()
    a, b = on.A.Custom.values()
    a.color, b.color = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    b.p1 = np.asarray(b.p1, float) + (5, 0)
    from quant4d.callbacks import customDetectorCallbacks as cd
    cd._computeAll(on)
    cd._plotCustom(on)
    rgb = np.array(on.Fig.Real.ColorMix)
    assert rgb.shape == (*SCAN, 3)
    b0 = np.asarray(on.B0)
    for k, c in enumerate((a, b)):
        image = [(f.reshape(DET) * _smooth(lambda at: cm.circle_detector(
            DET, np.asarray(c.p1) + at - b0, float(c.r1), at, c.mirrored, c.intra), centre)).sum()
            for f, (centre, _) in zip(on.Data, _centres(on))]
        assert np.corrcoef(np.ravel(rgb[..., k]), image)[0, 1] > 0.9999


@pytest.mark.parametrize("button", ["CDNewCircle", "CDNewGrid", "CDNewGridNoCenter", "CDNewBandpass", "CDNewWedge"])
def test_a_shape_drawn_again_is_the_shape_moved(win, qapp, button):
    """The function that follows the beam gives the drawn mask at the mean position, and for a whole
    pixel the same mask one pixel further."""
    from quant4d.callbacks.customDetectorCallbacks import _followingMask
    set_mode(win, qapp, "CustMod")
    getattr(win, button).click()
    qapp.processEvents()
    c = list(win.A.Custom.values())[-1]
    at = _followingMask(win, c, 3.0)
    np.testing.assert_array_equal(at(np.zeros(2)), np.asarray(c.mask, float))
    np.testing.assert_allclose(at(np.array([2.0, -1.0]))[2:-3, 4:-4], np.asarray(c.mask, float)[3:-2, 2:-6], atol=1e-6)


# ---------------------------------------------------------------------------
# Good enough or not
# ---------------------------------------------------------------------------
def test_low_signal(app, qapp, files):
    """8 counts per pattern: the blocks grow until the beam is found."""
    path, _, offsets = files["low"]
    _open(app, qapp, path)
    _tick(app, qapp)
    fit = app.P.BeamFitLast
    assert fit.good, fit.message
    assert np.sqrt(((fit.offsets() - offsets) ** 2).sum(-1).mean()) < 0.4 * fit.movement


@pytest.mark.parametrize("name, says", [("noise", "Not "), ("still", "Not needed")])
def test_a_poor_fit_is_not_used(app, qapp, files, name, says):
    _open(app, qapp, files[name][0])
    before = _images(app, qapp)
    set_mode(app, qapp, "AlignMod")
    _tick(app, qapp)
    assert not app.BeamFit.isChecked() and app.P.BeamFit is None
    assert app.BeamFitNote.text().startswith(says) and app.BeamFitNote.property("state") == "warn"
    assert _background(app) == "plane"
    _same(before, _images(app, qapp))


def test_an_error_is_said_in_the_note(win, qapp, monkeypatch):
    def fail(*a, **k):
        raise MemoryError("no room")
    monkeypatch.setattr(compute, "fit_beam", fail)
    _tick(win, qapp)
    assert not win.BeamFit.isChecked() and win.BeamFitNote.text() == "Not fitted: no room"


# ---------------------------------------------------------------------------
# iCoM background
# ---------------------------------------------------------------------------
def test_background_comes_back_unless_changed(win, qapp):
    combo = win.SettingsWindow.ICoMBackground
    combo.setCurrentIndex(combo.findData("none"))
    _tick(win, qapp)
    assert _background(win) == "mean"
    _tick(win, qapp, False)
    assert _background(win) == "none"
    _tick(win, qapp)
    combo.setCurrentIndex(combo.findData("plane"))          # the user's own choice while the fit is in use
    _tick(win, qapp, False)
    assert _background(win) == "plane"


# ---------------------------------------------------------------------------
# Area and settings
# ---------------------------------------------------------------------------
def _roi(win, qapp, y0, y1, x0, x1):
    mask = np.zeros(SCAN)
    mask[y0:y1, x0:x1] = 1
    win.Mask.RealROIFile = mask
    index = win.RealROIShape.findData("file")
    from quant4d.callbacks.signals import signals_blocked
    with signals_blocked(win.RealROIShape):
        win.RealROIShape.setCurrentIndex(index)
    return mask > 0


def test_a_vacuum_area_keeps_the_field(app, qapp, tmp_path):
    """Half of the scan is vacuum, the other half has a field that grows linearly from the edge: a fit
    to the vacuum leaves the field in CoM, a fit to the whole scan takes much of it away."""
    offsets_field = np.zeros(SCAN)
    offsets_field[:, 15:] = np.linspace(0, 1.5, 15)
    data, descan = simulate(scan=SCAN, det=DET, dose=400.0)
    moved = np.stack([np.roll(f.reshape(DET), 0) for f in data])
    for f, d in enumerate(offsets_field.ravel()):
        moved[f] = compute.shift_mask(moved[f], d, 0)
    path = tmp_path / "field.raw"
    moved.astype("<f4").tofile(path)
    _open(app, qapp, path)
    app.ScanDir.setValue(0)
    region = _roi(app, qapp, 0, SCAN[0], 0, 14)
    np.testing.assert_array_equal(beam_fit.roiRegion(app), region)

    def slope(settings):
        beam_fit.fitBeamPosition(app, settings)
        assert app.P.BeamFit is not None, app.P.BeamFitLast.message
        centre = _centres(app)
        x = [np.subtract(e, app.B0)[0] for _, e in centre]
        return np.sqrt(np.mean((np.array(x) - descan[:, 0] - (np.mean(x) - descan[:, 0].mean())) ** 2))
    vacuum, whole = slope(beam_fit.Settings(region=region)), slope(beam_fit.Settings())
    assert vacuum < 0.15 < 0.3 < whole


def test_a_declined_area_is_not_fitted_again_by_the_box(on, qapp):
    """The box fits with the settings that last worked, and the line says when an area was used."""
    _tick(on, qapp, False)
    small = np.zeros(SCAN, bool)
    small[2:4, 2:5] = True
    beam_fit.fitBeamPosition(on, beam_fit.Settings(region=small))
    assert on.P.BeamFit is None and "area: under 1 % of the scan" in on.BeamFitNote.text()
    assert "last good fit" in on.BeamFitNote.toolTip()
    assert on.P.BeamFitSettings.region is small             # what Details shows
    _tick(on, qapp)
    assert on.P.BeamFit is not None and on.P.BeamFit.settings.region is None
    half = np.zeros(SCAN, bool)
    half[:, :15] = True
    beam_fit.fitBeamPosition(on, beam_fit.Settings(region=half))
    if on.P.BeamFit is not None:
        assert "(area: 50 % of the scan)" in on.BeamFitNote.text() and "Area: 50 %" in on.BeamFitNote.toolTip()
    else:
        assert "area: 50 % of the scan" in on.BeamFitNote.text()


def test_details_window(on, qapp, tmp_path):
    on.BeamFitDetails.click()
    window = on.beamFitWindow
    assert window.isVisible() and "The detectors follow the beam" in window.quality.text()
    assert len(window.fig.axes) == 6                        # four maps, two colour bars
    window.model.setCurrentIndex(window.model.findData("parabola"))
    window.block.setValue(4)
    window.fitButton.click()
    assert on.P.BeamFit.fit.model == "parabola" and on.P.BeamFit.fit.block == (4, 4)
    path = window.save("npy", tmp_path / "beam")
    np.testing.assert_allclose(np.load(path), on.P.BeamFit.fit.surface())
    assert Path(window.save("png", tmp_path / "beam")).stat().st_size > 5000
    window.region.setCurrentIndex(window.region.findData("roi"))
    fit = on.P.BeamFit
    window.fitButton.click()                                # no ROI: nothing is fitted
    assert on.P.BeamFit is fit and "Draw a real-space ROI" in window.quality.text()
    window.close()


# ---------------------------------------------------------------------------
# Another beam, other data
# ---------------------------------------------------------------------------
def test_moving_the_beam_centre_keeps_the_fit(on, qapp):
    key = on.P.BeamFit.path.key
    on.TBX.setValue(on.TBX.value() + 1)
    assert on.P.BeamFit.path.key == key and on.BeamFitNote.property("state") == "ok"
    on.TBR.setValue(RADIUS * 1.5)
    assert "fit again" in on.BeamFitNote.text() and on.P.BeamFit is not None


def test_a_new_import_turns_it_off(on, qapp, files):
    _open(on, qapp, files["other"][0])
    assert on.P.BeamFit is None and not on.BeamFit.isChecked() and on.P.BeamFitLast is None
    assert _background(on) == "plane"


def _swap_dataset(on, qapp, path, det=DET):
    from quant4d.callbacks.import_io import importSelectFile
    on.actionSwap_Dataset.trigger()
    iw = on.ImportWindow
    importSelectFile(on, path=str(path))
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name, value in (("DNPxX", det[1]), ("DNPxY", det[0]), ("DNFrX", SCAN[1]), ("DNFrY", SCAN[0])):
        getattr(iw, name).setValue(value)
    qapp.processEvents()
    if not iw.ImpKeepP.isChecked():
        iw.ImpKeepP.click()
    assert iw.ImpKeepP.isChecked()
    done = []
    on._afterImport = [lambda: done.append(True)]
    iw.ImportDataButton.click()
    wait_until(qapp, lambda: done)
    qapp.processEvents()


def test_swapped_dataset_is_fitted_again(on, qapp, files):
    before = on.P.BeamFit.fit
    set_mode(on, qapp, "AnnMod")
    _swap_dataset(on, qapp, files["other"][0])
    np.testing.assert_array_equal(on.Data, files["other"][1])
    assert on.P.BeamFit is not None and on.P.BeamFit.fit is not before and _background(on) == "mean"
    expected = [(f.reshape(DET) * _annulus(on, c)).sum() for f, (c, _) in zip(on.Data, _centres(on))]
    np.testing.assert_allclose(np.ravel(on.Fig.Real.Image), expected, rtol=1e-5)
    assert np.sqrt(((on.P.BeamFit.fit.offsets() - files["other"][2]) ** 2).sum(-1).mean()) < 0.06
    _tick(on, qapp, False)
    assert _background(on) == "plane"


@pytest.mark.parametrize("answer, kept", [("Yes", False), ("No. Revert", True)])
def test_byte_order(on, qapp, monkeypatch, answer, kept):
    from quant4d.callbacks import datasetOptCallbacks as opt
    before = on.P.BeamFit.fit
    undo.record(on)
    steps = len(on.history.undo)

    def question(*a, **k):                                  # the undo timer runs while it is open
        assert not on.BeamFit.isChecked() and "fitted" not in on.StatusSummary.text()
        assert beam_fit.beamPath(on) is None and on.BeamFitNote.text() == beam_fit.NOTE_CHANGED
        assert not undo.record(on) and len(on.history.undo) == steps
        assert st.capture(on)["annular"]["icom_background"] == "plane"
        return answer
    monkeypatch.setattr(opt, "notifDLG", question)
    on.SettingsWindow.SwapByteOrder.click()
    qapp.processEvents()
    assert (on.P.BeamFitLast is before) == kept             # fitted again, unless the swap is taken back
    held = on.P.BeamFit
    assert on.BeamFit.isChecked() == (held is not None) and (held is None or beam_fit.beamPath(on) is not None)
    assert held is not None or not kept


def test_undo_after_a_byte_swap_taken_back(on, qapp, monkeypatch):
    """The data are what they were: the fits in the undo history are still theirs."""
    from quant4d.callbacks import datasetOptCallbacks as opt
    undo.record(on)
    fit = on.P.BeamFit.fit
    monkeypatch.setattr(opt, "notifDLG", lambda *a, **k: "No. Revert")
    for _ in range(2):
        on.SettingsWindow.SwapByteOrder.click()
        qapp.processEvents()
    _tick(on, qapp, False)
    assert undo.undo(on)
    assert on.P.BeamFit is not None and on.P.BeamFit.fit is fit and on.BeamFit.isChecked()


def test_setting_nans_to_zero_fits_again(on, qapp, monkeypatch):
    from quant4d.callbacks import datasetOptCallbacks as opt
    fit = on.P.BeamFit.fit
    on.Data[5, 3] = np.nan
    monkeypatch.setattr(opt, "checkNaN", lambda *a, **k: "Set NaNs to 0")
    opt.checkDataNaN(on)
    assert on.Data[5, 3] == 0 and on.P.BeamFit is not None and on.P.BeamFit.fit is not fit
    assert beam_fit.beamPath(on) is not None and _background(on) == "mean"


@pytest.mark.parametrize("swapped_in", [False, True])
@pytest.mark.parametrize("button", ["SwapDiffractionXY", "SwapRealXY"])
def test_swapping_axes_turns_it_off(on, qapp, files, button, swapped_in):
    """Also for a dataset that came in with Swap Dataset, which keeps the analysis."""
    if swapped_in:
        _swap_dataset(on, qapp, files["other"][0])
        assert on.P.BeamFit is not None
    getattr(on.SettingsWindow, button).click()              # not square: as after a fresh import
    qapp.processEvents()
    assert on.P.BeamFit is None and not on.BeamFit.isChecked() and _background(on) == "plane"
    assert on.P.BeamFitLast is None and on.P.BeamFitGood is None


@pytest.mark.parametrize("swapped_in", [False, True])
def test_swap_diffraction_xy_of_a_square_detector(app, qapp, tmp_path, monkeypatch, swapped_in):
    """The analysis is kept, transposed: the beam is measured again along the new axes."""
    from quant4d.callbacks import datasetOptCallbacks as opt
    det = (44, 44)
    _write(tmp_path / "square.raw", det=det)
    import_raw(app, qapp, tmp_path / "square.raw", SCAN[1], SCAN[0], det[1], det[0])
    app.TBR.setValue(RADIUS)
    app.TBX.setValue(21.7)
    app.TBY.setValue(22.2)
    _tick(app, qapp)
    if swapped_in:
        _swap_dataset(app, qapp, tmp_path / "square.raw", det)
    fit = app.P.BeamFit.fit
    undo.record(app)
    monkeypatch.setattr(opt, "notifDLG", lambda *a, **k: "Yes")
    app.SettingsWindow.SwapDiffractionXY.click()
    qapp.processEvents()
    held = app.P.BeamFit
    assert held is not None and held.fit is not fit
    now = compute.fit_beam(app.Data, SCAN, (app.D.NPxY, app.D.NPxX), float(app.TBR.value()))
    np.testing.assert_allclose(held.fit.coef, now.coef)
    # neither undo nor a session brings the surface with the old axes back
    state = st.capture(app)
    app.D.SwappedXY = (False, False)
    calls = []
    monkeypatch.setattr(beam_fit, "fitBeamPosition", lambda *a, **k: calls.append(a))
    beam_fit.apply_saved(app, state["calibration"]["beam_fit"], state)
    assert len(calls) == 1 and app.P.BeamFit is None


def test_transposing_or_rescaling_a_state_asks_for_a_new_fit(on):
    state = st.capture(on)
    assert "fit" in state["calibration"]["beam_fit"]
    for other in (st.transpose_diffraction(state), st.rescale(state, 2 * state["calibration"]["mrad_per_px"])):
        saved = other["calibration"]["beam_fit"]
        assert "fit" not in saved and saved["model"] == "plane"
    assert "fit" in state["calibration"]["beam_fit"]        # (a copy)


# ---------------------------------------------------------------------------
# Sessions, undo, batch
# ---------------------------------------------------------------------------
def test_session_round_trip(on, qapp, tmp_path, monkeypatch):
    set_mode(on, qapp, "CoMMod")
    images, key = _fieldImages(on), on.P.BeamFit.path.key
    path = str(tmp_path / "a.q4d.json")
    assert session.saveSession(on, path)
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    assert saved["calibration"]["beam_fit"]["model"] == "plane"
    assert saved["annular"]["icom_background"] == "plane"   # for versions that do not know the fit
    _tick(on, qapp, False)

    def again(*a, **k):
        raise AssertionError("the saved surface is used: nothing to fit")
    monkeypatch.setattr(compute, "fit_beam", again)
    assert session.openSession(on, path, ask=False)
    qapp.processEvents()
    assert on.BeamFit.isChecked() and on.P.BeamFit.path.key == key and _background(on) == "mean"
    _close(images, _fieldImages(on))
    _tick(on, qapp, False)
    assert _background(on) == "plane"


def test_a_session_with_an_area(win, qapp, tmp_path):
    region = np.ones(SCAN, bool)
    region[3:7, 4:9] = False                                # not a rectangle: kept as bits
    for area in (region, np.pad(np.ones((20, 20), bool), ((2, 2), (5, 5)))):
        np.testing.assert_array_equal(beam_fit._regionFrom(st.loads(st.dumps(
            dict(r=beam_fit._regionState(area), schema_version=1)))["r"]), area)
    beam_fit.fitBeamPosition(win, beam_fit.Settings(region=region))
    assert win.P.BeamFit is not None
    state = st.loads(st.dumps(st.capture(win)))
    _tick(win, qapp, False)
    st.apply(win, state)
    np.testing.assert_array_equal(win.P.BeamFit.settings.region, region)


def test_a_session_opened_with_another_dataset(on, qapp, files, tmp_path):
    """The saved surface belongs to another file: the beam is measured again, with the saved settings."""
    path = str(tmp_path / "a.q4d.json")
    beam_fit.fitBeamPosition(on, beam_fit.Settings(block=3))
    old = on.P.BeamFit.fit
    assert session.saveSession(on, path)
    _open(on, qapp, files["other"][0])
    st.apply(on, st.loads(Path(path).read_text(encoding="utf-8")), check_shape=False)
    qapp.processEvents()
    held = on.P.BeamFit
    assert held is not None and not np.array_equal(held.fit.coef, old.coef) and held.settings.block == 3
    assert np.sqrt(((held.fit.offsets() - files["other"][2]) ** 2).sum(-1).mean()) < 0.06


def test_the_background_before_is_that_of_the_state(on, qapp):
    """A state's ``icom_background`` is what comes back when its fit is turned off."""
    state = st.loads(st.dumps(st.capture(on)))
    state["annular"]["icom_background"] = "none"
    st.apply(on, state)
    assert _background(on) == "mean" and on.P.BeamFit.background == "none"
    _tick(on, qapp, False)
    assert _background(on) == "none"


def test_a_session_without_a_fit_turns_it_off(on, qapp):
    state = st.capture(on)
    state["calibration"].pop("beam_fit")
    st.apply(on, state)
    assert on.P.BeamFit is None and _background(on) == "plane"


def test_undo_and_redo(win, qapp, monkeypatch):
    set_mode(win, qapp, "CoMMod")
    undo.record(win)
    before = _fieldImages(win)
    _tick(win, qapp)
    undo.record(win)
    after, key, fit = _fieldImages(win), win.P.BeamFit.path.key, win.P.BeamFit.fit
    monkeypatch.setattr(compute, "fit_beam", lambda *a, **k: pytest.fail("undo fits nothing"))
    assert undo.undo(win)
    qapp.processEvents()
    assert win.P.BeamFit is None and not win.BeamFit.isChecked() and _background(win) == "plane"
    _close(_fieldImages(win), before)
    assert undo.redo(win)
    qapp.processEvents()
    assert win.P.BeamFit.path.key == key and _background(win) == "mean"
    _close(_fieldImages(win), after)
    assert win.P.BeamFitLast is fit and fit.measured is not None       # with the maps for Details


def test_batch_fits_every_file(on, qapp, files, tmp_path):
    set_mode(on, qapp, "AnnMod")
    path, out = tmp_path / "a.q4d.json", tmp_path / "out"
    session.writeSession(str(path), st.capture(on))
    rows = bt.runBatch(on, str(path), [str(files[n][0]) for n in ("moving", "other", "still")], str(out),
                       images=["Real"], formats=("tif",))
    assert [r["status"] for r in rows] == ["ok"] * 3, rows
    assert "beam position fit: Movement" in rows[0]["message"] and "beam position fit: Movement" in rows[1]["message"]
    assert "beam position fit not used: The beam hardly moves" in rows[2]["message"]
    fits = [json.loads((out / f"{n}.q4d.json").read_text(encoding="utf-8"))["calibration"].get("beam_fit")
            for n in ("moving", "other", "still")]
    assert fits[2] is None
    for name, saved in zip(("moving", "other"), fits):
        fit = compute.BeamFit.from_dict(saved["fit"])
        assert np.sqrt(((fit.offsets() - files[name][2]) ** 2).sum(-1).mean()) < 0.06


# ---------------------------------------------------------------------------
# Results handed on
# ---------------------------------------------------------------------------
def test_calibration_and_emd_origin_maps(on, qapp, tmp_path):
    import h5py
    set_mode(on, qapp, "AnnMod")                            # (leaving Alignment mode: the beam is set)
    cal = on.calibration()
    offsets = on.P.BeamFit.path.offsets.reshape(*SCAN, 2)
    np.testing.assert_allclose(cal["qx0"], on.B0[1] + offsets[..., 1])
    np.testing.assert_allclose(cal["qy0"], on.B0[0] + offsets[..., 0])
    assert cal["qx0"].mean() == pytest.approx(cal["qx0_mean"])

    from quant4d.callbacks.io.emd import write_emd
    from quant4d.callbacks.io.export import Region
    from quant4d.callbacks.save_export import emdCalibration
    frames, pixels = Region((2, 1), (10, 8), 2), Region((4, 6), (18, 16), 2)     # cropped, sampled and binned
    path = tmp_path / "a.h5"
    write_emd(str(path), on.Data, SCAN[::-1], DET[::-1], frames, pixels, emdCalibration(on, frames, pixels))
    found = {}
    with h5py.File(path) as f:
        f.visititems(lambda name, item: found.__setitem__(name.split("/")[-1], item[()])
                     if isinstance(item, h5py.Dataset) and "calibration" in name else None)
    part = (cal["qx0"][1:17:2, 2:22:2] - 6 - 0.5) / 2       # binned pixel 0 covers pixels 6 and 7
    np.testing.assert_allclose(found["qx0"], part)
    assert float(found["qx0_mean"]) == pytest.approx(part.mean())
    np.testing.assert_allclose(found["qx0_shift"], part - part.mean(), atol=1e-12)


def test_metadata_of_an_export(on, qapp):
    from quant4d.callbacks.io.export import Region
    from quant4d.callbacks.save_export import _metadata
    regions = Region((0, 0), SCAN[::-1], 1), Region((0, 0), DET[::-1], 1)
    set_mode(on, qapp, "AnnMod")                            # (leaving Alignment mode: the beam is set)
    fit = on.P.BeamFit.fit
    meta = _metadata(on, *regions)
    assert meta["beam_fit_model"] == "plane" and meta["beam_fit_uncertainty_px"] == fit.uncertainty
    np.testing.assert_allclose(compute.beam_surface(meta["beam_fit_coefficients_xy"], SCAN), fit.surface())
    on.BeamFit.click()
    assert not any(key.startswith("beam_fit") for key in _metadata(on, *regions))


class _Calibration:
    """The part of a py4DSTEM Calibration that apply_calibration uses."""

    def __init__(self):
        self.values = {}

    def __getattr__(self, name):
        if name.startswith("set_"):
            return lambda value: self.values.__setitem__(name[4:], value)
        if name.startswith("get_"):
            return lambda: self.values[name[4:]]            # (raises for one never set, as py4DSTEM does)
        raise AttributeError(name)


class _Cube:
    def __init__(self, data):
        self.data, self.calibration = data, _Calibration()


@pytest.mark.parametrize("had_maps", [False, True])
def test_apply_calibration_with_a_fit_and_after(on, qapp, had_maps):
    """The maps of a fit are written, and replaced by the earlier ones once it is off."""
    set_mode(on, qapp, "AnnMod")
    cube = _Cube(on.Data.reshape(*SCAN, *DET))
    descan = np.linspace(-1, 1, SCAN[0] * SCAN[1]).reshape(SCAN)
    if had_maps:
        cube.calibration.set_qx0(5 + descan)
        cube.calibration.set_qy0(7 - descan)
    cal = on.calibration()
    for _ in range(2):
        on.apply_calibration(cube)
        np.testing.assert_array_equal(cube.calibration.get_qx0(), cal["qx0"])
        np.testing.assert_array_equal(cube.calibration.get_qy0(), cal["qy0"])
    _tick(on, qapp, False)
    for _ in range(2):
        on.apply_calibration(cube)
        np.testing.assert_allclose(cube.calibration.get_qx0(), on.B0[1] + (descan if had_maps else 0 * descan))
        np.testing.assert_allclose(cube.calibration.get_qy0(), on.B0[0] - (descan if had_maps else 0 * descan))
    # maps set since by someone else are theirs
    _tick(on, qapp)
    on.apply_calibration(cube)
    cube.calibration.set_qx0(3 + 2 * descan)
    _tick(on, qapp, False)
    on.apply_calibration(cube)
    np.testing.assert_allclose(cube.calibration.get_qx0(), on.B0[1] + 2 * descan)


# ---------------------------------------------------------------------------
# On the compute thread
# ---------------------------------------------------------------------------
def test_threaded(win, qapp, threaded_compute):
    win.BeamFit.click()
    assert win.BeamFit.isChecked() and win.P.BeamFit is None and win.BeamFitNote.text().startswith("Measuring")
    set_mode(win, qapp, "AnnMod")                           # another mode does not stop it
    wait_until(qapp, lambda: win.P.BeamFit is not None)
    wait_until(qapp, lambda: not win.computeThread.busy)
    expected = [(f.reshape(DET) * _annulus(win, c)).sum() for f, (c, _) in zip(win.Data, _centres(win))]
    np.testing.assert_allclose(np.ravel(win.Fig.Real.Image), expected, rtol=1e-5)


def test_a_fit_being_made_is_saved_as_its_settings(win, qapp, threaded_compute):
    """Not as "no fit": opened again, the session fits.  An undo step comes when the fit is there."""
    undo.record(win)
    steps = len(win.history.undo)
    win.BeamFit.click()
    assert win.P.BeamFit is None
    state = st.loads(st.dumps(st.capture(win)))
    saved = state["calibration"]["beam_fit"]
    assert saved["model"] == "plane" and "fit" not in saved and saved["icom_background"] == "mean"
    assert not undo.record(win) and len(win.history.undo) == steps
    wait_until(qapp, lambda: win.P.BeamFit is not None)
    assert undo.record(win)
    _tick(win, qapp, False)
    st.apply(win, state)
    wait_until(qapp, lambda: win.P.BeamFit is not None)
    wait_until(qapp, lambda: not win.computeThread.busy)
    assert _background(win) == "mean"


def test_unticking_stops_a_fit(win, qapp, threaded_compute, monkeypatch):
    import threading
    started, stopped = threading.Event(), threading.Event()

    def slow(*args):
        started.set()
        try:
            for _ in range(2000):
                args[-1](0.4)
                threading.Event().wait(0.005)
        except BaseException:
            stopped.set()
            raise
    monkeypatch.setattr(compute, "fit_beam", slow)
    win.BeamFit.click()
    assert started.wait(5)
    wait_until(qapp, lambda: "40 %" in win.BeamFitNote.text())
    win.BeamFit.click()
    assert stopped.wait(5)
    wait_until(qapp, lambda: not win.computeThread.busy)
    assert win.P.BeamFit is None and not win.BeamFit.isChecked() and "Off" in win.BeamFitNote.text()


def test_data_changed_during_a_fit(win, qapp, threaded_compute):
    win.BeamFit.click()
    win.computeThread.waitIdle()                            # as before every change of the data
    assert not win.BeamFit.isChecked() and "fit again" in win.BeamFitNote.text()
