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
