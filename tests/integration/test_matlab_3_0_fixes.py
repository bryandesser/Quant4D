"""
The behaviours MATLAB Quant4D 3.0 fixed, checked in this version (two-way parity, December 2026).

Fixed here: a constant image is displayed scaled, the histogram copes with a float32 range that
overflows, "Set NaNs to 0" on a preview zeroes the preview (not the loaded dataset), and std is
available for an inverted point ROI.  Already right here and now covered: Color Mix orientation on
a non-square scan, File-mask invert, max/std over an ROI.  Not applicable: re-saving the DPC mask
TIFF stack (this version writes single images), the progress window (a bar in the main window).
"""
import numpy as np
import pytest

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, set_mode


# ---------------------------------------------------------------- constant image (MATLAB H14)
@pytest.mark.parametrize("value", [5.0, -3.0, 0.5, 0.0, 1.0])
def test_constant_image_is_displayed_within_0_1(loaded_app, qapp, value):
    from quant4d.callbacks.plotting import plotImage
    w = loaded_app
    saved = w.Fig.Real.Image
    try:
        w.Fig.Real.Image = np.full(saved.shape, value)
        plotImage(w, "Real")
        shown = np.asarray(w.ImageAx.Real.get_array(), float)
        assert np.all(np.isfinite(shown)) and shown.min() >= 0 and shown.max() <= 1
        if 0 <= value <= 1:
            np.testing.assert_allclose(shown, value)        # already in [0, 1]: shown as it is
    finally:
        w.Fig.Real.Image = saved
        plotImage(w, "Real")


# ---------------------------------------------------------------- histogram edges
def test_histogram_of_a_float32_image_spanning_its_range(loaded_app, qapp):
    from quant4d.callbacks.plotting import plotImage
    w = loaded_app
    sw = w.SettingsWindow
    saved = w.Fig.Real.Image
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Real"))
    try:
        img = np.zeros(saved.shape, np.float32)
        img.flat[0], img.flat[-1] = -3e38, 3e38          # max - min overflows float32
        w.Fig.Real.Image = img
        plotImage(w, "Real")
        counts = w.A.hist.get_data().values
        assert counts.sum() == img.size and np.all(np.isfinite(w.A.hist.get_data().edges))
    finally:
        w.Fig.Real.Image = saved
        plotImage(w, "Real")


# ---------------------------------------------------------------- preview "Set NaNs to 0" (MATLAB H15)
def test_set_nans_to_zero_applies_to_the_preview(app, qapp, tmp_path, monkeypatch):
    from quant4d.callbacks import utils
    data = np.ones((SCAN_X * SCAN_Y, DET_X * DET_Y), np.float32)
    data[0, :5] = np.nan                                 # frame (0, 0): the one previewed
    path = tmp_path / "nans.bin"
    data.tofile(path)
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    iw.CustomButton.click()
    qapp.processEvents()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name in ("DataOffset", "FrHead", "FrFoot"):
        getattr(iw, name).setValue(0)
    for name, val in (("DNPxX", DET_X), ("DNPxY", DET_Y), ("DNFrX", SCAN_X), ("DNFrY", SCAN_Y)):
        getattr(iw, name).setValue(val)
    qapp.processEvents()
    asked = []
    monkeypatch.setattr(utils, "notifDLG", lambda *a, **k: (asked.append(a[4] if len(a) > 4 else ""), "Set NaNs to 0")[1])
    app.PvFrX.setValue(0)
    app.PvFrY.setValue(0)
    app.PvTL.click()                    # top-left: frame (0, 0)
    qapp.processEvents()
    assert asked, "NaNs in the preview were not reported"
    frame = app.Fig.Preview.Image
    assert np.all(np.isfinite(frame)) and frame.ravel()[:5].tolist() == [0.0] * 5
    assert app.Data is None, "nothing was imported, so there is no dataset to change"


# ---------------------------------------------------------------- inverted point ROI (MATLAB H3/H4)
def test_inverted_point_roi_offers_std_over_the_other_frames(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    combo = w.DfrnCombine
    std_item = combo.model().item(combo.findData("std"))
    w.RealROIShape.setCurrentIndex(w.RealROIShape.findData("point"))
    qapp.processEvents()
    try:
        w.FrameX.setValue(2)
        w.FrameY.setValue(1)
        qapp.processEvents()
        assert not std_item.isEnabled(), "std of a single frame"
        w.RealROIInvert.click()
        qapp.processEvents()
        assert std_item.isEnabled(), "an inverted point is every frame but one"
        combo.setCurrentIndex(combo.findData("std"))
        qapp.processEvents()
        keep = np.ones(SCAN_X * SCAN_Y, bool)
        keep[1 * SCAN_X + 2] = False
        expected = np.asarray(w.Data, float)[keep].std(axis=0, ddof=1).reshape(DET_Y, DET_X)
        np.testing.assert_allclose(w.Fig.Dfrn.Image, expected, rtol=1e-5, atol=1e-6)
        w.RealROIInvert.click()
        qapp.processEvents()
        assert not std_item.isEnabled() and combo.currentData() != "std"
    finally:
        if w.RealROIInvert.isChecked():
            w.RealROIInvert.click()
        combo.setCurrentIndex(combo.findData("mean"))
        w.RealROIShape.setCurrentIndex(w.RealROIShape.findData("full"))
        qapp.processEvents()


# ---------------------------------------------------------------- Color Mix orientation (MATLAB H6)
def test_color_mix_real_image_has_the_scan_orientation(loaded_app, qapp):
    w = loaded_app
    assert SCAN_X != SCAN_Y, "needs a non-square scan"
    set_mode(w, qapp, "CustMod")
    try:
        w.CDNewCircle.click()
        qapp.processEvents()
        w.CDInterMask.setCurrentIndex(w.CDInterMask.findText("Color Mix"))
        qapp.processEvents()
        rgb, real = w.Fig.Real.ColorMix, w.Fig.Real.Image
        assert rgb.shape == (SCAN_Y, SCAN_X, 3) and real.shape == (SCAN_Y, SCAN_X)
        colour = np.asarray(next(iter(w.A.Custom.values())).color, float)
        k = int(np.argmax(colour))
        if np.ptp(real) > 0:
            assert np.corrcoef(rgb[..., k].ravel(), real.ravel())[0, 1] > 0.999
    finally:
        while w.A.Custom:
            w.CDT.selectRow(0)
            w.CDDelMask.click()
            qapp.processEvents()
        set_mode(w, qapp, "AnnMod")
