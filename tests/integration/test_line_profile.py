"""
Integration tests: the line profile tool (right-click image > Line profile).

A line is drawn by dragging on an image window; its profile appears in its own window and follows the line and
the image.  Plain + / - change the width of the line profile (and no longer zoom: Ctrl++ / Ctrl+- do); Shift
snaps an end to 45° steps; the profile can be copied or saved.
"""
from types import SimpleNamespace

import numpy as np
import pytest
from matplotlib.backend_bases import KeyEvent, MouseEvent
from PyQt5 import QtWidgets as qtw

import quant4d.callbacks.profile_tools as pt
from quant4d.callbacks import compute
from quant4d.callbacks.axis_direction import set_view
from quant4d.callbacks.plotting import plotImage
from conftest import set_mode


# ---------------------------------------------------------------------------
# helpers: events as the canvas delivers them
# ---------------------------------------------------------------------------
def _mouse(fig, name, xy, shift=False):
    x, y = fig.ax.transData.transform(xy)
    ev = MouseEvent(name, fig.canvas, x, y, button=1, key="shift" if shift else None)
    fig.canvas.callbacks.process(name, ev)


def _press(fig, xy, shift=False):
    _mouse(fig, "button_press_event", xy, shift)


def _move(fig, xy, shift=False):
    _mouse(fig, "motion_notify_event", xy, shift)


def _release(fig, xy, shift=False):
    _mouse(fig, "button_release_event", xy, shift)


def _drag(fig, a, b, shift=False, steps=3):
    _press(fig, a, shift)
    for t in np.linspace(0, 1, steps + 1)[1:]:
        _move(fig, (1 - t) * np.asarray(a, float) + t * np.asarray(b, float), shift)
    _release(fig, b, shift)


def _key(fig, key):
    fig.canvas.callbacks.process("key_press_event", KeyEvent("key_press_event", fig.canvas, key))


def _angle(ends):
    d = ends[1] - ends[0]
    return np.degrees(np.arctan2(d[1], d[0]))


def _draw(app, qapp, a=(3.0, 4.0), b=(13.0, 4.0), id="Diffraction"):
    fig = app.Fig[id]
    assert pt.armLineProfile(app, id)
    _drag(fig, a, b)
    qapp.processEvents()
    assert fig.lineTool is not None
    return fig.lineTool


@pytest.fixture()
def lp(loaded_app, qapp):
    """The loaded app in Annular mode with whole-image views; any tool is closed afterwards."""
    set_mode(loaded_app, qapp, "AnnMod")
    for id in ("Diffraction", "Real"):
        loaded_app.Fig[id].on_key_press(KeyEvent("key_press_event", loaded_app.Fig[id].canvas, "home"))
    yield loaded_app
    pt.closeTools(loaded_app)
    set_view(loaded_app.Fig.Diffraction.ax)
    for id in ("Diffraction", "Real"):
        loaded_app.Fig[id].on_key_press(KeyEvent("key_press_event", loaded_app.Fig[id].canvas, "home"))
    qapp.processEvents()


# ---------------------------------------------------------------------------
# starting the tool
# ---------------------------------------------------------------------------
class TestDrawing:
    def test_menu_entry_arms_the_tool(self, lp):
        menu = qtw.QMenu()
        pt.addToolActions(lp, "Diffraction", menu)
        action = [a for a in menu.actions() if a.text() == "Line Profile"][0]
        assert action.isEnabled()
        action.trigger()
        assert getattr(lp, "_toolArm", None) is not None
        pt.disarm(lp)
        assert lp._toolArm is None

    def test_drag_draws_the_line_and_opens_the_window(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        np.testing.assert_allclose(tool.line.ends, [[3, 4], [13, 4]], atol=1e-6)
        assert tool.window.isVisible()
        assert tool.line.selected
        d, v = compute.line_profile(fig.Image, [3, 4], [13, 4])
        np.testing.assert_allclose(tool.y, v)
        size, units = pt.axisScale(lp, "Diffraction")          # the diffraction pattern's scale: mrad per pixel
        np.testing.assert_allclose(tool.x, d * size if units != "px" else d)
        assert tool.xlabel == f"Distance ({units})"
        assert tool.window.curve.get_ydata() == pytest.approx(v)
        assert pt.InteractiveLine.lock is None          # the press/drag/release left nothing locked

    def test_arrow_follows_profile_direction_and_is_removed_on_delete(self, lp, qapp):
        tool = _draw(lp, qapp, a=(13.0, 4.0), b=(3.0, 4.0))
        fig = tool.fig
        arrow = tool.line.direction
        assert arrow.get_path().vertices[0, 0] > arrow.get_path().vertices[2, 0]
        tool.line.set_ends([[3, 4], [13, 4]])
        assert arrow.get_path().vertices[0, 0] < arrow.get_path().vertices[2, 0]

        _press(fig, (5, 10))
        _release(fig, (5, 10))
        _key(fig, "delete")
        assert fig.lineTool is tool
        _press(fig, (8, 4))
        _release(fig, (8, 4))
        _key(fig, "delete")
        assert fig.lineTool is None
        assert not tool.window.isVisible() and arrow.axes is None

    def test_a_click_makes_a_default_horizontal_line(self, lp, qapp):
        fig = lp.Fig.Diffraction
        assert pt.armLineProfile(lp, "Diffraction")
        _press(fig, (12.0, 8.0))
        _release(fig, (12.0, 8.0))
        tool = fig.lineTool
        ends = tool.line.ends
        assert ends[0, 1] == pytest.approx(8.0) and ends[1, 1] == pytest.approx(8.0)
        assert ends[1, 0] - ends[0, 0] >= 4 and (ends[0, 0] + ends[1, 0]) / 2 == pytest.approx(12.0)

    def test_arming_waits_for_the_press_inside_the_image(self, lp, qapp):
        fig = lp.Fig.Diffraction
        assert pt.armLineProfile(lp, "Diffraction")
        fig.canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", fig.canvas, -50, -50, button=1))
        assert fig.lineTool is None and lp._toolArm is not None      # outside the axes: still waiting
        _key(fig, "escape")
        assert lp._toolArm is None

    def test_a_second_line_replaces_the_first(self, lp, qapp):
        fig = lp.Fig.Diffraction
        first = _draw(lp, qapp)
        n_lines = len(fig.ax.lines)
        second = _draw(lp, qapp, (2, 2), (10, 6))
        assert second is not first and fig.lineTool is second
        assert not first.window.isVisible()
        assert len(fig.ax.lines) == n_lines
        np.testing.assert_allclose(second.line.ends, [[2, 2], [10, 6]], atol=1e-6)

    def test_drawing_does_not_pan_the_view(self, lp, qapp):
        fig = lp.Fig.Diffraction
        before = (fig.ax.get_xlim(), fig.ax.get_ylim())
        _draw(lp, qapp, (4, 3), (18, 11))
        assert (fig.ax.get_xlim(), fig.ax.get_ylim()) == before

    def test_works_on_the_real_space_image_too(self, lp, qapp):
        fig = lp.Fig.Real
        tool = _draw(lp, qapp, (0.0, 1.0), (5.0, 1.0), id="Real")
        d, v = compute.line_profile(fig.Image, [0, 1], [5, 1])
        np.testing.assert_allclose(tool.y, v)
        assert len(v) == 5


# ---------------------------------------------------------------------------
# moving the line
# ---------------------------------------------------------------------------
class TestMoving:
    def test_profile_follows_an_end(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _drag(fig, (13, 4), (13, 9))
        np.testing.assert_allclose(tool.line.ends, [[3, 4], [13, 9]], atol=1e-6)
        _, v = compute.line_profile(fig.Image, tool.line.ends[0], tool.line.ends[1])
        np.testing.assert_allclose(tool.y, v)

    def test_shift_snaps_an_end_to_45_degrees(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _drag(fig, (13, 4), (13, 7), shift=True)               # 16.7° from the other end: snaps to 0°
        e = tool.line.ends
        np.testing.assert_allclose(e[0], [3, 4], atol=1e-6)
        assert e[1, 1] == pytest.approx(4.0, abs=1e-6)
        assert np.hypot(*(e[1] - e[0])) == pytest.approx(np.hypot(10, 3), abs=1e-6)       # keeps the dragged length
        _drag(fig, tuple(e[1]), (9, 11), shift=True)           # towards (+6, +7): snaps to 45°
        assert _angle(tool.line.ends) == pytest.approx(45.0, abs=1e-6)
        _drag(fig, tuple(tool.line.ends[1]), (3.5, 11), shift=True)     # nearly straight down: 90°
        assert _angle(tool.line.ends) == pytest.approx(90.0, abs=1e-6)

    def test_without_shift_the_angle_is_free(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _drag(fig, (13, 4), (13, 7))
        np.testing.assert_allclose(tool.line.ends[1], [13, 7], atol=1e-6)
        assert _angle(tool.line.ends) % 45 != pytest.approx(0, abs=1)

    def test_shift_does_not_change_moving_the_whole_line(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _drag(fig, (8, 4), (10, 6), shift=True)                 # grabbed in the middle
        np.testing.assert_allclose(tool.line.ends, [[5, 6], [15, 6]], atol=1e-6)
        assert _angle(tool.line.ends) == pytest.approx(0.0, abs=1e-6)
        _drag(fig, (10, 6), (9, 8), shift=False)
        np.testing.assert_allclose(tool.line.ends, [[4, 8], [14, 8]], atol=1e-6)

    def test_never_shorter_than_a_pixel(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _drag(fig, (13, 4), (3, 4))                              # the end onto the other end
        assert tool.line.length >= 1.0 - 1e-9
        d, v = compute.line_profile(fig.Image, tool.line.ends[0], tool.line.ends[1])
        assert len(v) == 1 and tool.y.shape == (1,)

    def test_dragging_the_band_moves_the_line(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        for _ in range(6):
            _key(fig, "+")                                       # 7 px wide: the band is 3.5 px each side
        assert tool.line.width == 7 and tool.line.band.get_visible()
        _drag(fig, (8, 6.0), (8, 8.0))                           # inside the band, 2 px from the line
        np.testing.assert_allclose(tool.line.ends, [[3, 6], [13, 6]], atol=1e-6)


# ---------------------------------------------------------------------------
# width: + and -
# ---------------------------------------------------------------------------
class TestWidth:
    def test_plus_and_minus_with_the_line_selected(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        assert tool.line.width == 1
        _key(fig, "+")
        _key(fig, "+")
        assert tool.line.width == 3
        assert tool.window.widthBox.value() == 3
        _key(fig, "-")
        assert tool.line.width == 2
        _, v = compute.line_profile(fig.Image, *tool.line.ends, width=2)
        np.testing.assert_allclose(tool.y, v)

    def test_one_pixel_minimum_no_maximum(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        for _ in range(3):
            _key(fig, "-")
        assert tool.line.width == 1
        for _ in range(60):
            _key(fig, "+")
        assert tool.line.width == 61                                # wider than the image: allowed
        assert tool.window.widthBox.value() == 61
        assert np.all(np.isfinite(tool.y))

    def test_equals_and_underscore_are_the_unshifted_and_shifted_keys(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _key(fig, "=")
        assert tool.line.width == 2
        _key(fig, "_")
        assert tool.line.width == 1

    def test_keys_change_the_width_whether_or_not_the_line_is_selected(self, lp, qapp):
        """As in the MATLAB app: with a line profile on the window, bare + - = _ set its width."""
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _press(fig, (20, 14))                                       # a click elsewhere on the image
        _release(fig, (20, 14))
        assert not tool.line.selected
        view = (fig.ax.get_xlim(), fig.ax.get_ylim())
        _key(fig, "+")
        _key(fig, "=")
        assert tool.line.width == 3
        _key(fig, "-")
        _key(fig, "_")
        assert tool.line.width == 1
        assert (fig.ax.get_xlim(), fig.ax.get_ylim()) == view       # and they do not zoom

    def test_clicking_the_line_selects_it_again(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        _press(fig, (20, 14))
        _release(fig, (20, 14))
        assert not tool.line.selected
        _press(fig, (8, 4))
        _release(fig, (8, 4))
        assert tool.line.selected
        _key(fig, "+")
        assert tool.line.width == 2

    def test_plus_minus_do_not_zoom_but_ctrl_does(self, lp, qapp):
        fig = lp.Fig.Diffraction
        _draw(lp, qapp)
        width = np.ptp(fig.ax.get_xlim())
        _key(fig, "+")
        assert np.ptp(fig.ax.get_xlim()) == pytest.approx(width)
        _key(fig, "ctrl+=")
        assert np.ptp(fig.ax.get_xlim()) == pytest.approx(width / 1.25)

    def test_the_width_box_sets_the_width(self, lp, qapp):
        tool = _draw(lp, qapp)
        tool.window.widthBox.setValue(5)
        assert tool.line.width == 5 and tool.line.band.get_visible()
        tool.window.widthBox.setValue(1)
        assert tool.line.width == 1 and not tool.line.band.get_visible()


# ---------------------------------------------------------------------------
# the profile window: units, export, closing
# ---------------------------------------------------------------------------
class TestWindow:
    def test_uncalibrated_data_is_in_pixels(self, lp, qapp, monkeypatch):
        monkeypatch.setattr(pt, "axisScale", lambda app, id: (1.0, "px"))
        tool = _draw(lp, qapp)
        assert not tool.window.unitsBox.isEnabled()
        assert tool.xlabel == "Distance (px)"

    def test_calibrated_axis_and_the_toggle_to_pixels(self, lp, qapp, monkeypatch):
        monkeypatch.setattr(pt, "axisScale", lambda app, id: (0.25, "mrad"))
        tool = _draw(lp, qapp)
        assert tool.window.unitsBox.isEnabled() and tool.window.unitsBox.isChecked()
        d, _ = compute.line_profile(lp.Fig.Diffraction.Image, *tool.line.ends)
        np.testing.assert_allclose(tool.x, d * 0.25)
        assert tool.xlabel == "Distance (mrad)"
        tool.window.unitsBox.setChecked(False)
        np.testing.assert_allclose(tool.x, d)
        assert tool.xlabel == "Distance (px)"
        assert tool.window.ax.get_xlabel() == "Distance (px)"

    def test_copy(self, lp, qapp):
        tool = _draw(lp, qapp)
        text = tool.copy()
        assert qtw.QApplication.clipboard().text() == text
        rows = text.splitlines()
        assert rows[0] == f"{tool.xlabel}\tIntensity"
        assert len(rows) == 1 + len(tool.y)
        assert [float(a) for a in rows[1].split("\t")] == pytest.approx([tool.x[0], tool.y[0]])

    def test_save_csv_and_npy(self, lp, qapp, tmp_path):
        tool = _draw(lp, qapp)
        _key(lp.Fig.Diffraction, "+")
        csv = tool.save("csv", tmp_path / "profile")             # the extension is added
        assert csv.endswith(".csv")
        lines = open(csv).read().splitlines()
        assert lines[0].startswith("# Quant4D line profile")
        assert any("width 2 px" in line for line in lines[:4])
        header = [i for i, line in enumerate(lines) if line.startswith("Distance")][0]
        data = np.array([[float(a) for a in line.split(",")] for line in lines[header + 1:]])
        np.testing.assert_allclose(data[:, 0], tool.x)
        np.testing.assert_allclose(data[:, 1], tool.y)
        npy = tool.save("npy", tmp_path / "profile.npy")
        arr = np.load(npy)
        assert arr.shape == (len(tool.y), 2)
        np.testing.assert_allclose(arr[:, 1], tool.y)

    def test_closing_the_window_removes_the_line(self, lp, qapp):
        fig = lp.Fig.Diffraction
        n = len(fig.ax.lines)
        tool = _draw(lp, qapp)
        assert len(fig.ax.lines) == n + 1
        tool.window.close()
        qapp.processEvents()
        assert fig.lineTool is None
        assert len(fig.ax.lines) == n
        assert tool.line.band not in fig.ax.patches
        assert pt.InteractiveLine.lock is None


# ---------------------------------------------------------------------------
# following the image
# ---------------------------------------------------------------------------
class TestFollowsTheImage:
    def test_profile_updates_when_the_image_changes(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        old = fig.Image
        try:
            fig.Image = np.asarray(old, float) * 3.0 + 1.0
            plotImage(lp, "Diffraction")
            _, v = compute.line_profile(fig.Image, *tool.line.ends)
            np.testing.assert_allclose(tool.y, v)
        finally:
            fig.Image = old
            plotImage(lp, "Diffraction")

    def test_the_tool_ends_when_the_image_changes_size(self, lp, qapp):
        fig = lp.Fig.Diffraction
        _draw(lp, qapp)
        old = fig.Image
        try:
            fig.Image = np.zeros((old.shape[0] + 2, old.shape[1]))
            plotImage(lp, "Diffraction")
            assert fig.lineTool is None
        finally:
            fig.Image = old
            plotImage(lp, "Diffraction")

    def test_the_tool_ends_when_the_image_is_cleared(self, lp, qapp):
        fig = lp.Fig.Diffraction
        _draw(lp, qapp)
        old = fig.Image
        try:
            fig.Image = None
            plotImage(lp, "Diffraction")
            assert fig.lineTool is None
        finally:
            fig.Image = old
            plotImage(lp, "Diffraction")

    def test_closeTools_ends_every_tool(self, lp, qapp):
        _draw(lp, qapp)
        _draw(lp, qapp, (0, 1), (5, 1), id="Real")
        pt.closeTools(lp)
        assert lp.Fig.Diffraction.lineTool is None and lp.Fig.Real.lineTool is None

    def test_a_rotated_view_changes_nothing_in_the_profile(self, lp, qapp):
        fig = lp.Fig.Diffraction
        tool = _draw(lp, qapp)
        before = tool.y.copy()
        set_view(fig.ax, rotation=90)
        plotImage(lp, "Diffraction")
        np.testing.assert_allclose(tool.line.ends, [[3, 4], [13, 4]], atol=1e-6)     # data coordinates
        np.testing.assert_allclose(tool.y, before)
        _drag(fig, (13, 4), (13, 9), shift=True)                 # Shift snaps in the turned view too
        a = _angle(tool.line.ends)
        assert a / 45 == pytest.approx(round(a / 45), abs=1e-6)
        _key(fig, "+")
        assert tool.line.width == 2
        set_view(fig.ax)


# ---------------------------------------------------------------------------
# where the tool is not available
# ---------------------------------------------------------------------------
class TestUnavailable:
    @staticmethod
    def _app(**figs):
        return SimpleNamespace(Fig={k: SimpleNamespace(Image=v, space="Real", type="Primary") for k, v in figs.items()})

    def test_line_scan_is_disabled(self):
        app = self._app(Real=np.zeros((1, 12)), Diffraction=np.zeros((8, 12)))
        assert pt.toolImage(app, "Real") is None
        assert pt.toolImage(app, "Diffraction") is not None
        assert pt.armLineProfile(app, "Real") is False

    def test_no_image_preview_and_colour_wheel(self):
        app = self._app(Real=None, Preview=np.zeros((8, 8)), ColorWheel=np.zeros((8, 8)), CoMMag=np.zeros((8, 8, 3)))
        for id in ("Real", "Preview", "ColorWheel", "CoMMag"):
            assert pt.toolImage(app, id) is None

    def test_menu_entry_disabled_without_an_image(self):
        app = self._app(Real=np.zeros((1, 12)))
        menu = qtw.QMenu()
        pt.addToolActions(app, "Real", menu)
        action = [a for a in menu.actions() if a.text() == "Line Profile"][0]
        assert not action.isEnabled()
