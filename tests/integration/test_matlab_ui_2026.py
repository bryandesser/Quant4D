"""The MATLAB UI changes ported in November 2026: Annular Integration Step, Settings > Windows (show
image windows + vector field, iCoM/dCoM bandpass filter, window size and orientation per space),
slimmer Misc, Info's "Show all variables" and the Variables tab, the mirror-angle controls following
the mirror button, CoM before DPC, and the grid-without-transmitted-beam icon."""
import numpy as np
import pytest

from conftest import set_mode


# ------------------------------------------------------------------ layout
class TestLayout:
    def test_settings_tabs(self, app):
        tabs = app.SettingsWindow.SettingsTabGroup
        names = [tabs.widget(i).objectName() for i in range(tabs.count())]
        assert names == ["DisplayTab", "WindowsTab", "InfoTab", "MathTab", "VariablesTab"]     # no Misc tab

    def test_windows_tab(self, app):
        from PyQt5 import QtWidgets as qtw
        sw = app.SettingsWindow
        box = sw.ShowImageWindowsBox
        for name in ("ShowDiffractionWdw", "ShowRealWdw", "ShowiCoMWdw", "ShowColorWheelWdw_2",
                     "DispVecField", "DispVecColor", "DispVecFieldLabel"):
            assert box.isAncestorOf(getattr(sw, name)), name
        assert sw.BandpassFilterBox.isAncestorOf(sw.BandpassFilter)
        # a Diffraction / Real-space switch over the two pages (UI modernisation, Phase 3)
        assert [sw.WindowResizeDiffractionButton.text(), sw.WindowResizeRealButton.text()] == ["Diffraction", "Real-space"]
        assert sw.WindowResizeTabGroup.indexOf(sw.DiffractionWindowTab) == 0 and sw.WindowResizeTabGroup.indexOf(sw.RealWindowTab) == 1
        for space, page in (("Diffraction", sw.DiffractionWindowTab), ("Real", sw.RealWindowTab)):
            for name in (f"Show{space}Axes", f"RvsX{space}", f"RvsY{space}", f"Rot{space}", f"WdwW{space}",
                         f"WdwH{space}", f"WdwSet{space}", f"WdwSetAll{space}"):
                assert page.isAncestorOf(getattr(sw, name)), name
        assert isinstance(sw.BandpassFilterLow, qtw.QDoubleSpinBox) and sw.BandpassFilterLow.suffix() == ""

    def test_misc_and_info(self, app):
        # the Misc tab is gone; its controls sit where they are used (UI modernisation, Phase 3)
        sw = app.SettingsWindow
        tabs = sw.SettingsTabGroup
        assert tabs.indexOf(sw.MiscTab) == -1
        for name in ("DCSys", "DCPos"):
            assert app.CustomDetectorTab.isAncestorOf(getattr(sw, name)), name
        policy_menu = next(a.menu() for a in app.menuSettings.actions() if a.text() == "Calculation Policy")
        assert [a.text() for a in policy_menu.actions()] == ["Active", "Reduced", "Passive"]
        assert [a.text() for a in policy_menu.actions() if a.isChecked()] == ["Active"]
        assert [a.text() for a in app.menuDataset.actions()] == ["Swap Byte Order", "Swap Diffraction X/Y",
                                                                 "Swap Real-space X/Y"]
        # both calibrations live in Settings > Windows (Bryan, 2026-11-20)
        for name in ("WdwWDiffraction", "RotDiffraction", "DfScale", "RsStep", "RsUnits"):
            assert sw.WindowsTab.isAncestorOf(getattr(sw, name)), name
        assert sw.InfoTab.isAncestorOf(sw.DataInfo)

    def test_main_window(self, app):
        assert not hasattr(app, "DispVecField") and not hasattr(app, "ShowColorWheelWdw")
        assert app.AlignmentTab.isAncestorOf(app.AlignmentHelpIcon)
        assert "Convergence angle" in app.AlignmentHelpIcon.toolTip()
        modes = [app.DetrMode.itemData(i) for i in range(app.DetrMode.count())]
        assert modes.index("CoMMod") < modes.index("DPCMod")

    def test_grid_without_beam_button(self, app):
        from PyQt5 import QtWidgets as qtw
        buttons = app.findChildren(qtw.QToolButton, "CDNewGridNoCenter")
        assert len(buttons) == 1, "the button is in the .ui now; it must not also be added by code"
        assert not buttons[0].icon().isNull() and buttons[0].text() != "×"


# ------------------------------------------------------------------ annular integration step
class TestAnnularStep:
    def test_default_and_placement(self, loaded_app, qapp):
        w = loaded_app
        # one place in every mode: Diffraction Calibration on the Alignment page (Bryan, 2026-12-09)
        set_mode(w, qapp, "AlignMod")
        assert w.DiffractionCalibPanel.isAncestorOf(w.AnnStep) and w.AnnStep.isVisibleTo(w.AlignmentTab)
        # one pixel or 250 rings, fitted to the beam's radius (feedback 2026-12-22)
        from quant4d.callbacks.annularDetectorCallbacks import fitRingWidth
        assert w.D.annWidth == pytest.approx(fitRingWidth(w, max(1.0, w.P.RMax / 250)))
        assert w.AnnStep.value() == pytest.approx(w.D.annWidth * w.mradPx.value(), abs=1e-3)
        for mode in ("AnnMod", "CoMMod", "DPCMod"):
            set_mode(w, qapp, mode)
            assert w.DiffractionCalibPanel.isAncestorOf(w.AnnStep), mode
            assert not w.AnnularDetectorTab.isAncestorOf(w.AnnStep), mode
        set_mode(w, qapp, "AnnMod")

    def test_coarser_step_reintegrates_and_keeps_the_detector_size(self, loaded_app, qapp):
        from quant4d.callbacks import compute
        w = loaded_app
        set_mode(w, qapp, "AnnMod")
        step0 = w.AnnStep.value()
        w.AnnRi.setValue((2, 8))
        qapp.processEvents()
        px0 = np.array(w.AnnRi.value()) * w.D.annWidth
        rings0 = w.adfImages.shape[2]
        try:
            w.AnnStep.setValue(2 * step0)
            qapp.processEvents()
            from quant4d.callbacks.annularDetectorCallbacks import fitRingWidth
            assert w.D.annWidth == pytest.approx(fitRingWidth(w, 2 * step0 / w.mradPx.value()))
            assert w.adfImages.shape[2] < rings0, "annular images not integrated again"
            np.testing.assert_allclose(np.array(w.AnnRi.value()) * w.D.annWidth, px0, atol=w.D.annWidth)
            ri, ro = w.AnnRi.value()
            mask = compute.annular_mask(w.A.k, ri, ro)
            expected = (np.asarray(w.Data, float) @ mask.ravel().astype(float)).reshape(w.Fig.Real.Image.shape)
            np.testing.assert_allclose(w.Fig.Real.Image, expected, rtol=1e-4)
            np.testing.assert_allclose(np.ravel(w.A.adf.radius), np.array([ri, ro]) * w.D.annWidth)
            assert w.AnnRo_NF.singleStep() == pytest.approx(w.D.annWidth * w.DfPxR)
        finally:
            w.AnnStep.setValue(step0)
            qapp.processEvents()


# ------------------------------------------------------------------ bandpass filter
class TestBandpass:
    def test_reset_to_all_frequencies_on_import(self, loaded_app):
        sw = loaded_app.SettingsWindow
        ny, nx = loaded_app.Fig.Real.Image.shape
        kmax = int(max(1, np.ceil(np.hypot(nx // 2, (ny // 2) * nx / ny))))     # cycles per scan width
        assert (sw.BandpassFilterLow.value(), sw.BandpassFilterHigh.value()) == (0, kmax)
        assert tuple(sw.BandpassFilter.value()) == (0, kmax)

    def test_filters_icom_and_dcom(self, loaded_app, qapp):
        from quant4d.callbacks import compute
        w = loaded_app
        sw = w.SettingsWindow
        set_mode(w, qapp, "CoMMod")
        kmax = sw.BandpassFilterHigh.maximum()
        try:
            unfiltered = compute.integrate_field(w.Fig.CoMX.Image, w.Fig.CoMY.Image, "plane")
            np.testing.assert_allclose(w.Fig.iCoM.Image, unfiltered)       # all-pass: unchanged
            sw.BandpassFilterHigh.setValue(1)
            qapp.processEvents()
            assert tuple(sw.BandpassFilter.value()) == (0, 1), "slider not following the spin box"
            np.testing.assert_allclose(w.Fig.iCoM.Image, compute.fourier_bandpass(unfiltered, 0, 1, boundary="mirror"))
            np.testing.assert_allclose(w.Fig.dCoM.Image, compute.fourier_bandpass(
                compute.fourier_divergence(w.Fig.CoMX.Image, w.Fig.CoMY.Image), 0, 1))
            sw.BandpassFilter.setValue((1, 2))
            qapp.processEvents()
            assert (sw.BandpassFilterLow.value(), sw.BandpassFilterHigh.value()) == (1, 2)
        finally:
            sw.BandpassFilter.setValue((0, kmax))
            qapp.processEvents()
            set_mode(w, qapp, "AnnMod")


# ------------------------------------------------------------------ variables, mirror controls
class TestVariables:
    def test_show_all_variables(self, loaded_app, qapp):
        w = loaded_app
        sw = w.SettingsWindow
        tabs = sw.SettingsTabGroup
        set_mode(w, qapp, "AnnMod")
        assert not tabs.isTabVisible(tabs.indexOf(sw.VariablesTab))
        sw.ShowVariables.click()
        qapp.processEvents()
        try:
            assert tabs.isTabVisible(tabs.indexOf(sw.VariablesTab))
            assert sw.ShowVariables.text() == "Hide variables"
            groups = [sw.VariablesTree.topLevelItem(i).text(0) for i in range(sw.VariablesTree.topLevelItemCount())]
            assert "Dataset (D)" in groups and "Transmitted beam" in groups
            d = sw.VariablesTree.topLevelItem(groups.index("Dataset (D)"))
            rows = {d.child(i).text(0): d.child(i).text(1) for i in range(d.childCount())}
            assert rows["NFrX"] == repr(w.D.NFrX)
        finally:
            sw.ShowVariables.click()
            qapp.processEvents()
        assert not tabs.isTabVisible(tabs.indexOf(sw.VariablesTab))
        assert sw.ShowVariables.text() == "Show all variables"

    def test_describe(self):
        from quant4d.callbacks.variables import describe
        assert describe(np.arange(3)) == "[0, 1, 2]"
        assert describe(np.zeros((40, 50), np.float32)).startswith("array (40, 50) float32, 0 .. 0")
        assert describe(0.123456789) == "0.123457"


def test_mirror_angle_follows_the_mirror_button(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "VrApMod")
    try:
        if w.VrApMirror.isChecked():
            w.VrApMirror.click()
            qapp.processEvents()
        assert not w.VrApMirrRot.isEnabled() and not w.VrApMirrRot_NF.isEnabled()
        w.VrApMirror.click()
        qapp.processEvents()
        assert w.VrApMirrRot.isEnabled() and w.VrApMirrRot_NF.isEnabled()
    finally:
        if w.VrApMirror.isChecked():
            w.VrApMirror.click()
        set_mode(w, qapp, "AnnMod")


def test_mirror_angle_off_at_startup(app):
    assert not app.VrApMirror.isChecked() and not app.VrApMirrRot.isEnabled()
