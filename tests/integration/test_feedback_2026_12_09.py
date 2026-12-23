"""Bryan's interactive-testing round of 2026-12-09: deleting real-space ROIs from their right-click menu,
distinct custom-detector colours, and no selection colour over the mask colours or the details table."""
import colorsys

import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PyQt5 import QtWidgets as qtw

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, set_mode


# ---------------------------------------------------------------------- real-space ROI: Delete ROI
def _shape(win, qapp, data):
    win.RealROIShape.setCurrentIndex(win.RealROIShape.findData(data))
    qapp.processEvents()


def _press(roi, xy, button=3):
    ax = roi.axis if hasattr(roi, "axis") else roi.point.axes
    px, py = ax.transData.transform(xy)
    event = MouseEvent("button_press_event", ax.figure.canvas, px, py, button=button)
    return event


@pytest.fixture()
def annular(loaded_app, qapp):
    set_mode(loaded_app, qapp, "AnnMod")
    yield loaded_app
    _shape(loaded_app, qapp, "full")


@pytest.mark.parametrize("shape", ["point", "ellipse", "rectangle"])
def test_delete_roi_from_its_menu(annular, qapp, shape):
    from quant4d.callbacks.realSpaceROICallbacks import roiMenu
    w = annular
    _shape(w, qapp, shape)
    menu = roiMenu(w, w.A.RealROI["Real"])
    delete = menu.actions()[-1]
    assert delete.text() == "Delete ROI"
    delete.trigger()
    qapp.processEvents()
    assert w.RealROIShape.currentData() == "full"


def test_delete_polygon_roi(annular, qapp):
    from quant4d.annotationsClasses.interactivePolygon import InteractivePolygon
    from quant4d.callbacks.realSpaceROICallbacks import roiMenu
    w = annular
    roi = InteractivePolygon(w.Fig.Real.ax, vertices=np.array([[0.5, 0.5], [3.0, 0.5], [2.0, 2.5]]), color="r")
    menu = roiMenu(w, roi)
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == ["Delete ROI"], "a polygon has no aspect-ratio options"
    roi.patch.remove()
    roi.handles.remove()


def test_ellipse_menu_keeps_aspect_options_then_delete(annular, qapp):
    from quant4d.callbacks.realSpaceROICallbacks import roiMenu
    _shape(annular, qapp, "ellipse")
    menu = roiMenu(annular, annular.A.RealROI["Real"])
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == ["Fix Aspect Ratio", "Fix Circle", "Delete ROI"]


def test_menu_only_on_the_roi(annular, qapp, monkeypatch):
    from quant4d.callbacks import realSpaceROICallbacks as rs
    w = annular
    _shape(w, qapp, "rectangle")
    roi = w.A.RealROI["Real"]
    shown = []
    monkeypatch.setattr(qtw.QMenu, "popup", lambda self, *a: shown.append(self))
    w.Fig.Real.canvas.draw()
    rs.showROIMenu(w, roi, _press(roi, roi.center))
    assert len(shown) == 1, "right-click inside the ROI opens its menu"
    xl, xr = sorted(roi.axis.get_xlim())
    yl, yr = sorted(roi.axis.get_ylim())
    far = np.array([xl + 0.02 * (xr - xl), yl + 0.02 * (yr - yl)])
    if roi.patch.contains(_press(roi, far))[0]:
        pytest.skip("the default rectangle covers the corner of this small scan")
    rs.showROIMenu(w, roi, _press(roi, far))
    assert len(shown) == 1, "right-click away from the ROI opens nothing"


# ---------------------------------------------------------------------- custom detector colours
def _hue_gaps(win):
    hues = sorted(colorsys.rgb_to_hsv(*m.color)[0] for m in win.A.Custom.values())
    return [((b - a) % 1.0) * 360 for a, b in zip(hues, hues[1:] + hues[:1])]


@pytest.fixture()
def custom(loaded_app, qapp):
    set_mode(loaded_app, qapp, "CustMod")
    for cmask in list(loaded_app.A.Custom.values()):
        loaded_app.CDT.selectRow(0)
        loaded_app.CDDelMask.click()
        qapp.processEvents()
    yield loaded_app
    while loaded_app.A.Custom:
        loaded_app.CDT.selectRow(0)
        loaded_app.CDDelMask.click()
        qapp.processEvents()


def test_new_masks_get_distinct_colours(custom, qapp):
    for button in (custom.CDNewCircle, custom.CDNewGrid, custom.CDNewWedge, custom.CDNewBandpass):
        button.click()
        qapp.processEvents()
    assert len(custom.A.Custom) == 4
    assert min(_hue_gaps(custom)) >= 80, f"hues too close: {_hue_gaps(custom)}"
    for cmask in custom.A.Custom.values():
        h, s, v = colorsys.rgb_to_hsv(*cmask.color)
        assert s >= 0.7 and v >= 0.9, "bright enough to see on a diffraction pattern"


def test_first_two_masks_differ(custom, qapp):
    custom.CDNewCircle.click()
    custom.CDNewCircle.click()
    qapp.processEvents()
    a, b = [colorsys.rgb_to_hsv(*m.color)[0] for m in custom.A.Custom.values()]
    assert abs(((a - b + 0.5) % 1.0) - 0.5) * 360 >= 170, "the second mask takes the opposite hue"


def test_selection_does_not_cover_the_mask_colour(custom, qapp):
    custom.CDNewCircle.click()
    custom.CDNewGrid.click()
    qapp.processEvents()
    t = custom.CDT
    t.selectRow(0)
    qapp.processEvents()
    t.show()
    rect = t.visualItemRect(t.item(0, 2))
    image = t.viewport().grab(rect).toImage()
    pixel = image.pixelColor(rect.width() // 2, rect.height() - 4)
    expected = np.array(list(custom.A.Custom.values())[0].color) * 255
    assert np.allclose([pixel.red(), pixel.green(), pixel.blue()], expected, atol=6), \
        "the selected row's Label cell still shows the mask colour"


def test_details_table_never_highlights(custom, qapp):
    custom.CDNewGrid.click()
    qapp.processEvents()
    d = custom.CDDTable
    assert d.selectionMode() == qtw.QAbstractItemView.NoSelection
    d.setCurrentCell(0, 1)
    assert not d.selectedItems()


# ====================================================================== second round, 2026-12-09
# ---------------------------------------------------------------------- Swap Byte Order
def test_statistics_of_an_all_nan_image(loaded_app, qapp):
    """Swapping to the wrong byte order can leave no finite value; the statistics used to crash."""
    from quant4d.callbacks.plotting import plotImage
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    sw = w.SettingsWindow
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Diffraction"))
    saved = w.Fig.Diffraction.Image
    try:
        w.Fig.Diffraction.Image = np.full_like(np.asarray(saved, float), np.nan)
        plotImage(w, "Diffraction")
        assert "All NaN/Inf" in sw.ImStatsNotes.toPlainText()
    finally:
        w.Fig.Diffraction.Image = saved
        plotImage(w, "Diffraction")


def test_swap_byte_order_and_back(loaded_app, qapp, monkeypatch):
    import quant4d.callbacks.datasetOptCallbacks as dso
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    before = np.array(w.Data[:2], copy=True)
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: "Yes")
    w.actionSwapByteOrder.trigger()                 # used to raise in the image statistics
    qapp.processEvents()
    w.actionSwapByteOrder.trigger()                 # and back
    qapp.processEvents()
    np.testing.assert_array_equal(np.asarray(w.Data[:2]), before)


def test_dataset_menu_name(app):
    assert app.menuDataset.title() == "Dataset Operations"


# ---------------------------------------------------------------------- Import: Settings and Preview
def test_settings_wait_for_a_previewed_frame(app, qapp, sample_raw_file):
    from conftest import open_for_preview
    app.ImportWindow.ImpFilePath.setText("")
    app.ShowImportWdw.trigger()
    qapp.processEvents()
    assert app.ImportWindow.isVisible() and not app.SettingsWindow.isVisible()
    app.ImportWindow.ImpFilePath.setText(str(sample_raw_file) + ".missing")
    app.ImportWindow.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    assert not app.SettingsWindow.isVisible(), "an invalid path shows nothing yet"
    open_for_preview(app, qapp, sample_raw_file)
    assert app.DiffractionDetrTabGroup.isVisible() and not app.SettingsWindow.isVisible(), \
        "a valid file shows the preview panel; the display settings wait for a frame"
    app.PvTL.click()
    qapp.processEvents()
    assert app.Fig.Preview.isVisible() and app.SettingsWindow.isVisible()
    assert app.SettingsWindow.SettingsTabGroup.currentWidget() is app.SettingsWindow.DisplayTab


def test_no_preview_button(app):
    assert not hasattr(app, "PreviewButton")
    from quant4d.callbacks import previewCallbacks
    assert hasattr(previewCallbacks, "showPreviewFrame")


# ---------------------------------------------------------------------- windows
def test_mask_window_opens_below_its_image(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    for space in ("Diffraction", "Real"):
        image, mask = w.Fig[space], w.Fig[space + "Mask"]
        mask.hide()
        image.show()
        image.setImageSize(120, 120)
        image.move(image.screen().availableGeometry().topLeft() + qtw.QWidget().pos())
        qapp.processEvents()
        mask.show()
        qapp.processEvents()
        assert mask.geometry().top() > image.frameGeometry().bottom(), f"{space} mask covers its image"
        assert mask.geometry().left() == image.geometry().left()
        mask.hide()


def test_window_buttons_close_on_second_click(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    button, fig = w.SettingsWindow.ShowRealMaskWdw_2, w.Fig.RealMask
    fig.hide()
    qapp.processEvents()
    button.click()
    qapp.processEvents()
    assert fig.isVisible() and button.isChecked()
    button.click()
    qapp.processEvents()
    assert not fig.isVisible() and not button.isChecked()


def test_square_buttons_are_30px(app):
    from quant4d.gui import icons
    for name in ("CDDuplicate", "CDDelMask", "CDRotCW", "RealROIInvert"):
        b = getattr(app, name)
        assert (b.width(), b.height()) == (icons.SQUARE_BUTTON, icons.SQUARE_BUTTON), name
        assert b.iconSize().width() == icons.FORM_ICON
    assert app.SettingsWindow.DispLock.width() == icons.SQUARE_BUTTON


def test_bandpass_only_in_com_and_dpc(loaded_app, qapp):
    box = loaded_app.SettingsWindow.BandpassFilterBox
    for mode, on in (("AnnMod", False), ("CoMMod", True), ("VrApMod", False), ("DPCMod", True), ("CustMod", False),
                     ("AnnMod", False)):
        set_mode(loaded_app, qapp, mode)
        assert box.isEnabled() == on, mode


@pytest.fixture()
def grouped(loaded_app, qapp):
    yield loaded_app
    for box in (loaded_app.SettingsWindow.GroupDiffraction, loaded_app.SettingsWindow.GroupReal):
        box.setChecked(False)
    qapp.processEvents()


def test_grouping_keeps_order_size_and_screen(grouped, qapp):
    w = grouped
    set_mode(w, qapp, "CustMod")
    w.Fig.DiffractionMask.show()
    diffraction = w.Fig.Diffraction
    diffraction.show()
    diffraction.setImageSize(200, 200)
    top = diffraction.screen().availableGeometry().top()
    diffraction.setGeometry(diffraction.geometry().translated(0, top - diffraction.frameGeometry().top()))   # title bar at the top
    qapp.processEvents()
    image = diffraction.imageSize()
    w.SettingsWindow.GroupDiffraction.setChecked(True)
    qapp.processEvents()
    g = w.windowGroups["Diffraction"]
    assert [g.tabs.tabText(i) for i in range(g.tabs.count())][:2] == ["Diffraction", "Diffraction Mask"]
    assert diffraction.canvas.size() == image, "the image area keeps its size (no black bars)"
    assert g.frameGeometry().top() >= g.screen().availableGeometry().top(), "the title bar stays on screen"
    set_mode(w, qapp, "CoMMod")
    w.SettingsWindow.GroupReal.setChecked(True)
    qapp.processEvents()
    r = w.windowGroups["Real"]
    assert r.tabs.tabText(0) == "Real-space"


def test_keep_on_screen_moves_a_window_down(qapp):
    from quant4d.callbacks.window_groups import keepOnScreen
    win = qtw.QMainWindow()
    win.resize(200, 150)
    win.show()
    avail = win.screen().availableGeometry()
    win.move(avail.left() + 10, avail.top() - 80)
    keepOnScreen(win)
    assert win.frameGeometry().top() >= avail.top()
    win.close()


# ====================================================================== third round, 2026-12-09
def test_frame_fields_inline_with_roi_shape(app):
    assert app.FrameX.parent() is app.RealROIShape.parent()
    row = app.RealSpaceRow if hasattr(app, "RealSpaceRow") else None
    lay = app.RealSpacePanelGrid
    found = [lay.itemAt(i).layout() for i in range(lay.count()) if lay.itemAt(i).layout() is not None]
    assert any(l.indexOf(app.FrameX) >= 0 and l.indexOf(app.RealROIShape) >= 0 for l in found), row
    assert app.FrameXLabel.text() == "Frame X" and not app.FrameLabel.isVisibleTo(app)


def test_right_click_resets_the_view(loaded_app, qapp, monkeypatch):
    from quant4d.callbacks import view_zoom
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    fig = w.Fig.Diffraction
    full = (fig.ax.get_xlim(), fig.ax.get_ylim())
    view_zoom.zoomView(w, "Diffraction", 0.5)
    assert fig.ax.get_xlim() != full[0]
    shown = []
    monkeypatch.setattr(qtw.QMenu, "popup", lambda self, *a: shown.append(self))
    view_zoom.imageMenu(w, "Diffraction", fig.canvas.rect().center())
    assert shown
    texts = [a.text() for a in shown[0].actions() if a.text()]
    assert texts[0] == "Reset View" and texts[1:] == ["Line Profile", "FFT of Region", "Measure", "Region Statistics"]
    shown[0].actions()[0].trigger()
    assert fig.ax.get_xlim() == pytest.approx(full[0]) and fig.ax.get_ylim() == pytest.approx(full[1])


@pytest.mark.parametrize("mode", ["CoMMod", "CustMod", "VrApMod"])
@pytest.mark.parametrize("action", ["actionSwapRealXY", "actionSwapDiffractionXY"])
def test_swap_xy_keeps_the_mode(loaded_app, qapp, mode, action):
    w = loaded_app
    set_mode(w, qapp, mode)
    try:
        getattr(w, action).trigger()
        qapp.processEvents()
        # a non-square detector swapped: Alignment, as after a fresh import (feedback 2026-12-22)
        assert w.DetrMode.currentData() == ("AlignMod" if action == "actionSwapDiffractionXY" else mode)
        real, diffraction = (w.D.NFrY, w.D.NFrX), (w.D.NPxY, w.D.NPxX)
        for id, shape in (("Real", real), ("RealMask", real), ("Diffraction", diffraction), ("DiffractionMask", diffraction)):
            assert w.Fig[id].Image.shape[:2] == shape, f"{id} not recomputed"
    finally:
        getattr(w, action).trigger()                # back to the shared dataset's orientation
        qapp.processEvents()
        set_mode(w, qapp, "AnnMod")


def test_math_tab_only_with_a_math_mask(custom, qapp):
    sw = custom.SettingsWindow
    tabs = sw.SettingsTabGroup
    shown = lambda: tabs.isTabVisible(tabs.indexOf(sw.MathTab))      # noqa: E731
    assert not shown()
    custom.CDNewCircle.click()
    assert not shown()
    custom.CDNewMath.click()
    qapp.processEvents()
    assert shown() and tabs.currentWidget() is sw.MathTab
    custom.CDT.selectRow(1)
    custom.CDDelMask.click()
    qapp.processEvents()
    assert not shown()


def test_splitter_between_list_and_details(custom, qapp):
    split = custom.CDSplitter
    assert split.widget(0) is custom.CDT and split.widget(1).isAncestorOf(custom.CDDTable)
    for button in (custom.CDNewCircle, custom.CDNewGrid, custom.CDNewWedge):
        button.click()
    qapp.processEvents()
    top, bottom = split.sizes()
    split.setSizes([top - 30, bottom + 30])
    qapp.processEvents()
    assert split.sizes()[0] < top, "the details take height from the list"
    split.setSizes([top, bottom])
    qapp.processEvents()
    assert split.sizes()[0] == top, "and give it back"


def test_axis_drag_leaves_no_phantom(custom, qapp):
    """While the centre axis is dragged the rebuilt outline is animated (not baked into the blit background)."""
    custom.CDNewGrid.click()
    qapp.processEvents()
    cmask = list(custom.A.Custom.values())[-1]
    custom.CDAxis.setChecked(True)
    custom.CDAxis.clicked.emit(True)
    qapp.processEvents()
    axis = next(h for h in cmask.handles if getattr(h, "isAxis", False))
    canvas, ax = custom.Fig.Diffraction.canvas, custom.Fig.Diffraction.ax
    canvas.draw()
    x, y = ax.transData.transform(axis.point.get_offsets()[0])
    canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", canvas, x, y, button=1))
    try:
        for step in (3, 6):
            canvas.callbacks.process("motion_notify_event", MouseEvent("motion_notify_event", canvas, x + step, y + step))
            canvas.draw()                                   # a full redraw mid-drag
            assert cmask.artists and all(a.get_animated() for a in cmask.artists), "outline baked into the background"
    finally:
        canvas.callbacks.process("button_release_event",
                                 MouseEvent("button_release_event", canvas, x + 6, y + 6, button=1))
    qapp.processEvents()
    assert not any(a.get_animated() for a in cmask.artists)


def test_export_region_boxes(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    sv = w.SaveWindow
    w.ShowSaveWdw.trigger()
    sv.SaveTabGroup.setCurrentWidget(sv.ExportTab)
    qapp.processEvents()
    try:
        assert not getattr(w, "exportROIs", {})
        sv.ExpPxPart.setChecked(True)
        qapp.processEvents()
        assert "Diffraction" in w.exportROIs and "Real" not in w.exportROIs
        sv.ExpFrPart.setChecked(True)
        sv.EPxX1.setValue(2)
        sv.ENPxX.setValue(6)
        qapp.processEvents()
        box = w.exportROIs["Diffraction"]
        assert box.center[0] - box.size[0] / 2 == pytest.approx(1.5) and box.size[0] == pytest.approx(6)
        assert "Real" in w.exportROIs and not box.rotatable
        box.center = box.center + [3, 0]
        box._update_artists()
        box.updateRect.emit()                               # as a drag would
        qapp.processEvents()
        assert sv.EPxX1.value() == 5, "the fields follow the box"
        sv.hide()
        qapp.processEvents()
        assert not w.exportROIs, "the boxes go with the Save window"
    finally:
        for part in (sv.ExpPxPart, sv.ExpFrPart):
            part.setChecked(False)
        sv.hide()


def test_mask_type_buttons_are_larger(app):
    from quant4d.gui import icons
    for name in icons.LARGE:
        b = getattr(app, name)
        assert (b.width(), b.iconSize().width()) == (icons.LARGE_BUTTON, icons.LARGE_ICON), name


def test_drawn_mask_type_icons(app):
    """Grid, Grid (x) and Wedge are drawn in code (from the MATLAB icons), in the theme's ink."""
    from PyQt5 import QtGui as qtg
    from quant4d.gui import icons, theme
    ink = qtg.QColor(theme.tokens()["ink"])
    for name in ("CDNewGrid", "CDNewGridNoCenter", "CDNewWedge"):
        assert icons.ICONS[name].startswith("draw:")
        image = getattr(app, name).icon().pixmap(48, 48).toImage()
        inked = [image.pixelColor(x, y) for x in range(0, 48, 2) for y in range(0, 48, 2)
                 if image.pixelColor(x, y).alpha() > 200]
        assert len(inked) > 20, name
        assert all(abs(c.red() - ink.red()) < 40 for c in inked), name
    grid = app.CDNewGrid.icon().pixmap(48, 48).toImage()
    gx = app.CDNewGridNoCenter.icon().pixmap(48, 48).toImage()
    assert grid != gx


# ====================================================================== fourth round, 2026-12-10
def test_com_controls_off_at_startup(app):
    sw = app.SettingsWindow
    assert app.DetrMode.currentData() == "PrvwMod"
    assert not sw.BandpassFilterBox.isEnabled() and not sw.DispVecField.isEnabled()
    assert not any(b.isEnabled() for b in app.G.CoM_btns)


def test_point_roi_offers_sum_not_mean_or_max(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    combo = w.DiffractionCombine
    combo.setCurrentIndex(combo.findData("mean"))
    enabled = lambda mode: combo.model().item(combo.findData(mode)).isEnabled()     # noqa: E731
    try:
        w.RealROIShape.setCurrentIndex(w.RealROIShape.findData("point"))
        qapp.processEvents()
        assert not any(enabled(m) for m in ("mean", "max", "std"))
        assert all(enabled(m) for m in ("sum", "sqrt", "ln", "log10"))
        assert combo.currentData() == "sum"
        w.RealROIInvert.click()                          # every frame but one: all modes again
        qapp.processEvents()
        assert all(enabled(m) for m in ("mean", "max", "std"))
        w.RealROIInvert.click()
        qapp.processEvents()
    finally:
        w.RealROIShape.setCurrentIndex(w.RealROIShape.findData("full"))
        qapp.processEvents()
    assert combo.currentData() == "mean", "the choice made before the point ROI comes back"


def test_show_all_windows_only_shows_the_modes_windows(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    try:
        w.actionShow_All_Windows.trigger()
        qapp.processEvents()
        for id in ("Diffraction", "DiffractionMask", "Real", "RealMask"):
            assert w.Fig[id].isVisible(), id
        for id in ("iCoM", "CoMX", "ColorWheel", "Preview"):
            assert not w.Fig[id].isVisible(), id
    finally:
        for id in ("DiffractionMask", "RealMask"):
            w.Fig[id].hide()


def test_double_click_axis_recentres(custom, qapp):
    custom.CDNewGrid.click()
    qapp.processEvents()
    cmask = list(custom.A.Custom.values())[-1]
    custom.CDAxis.setChecked(True)
    custom.CDAxis.clicked.emit(True)
    qapp.processEvents()
    from quant4d.callbacks import customDetectorCallbacks as cdc
    axis = next(h for h in cmask.handles if getattr(h, "isAxis", False))
    cdc._onAxisMoved(custom, cmask, axis, new=np.asarray(custom.B0, float) + [2, 1])
    assert not np.allclose(cdc._axis(custom, cmask), custom.B0)
    canvas, ax = custom.Fig.Diffraction.canvas, custom.Fig.Diffraction.ax
    canvas.draw()
    x, y = ax.transData.transform(axis.point.get_offsets()[0])
    canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", canvas, x, y, button=1, dblclick=True))
    qapp.processEvents()
    assert np.allclose(cdc._axis(custom, cmask), custom.B0)


def test_no_polygon_instructions_popup(custom, qapp, monkeypatch):
    from quant4d.callbacks import customDetectorCallbacks as cdc
    told = []
    monkeypatch.setattr(cdc, "_tell", lambda *a, **k: told.append(a))
    custom.CDNewPolygon.click()
    qapp.processEvents()
    assert not told
    assert "Esc" in custom.CDNewPolygon.toolTip()
    sel = getattr(custom, "_cdSelector", None)
    if sel is not None:
        sel.disconnect_events()
        custom._cdSelector = None


@pytest.mark.parametrize("kind", ["CDNewGrid", "CDNewGridNoCenter"])
def test_grid_basis_apertures_share_the_radius(custom, qapp, kind):
    getattr(custom, kind).click()
    qapp.processEvents()
    cmask = list(custom.A.Custom.values())[-1]
    canvas, ax = custom.Fig.Diffraction.canvas, custom.Fig.Diffraction.ax
    (x0, x1), (y1, y0) = ax.get_xlim(), ax.get_ylim()

    def inside(h):
        px, py = h.point.get_offsets()[0]
        return x0 < px < x1 - 1 and y0 < py < y1
    first = next(h for h in cmask.handles[:2] if inside(h))        # its resize point on the image
    second = next(h for h in cmask.handles[:2] if h is not first)
    r0 = cmask.r1
    canvas.draw()
    handle = np.asarray(first.point.get_offsets()[0], float)       # the resize handle on the circle
    x, y = ax.transData.transform(handle)
    canvas.callbacks.process("button_press_event", MouseEvent("button_press_event", canvas, x, y, button=1))
    canvas.callbacks.process("motion_notify_event", MouseEvent("motion_notify_event", canvas, x + 6, y))
    canvas.callbacks.process("button_release_event", MouseEvent("button_release_event", canvas, x + 6, y, button=1))
    qapp.processEvents()
    r = cmask.r1
    assert r != pytest.approx(r0), "the drag resized the aperture"
    assert second.radius[-1] == pytest.approx(r) and first.radius[-1] == pytest.approx(r)
    xs = second.circ[0].get_xdata()
    assert (xs.max() - xs.min()) / 2 == pytest.approx(r, rel=1e-3), "the other basis circle is drawn at the new radius"


# ====================================================================== fifth round, 2026-12-10
def test_main_window_as_tall_as_settings(app, qapp, sample_raw_file):
    from conftest import import_raw
    import_raw(app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    qapp.processEvents()
    assert app.frameGeometry().height() == app.SettingsWindow.frameGeometry().height()


def test_details_table_starts_with_two_rows(app, qapp, sample_raw_file):
    from conftest import import_raw
    from quant4d.callbacks.main_layout import detailsHeight
    import_raw(app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    set_mode(app, qapp, "CustMod")
    app.CDNewGrid.click()
    qapp.processEvents()
    top, bottom = app.CDSplitter.sizes()
    assert bottom == detailsHeight(app), "the details just fit two table rows"
    d = app.CDDTable
    two_rows = d.horizontalHeader().height() + 2 * d.verticalHeader().defaultSectionSize()
    assert abs(d.viewport().height() + d.horizontalHeader().height() - two_rows) <= 2
    app.resize(app.width(), app.height() + 100)
    qapp.processEvents()
    assert app.CDSplitter.sizes()[1] == bottom and app.CDSplitter.sizes()[0] == top + 100, "the list takes extra height"


def test_main_window_as_tall_as_settings_from_the_start(app, qapp):
    """Before any import (Import Preview) too, not only after the first import."""
    assert app.DetrMode.currentData() == "PrvwMod"
    assert app.height() == app.SettingsWindow.height()


# ====================================================================== sixth round, 2026-12-10
@pytest.mark.parametrize("name", ["sample_rotated_14.7_24x16x6x4.raw", "sample_24x16x6x4.raw"])
def test_raw_name_dims_are_read_for_non_empad_files(app, qapp, tmp_path, synthetic_data, name):
    """A .raw file that cannot be EMPAD (size, or another detector size in its name) is a custom import
    with the name's dimensions; it used to be taken for EMPAD and left at 128 x 128 x 1 x 1."""
    path = tmp_path / name
    synthetic_data.astype("<f4").tofile(path)
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    assert app.T.fileKind == "custom"
    assert (iw.DNPxX.value(), iw.DNPxY.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (DET_X, DET_Y, SCAN_X, SCAN_Y)


def test_empad_raw_still_recognised(app, qapp, tmp_path):
    path = tmp_path / "scan_x4_y2.raw"
    np.zeros((8, 128 * 128), "<f4").tofile(path)                     # EMPAD v2: 128 x 128 float32 frames
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    assert app.T.fileKind == "empad"
    assert (iw.DNPxX.value(), iw.DNPxY.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (128, 128, 4, 2)


def test_settings_labels_follow_com_or_dpc(loaded_app, qapp):
    sw = loaded_app.SettingsWindow
    set_mode(loaded_app, qapp, "DPCMod")
    assert sw.ShowWdwCoMLabel.text() == "DPC" and sw.BandpassFilterBox.title().startswith("iDPC / dDPC")
    set_mode(loaded_app, qapp, "CoMMod")
    assert sw.ShowWdwCoMLabel.text() == "Center of Mass" and sw.BandpassFilterBox.title().startswith("iCoM / dCoM")
    set_mode(loaded_app, qapp, "AnnMod")
