"""Bryan's interactive-testing round of 2026-12-09: deleting real-space ROIs from their right-click menu,
distinct custom-detector colours, and no selection colour over the mask colours or the details table."""
import colorsys

import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PyQt5 import QtWidgets as qtw

from conftest import set_mode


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
    assert texts == ["Fix aspect ratio", "Fix circle", "Delete ROI"]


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
    sw.DispImage.setCurrentIndex(sw.DispImage.findData("Dfrn"))
    saved = w.Fig.Dfrn.Image
    try:
        w.Fig.Dfrn.Image = np.full_like(np.asarray(saved, float), np.nan)
        plotImage(w, "Dfrn")
        assert "All NaN/Inf" in sw.ImStatsNotes.toPlainText()
    finally:
        w.Fig.Dfrn.Image = saved
        plotImage(w, "Dfrn")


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
    assert app.menuDataset.title() == "Dataset Operations..."


# ---------------------------------------------------------------------- Import: Settings and Preview
def test_settings_wait_for_a_valid_file(app, qapp, sample_raw_file):
    app.ImportWindow.ImpFilePath.setText("")
    app.ShowImportWdw.trigger()
    qapp.processEvents()
    assert app.ImportWindow.isVisible() and not app.SettingsWindow.isVisible()
    app.ImportWindow.ImpFilePath.setText(str(sample_raw_file) + ".missing")
    app.ImportWindow.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    assert not app.SettingsWindow.isVisible(), "an invalid path shows nothing yet"
    app.ImportWindow.ImpFilePath.setText(str(sample_raw_file))
    app.ImportWindow.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    assert app.SettingsWindow.isVisible() and app.DfrnDetrTabGroup.isVisible()
    assert app.SettingsWindow.SettingsTabGroup.currentWidget() is app.SettingsWindow.DisplayTab


def test_no_preview_button(app):
    assert not hasattr(app, "PreviewButton")
    from quant4d.callbacks import previewCallbacks
    assert hasattr(previewCallbacks, "showPreviewFrame")


# ---------------------------------------------------------------------- windows
def test_mask_window_opens_below_its_image(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "AnnMod")
    for space in ("Dfrn", "Real"):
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
    for name in ("CDNewCircle", "CDDelMask", "CDRotCW", "RealROIInvert"):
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
    for box in (loaded_app.SettingsWindow.GroupDfrn, loaded_app.SettingsWindow.GroupReal):
        box.setChecked(False)
    qapp.processEvents()


def test_grouping_keeps_order_size_and_screen(grouped, qapp):
    w = grouped
    set_mode(w, qapp, "CustMod")
    w.Fig.DfrnMask.show()
    dfrn = w.Fig.Dfrn
    dfrn.show()
    dfrn.setImageSize(200, 200)
    top = dfrn.screen().availableGeometry().top()
    dfrn.setGeometry(dfrn.geometry().translated(0, top - dfrn.frameGeometry().top()))   # title bar at the top
    qapp.processEvents()
    image = dfrn.imageSize()
    w.SettingsWindow.GroupDfrn.setChecked(True)
    qapp.processEvents()
    g = w.windowGroups["Dfrn"]
    assert [g.tabs.tabText(i) for i in range(g.tabs.count())][:2] == ["Diffraction", "Diffraction Mask"]
    assert dfrn.canvas.size() == image, "the image area keeps its size (no black bars)"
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
