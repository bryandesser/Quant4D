"""UI feedback of 2026-12-22 (Python items)."""
import json

import numpy as np
import pytest
from PyQt5 import QtCore as qtc
from PyQt5 import QtTest as qtest

pytestmark = pytest.mark.ui


def _tip_at(widget):
    """The tooltip Qt shows over *widget*: its own, else the nearest parent's."""
    w = widget
    while w is not None:
        if w.toolTip():
            return w.toolTip()
        w = w.parentWidget()
    return ""


def test_custom_detector_lists_have_their_own_tooltips(app):
    splitter_tip = app.CDSplitter.handle(1).toolTip()
    assert "Drag" in splitter_tip
    assert app.CDSplitter.toolTip() == ""                 # not shown over the whole panel
    assert _tip_at(app.CDIntraMask).startswith("Combine the regions")
    assert _tip_at(app.CDInterMask).startswith("Combine the masks")
    assert "Point" in app.RealROIShape.toolTip()


def test_transpose_and_pin_tooltips(app):
    assert app.CDTranspose.toolTip() == "Transpose (x, y → y, x)"
    assert app.SettingsWindow.DispLock.toolTip() == ("Lock image selection: keep image statistics and histogram "
                                                     "tied to this image regardless of window selection")


def test_no_debug_breakpoint_action(app):
    assert not hasattr(app, "breakpoint")
    assert all("breakpoint" not in a.text() for a in app.menuDebug.actions())


def test_dialogs_have_no_help_button(app):
    from quant4d.callbacks.batch import BatchDialog
    from quant4d.callbacks.shortcuts import ShortcutsWindow
    for dialog in (BatchDialog(app), ShortcutsWindow(app)):
        assert not dialog.windowFlags() & qtc.Qt.WindowType.WindowContextHelpButtonHint
        dialog.deleteLater()


# ---------------------------------------------------------------------------
# helpers: events as the canvas delivers them
# ---------------------------------------------------------------------------
def _mouse(fig, name, xy):
    from matplotlib.backend_bases import MouseEvent
    x, y = fig.ax.transData.transform(xy)
    fig.canvas.callbacks.process(name, MouseEvent(name, fig.canvas, x, y, button=1))


def test_diffraction_window_has_only_the_pattern_list(loaded_app, qapp):
    tb = loaded_app.Fig.Diffraction.toolbar
    visible = [a for a in tb.actions() if a.isVisible()]
    # the pattern list and the cursor readout (feedback 2026-12-23), no navigation buttons
    assert [tb.widgetForAction(a) for a in visible] == [loaded_app.DiffractionCombine, tb.readout]
    assert any(a.isVisible() for a in loaded_app.Fig.Real.toolbar.actions() if a.text() == "Zoom")


def test_profile_window_takes_plus_and_minus(loaded_app, qapp):
    import quant4d.callbacks.profile_tools as pt
    fig = loaded_app.Fig.Diffraction
    assert pt.armLineProfile(loaded_app, "Diffraction")
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "motion_notify_event", (13.0, 4.0))
    _mouse(fig, "button_release_event", (13.0, 4.0))
    qapp.processEvents()
    tool = fig.lineTool
    try:
        keys = {sc.key().toString(): sc for sc in tool.window._widthKeys}
        keys["+"].activated.emit()
        keys["+"].activated.emit()
        assert tool.line.width == 3
        keys["-"].activated.emit()
        assert tool.line.width == 2
    finally:
        tool.close()


def test_closing_an_fft_redraws_at_once(loaded_app, qapp, monkeypatch):
    import quant4d.callbacks.fft_tools as ft
    fig = loaded_app.Fig.Diffraction
    tool = ft.FFTTool(loaded_app, "Diffraction", np.array([8.0, 8.0]), (6.0, 6.0))
    qapp.processEvents()
    calls = []
    monkeypatch.setattr(fig.canvas, "draw_idle", lambda *a, **k: calls.append(1))
    tool.close()
    assert calls, "the rectangle disappears without waiting for the next mouse move"
    assert tool.rect.patch not in fig.ax.patches


def test_both_grid_apertures_show_the_grab_cursor(loaded_app, qapp):
    from conftest import set_mode
    set_mode(loaded_app, qapp, "CustMod")
    try:
        for button in ("CDNewGrid", "CDNewGridNoCenter"):
            getattr(loaded_app, button).click()
            qapp.processEvents()
            m = list(loaded_app.A.Custom.values())[-1]
            fig = loaded_app.Fig.Diffraction
            fig.canvas.draw()
            shapes = []
            for h in m.handles[:2]:
                _mouse(fig, "motion_notify_event", tuple(h.center))
                shapes.append(fig.canvas.cursor().shape())
                _mouse(fig, "motion_notify_event", (0.5, 0.5))         # away again
            assert shapes[0] == shapes[1] != qtc.Qt.CursorShape.ArrowCursor, button
    finally:
        while loaded_app.A.Custom:
            loaded_app.CDT.selectRow(0)
            loaded_app.CDDelMask.click()
            qapp.processEvents()
        set_mode(loaded_app, qapp, "AnnMod")


def test_status_bar_names_the_file_as_soon_as_its_import_starts(loaded_app, qapp, monkeypatch, sample_raw_file):
    import quant4d.callbacks.io.file_reader as fr
    from quant4d.callbacks.import_io import importData
    seen = []
    monkeypatch.setattr(fr, "readFile", lambda app: seen.append(app.StatusSummary.text()))
    from quant4d.callbacks.main_layout import updateStatusSummary
    sw = loaded_app.SaveWindow
    before = (loaded_app.windowTitle(), sw.SaveDir.text(), sw.SaveImgPrefix.text(),
              loaded_app.ImportWindow.ImpFilePath.text())
    loaded_app.ImportWindow.ImpFilePath.setText(str(sample_raw_file))
    monkeypatch.setattr(loaded_app, "fileName", "next_dataset.raw")
    try:
        importData(loaded_app)
    finally:
        loaded_app.setWindowTitle(before[0])
        sw.SaveDir.setText(before[1])
        sw.SaveImgPrefix.setText(before[2])
        loaded_app.ImportWindow.ImpFilePath.setText(before[3])
        updateStatusSummary(loaded_app)
    assert seen and seen[0].startswith("next_dataset.raw")


def test_ctrl_w_closes_the_tool_windows(app, qapp):
    from quant4d.callbacks.shortcuts import showShortcuts
    windows = [app.SettingsWindow, app.ImportWindow, app.SaveWindow, showShortcuts(app)]
    for w in windows:
        w.show()
        qapp.processEvents()
        sc = w._closeShortcut
        assert sc.key().toString() == "Ctrl+W"
        sc.activated.emit()
        qapp.processEvents()
        assert not w.isVisible(), w.objectName()


def test_figure_panel_dialog_starts_in_the_chosen_format(loaded_app, qapp, monkeypatch, tmp_path):
    import quant4d.callbacks.figure_export as fe
    from PyQt5 import QtWidgets as qtw
    sw = loaded_app.SaveWindow
    lst = sw.SaveImgList
    lst.clearSelection()
    lst.item(0).setSelected(True)
    sw.AnnotFormat.setCurrentIndex(sw.AnnotFormat.findData("pdf"))
    asked = {}

    def fake(parent, title, start, filters, selected=""):
        asked.update(start=start, selected=selected)
        return str(tmp_path / "panel"), selected           # no extension typed

    saved = []
    monkeypatch.setattr(qtw.QFileDialog, "getSaveFileName", staticmethod(fake))
    monkeypatch.setattr(fe, "savePanel", lambda app, path, spec: saved.append(path))
    monkeypatch.setattr("quant4d.callbacks.save_export._tell", lambda *a, **k: None)
    try:
        fe._panelDialog(loaded_app)
    finally:
        sw.AnnotFormat.setCurrentIndex(sw.AnnotFormat.findData("png"))
        lst.clearSelection()
    assert asked["start"].endswith("panel.pdf") and asked["selected"].startswith("PDF")
    assert saved == [str(tmp_path / "panel.pdf")]


def test_tall_save_window_keeps_its_title_bar_on_screen(app, qapp):
    from quant4d.callbacks.window_manager import keepOnScreen
    sw = app.SaveWindow
    avail = app.screen().availableGeometry()
    sw.resize(sw.width(), avail.height() + 300)
    sw.move(avail.left(), avail.top() - 200)
    keepOnScreen(app, sw)
    frame = sw.frameGeometry()
    assert frame.top() >= avail.top() and frame.bottom() <= avail.bottom()


def test_import_window_hides_tool_windows_and_an_import_closes_them(loaded_app, qapp):
    import quant4d.callbacks.profile_tools as pt
    from quant4d.callbacks.window_manager import hideAllWindows, unHideOpenWindows
    fig = loaded_app.Fig.Diffraction
    assert pt.armLineProfile(loaded_app, "Diffraction")
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "button_release_event", (13.0, 4.0))
    qapp.processEvents()
    tool = fig.lineTool
    assert tool.window.isVisible()
    hideAllWindows(loaded_app)
    assert not tool.window.isVisible()
    unHideOpenWindows(loaded_app)
    assert tool.window.isVisible()
    pt.closeTools(loaded_app)
    assert fig.lineTool is None


def test_open_session_reimports_a_differently_sized_import_of_the_same_file(loaded_app, qapp, tmp_path,
                                                                             monkeypatch):
    from quant4d.callbacks import session
    path = session.saveSession(loaded_app, str(tmp_path / "s.q4d.json"))
    calls = []
    monkeypatch.setattr(session, "_importFor", lambda app, state, ds, p: calls.append(state) or True)
    monkeypatch.setattr(session, "_applyNow", lambda app, state, p: calls.append("applied") or True)
    assert session.openSession(loaded_app, path, ask=False)
    assert calls == ["applied"], "same file, same import: applied at once"

    raw = json.loads(open(path, encoding="utf-8").read())
    imp = raw["dataset"]["import"]
    det = imp["detector"]
    imp["detector_part"] = dict(start=[0, 0], size=[det[0], det[1] - 1], binning=1)   # a partial import
    with open(path, "w", encoding="utf-8") as f:
        json.dump(raw, f)
    calls.clear()
    assert session.openSession(loaded_app, path, ask=False)
    assert calls and calls[0] != "applied", "another size of the same file: imported again"


def test_same_import_compares_the_dataset_shape():
    from quant4d.callbacks.session import _sameImport
    have = dict(import_=dict(detector=[8, 8], scan=[4, 4], detector_part=None, scan_part=None, kV=200.0))
    assert _sameImport(have, dict(import_=dict(detector=[8, 8], scan=[4, 4], detector_part=None, kV=300.0)))
    assert not _sameImport(have, dict(import_=dict(detector=[8, 8], scan=[4, 4],
                                                   scan_part=dict(start=[0, 0], size=[4, 3], sampling=1))))
    assert _sameImport(have, {})


def test_clicking_into_a_number_field_selects_it(app, qapp):
    import time
    from PyQt5 import QtWidgets as qtw
    box = qtw.QDoubleSpinBox()
    box.setValue(12.5)
    box.show()
    box.activateWindow()
    qapp.processEvents()
    box.lineEdit().deselect()
    box.setFocus(qtc.Qt.FocusReason.MouseFocusReason)
    for _ in range(3):
        qapp.processEvents()
        time.sleep(0.01)
    assert box.hasFocus()
    assert box.lineEdit().selectedText() == box.lineEdit().text()
    box.deleteLater()


def test_delete_key_removes_the_selected_custom_mask(loaded_app, qapp):
    from matplotlib.backend_bases import KeyEvent
    from conftest import set_mode
    set_mode(loaded_app, qapp, "CustMod")
    try:
        loaded_app.CDNewCircle.click()
        loaded_app.CDNewCircle.click()
        qapp.processEvents()
        assert len(loaded_app.A.Custom) == 2
        fig = loaded_app.Fig.Diffraction
        fig.canvas.callbacks.process("key_press_event", KeyEvent("key_press_event", fig.canvas, "delete"))
        qapp.processEvents()
        assert len(loaded_app.A.Custom) == 1
        loaded_app.CDT.deleteShortcut.activated.emit()          # in the mask table
        qapp.processEvents()
        assert len(loaded_app.A.Custom) == 0
    finally:
        while loaded_app.A.Custom:
            loaded_app.CDT.selectRow(0)
            loaded_app.CDDelMask.click()
            qapp.processEvents()
        set_mode(loaded_app, qapp, "AnnMod")


def test_vector_field_arrows_do_not_depend_on_the_zoom(loaded_app, qapp):
    from conftest import set_mode
    from quant4d.callbacks.plotting import plotVectorField
    set_mode(loaded_app, qapp, "CoMMod")
    fig = loaded_app.Fig.Real
    fig.vecField = 1
    try:
        fig.canvas.draw()
        plotVectorField(loaded_app, "Real")
        q = loaded_app.A.vectField["Real"]
        fig.canvas.draw()
        full = (q.scale, q.width)
        xlim, ylim = fig.ax.get_xlim(), fig.ax.get_ylim()
        fig.ax.set_xlim(xlim[0], xlim[0] + (xlim[1] - xlim[0]) / 4)          # zoomed in, redrawn
        fig.ax.set_ylim(ylim[0], ylim[0] + (ylim[1] - ylim[0]) / 4)
        plotVectorField(loaded_app, "Real")
        q = loaded_app.A.vectField["Real"]
        fig.canvas.draw()
        assert (q.scale, q.width) == pytest.approx(full)
        fig.ax.set_xlim(xlim)
        fig.ax.set_ylim(ylim)
    finally:
        fig.vecField = 0
        plotVectorField(loaded_app, "Real")
        set_mode(loaded_app, qapp, "AnnMod")


def test_virtual_aperture_mask_and_shading_follow_its_controls(loaded_app, qapp):
    from conftest import set_mode
    fig = loaded_app.Fig.Diffraction
    set_mode(loaded_app, qapp, "AnnMod")
    annular = np.array(loaded_app.Fig.DiffractionMask.Image, copy=True)
    old = fig.maskOpa
    fig.maskOpa = 50
    try:
        set_mode(loaded_app, qapp, "VrApMod")
        set_mode(loaded_app, qapp, "AnnMod")
        set_mode(loaded_app, qapp, "VrApMod")          # parameters as before: the image is the cached one
        va = np.array(loaded_app.Fig.DiffractionMask.Image, copy=True)
        assert not np.array_equal(va.astype(bool), annular.astype(bool)), "the annular mask was left"
        loaded_app.VrApInvert.click()                  # a control that changes only the mask
        qapp.processEvents()
        inverted = loaded_app.Fig.DiffractionMask.Image.astype(bool)
        assert np.array_equal(inverted, ~va.astype(bool))
        alpha = np.asarray(loaded_app.ImageAx["Diffraction"].get_alpha())
        assert np.allclose(alpha[inverted], 1.0) and np.allclose(alpha[~inverted], 0.5)
    finally:
        if loaded_app.VrApInvert.isChecked():
            loaded_app.VrApInvert.click()
        fig.maskOpa = old
        set_mode(loaded_app, qapp, "AnnMod")


def test_a_redraw_during_a_drag_renews_the_blit_background(loaded_app, qapp):
    from matplotlib.backend_bases import MouseEvent
    from quant4d.annotationsClasses.interactiveRectangle import InteractiveRectangle
    fig = loaded_app.Fig.Real
    fig.canvas.draw()
    rect = InteractiveRectangle(fig.ax, np.array([5.0, 5.0]), np.array([4.0, 4.0]), color="r", interactions="all")
    rect.connect()
    try:
        fig.canvas.draw()
        x, y = fig.ax.transData.transform((5.0, 5.0))
        rect.startDrag(MouseEvent("button_press_event", fig.canvas, x, y, button=1), "translate")
        assert rect.dragging
        first = rect.background
        fig.canvas.draw()                               # the image under it changed
        assert rect.background is not first
        rect.on_release(MouseEvent("button_release_event", fig.canvas, x, y, button=1))
    finally:
        rect.remove()


# ---------------------------------------------------------------------------
# Swap Diffraction X/Y
# ---------------------------------------------------------------------------
def test_transpose_diffraction_state():
    from quant4d.callbacks.compute import com
    from quant4d.callbacks.state import transpose_diffraction
    state = dict(calibration=dict(beam_centre_px=[10.0, 4.0]),
                 annular=dict(rotation_deg=30.0, scan_dir_deg=20.0, scan_y_flip=False),
                 virtual=dict(centre_px=[1.0, 2.0], mirror_angle_deg=10.0),
                 custom=dict(masks=[dict(p1=np.array([1.0, 2.0]), p2=None, vertices=np.array([[0.0, 1.0], [2.0, 3.0]]),
                                         axis=np.array([5.0, 6.0]), file_mask=None)]))
    t = transpose_diffraction(state)
    assert t["calibration"]["beam_centre_px"] == [4.0, 10.0]
    assert t["virtual"]["centre_px"] == [2.0, 1.0] and t["virtual"]["mirror_angle_deg"] == 80.0
    assert t["annular"]["rotation_deg"] == 60.0
    m = t["custom"]["masks"][0]
    assert m["p1"].tolist() == [2.0, 1.0] and m["vertices"].tolist() == [[1.0, 0.0], [3.0, 2.0]]
    assert state["calibration"]["beam_centre_px"] == [10.0, 4.0], "the original is not changed"
    # the CoM field in the scan frame is the same from the swapped components
    rng = np.random.default_rng(0)
    cx, cy = rng.random(5), rng.random(5)
    for flip in (False, True):
        a = dict(scan_dir_deg=20.0, scan_y_flip=flip)
        b = transpose_diffraction(dict(annular=a))["annular"]
        syf, syf2 = 1 - 2 * flip, 1 - 2 * b["scan_y_flip"]
        np.testing.assert_allclose(com.rotate_field(cx, cy * syf, a["scan_dir_deg"]),
                                   com.rotate_field(cy, cx * syf2, b["scan_dir_deg"]), atol=1e-12)


@pytest.fixture()
def square(app, qapp, tmp_path):
    """A dataset with a square 16 x 16 detector."""
    from conftest import import_raw, make_dataset
    data = make_dataset(6, 4, 16, 16)
    path = tmp_path / "square.raw"
    data.astype("<f4").tofile(path)
    import_raw(app, qapp, path, 6, 4, 16, 16)
    return app


@pytest.mark.parametrize("answer", ["Yes", "No. Align Again"])
def test_swap_diffraction_xy_on_a_square_detector(square, qapp, monkeypatch, answer):
    import quant4d.callbacks.datasetOptCallbacks as dso
    from conftest import set_mode
    w = square
    set_mode(w, qapp, "VrApMod")
    w.P.VrApXY = np.array([5.0, 9.0])
    w.VrApR.setValue(2.0)
    set_mode(w, qapp, "AnnMod")
    set_mode(w, qapp, "VrApMod")
    b0 = np.array(w.B0, float).copy()
    asked = []
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: asked.append(a[3]) or answer)
    w.SettingsWindow.SwapDiffractionXY.click()
    qapp.processEvents()
    assert asked, "a square detector asks whether the alignment is still valid"
    if answer == "Yes":
        assert w.DetrMode.currentData() == "VrApMod"
        assert np.allclose(w.B0, b0[::-1])
        assert np.allclose(w.P.VrApXY, [9.0, 5.0])
    else:
        assert w.DetrMode.currentData() == "AlignMod"


def test_swap_diffraction_xy_non_square_goes_to_alignment_without_asking(loaded_app, qapp, monkeypatch):
    import quant4d.callbacks.datasetOptCallbacks as dso
    from conftest import set_mode
    asked = []
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: asked.append(1))
    set_mode(loaded_app, qapp, "CoMMod")
    try:
        loaded_app.SettingsWindow.SwapDiffractionXY.click()
        qapp.processEvents()
        assert loaded_app.DetrMode.currentData() == "AlignMod" and not asked
    finally:
        loaded_app.SettingsWindow.SwapDiffractionXY.click()
        qapp.processEvents()
        set_mode(loaded_app, qapp, "AnnMod")


def test_show_all_is_ctrl_u_and_ctrl_a_is_free(app):
    from PyQt5 import QtWidgets as qtw
    assert app.actionShow_All_Windows.shortcut().toString() == "Ctrl+U"
    assert app.actionHide_All_Windows.shortcut().toString() == "Ctrl+H"
    taken = [a.objectName() for a in app.findChildren(qtw.QAction) if a.shortcut().toString() == "Ctrl+A"]
    assert taken == []


# ---------------------------------------------------------------------------
# Arrow keys, whole-pixel point ROI, Shift-rotate
# ---------------------------------------------------------------------------
def _key(fig, key):
    from matplotlib.backend_bases import KeyEvent
    fig.canvas.callbacks.process("key_press_event", KeyEvent("key_press_event", fig.canvas, key))


def _roi_shape(win, qapp, data):
    win.RealROIShape.setCurrentIndex(win.RealROIShape.findData(data))
    qapp.processEvents()


def test_arrow_keys_move_the_pressed_real_space_roi(loaded_app, qapp):
    from quant4d.annotationsClasses._keys import set_key_target
    fig = loaded_app.Fig.Real
    _roi_shape(loaded_app, qapp, "rectangle")
    try:
        roi = loaded_app.A.RealROI["Real"]
        set_key_target(fig.canvas, roi)                  # what pressing it does
        c0 = np.array(roi.center, float).copy()
        _key(fig, "right")
        _key(fig, "shift+down")
        qapp.processEvents()
        moved = np.array(roi.center, float) - c0
        # one pixel right; ten down the screen (the image's y grows downwards)
        assert moved == pytest.approx([1.0, 10.0])
    finally:
        _roi_shape(loaded_app, qapp, "full")


def test_point_roi_sits_on_whole_pixels(loaded_app, qapp):
    from quant4d.annotationsClasses._keys import set_key_target
    fig = loaded_app.Fig.Real
    _roi_shape(loaded_app, qapp, "point")
    try:
        roi = loaded_app.A.RealROI["Real"]
        assert roi.snapToPixels
        set_key_target(fig.canvas, roi)
        roi.nudge(0.4, 0.7)
        xy = np.asarray(roi.point.get_offsets())[0]
        assert np.allclose(xy, np.round(xy))
        _key(fig, "left")
        assert np.allclose(np.asarray(roi.point.get_offsets())[0], np.round(xy) - (1, 0))
    finally:
        _roi_shape(loaded_app, qapp, "full")


def test_arrow_keys_move_a_line_profile(loaded_app, qapp):
    import quant4d.callbacks.profile_tools as pt
    fig = loaded_app.Fig.Diffraction
    assert pt.armLineProfile(loaded_app, "Diffraction")
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "motion_notify_event", (13.0, 4.0))
    _mouse(fig, "button_release_event", (13.0, 4.0))
    qapp.processEvents()
    tool = fig.lineTool
    try:
        ends = tool.line.ends.copy()
        _key(fig, "up")
        assert tool.line.ends - ends == pytest.approx(np.array([[0.0, -1.0], [0.0, -1.0]]))
    finally:
        tool.close()


@pytest.mark.parametrize("shift, expected", [(True, 45.0), (False, None)])
def test_shift_snaps_roi_rotation_to_45_degrees(qapp, shift, expected):
    from matplotlib.backend_bases import MouseEvent
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from quant4d.annotationsClasses.interactiveRectangle import InteractiveRectangle
    f = Figure()
    FigureCanvasAgg(f)
    ax = f.add_subplot()
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    rect = InteractiveRectangle(ax, np.array([50.0, 50.0]), np.array([20.0, 20.0]), color="r", interactions="all")
    rect.connect()
    f.canvas.draw()

    def ev(name, xy):
        x, y = ax.transData.transform(xy)
        e = MouseEvent(name, f.canvas, x, y, button=1, key="shift" if shift else None)
        return e
    end = (50.0 + 20 * np.cos(np.radians(50)), 50.0 + 20 * np.sin(np.radians(50)))
    rect.startDrag(ev("button_press_event", (70.0, 50.0)), "rotate")
    try:
        rect.on_motion(ev("motion_notify_event", end))
        if expected is None:
            assert rect.rotation % 45 != pytest.approx(0.0)
        else:
            assert rect.rotation == pytest.approx(expected)
    finally:
        rect.on_release(ev("button_release_event", end))       # frees the class-wide drag lock
        assert InteractiveRectangle.lock is None


def test_session_brings_back_brightness_contrast_and_mask_colours(loaded_app, qapp, tmp_path):
    from conftest import set_mode
    from quant4d.callbacks import session
    w = loaded_app
    sw = w.SettingsWindow
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Real"))
    sw.DispBrightness.setValue(70)
    sw.DispContrast.setValue(35)
    qapp.processEvents()
    set_mode(w, qapp, "CustMod")
    try:
        w.CDNewCircle.click()
        qapp.processEvents()
        mask = list(w.A.Custom.values())[-1]
        mask.color = np.array([0.2, 0.6, 0.9])
        path = session.saveSession(w, str(tmp_path / "s.q4d.json"))
        sw.DispBrightness.setValue(50)
        sw.DispContrast.setValue(50)
        mask.color = np.array([1.0, 0.0, 0.0])
        qapp.processEvents()
        assert session.openSession(w, path)
        qapp.processEvents()
        assert (w.Fig.Real.brightness, w.Fig.Real.contrast) == (70, 35)
        sw.DispImage.setCurrentIndex(sw.DispImage.findData("Real"))
        qapp.processEvents()
        assert (sw.DispBrightness.value(), sw.DispContrast.value()) == (70, 35)
        assert np.allclose(list(w.A.Custom.values())[-1].color, [0.2, 0.6, 0.9])
    finally:
        sw.DispBrightness.setValue(50)
        sw.DispContrast.setValue(50)
        while w.A.Custom:
            w.CDT.selectRow(0)
            w.CDDelMask.click()
            qapp.processEvents()
        set_mode(w, qapp, "AnnMod")


@pytest.mark.parametrize("button, id", [("ShowRealMaskWdw", "RealMask"), ("ShowDiffractionMaskWdw", "DiffractionMask")])
def test_mask_buttons_are_show_hide_state_buttons(loaded_app, qapp, button, id):
    b = getattr(loaded_app, button)
    fig = loaded_app.Fig[id]
    assert b.isCheckable()
    was = fig.isVisible()
    try:
        if was:
            b.click()
            qapp.processEvents()
        assert not fig.isVisible() and not b.isChecked()
        b.click()
        qapp.processEvents()
        assert fig.isVisible() and b.isChecked()
        fig._closeByUser()                              # closed another way: the button follows
        qapp.processEvents()
        assert not b.isChecked()
    finally:
        if was != fig.isVisible():
            b.click()
            qapp.processEvents()


def test_annular_step_divides_the_transmitted_beam(loaded_app, qapp):
    from conftest import set_mode
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    r = float(w.TBR.value())
    n = r / float(w.D.annWidth)
    assert n == pytest.approx(round(n)), "the default step fits the beam"
    before = float(w.AnnStep.value())
    try:
        w.AnnStep.setValue(before * 1.37)               # any step: made to fit
        qapp.processEvents()
        n = r / float(w.D.annWidth)
        assert n == pytest.approx(round(n)) and round(n) >= 1
        assert float(w.AnnStep.value()) == pytest.approx(w.D.annWidth * float(w.mradPx.value()),
                                                         abs=10 ** -w.AnnStep.decimals())
    finally:
        w.AnnStep.setValue(before)
        qapp.processEvents()


def test_wheel_steps_a_custom_mask_coordinate(loaded_app, qapp):
    from PyQt5 import QtCore as qtc, QtGui as qtg, QtWidgets as qtw
    from conftest import set_mode
    w = loaded_app
    set_mode(w, qapp, "CustMod")
    try:
        w.CDNewCircle.click()
        qapp.processEvents()
        mask = list(w.A.Custom.values())[-1]
        d = w.CDDTable
        x0 = float(mask.p1[0])
        rect = d.visualItemRect(d.item(0, 0))

        def wheel(notches, mods=qtc.Qt.KeyboardModifier.NoModifier):
            pos = qtc.QPointF(rect.center())
            ev = qtg.QWheelEvent(pos, qtc.QPointF(d.viewport().mapToGlobal(rect.center())), qtc.QPoint(),
                                 qtc.QPoint(0, 120 * notches), qtc.Qt.MouseButton.NoButton, mods,
                                 qtc.Qt.ScrollPhase.NoScrollPhase, False)
            qtw.QApplication.sendEvent(d.viewport(), ev)
            qapp.processEvents()
        wheel(1)
        assert float(mask.p1[0]) == pytest.approx(x0 + 1.0)                 # one pixel (units: px)
        wheel(-1, qtc.Qt.KeyboardModifier.ShiftModifier)
        assert float(mask.p1[0]) == pytest.approx(x0 - 9.0)
    finally:
        while w.A.Custom:
            w.CDT.selectRow(0)
            w.CDDelMask.click()
            qapp.processEvents()
        set_mode(w, qapp, "AnnMod")


def test_default_layout_puts_main_top_left_and_settings_beside_it(loaded_app, qapp):
    from quant4d.callbacks.layouts import DEFAULT, applyLayout
    w = loaded_app
    sw = w.SettingsWindow
    pos0, spos0 = w.pos(), sw.pos()
    try:
        w.move(w.pos() + qtc.QPoint(120, 80))
        assert applyLayout(w, DEFAULT)
        qapp.processEvents()
        avail = w.screen().availableGeometry()
        assert (w.frameGeometry().left(), w.frameGeometry().top()) == (avail.left(), avail.top())
        assert sw.frameGeometry().top() == w.frameGeometry().top()
        if w.frameGeometry().right() + sw.frameGeometry().width() < avail.right():     # room beside it
            assert sw.frameGeometry().left() > w.frameGeometry().right()
    finally:
        w.move(pos0)
        sw.move(spos0)


def test_plot_zoom_wheel_pan_and_double_click(qapp):
    from matplotlib.backend_bases import MouseEvent
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from quant4d.callbacks.plot_zoom import PlotZoom
    f = Figure()
    FigureCanvasAgg(f)
    ax = f.add_subplot()
    z = PlotZoom(ax, f.canvas)
    z.setFull((0.0, 100.0), (10.0, -10.0))             # an inverted y, as on the FFT
    f.canvas.draw()

    def ev(name, xy, **kw):
        x, y = ax.transData.transform(xy)
        e = MouseEvent(name, f.canvas, x, y, **kw)
        f.canvas.callbacks.process(name, e)
    ev("scroll_event", (50.0, 0.0), step=1)
    assert ax.get_xlim() == pytest.approx((10.0, 90.0))
    assert ax.get_ylim()[0] > ax.get_ylim()[1], "direction kept"
    ev("button_press_event", (50.0, 0.0), button=1)
    ev("motion_notify_event", (40.0, 0.0), button=1)
    ev("button_release_event", (40.0, 0.0), button=1)
    assert ax.get_xlim() == pytest.approx((20.0, 100.0))       # dragged left: clamped at the end
    z.setFull((0.0, 200.0), (10.0, -10.0))                     # redrawn: the zoom kept in proportion
    assert ax.get_xlim() == pytest.approx((40.0, 200.0))
    ev("button_press_event", (100.0, 0.0), button=1, dblclick=True)
    assert ax.get_xlim() == pytest.approx((0.0, 200.0))
    for _ in range(30):
        ev("scroll_event", (100.0, 0.0), step=-1)              # never past the whole plot
    assert ax.get_xlim() == pytest.approx((0.0, 200.0))


# ---------------------------------------------------------------------------
# feedback 2026-12-23
# ---------------------------------------------------------------------------
def _profile(loaded_app, qapp):
    import quant4d.callbacks.profile_tools as pt
    fig = loaded_app.Fig.Diffraction
    assert pt.armLineProfile(loaded_app, "Diffraction")
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "motion_notify_event", (13.0, 4.0))
    _mouse(fig, "button_release_event", (13.0, 4.0))
    qapp.processEvents()
    return fig.lineTool


def test_profile_opens_with_the_plot_focused_and_the_box_steps_on_plus(loaded_app, qapp):
    tool = _profile(loaded_app, qapp)
    try:
        w = tool.window
        assert w.focusProxy() is w.canvas
        assert w.widthBox.focusPolicy() != 0
        before = w.widthBox.value()
        w.widthBox.setFocus()
        qtest.QTest.keyClick(w.widthBox, qtc.Qt.Key.Key_Plus)
        assert w.widthBox.value() == before + 1
        assert "+" not in w.widthBox.lineEdit().text()
        qtest.QTest.keyClick(w.widthBox, qtc.Qt.Key.Key_Minus)
        assert w.widthBox.value() == before
    finally:
        tool.close()


def test_profile_zoom_keeps_the_y_limits(qapp):
    from matplotlib.backend_bases import MouseEvent
    from quant4d.callbacks.profile_tools import ProfileWindow
    w = ProfileWindow("t")
    w.show()
    w.setProfile(np.arange(100.0), np.sin(np.arange(100.0) / 10), "px", "")
    w.canvas.draw()
    ylim = w.ax.get_ylim()
    xlim = w.ax.get_xlim()
    w.zoom.zoom(2.0, (50.0, 0.0))
    assert w.ax.get_ylim() == ylim
    assert w.ax.get_xlim()[1] - w.ax.get_xlim()[0] == pytest.approx((xlim[1] - xlim[0]) / 2)
    # Ctrl+drag up scales y in
    x, y = w.ax.transData.transform((50.0, 0.0))
    press = MouseEvent("button_press_event", w.canvas, x, y, button=1, key="control")
    w.canvas.callbacks.process("button_press_event", press)
    w.canvas.callbacks.process("motion_notify_event", MouseEvent("motion_notify_event", w.canvas, x, y + 60, key="control"))
    w.canvas.callbacks.process("button_release_event", MouseEvent("button_release_event", w.canvas, x, y + 60, button=1))
    assert w.ax.get_ylim()[1] - w.ax.get_ylim()[0] < ylim[1] - ylim[0]
    w.close()


def test_histogram_does_not_show_a_hidden_image(loaded_app, qapp):
    """Dragging the histogram box (or its Log box, a double-click reset) refreshed the controls
    through the branch that shows the selected image."""
    from quant4d.callbacks.plotting import resetDisplay
    sw = loaded_app.SettingsWindow
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Real"))
    qapp.processEvents()
    fig = loaded_app.Fig.Real
    fig.hide()
    hb = loaded_app.A.histBox
    hb._on_change(hb._lo, hb._hi)
    sw.HistLog.click()
    sw.HistLog.click()
    resetDisplay(loaded_app)
    qapp.processEvents()
    assert not fig.isVisible()
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Diffraction"))
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Real"))       # choosing it still shows it
    qapp.processEvents()
    assert fig.isVisible()


def test_ctrl_l_arms_the_line_profile(loaded_app, qapp):
    fig = loaded_app.Fig.Diffraction
    assert fig.profileShortcut.key().toString() == "Ctrl+L"
    fig.profileShortcut.activated.emit()
    qapp.processEvents()
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "motion_notify_event", (13.0, 4.0))
    _mouse(fig, "button_release_event", (13.0, 4.0))
    qapp.processEvents()
    assert fig.lineTool is not None
    fig.lineTool.close()


def test_metadata_notes_are_read_only(app):
    assert app.ImportWindow.ImpFileMetaNotes.isReadOnly()


@pytest.mark.parametrize("shape", ["rectangle", "point"])
def test_choosing_an_roi_selects_it_for_the_arrow_keys(loaded_app, qapp, shape):
    from quant4d.annotationsClasses._keys import key_target
    app = loaded_app
    app.Fig.Real.show()
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData(shape))
    qapp.processEvents()
    roi = app.A.RealROI["Real"]
    assert key_target(app.Fig.Real.canvas) is roi
    assert app.Fig.Real.selectedRealROI is None          # Delete waits for a press on it
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData("full"))
    qapp.processEvents()


def test_point_roi_stays_on_the_scan(loaded_app, qapp):
    app = loaded_app
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData("point"))
    qapp.processEvents()
    roi = app.A.RealROI["Real"]
    for _ in range(3):
        roi.nudge(-10.0, -10.0)
    qapp.processEvents()
    assert tuple(roi.position) == (0.0, 0.0)
    assert (app.FrameX.value(), app.FrameY.value()) == (0, 0)
    for _ in range(5):
        roi.nudge(100.0, 100.0)
    qapp.processEvents()
    assert tuple(roi.position) == (app.D.NFrX - 1, app.D.NFrY - 1)
    # feedback 2026-12-23: Edit > X, Y took numbers off the scan too
    app.RoiEdit.setChecked(True)
    qapp.processEvents()
    assert app.RoiCx.minimum() == 0 and app.RoiCy.minimum() == 0
    assert app.RoiCx.value() <= app.RoiCx.maximum() == pytest.approx((app.D.NFrX - 1) * app.RoiCx.singleStep())
    app.RoiCx.setValue(-5.0)
    app.RoiCy.setValue(1e6)
    qapp.processEvents()
    assert tuple(roi.position) == (0.0, app.D.NFrY - 1)
    app.RoiEdit.setChecked(False)
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData("full"))
    qapp.processEvents()


def test_panel_takes_the_images_in_click_order(loaded_app, qapp):
    from quant4d.callbacks.figure_export import panelIds, panelLetter
    sw = loaded_app.SaveWindow
    lst = sw.SaveImgList
    lst.clearSelection()
    rows = [lst.item(r) for r in range(lst.count())]
    assert len(rows) >= 3
    ids = [(it.data(qtc.Qt.ItemDataRole.UserRole) or it.text()) for it in rows]
    for r in (2, 0, 1):                          # clicked in this order
        rows[r].setSelected(True)
    qapp.processEvents()
    assert panelIds(loaded_app) == [ids[2], ids[0], ids[1]]
    assert sw.PanelOrderLabel.text().startswith(f"Panel: (a) {rows[2].text()}")
    rows[2].setSelected(False)
    rows[2].setSelected(True)                    # off and on: to the end
    assert panelIds(loaded_app) == [ids[0], ids[1], ids[2]]
    assert [panelLetter(k) for k in (0, 25, 26)] == ["a", "z", "aa"]
    lst.clearSelection()


@pytest.mark.parametrize("radius_px, mpp, asked_mrad, expected_mrad", [
    (12.5, 0.8, 0.3, 0.25),        # α = 10 mrad: a round step that divides it
    (12.5, 0.8, 0.5, 0.5),         # asked for one that fits: kept
    (12.5, 0.8, 0.1, 0.1),
    (25.0, 1.0, 0.9, 1.0),         # α = 25 mrad
    (10.0, 0.2, 0.25, 0.25),       # α = 2 mrad
    (7.37, 1.6282, 1.6282, 2.0),   # feedback 2026-12-23: α = 12 mrad from a rounded scale (not 12/7)
    (27.59, 0.4349, 0.4349, 0.5),  # α = 12 mrad (not 0.429)
    (64.0, 0.0156, 0.0156, 0.02),  # α = 1 mrad
])
def test_ring_step_prefers_a_round_step_dividing_alpha(radius_px, mpp, asked_mrad, expected_mrad):
    from quant4d.callbacks.annularDetectorCallbacks import fitRingStep
    width = fitRingStep(asked_mrad / mpp, radius_px, mpp)
    assert width * mpp == pytest.approx(expected_mrad, rel=5e-3)   # the scale is rounded
    n = radius_px / width
    assert n == pytest.approx(round(n))          # divides the beam's radius


def test_ring_step_without_a_round_alpha_divides_the_radius():
    from quant4d.callbacks.annularDetectorCallbacks import fitRingStep
    width = fitRingStep(0.3 / 0.7371, 13.37, 0.7371)          # α = 9.855... mrad: no round step fits
    n = 13.37 / width
    assert n == pytest.approx(round(n))
    assert fitRingStep(1.7, 10.0) == pytest.approx(10.0 / 6)  # uncalibrated: radius / n
    width = fitRingStep(1.0, 40.0, 0.3093)                    # α = 12.37: only 0.01 divides it, too fine
    assert width == pytest.approx(1.0)


def test_import_window_hides_the_mask_windows(loaded_app, qapp):
    """Feedback 2026-12-23: the diffraction and real-space masks stayed up for a new import."""
    w = loaded_app
    for id in ("DiffractionMask", "RealMask"):
        w.Fig[id].show()
    qapp.processEvents()
    w.ShowImportWdw.trigger()
    qapp.processEvents()
    try:
        assert not any(w.Fig[id].isVisible() for id in ("Diffraction", "Real", "DiffractionMask", "RealMask"))
    finally:
        from quant4d.callbacks.importCallbacks import cancelImport
        cancelImport(w)
        qapp.processEvents()


def test_ctrl_m_measures_and_ctrl_home_is_the_default_layout(loaded_app, qapp):
    """Feedback 2026-12-23: Ctrl+M is the right-click Measure (Custom Aperture Maths has no key),
    and Ctrl+Home is Window > Layouts > Default."""
    w = loaded_app
    assert w.actionCustom_Aperture_Maths.shortcut().isEmpty()
    assert w.Fig.Real.measureShortcut.key().toString() == "Ctrl+M"
    default = [a for a in w.menuLayouts.actions() if a.text() == "Default"][0]
    assert default.shortcut().toString() == "Ctrl+Home"
    from quant4d.callbacks.shortcuts import OTHER_KEYS
    assert any(k == "Ctrl+M" for k, *_ in OTHER_KEYS)


def test_file_roi_from_a_session_can_be_inverted(loaded_app, qapp):
    """Feedback 2026-12-23: Invert stayed greyed after opening a session with an ROI from a file."""
    import numpy as np
    from quant4d.callbacks import state as st
    w = loaded_app
    mask = np.zeros((w.D.NFrY, w.D.NFrX))
    mask[1:3, 1:4] = 1
    s = st.capture(w, ["roi"])
    s["roi"] = dict(shape="file", invert=False, geometry=None, pattern=s["roi"].get("pattern"), file_mask=mask)
    st.apply(w, s, ["roi"])
    qapp.processEvents()
    try:
        assert w.RealROIShape.currentData() == "file"
        assert w.RealROIInvert.isEnabled()
    finally:
        w.RealROIShape.setCurrentIndex(w.RealROIShape.findData("full"))
        qapp.processEvents()


@pytest.mark.parametrize("tool", ["profile", "fft", "measure", "stats"])
def test_tool_window_home_and_delete(loaded_app, qapp, tool):
    """Feedback 2026-12-23: Home shows the whole plot; Delete closes the window with its annotation."""
    import quant4d.callbacks.fft_tools as ft
    import quant4d.callbacks.measure_tools as mt
    import quant4d.callbacks.profile_tools as pt
    from PyQt5 import QtCore, QtTest
    arm, attr = {"profile": (pt.armLineProfile, "lineTool"), "fft": (ft.armFFT, "fftTool"),
                 "measure": (mt.armMeasure, mt.MeasureTool.attr),
                 "stats": (mt.armRegionStats, mt.RegionStatsTool.attr)}[tool]
    fig = loaded_app.Fig.Diffraction
    before = len(fig.ax.lines) + len(fig.ax.patches)
    assert arm(loaded_app, "Diffraction")
    _mouse(fig, "button_press_event", (3.0, 4.0))
    _mouse(fig, "motion_notify_event", (13.0, 12.0))
    _mouse(fig, "button_release_event", (13.0, 12.0))
    qapp.processEvents()
    try:
        win = getattr(fig, attr).window
        win.activateWindow()
        qapp.processEvents()
        if tool in ("profile", "fft"):
            whole = win.ax.get_xlim()
            win.zoom.zoom(2.0)
            assert win.ax.get_xlim() != whole
            QtTest.QTest.keyClick(win.canvas, QtCore.Qt.Key.Key_Home)
            assert win.ax.get_xlim() == pytest.approx(whole)
            box = win.widthBox if tool == "profile" else win.binBox
            box.setFocus()
            QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Delete)       # edits the number
            assert getattr(fig, attr) is not None
            win.canvas.setFocus()
        QtTest.QTest.keyClick(win.canvas if hasattr(win, "canvas") else win.table, QtCore.Qt.Key.Key_Delete)
        qapp.processEvents()
        assert getattr(fig, attr) is None and not win.isVisible()
        assert len(fig.ax.lines) + len(fig.ax.patches) == before
    finally:
        pt.closeTools(loaded_app)


def test_polygon_nudge(qapp):
    """The arrow keys raised AttributeError on a polygon ROI."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from quant4d.annotationsClasses.interactivePolygon import InteractivePolygon
    f = Figure()
    FigureCanvasAgg(f)
    ax = f.add_subplot()
    ax.set(xlim=(0, 10), ylim=(0, 10))
    roi = InteractivePolygon(ax, [(1, 1), (4, 1), (4, 4)])
    moved = []
    roi.updatePoly.connect(lambda: moved.append(1))
    assert roi.nudge(1.0, -0.5)
    assert np.allclose(roi.vertices, [(2, 0.5), (5, 0.5), (5, 3.5)])
    assert moved
