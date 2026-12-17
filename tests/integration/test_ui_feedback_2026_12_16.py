"""Changes asked for after the MATLAB parity check (2026-12-16): axis ordering on import, no file-type
buttons, Settings menu order and toolbar state button, 1 mrad, circular ellipse ROI, polygon vertex menu,
cheaper point-ROI drags."""
import h5py
import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PyQt5 import QtWidgets as qtw

from conftest import wait_until
from quant4d.callbacks.io.axis_order import AXIS_ORDERS, DISK_AXES, canonical_dims
from quant4d.callbacks.io.hdf5 import open_frames_h5
from quant4d.callbacks.io.raw import open_frames_ordered, read_frames

NX, NY, PX, PY = 5, 3, 4, 6                     # a scan of 5 x 3 positions of 4 x 6 pixel patterns
TRUTH = np.random.default_rng(3).integers(0, 60000, (NY, NX, PY, PX)).astype("<u2")      # (ry, rx, ky, kx)
FLAT = TRUTH.reshape(NY * NX, PY * PX)


def _on_disk(order):
    perm = [("ry", "rx", "ky", "kx").index(a) for a in DISK_AXES[order]]
    return np.ascontiguousarray(TRUTH.transpose(perm))


@pytest.mark.parametrize("order", AXIS_ORDERS)
def test_raw_frames_in_every_axis_order(tmp_path, order):
    path = tmp_path / "d.raw"
    _on_disk(order).tofile(path)
    frames = open_frames_ordered(str(path), 0, (NX, NY), (PX, PY), "u2", 0, 0, "l", order)
    assert frames.shape == FLAT.shape
    assert np.array_equal(np.asarray(frames[0:NX * NY]), FLAT)
    assert np.array_equal(np.asarray(frames[7]), FLAT[7])
    assert np.array_equal(np.asarray(frames[[2, 9, 11]]), FLAT[[2, 9, 11]])
    assert np.array_equal(read_frames(frames, (NX, NY), (PX, PY)), FLAT)


def test_header_and_footer_with_frames_stored_one_after_the_other(tmp_path):
    """(ky kx ry rx): each frame is a record; its pixels are in the other order."""
    rec = np.dtype([("h", "u1", (3,)), ("d", "<u2", (PX * PY,)), ("f", "u1", (2,))])
    disk = np.zeros(NX * NY, rec)
    disk["d"] = _on_disk("kr_inv").reshape(NX * NY, PX * PY)          # frames in (rx, ry) order
    path = tmp_path / "d.raw"
    disk.tofile(path)
    frames = open_frames_ordered(str(path), 0, (NX, NY), (PX, PY), "u2", 3, 2, "l", "kr_inv")
    assert np.array_equal(np.asarray(frames[0:NX * NY]), FLAT)


def test_header_is_refused_when_pixels_of_all_frames_are_interleaved(tmp_path):
    path = tmp_path / "d.raw"
    _on_disk("rk").tofile(path)
    with pytest.raises(ValueError, match="header"):
        open_frames_ordered(str(path), 0, (NX, NY), (PX, PY), "u2", 4, 0, "l", "rk")


def test_unknown_order_is_refused(tmp_path):
    with pytest.raises(ValueError):
        open_frames_ordered(str(tmp_path / "x"), 0, (1, 1), (1, 1), "u2", 0, 0, "l", "nope")


@pytest.mark.parametrize("order", AXIS_ORDERS)
def test_hdf5_frames_in_every_axis_order(tmp_path, order):
    path = tmp_path / "d.h5"
    with h5py.File(path, "w") as f:
        f["d"] = _on_disk(order)
    frames = open_frames_h5(str(path), "d", order)
    try:
        assert frames.shape == FLAT.shape
        assert np.array_equal(np.asarray(frames[0:NX * NY]), FLAT)
        assert np.array_equal(np.asarray(frames[4]), FLAT[4])
        assert np.array_equal(np.asarray(frames[[1, 8, 13]]), FLAT[[1, 8, 13]])
    finally:
        frames.close()


def test_canonical_dims_follow_the_order():
    for order in AXIS_ORDERS:
        assert canonical_dims(_on_disk(order).shape, order) == (NY, NX, PY, PX)
    assert canonical_dims((7, 5, 4), "rk") == (1, 7, 5, 4)         # a 3-D stack has no axes to reorder


# ------------------------------------------------------------------ the Import window
def _import_window(app, qapp, path):
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    return iw


def test_axis_ordering_dropdown_lists_the_four_orders(app):
    box = app.ImportWindow.ImpAxisOrder
    assert [box.itemData(i) for i in range(box.count())] == list(AXIS_ORDERS)
    assert box.currentData() == "kr"


def test_import_through_the_window_with_each_order(app, qapp, tmp_path):
    for order in AXIS_ORDERS:
        path = tmp_path / f"{order}.raw"
        _on_disk(order).tofile(path)
        iw = _import_window(app, qapp, path)
        iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("u2"))
        for name, val in (("DNPxX", PX), ("DNPxY", PY), ("DNFrX", NX), ("DNFrY", NY)):
            getattr(iw, name).setValue(val)
        iw.ImpAxisOrder.setCurrentIndex(iw.ImpAxisOrder.findData(order))
        qapp.processEvents()
        assert iw.FrHead.isEnabled() == (not order.startswith("rk"))
        iw.ImportDataButton.click()
        assert wait_until(qapp, lambda: app.Data is not None and app.Data.shape == FLAT.shape
                          and app.D.AxisOrder == order), order
        assert np.array_equal(np.asarray(app.Data), FLAT), order


def test_hdf5_sizes_follow_the_axis_ordering(app, qapp, tmp_path):
    path = tmp_path / "d.h5"
    with h5py.File(path, "w") as f:
        f["d"] = _on_disk("rk")
    iw = _import_window(app, qapp, path)
    iw.ImpAxisOrder.setCurrentIndex(iw.ImpAxisOrder.findData("rk"))
    qapp.processEvents()
    assert (iw.DNPxX.value(), iw.DNPxY.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (PX, PY, NX, NY)


def test_no_file_type_buttons_and_new_labels(app):
    iw = app.ImportWindow
    assert iw.ImpFileSelect.text().startswith("Browse")
    assert iw.ImpFilePath.placeholderText() == "/path/to/dataset"
    # one label per row, the two boxes side by side in the column of the inputs above (2026-12-17)
    assert iw.DNPxLabel.text() == "Pixels (k<sub>x</sub>, k<sub>y</sub>)"
    assert iw.DNFrLabel.text() == "Frames (r<sub>x</sub>, r<sub>y</sub>)"
    assert not hasattr(iw, "DNPxXLabel")
    assert iw.DNPxX.parentWidget() is iw.FrFoot.parentWidget()
    assert iw.IFrX1Label.text() == "x₀" and iw.IPxY1Label.text() == "y₀"
    assert iw.DataOffset.lineEdit().findChild(qtw.QLabel).text() == "bytes"


def test_preview_frame_starts_at_the_minimum(app):
    assert app.PvFrX.minimum() == 0 and app.PvFrX.value() == 0
    assert app.PvFrY.minimum() == 0 and app.PvFrY.value() == 0


def test_alignment_starts_at_one_mrad(app, loaded_app):
    assert app.Alpha.value() == pytest.approx(1)


# ------------------------------------------------------------------ menus and toolbar
def test_settings_menu_lists_calculation_policy_above_theme_between_separators(app):
    items = app.menuSettings.actions()
    names = [("-" if a.isSeparator() else a.text()) for a in items]
    i = names.index("Calculation Policy")
    assert names[i + 1] == "-" and names[i + 2] == "Theme" and names[i - 1] == "-"


def test_preferences_button_shows_whether_the_window_is_open(app, qapp):
    action = app.ShowSettingsWdw
    assert action.isCheckable()
    button = app.toolBar.widgetForAction(action)
    assert button.property("role") == "state"
    app.SettingsWindow.hide()
    qapp.processEvents()
    assert not action.isChecked()
    action.trigger()
    assert app.SettingsWindow.isVisible() and action.isChecked()
    action.trigger()
    assert not app.SettingsWindow.isVisible() and not action.isChecked()
    app.SettingsWindow.show()                       # opened another way: the button follows
    assert action.isChecked()
    app.SettingsWindow.hide()
    assert not action.isChecked()


# ------------------------------------------------------------------ ROIs
def _real_roi(win, qapp, shape):
    win.RealROIShape.setCurrentIndex(win.RealROIShape.findData(shape))
    qapp.processEvents()
    return win.A.RealROI["Real"]


def test_ellipse_roi_starts_as_a_circle_that_can_be_stretched(loaded_app, qapp):
    roi = _real_roi(loaded_app, qapp, "ellipse")
    assert roi.semiaxes[0] == pytest.approx(roi.semiaxes[1])
    assert not roi.keep_aspect
    loaded_app.RealROIShape.setCurrentIndex(loaded_app.RealROIShape.findData("full"))


def test_polygon_roi_vertices_can_be_added_and_deleted(loaded_app, qapp):
    from quant4d.annotationsClasses.interactivePolygon import InteractivePolygon
    from quant4d.callbacks.realSpaceROICallbacks import roiMenu
    app = loaded_app
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData("full"))
    qapp.processEvents()
    ax = app.Fig.Real.ax
    canvas = app.Fig.Real.canvas
    verts = np.array([[2.0, 2.0], [12.0, 2.0], [12.0, 8.0]])
    polys = []
    for img_id in [i for i in app.G.Img[(app.G.Img.space == "Real") & (app.G.Img.type != "Mask")].id]:
        p = InteractivePolygon(app.Fig[img_id].ax, verts.copy(), color="r")
        app.A.RealROI[img_id] = p
        polys.append(p)
    roi = app.A.RealROI["Real"]

    def event(x, y):
        px = ax.transData.transform((x, y))
        return MouseEvent("button_press_event", canvas, px[0], px[1], button=3)

    menu = roiMenu(app, roi, event(7.0, 2.0))               # on the first edge
    assert [a.text() for a in menu.actions() if not a.isSeparator()][0] == "Add Vertex"
    menu.actions()[0].trigger()
    assert all(len(p.vertices) == 4 for p in polys)
    assert np.allclose(roi.vertices[1], (7.0, 2.0), atol=0.5)       # (the mouse position is in whole pixels)

    menu = roiMenu(app, roi, event(12.0, 8.0))              # on a vertex
    assert [a.text() for a in menu.actions() if not a.isSeparator()][0] == "Delete Vertex"
    menu.actions()[0].trigger()
    assert all(len(p.vertices) == 3 for p in polys)

    menu = roiMenu(app, roi, event(2.0, 2.0))               # three vertices left: no more can go
    assert not menu.actions()[0].isEnabled()

    menu = roiMenu(app, roi, event(30.0, 30.0))             # away from the outline: only Delete ROI
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == ["Delete ROI"]
    for p in polys:
        p.remove()
    app.A.RealROI.clear()


def test_dragging_a_point_roi_repaints_only_the_windows_that_are_shown(loaded_app, qapp):
    app = loaded_app
    roi = _real_roi(app, qapp, "point")
    hidden = [i for i, f in app.Fig.items() if f.space == "Real" and f.type != "Mask" and not f.isVisible()]
    assert hidden, "the test needs a hidden real-space window"
    painted = []
    for i in hidden:
        canvas = app.Fig[i].canvas
        canvas.draw_idle = lambda i=i: painted.append(i)
    x, y = roi.position
    roi.position = (x + 1, y + 1)
    roi.positionChanged.emit()
    qapp.processEvents()
    assert painted == []
    app.RealROIShape.setCurrentIndex(app.RealROIShape.findData("full"))
