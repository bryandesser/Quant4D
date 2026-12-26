"""Numbers for the real-space ROI (2026-12-17): an Edit button in the Real-space row flaps out the centre
(a point: its position), the size (rectangle: width, height; ellipse: axis 1, axis 2, full lengths), the
angle, polygon vertices and a Calibrated units tick box (off by default); with no scan step, a link opens the
scan step field. Sizes between frame edges; the angle from +x towards +y as the scan rotation."""
import numpy as np
import pytest

from quant4d.callbacks import realspace_roi_edit as rre
from quant4d.callbacks.realSpaceROICallbacks import _roi_to_mask


def _shape(w, qapp, typ):
    w.RealROIShape.setCurrentIndex(w.RealROIShape.findData(typ))
    qapp.processEvents()


@pytest.fixture()
def app_(loaded_app, qapp):
    w = loaded_app
    w.DetrMode.setCurrentIndex(w.DetrMode.findData("AnnMod"))
    qapp.processEvents()
    yield w
    w.RoiCalibrated.setChecked(False)
    w.RoiEdit.setChecked(False)
    _shape(w, qapp, "full")


def test_row_has_only_the_edit_button_and_the_flap_follows_the_shape(app_, qapp):
    w = app_
    _shape(w, qapp, "point")
    assert not w.FrameX.isVisibleTo(w) and w.RoiEdit.isEnabled()
    w.RoiEdit.setChecked(True)
    assert w.RoiCxLabel.text() == "X" and not w.RoiW.isVisibleTo(w)
    _shape(w, qapp, "rectangle")
    assert (w.RoiWLabel.text(), w.RoiHLabel.text()) == ("Width", "Height") and w.RoiW.isVisibleTo(w)
    _shape(w, qapp, "ellipse")
    assert (w.RoiWLabel.text(), w.RoiHLabel.text()) == ("Axis 1", "Axis 2")
    _shape(w, qapp, "full")
    assert not w.RoiEdit.isEnabled() and not w.RoiEditFlap.isVisibleTo(w)


def test_without_a_scan_step_a_link_opens_the_field(app_, qapp):
    w = app_
    _shape(w, qapp, "rectangle")
    w.RoiEdit.setChecked(True)
    assert w.D.ScanUnits == "pixels"
    assert not w.RoiCalibrated.isEnabled()
    assert "<a href" in w.RoiUnitsNote.text()
    sw = w.SettingsWindow
    sw.hide()
    w.RoiUnitsNote.linkActivated.emit("scanstep")
    qapp.processEvents()
    assert sw.isVisible()
    assert sw.SettingsTabGroup.currentWidget() is sw.WindowsTab
    assert sw.WindowResizeRealButton.isChecked()


def test_uncalibrated_by_default(app_):
    assert not app_.RoiCalibrated.isChecked()
    assert app_.RoiW.suffix() == " fr"


def test_rectangle_numbers_set_the_roi_and_the_mask(app_, qapp):
    w = app_
    _shape(w, qapp, "rectangle")
    w.RoiEdit.setChecked(True)
    w.RoiCx.setValue(2.5)
    w.RoiCy.setValue(1.5)
    w.RoiW.setValue(4.0)                    # frames 1..4: edges 0.5 .. 4.5
    w.RoiH.setValue(2.0)                    # frames 1..2
    w.RoiAngle.setValue(0.0)
    qapp.processEvents()
    roi = w.A.RealROI["Real"]
    np.testing.assert_allclose(roi.center, [2.5, 1.5])
    np.testing.assert_allclose(roi.size, [4.0, 2.0])
    mask = _roi_to_mask(roi, (w.D.NFrY, w.D.NFrX), "rectangle")
    assert mask.sum() == 8                  # edges: a 4 x 2 ROI covers 4 x 2 frames
    assert np.array_equal(np.asarray(w.Fig.RealMask.Image) > 0, mask)


def test_ellipse_axes_are_full_lengths_and_angle_as_the_scan_rotation(app_, qapp):
    w = app_
    _shape(w, qapp, "ellipse")
    w.RoiW.setValue(4.0)
    w.RoiH.setValue(2.0)
    w.RoiAngle.setValue(30.0)
    qapp.processEvents()
    roi = w.A.RealROI["Real"]
    np.testing.assert_allclose(roi.semiaxes, [2.0, 1.0])
    assert roi.rotation == pytest.approx(30.0)
    # +x towards +y: the first axis' end is below-right of the centre (y down on screen)
    end = roi.center + 2.0 * np.array([np.cos(np.radians(30)), np.sin(np.radians(30))])
    assert end[1] > roi.center[1]


def test_calibrated_units_scale_by_the_scan_step(app_, qapp):
    w = app_
    _shape(w, qapp, "rectangle")
    w.RoiW.setValue(4.0)
    qapp.processEvents()
    assert rre.units(w) == (1.0, "fr")
    old = (w.D.ScanStep, w.D.ScanUnits)
    w.D.ScanStep, w.D.ScanUnits = 0.5, "nm"
    try:
        w.RoiCalibrated.setChecked(True)
        qapp.processEvents()
        assert w.RoiW.suffix() == " nm"
        assert w.RoiW.value() == pytest.approx(2.0, rel=1e-3)
        w.RoiW.setValue(3.0)
        qapp.processEvents()
        assert w.A.RealROI["Real"].size[0] == pytest.approx(6.0, rel=1e-3)
    finally:
        w.RoiCalibrated.setChecked(False)
        w.D.ScanStep, w.D.ScanUnits = old


def test_point_position_from_the_flap(app_, qapp):
    w = app_
    _shape(w, qapp, "point")
    w.RoiEdit.setChecked(True)
    w.RoiCx.setValue(3.0)
    w.RoiCy.setValue(2.0)
    qapp.processEvents()
    assert (w.FrameX.value(), w.FrameY.value()) == (3, 2)
    assert np.asarray(w.Fig.RealMask.Image)[2, 3] == 1


def test_polygon_vertices_table_moves_a_vertex(app_, qapp):
    from quant4d.annotationsClasses.interactivePolygon import InteractivePolygon
    w = app_
    _shape(w, qapp, "rectangle")                # a polygon is drawn by mouse: put one in place directly
    with_signals = w.RealROIShape
    with_signals.blockSignals(True)
    with_signals.setCurrentIndex(with_signals.findData("poly"))
    with_signals.blockSignals(False)
    for roi in w.A.RealROI.values():
        roi.remove()
    poly = InteractivePolygon(w.Fig.Real.ax, vertices=[[0, 0], [4, 0], [4, 3]])
    poly.connect()
    w.A.RealROI = {"Real": poly}
    rre.refresh(w)
    w.RoiEdit.setChecked(True)
    assert w.RoiVertices.rowCount() == 3
    w.RoiVertices.item(1, 0).setText("5")
    qapp.processEvents()
    np.testing.assert_allclose(poly.vertices[1], [5, 0])
    for slip in (",7", "", "nan", "inf"):           # put back, and the status bar says so
        w.statusBar.clearMessage()
        w.RoiVertices.item(1, 0).setText(slip)
        np.testing.assert_allclose(poly.vertices[1], [5, 0])
        assert w.RoiVertices.item(1, 0).text() == "5.00"
        assert w.statusBar.currentMessage().startswith("Not changed: ")
    poly.vertices = np.array([[0.123456, 0], [5, 0], [4, 3]])       # the vertices not edited are not rounded
    rre.refresh(w)
    w.RoiVertices.item(1, 0).setText("4.5")
    np.testing.assert_allclose(poly.vertices, [[0.123456, 0], [4.5, 0], [4, 3]], atol=1e-12)
    assert not w.statusBar.currentMessage()


def test_status_summarises_the_roi(app_, qapp):
    w = app_
    _shape(w, qapp, "point")
    w.RoiEdit.setChecked(True)
    w.RoiCx.setValue(3.0)
    w.RoiCy.setValue(2.0)
    qapp.processEvents()
    assert w.RoiStatus.text() == "(3, 2)"
    _shape(w, qapp, "rectangle")
    w.RoiW.setValue(4.0)
    w.RoiH.setValue(2.0)
    w.RoiAngle.setValue(30.0)
    qapp.processEvents()
    assert w.RoiStatus.text() == "(2, 4, 30°)"           # height, width, angle
    _shape(w, qapp, "ellipse")
    w.RoiW.setValue(4.0)
    w.RoiH.setValue(2.0)
    w.RoiAngle.setValue(10.0)
    qapp.processEvents()
    assert w.RoiStatus.text() == "(4, 2, 10°)"           # axis 1, axis 2, angle
    _shape(w, qapp, "full")
    assert w.RoiStatus.text() == ""


def test_panel_gives_the_flap_height_back_when_edit_is_released(app_, qapp):
    w = app_
    _shape(w, qapp, "rectangle")
    closed = w.RealSpacePanel.sizeHint().height()
    w.RoiEdit.setChecked(True)
    qapp.processEvents()
    assert w.RealSpacePanel.height() > closed
    w.RoiEdit.setChecked(False)
    qapp.processEvents()
    assert w.RealSpacePanel.height() == closed
