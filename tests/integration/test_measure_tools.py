"""Measure, Region Statistics (callbacks.measure_tools) and the median/min pattern modes."""
import numpy as np
import pytest
from matplotlib.backend_bases import KeyEvent, MouseEvent
from PyQt5 import QtWidgets as qtw

import quant4d.callbacks.measure_tools as mt
import quant4d.callbacks.profile_tools as pt
from quant4d.callbacks import compute
from conftest import set_mode

pytestmark = pytest.mark.ui


def _mouse(fig, name, xy):
    x, y = fig.ax.transData.transform(xy)
    fig.canvas.callbacks.process(name, MouseEvent(name, fig.canvas, x, y, button=1))


def _drag(fig, a, b, steps=3):
    _mouse(fig, "button_press_event", a)
    for t in np.linspace(0, 1, steps + 1)[1:]:
        _mouse(fig, "motion_notify_event", (1 - t) * np.asarray(a, float) + t * np.asarray(b, float))
    _mouse(fig, "button_release_event", b)


@pytest.fixture()
def fx(loaded_app, qapp):
    set_mode(loaded_app, qapp, "AnnMod")
    for id in ("Dfrn", "Real"):
        loaded_app.Fig[id].on_key_press(KeyEvent("key_press_event", loaded_app.Fig[id].canvas, "home"))
    yield loaded_app
    pt.closeTools(loaded_app)
    qapp.processEvents()


# ---------------------------------------------------------------------------
# The maths
# ---------------------------------------------------------------------------
def test_measure_line_numbers():
    r = compute.measure_line((1, 1), (4, 5))
    assert r["length_px"] == pytest.approx(5.0)
    assert r["angle_deg"] == pytest.approx(np.degrees(np.arctan2(4, 3)))
    assert "length" not in r
    r = compute.measure_line((0, 0), (10, 0), pixel_size=0.5, units="mrad", kV=300)
    assert r["length"] == pytest.approx(5.0)
    assert r["d_A"] == pytest.approx(0.019687 / 5e-3, rel=1e-3)        # λ(300 kV) / 5 mrad


def test_rect_mask_and_stats():
    img = np.arange(20, dtype=float).reshape(4, 5)          # [y, x]
    m = compute.rect_mask(img.shape, (2, 1.5), (3, 2))       # x 0.5..3.5 -> 1..3, y 0.5..2.5 -> 1..2
    assert m.sum() == 6 and m[1, 1] and m[2, 3] and not m[0, 1] and not m[1, 0]
    s = compute.region_stats(img, m)
    vals = img[1:3, 1:4]
    assert s["pixels"] == 6
    assert s["mean"] == pytest.approx(vals.mean()) and s["median"] == pytest.approx(np.median(vals))
    assert s["std"] == pytest.approx(vals.std(ddof=1))
    assert (s["min"], s["max"], s["sum"]) == (vals.min(), vals.max(), vals.sum())
    turned = compute.rect_mask(img.shape, (2, 1.5), (3, 2), rotation=90)
    assert turned.sum() == 6 and turned[0, 2] and not turned[1, 1]
    assert compute.region_stats(img, np.zeros_like(m))["pixels"] == 0


def test_median_and_min_pattern_modes():
    rng = np.random.default_rng(1)
    data = rng.random((12, 7)).astype(np.float32)
    w = np.zeros(12)
    w[[1, 4, 5, 9]] = 1
    np.testing.assert_allclose(compute.combine_frames(data, w, "median"), np.median(data[[1, 4, 5, 9]], axis=0),
                               rtol=1e-6)
    np.testing.assert_allclose(compute.combine_frames(data, w, "min"), data[[1, 4, 5, 9]].min(axis=0), rtol=1e-6)
    from quant4d.callbacks.compute import roi
    saved = roi.MEDIAN_BLOCK_BYTES
    roi.MEDIAN_BLOCK_BYTES = 4 * 4 * 2                     # two detector pixels per block
    try:
        np.testing.assert_allclose(compute.combine_frames(data, w, "median"),
                                   np.median(data[[1, 4, 5, 9]], axis=0), rtol=1e-6)
    finally:
        roi.MEDIAN_BLOCK_BYTES = saved


# ---------------------------------------------------------------------------
# The tools in the app
# ---------------------------------------------------------------------------
def test_menu_has_the_tools(fx):
    menu = qtw.QMenu()
    pt.addToolActions(fx, "Real", menu)
    texts = [a.text() for a in menu.actions()]
    assert "Measure" in texts and "Region Statistics" in texts


def test_measure_a_line(fx, qapp):
    assert mt.armMeasure(fx, "Dfrn")
    _drag(fx.Fig.Dfrn, (4.0, 4.0), (10.0, 12.0))
    qapp.processEvents()
    tool = fx.Fig.Dfrn.measureTool
    assert tool is not None and tool.window.isVisible()
    assert tool.result["length_px"] == pytest.approx(10.0, abs=1e-6)
    text = tool.copy()
    assert "Length (px)\t10" in text
    tool.window.close()
    qapp.processEvents()
    assert fx.Fig.Dfrn.measureTool is None


def test_region_statistics_follow_the_image(fx, qapp, tmp_path):
    assert mt.armRegionStats(fx, "Dfrn")
    _drag(fx.Fig.Dfrn, (4.0, 3.0), (14.0, 13.0))
    qapp.processEvents()
    tool = fx.Fig.Dfrn.statsTool
    assert tool is not None and tool.window.isVisible()
    img = np.asarray(fx.Fig.Dfrn.Image, float)
    mask = compute.rect_mask(img.shape, tool.rect.center, tool.rect.size, tool.rect.rotation)
    assert tool.stats["pixels"] == int(mask.sum()) > 0
    assert tool.stats["mean"] == pytest.approx(img[mask].mean())
    path = tool.save(tmp_path / "stats")
    text = open(path, encoding="utf-8").read()
    assert path.endswith(".csv") and "Mean," in text and "Pixels," in text
    tool.rect.center = tool.rect.center + 1.0
    tool.rect.updateRect.emit()
    qapp.processEvents()
    mask = compute.rect_mask(img.shape, tool.rect.center, tool.rect.size, tool.rect.rotation)
    assert tool.stats["mean"] == pytest.approx(img[mask].mean())


def test_point_roi_greys_out_median_and_min(fx, qapp):
    combo = fx.DfrnCombine
    assert combo.findData("median") >= 0 and combo.findData("min") >= 0
    try:
        fx.RealROIShape.setCurrentIndex(fx.RealROIShape.findData("point"))
        qapp.processEvents()
        for mode in ("median", "min"):
            assert not combo.model().item(combo.findData(mode)).isEnabled()
    finally:
        fx.RealROIShape.setCurrentIndex(fx.RealROIShape.findData("full"))
        qapp.processEvents()
