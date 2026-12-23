"""
Integration tests: the FFT tool (right-click image > FFT of region).

A rectangle is dragged out on an image window; the FFT of what is inside it opens in its own window and follows
the rectangle (move, resize, rotate) and the image.  Log/linear, modulus/phase, binning, clip and the window and
mean-subtraction boxes change the picture; the region never changes the real-space ROI or the diffraction pattern.
"""
from types import SimpleNamespace

import numpy as np
import pytest
from matplotlib.backend_bases import KeyEvent, MouseEvent
from PyQt5 import QtWidgets as qtw

import quant4d.callbacks.fft_tools as ft
import quant4d.callbacks.profile_tools as pt
from quant4d.callbacks import compute
from quant4d.callbacks.compute.fft import MIN_SIZE
from quant4d.callbacks.plotting import plotImage
from conftest import set_mode


def _mouse(fig, name, xy):
    x, y = fig.ax.transData.transform(xy)
    fig.canvas.callbacks.process(name, MouseEvent(name, fig.canvas, x, y, button=1))


def _drag(fig, a, b, steps=3):
    _mouse(fig, "button_press_event", a)
    for t in np.linspace(0, 1, steps + 1)[1:]:
        _mouse(fig, "motion_notify_event", (1 - t) * np.asarray(a, float) + t * np.asarray(b, float))
    _mouse(fig, "button_release_event", b)


def _draw(app, qapp, a=(4.0, 3.0), b=(14.0, 13.0), id="Diffraction"):
    assert ft.armFFT(app, id)
    _drag(app.Fig[id], a, b)
    qapp.processEvents()
    tool = app.Fig[id].fftTool
    assert tool is not None
    return tool


def _settle(qapp, tool):
    qapp.processEvents()                       # the FFT is computed on the next pass of the event loop
    return tool


@pytest.fixture()
def fx(loaded_app, qapp):
    set_mode(loaded_app, qapp, "AnnMod")
    for id in ("Diffraction", "Real"):
        loaded_app.Fig[id].on_key_press(KeyEvent("key_press_event", loaded_app.Fig[id].canvas, "home"))
    yield loaded_app
    pt.closeTools(loaded_app)
    for id in ("Diffraction", "Real"):
        loaded_app.Fig[id].on_key_press(KeyEvent("key_press_event", loaded_app.Fig[id].canvas, "home"))
    qapp.processEvents()


class TestDrawing:
    def test_menu_entry_arms_the_tool(self, fx):
        menu = qtw.QMenu()
        pt.addToolActions(fx, "Diffraction", menu)
        action = [a for a in menu.actions() if a.text() == "FFT of Region"][0]
        assert action.isEnabled()
        action.trigger()
        assert getattr(fx, "_toolArm", None) is not None
        pt.disarm(fx)

    def test_drag_draws_the_rectangle_and_opens_the_window(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        np.testing.assert_allclose(tool.rect.center, [9, 8], atol=1e-6)
        np.testing.assert_allclose(tool.rect.size, [10, 10], atol=1e-6)
        assert tool.window.isVisible()
        crop = compute.roi_crop(fig.Image, tool.rect.center, tool.rect.size, tool.rect.rotation)
        np.testing.assert_allclose(tool.F, compute.roi_fft(crop, subtract_mean=False))
        assert tool.F.shape == (10, 10)
        assert tool.shown.image.shape == (10, 10)
        assert pt.InteractiveLine.lock is None and ft.InteractiveRectangle.lock is None

    def test_a_click_makes_a_default_square(self, fx, qapp):
        fig = fx.Fig.Diffraction
        assert ft.armFFT(fx, "Diffraction")
        _mouse(fig, "button_press_event", (12.0, 8.0))
        _mouse(fig, "button_release_event", (12.0, 8.0))
        tool = fig.fftTool
        np.testing.assert_allclose(tool.rect.center, [12, 8], atol=1e-6)
        side = max(MIN_SIZE, min(fig.Image.shape) // 2)
        np.testing.assert_allclose(tool.rect.size, [side, side])
        assert tool.window.isVisible()

    def test_a_tiny_drag_gives_the_smallest_region(self, fx, qapp):
        tool = _draw(fx, qapp, (6.0, 6.0), (8.0, 9.0))
        assert np.all(tool.rect.size >= MIN_SIZE)
        assert tool.F.shape[0] >= MIN_SIZE and tool.F.shape[1] >= MIN_SIZE

    def test_a_second_region_replaces_the_first(self, fx, qapp):
        fig = fx.Fig.Diffraction
        first = _draw(fx, qapp)
        n = len(fig.ax.patches)
        second = _draw(fx, qapp, (2, 2), (12, 10))
        assert second is not first and fig.fftTool is second
        assert not first.window.isVisible()
        assert len(fig.ax.patches) == n
        np.testing.assert_allclose(second.rect.center, [7, 6], atol=1e-6)

    def test_drawing_does_not_pan_the_view(self, fx, qapp):
        fig = fx.Fig.Diffraction
        before = (fig.ax.get_xlim(), fig.ax.get_ylim())
        _draw(fx, qapp)
        assert (fig.ax.get_xlim(), fig.ax.get_ylim()) == before

    def test_does_not_change_the_diffraction_pattern_or_the_roi(self, fx, qapp):
        pattern = fx.Fig.Diffraction.Image.copy()
        roi = fx.Fig.RealMask.Image.copy() if fx.Fig.RealMask.Image is not None else None
        tool = _draw(fx, qapp, (0.0, 0.0), (5.0, 3.0), id="Real")
        _drag(fx.Fig.Real, tuple(tool.rect.center), (3.0, 2.0))
        qapp.processEvents()
        np.testing.assert_array_equal(fx.Fig.Diffraction.Image, pattern)
        if roi is not None:
            np.testing.assert_array_equal(fx.Fig.RealMask.Image, roi)

    def test_works_on_the_real_space_image(self, fx, qapp):
        tool = _draw(fx, qapp, (0.0, 0.0), (5.0, 3.0), id="Real")
        assert tool.window.isVisible()
        assert np.all(np.isfinite(tool.F))


class TestFollowsTheRegion:
    def test_moving_the_rectangle_updates_the_fft(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        before = tool.F.copy()
        _drag(fig, (9.0, 8.0), (11.0, 9.0))                         # inside the rectangle: move it
        _settle(qapp, tool)
        np.testing.assert_allclose(tool.rect.center, [11, 9], atol=1e-6)
        crop = compute.roi_crop(fig.Image, tool.rect.center, tool.rect.size, 0.0)
        np.testing.assert_allclose(tool.F, compute.roi_fft(crop, subtract_mean=False))
        assert not np.allclose(tool.F, before)

    def test_resizing_changes_the_fft_size(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        corner = tuple(tool.rect._corner_positions()[2])               # the (+w, +h) corner at (14, 13)
        _drag(fig, corner, (16.0, 14.0))
        _settle(qapp, tool)
        assert tool.F.shape == (int(round(tool.rect.size[1])), int(round(tool.rect.size[0])))
        assert tool.F.shape == (11, 12)

    def test_rotating_changes_the_crop_and_follows_the_rectangle_frame(self, fx, qapp):
        fig = fx.Fig.Diffraction
        phi = 30.0
        yy, xx = np.mgrid[0:fig.Image.shape[0], 0:fig.Image.shape[1]]
        pattern = np.cos(2 * np.pi * (xx * np.cos(np.radians(phi)) + yy * np.sin(np.radians(phi))) / 6.0)
        old = fig.Image
        try:
            fig.Image = pattern
            plotImage(fx, "Diffraction")
            tool = _draw(fx, qapp, (6.0, 2.0), (18.0, 14.0))        # 12 x 12 about (12, 8)
            tool.rect.rotation = phi
            tool.rect.updateRect.emit()
            _settle(qapp, tool)
            mag = np.abs(tool.F)
            row, col = np.unravel_index(np.argmax(mag), mag.shape)
            assert row == mag.shape[0] // 2                         # the stripes run across the rectangle's x axis
            assert abs(col - mag.shape[1] // 2) == 2                # 12 px / 6 px period
        finally:
            fig.Image = old
            plotImage(fx, "Diffraction")

    def test_minimum_size(self, fx, qapp):
        tool = _draw(fx, qapp)
        tool.rect.size = np.array([3.0, 3.0])
        tool.rect.updateRect.emit()
        _settle(qapp, tool)
        assert np.all(tool.rect.size >= MIN_SIZE)

    def test_follows_the_image(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        old = fig.Image
        try:
            fig.Image = np.asarray(old, float) ** 2 + 1.0
            plotImage(fx, "Diffraction")
            crop = compute.roi_crop(fig.Image, tool.rect.center, tool.rect.size, 0.0)
            np.testing.assert_allclose(tool.F, compute.roi_fft(crop, subtract_mean=False))
            fig.Image = np.zeros((old.shape[0] + 2, old.shape[1]))
            plotImage(fx, "Diffraction")
            assert fig.fftTool is None
        finally:
            fig.Image = old
            plotImage(fx, "Diffraction")


class TestDisplayControls:
    @pytest.fixture(autouse=True)
    def _in_pixels(self, monkeypatch):
        monkeypatch.setattr(ft, "fftScale", lambda app, id: (1.0, None))      # cycles/px

    def test_display_controls_do_not_transform_again(self, fx, qapp, monkeypatch):
        tool = _draw(fx, qapp)
        calls = []
        real = compute.roi_fft
        monkeypatch.setattr(ft.compute, "roi_fft", lambda *a, **k: calls.append(1) or real(*a, **k))
        w = tool.window
        w.logBox.setChecked(False)
        w.modeBox.setCurrentIndex(w.modeBox.findData("phase"))
        w.binBox.setValue(2)
        w.lowBox.setValue(5.0)
        w.binModeBox.setCurrentIndex(w.binModeBox.findData("max"))
        assert calls == []
        w.windowBox.setChecked(False)                                  # these change the transform itself
        assert len(calls) == 1
        w.meanBox.setChecked(True)
        assert len(calls) == 2

    def test_linear_is_the_default_and_log_differs(self, fx, qapp):
        tool = _draw(fx, qapp)
        assert not tool.window.logBox.isChecked() and tool.window.mode == "mod"     # feedback 2026-12-22
        np.testing.assert_allclose(tool.shown.values, np.abs(tool.F))
        linear = tool.shown.values.copy()
        tool.window.logBox.setChecked(True)
        assert not np.allclose(linear, tool.shown.values)

    def test_phase_is_a_colour_image(self, fx, qapp):
        tool = _draw(fx, qapp)
        assert tool.shown.image.ndim == 2
        tool.window.modeBox.setCurrentIndex(tool.window.modeBox.findData("phase"))
        assert tool.shown.image.shape == tool.F.shape + (3,)
        assert tool.window.image.get_array().shape == tool.F.shape + (3,)

    def test_binning_shrinks_the_picture_and_keeps_the_axes(self, fx, qapp):
        tool = _draw(fx, qapp)
        tool.window.binBox.setValue(2)
        assert tool.shown.image.shape == (5, 5)
        assert len(tool.shown.kx) == 5
        assert tool.window.image.get_array().shape == (5, 5)

    def test_clip_percentiles(self, fx, qapp):
        tool = _draw(fx, qapp)
        w = tool.window
        assert (w.lowBox.value(), w.highBox.value()) == (1.0, 99.0)
        lo, hi = np.percentile(tool.shown.values, [1, 99])
        assert (tool.shown.vmin, tool.shown.vmax) == pytest.approx((lo, hi))
        w.lowBox.setValue(0.0)
        w.highBox.setValue(100.0)
        assert tool.shown.vmin == pytest.approx(tool.shown.values.min())
        assert tool.shown.vmax == pytest.approx(tool.shown.values.max())

    def test_window_and_mean_toggles(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        # window on, the mean kept (feedback 2026-12-22)
        assert tool.window.windowBox.isChecked() and not tool.window.meanBox.isChecked()
        cx, cy = tool.F.shape[1] // 2, tool.F.shape[0] // 2
        assert abs(tool.F[cy, cx]) > 1e-3
        crop = compute.roi_crop(fig.Image, tool.rect.center, tool.rect.size, 0.0)
        np.testing.assert_allclose(tool.F, compute.roi_fft(crop, window=True, subtract_mean=False))
        tool.window.meanBox.setChecked(True)
        assert abs(tool.F[cy, cx]) < 1e-6 * max(1.0, np.abs(tool.F).max())             # the mean is gone

    def test_aspect_is_equal_in_frequency(self, fx, qapp):
        tool = _draw(fx, qapp, (3.0, 2.0), (21.0, 12.0))                  # 18 wide, 10 high: k pixels not square
        assert tool.F.shape == (10, 18)
        kx, ky = tool.shown.kx, tool.shown.ky
        assert (kx[1] - kx[0]) == pytest.approx(1 / 18) and (ky[1] - ky[0]) == pytest.approx(1 / 10)
        assert tool.window.ax.get_aspect() == 1.0


class TestUnits:
    def test_calibrated_diffraction_is_one_over_mrad(self, fx, qapp, monkeypatch):
        monkeypatch.setattr(ft, "fftScale", lambda app, id: (0.25, "mrad"))
        tool = _draw(fx, qapp)
        assert tool.window.unitsBox.isEnabled() and tool.window.unitsBox.isChecked()
        assert tool.kunits == "1/mrad" and tool.dunits == "mrad"
        assert not tool.window.calibLink.isVisibleTo(tool.window)
        tool.window.unitsBox.setChecked(False)
        assert tool.kunits == "cycles/px"

    def test_diffraction_in_inverse_angstrom_gives_angstrom(self, fx, qapp, monkeypatch):
        monkeypatch.setattr(ft, "fftScale", lambda app, id: (0.01, "1/Å"))
        tool = _draw(fx, qapp)
        assert tool.kunits == "Å" and tool.dunits == "1/Å"

    def test_uncalibrated_diffraction_links_to_the_calibration(self, fx, qapp, monkeypatch):
        monkeypatch.setattr(ft, "fftScale", lambda app, id: (1.0, None))
        tool = _draw(fx, qapp)
        assert not tool.window.unitsBox.isEnabled() and tool.kunits == "cycles/px"
        assert tool.window.calibLink.isVisibleTo(tool.window)
        assert "diffraction calibration" in tool.window.calibLink.text()
        tool.window.calibLink.linkActivated.emit("#")
        qapp.processEvents()
        sw = fx.SettingsWindow
        assert sw.SettingsTabGroup.currentWidget() is sw.WindowsTab

    @pytest.mark.parametrize("code, shown", [("A", "Å"), ("um", "µm"), ("nm", "nm")])
    def test_real_space_units_are_shown_as_symbols(self, fx, qapp, monkeypatch, code, shown):
        from quant4d.callbacks import profile_tools as pt
        monkeypatch.setattr(fx.D, "ScanUnits", code)
        monkeypatch.setattr(fx.D, "ScanStep", 0.5)
        assert pt.axisScale(fx, "Real") == (0.5, shown)
        tool = _draw(fx, qapp, (0.0, 0.0), (5.0, 3.0), id="Real")
        assert (tool.kunits, tool.dunits) == (f"1/{shown}", shown)
        assert tool.window.ax.get_xlabel() == f"kx (1/{shown})"

    def test_real_space_is_one_over_nm_with_a_toggle_to_pixels(self, fx, qapp, monkeypatch):
        monkeypatch.setattr(ft, "axisScale", lambda app, id: (0.5, "nm"))
        tool = _draw(fx, qapp, (0.0, 0.0), (5.0, 3.0), id="Real")
        assert tool.window.unitsBox.isEnabled() and tool.window.unitsBox.isChecked()
        assert tool.kunits == "1/nm" and "1/nm" in tool.window.ax.get_xlabel()
        n = tool.F.shape[1]
        assert tool.shown.kx[1] - tool.shown.kx[0] == pytest.approx(1 / (n * 0.5))
        tool.window.unitsBox.setChecked(False)
        assert tool.kunits == "cycles/px"
        assert tool.shown.kx[1] - tool.shown.kx[0] == pytest.approx(1 / n)

    def test_uncalibrated_real_space_is_cycles_per_pixel(self, fx, qapp, monkeypatch):
        monkeypatch.setattr(ft, "axisScale", lambda app, id: (1.0, "px"))
        tool = _draw(fx, qapp, (0.0, 0.0), (5.0, 3.0), id="Real")
        assert not tool.window.unitsBox.isEnabled()
        assert tool.kunits == "cycles/px"
        assert "scan step" in tool.window.calibLink.text() and tool.window.calibLink.isVisibleTo(tool.window)


class TestReadoutAndExport:
    @pytest.fixture(autouse=True)
    def _in_pixels(self, monkeypatch):
        monkeypatch.setattr(ft, "fftScale", lambda app, id: (1.0, None))      # cycles/px

    def test_click_gives_frequency_spacing_and_angle(self, fx, qapp):
        tool = _draw(fx, qapp)
        ax = tool.window.ax
        x, y = ax.transData.transform((0.1, 0.1))
        ev = MouseEvent("button_press_event", tool.window.canvas, x, y, button=1)
        tool.window.canvas.callbacks.process("button_press_event", ev)
        text = tool.window.info.text()
        assert "|k| = 0.1414" in text and "d = 7.071 px" in text and "angle = 45.0" in text
        assert tool.window.marker.get_xdata() == pytest.approx([0.1])

    def test_readout_text(self, fx, qapp):
        tool = _draw(fx, qapp)
        assert "d = -" in tool.readout(0.0, 0.0)
        assert "angle = 90.0" in tool.readout(0.0, 0.25) and "d = 4 px" in tool.readout(0.0, 0.25)

    def test_save_png_and_npy(self, fx, qapp, tmp_path):
        tool = _draw(fx, qapp)
        png = tool.save("png", tmp_path / "fft")
        assert png.endswith(".png") and open(png, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
        npy = tool.save("npy", tmp_path / "fft")
        arr = np.load(npy)
        assert arr.dtype.kind == "c" and arr.shape == tool.F.shape
        np.testing.assert_allclose(arr, tool.F)

    def test_the_array_is_saved_before_binning(self, fx, qapp, tmp_path):
        tool = _draw(fx, qapp)
        tool.window.binBox.setValue(2)
        assert np.load(tool.save("npy", tmp_path / "b.npy")).shape == (10, 10)


class TestClosing:
    def test_closing_the_window_removes_the_rectangle(self, fx, qapp):
        fig = fx.Fig.Diffraction
        n = len(fig.ax.patches)
        tool = _draw(fx, qapp)
        assert len(fig.ax.patches) == n + 1
        tool.window.close()
        qapp.processEvents()
        assert fig.fftTool is None
        assert len(fig.ax.patches) == n
        assert ft.InteractiveRectangle.lock is None

    def test_a_removed_rectangle_no_longer_reacts(self, fx, qapp):
        fig = fx.Fig.Diffraction
        tool = _draw(fx, qapp)
        tool.close()
        before = (fig.ax.get_xlim(), fig.ax.get_ylim())
        _drag(fig, (9.0, 8.0), (12.0, 10.0))
        assert ft.InteractiveRectangle.lock is None
        assert (fig.ax.get_xlim(), fig.ax.get_ylim()) == before

    def test_both_tools_can_share_an_image_and_close_together(self, fx, qapp):
        fig = fx.Fig.Diffraction
        _draw(fx, qapp, (3.0, 3.0), (11.0, 11.0))
        assert pt.armLineProfile(fx, "Diffraction")
        _drag(fig, (14.0, 2.0), (20.0, 2.0))
        qapp.processEvents()
        assert fig.fftTool is not None and fig.lineTool is not None
        pt.closeTools(fx)
        assert fig.fftTool is None and fig.lineTool is None

    def test_cleared_data_ends_the_tool(self, fx, qapp):
        fig = fx.Fig.Diffraction
        _draw(fx, qapp)
        old = fig.Image
        try:
            fig.Image = None
            plotImage(fx, "Diffraction")
            assert fig.fftTool is None
        finally:
            fig.Image = old
            plotImage(fx, "Diffraction")


class TestUnavailable:
    def test_line_scan_and_other_windows(self):
        app = SimpleNamespace(Fig={"Real": SimpleNamespace(Image=np.zeros((1, 12)), space="Real", type="Primary"),
                                   "Preview": SimpleNamespace(Image=np.zeros((8, 8)), space="Diffraction", type="Preview")})
        assert ft.armFFT(app, "Real") is False
        assert ft.armFFT(app, "Preview") is False

    def test_menu_entry_disabled_without_an_image(self):
        app = SimpleNamespace(Fig={"Real": SimpleNamespace(Image=np.zeros((1, 12)), space="Real", type="Primary")})
        menu = qtw.QMenu()
        pt.addToolActions(app, "Real", menu)
        action = [a for a in menu.actions() if a.text() == "FFT of Region"][0]
        assert not action.isEnabled()
