"""Line-scan view (Bryan's option 1): one-position-wide real-space images become a line plot with a frame cursor."""
import types

import numpy as np
import pytest

from quant4d.callbacks.line_scan import _onPress, isLineScan, selectPosition
from quant4d.callbacks.py4dstem_bridge import loadDataCube

pytestmark = pytest.mark.ui


def series(n=10, px=16):
    """n frames; frame i is uniform with value i + 1, so the summed (bright-field-like) signal rises with i."""
    return np.stack([np.full((px, px), i + 1.0, np.float32) for i in range(n)])


def load(app, arr):
    loadDataCube(app, arr, name="t")
    app.UpdateImages.trigger()


@pytest.mark.parametrize("shape, line", [((1, 5), True), ((5, 1), True), ((1, 1), False), ((3, 4), False), ((5,), False)])
def test_is_line_scan(shape, line):
    assert isLineScan(np.zeros(shape)) is line


def test_one_row_dataset_shows_a_line_plot(app):
    load(app, series(10)[None])                                    # (1, 10, 16, 16): a 10-frame series
    real = app.Fig.Real
    assert real.lineAx.get_visible() and not real.ax.get_visible()
    x, y = real.lineArtist.get_data()
    assert len(x) == 10 and np.array_equal(np.asarray(y, float), np.ravel(real.Image).astype(float))


def test_two_d_dataset_brings_the_image_back(app):
    load(app, series(10)[None])
    load(app, np.ones((3, 4, 8, 8), np.float32))
    assert not app.Fig.Real.lineAx.get_visible() and app.Fig.Real.ax.get_visible()


def test_click_selects_the_frame_and_moves_the_cursor(app):
    data = series(10)
    load(app, data[None])
    real = app.Fig.Real
    _onPress(app, real, types.SimpleNamespace(inaxes=real.lineAx, xdata=6.3))
    assert app.RealROIShape.currentData() == "point" and app.FrameX.value() == 6
    assert list(real.lineCursor.get_xdata()) == [6, 6]
    assert np.allclose(np.asarray(app.Fig.Diffraction.Image, float), 7.0)        # frame 6 has value 7


def test_click_outside_the_plot_is_ignored(app):
    load(app, series(10)[None])
    before = app.FrameX.value()
    _onPress(app, app.Fig.Real, types.SimpleNamespace(inaxes=None, xdata=None))
    assert app.FrameX.value() == before


def test_column_dataset_uses_frame_y(app):
    load(app, series(8)[:, None])                                  # (8, 1, 16, 16): one column
    real = app.Fig.Real
    assert real.lineAx.get_visible()
    _onPress(app, real, types.SimpleNamespace(inaxes=real.lineAx, xdata=3))
    assert app.FrameY.value() == 3


def test_frame_spinbox_moves_the_cursor(app):
    load(app, series(10)[None])
    selectPosition(app, 2)
    app.FrameX.setValue(8)
    assert list(app.Fig.Real.lineCursor.get_xdata()) == [8, 8]


def test_nan_positions_leave_gaps(app):
    from quant4d.callbacks.line_scan import showLineScan
    load(app, series(10)[None])
    img = np.arange(10, dtype=float)[None]
    img[0, 4:7] = np.nan                                           # not yet acquired
    app.Fig.Real.Image = img
    showLineScan(app, "Real")
    assert app.Fig.Real.lineDirection.xy == (1, 0)    # toward increasing scan position
    y = np.asarray(app.Fig.Real.lineArtist.get_data()[1], float)
    assert np.isnan(y[4:7]).all() and np.isfinite(y[:4]).all()
    lo, hi = app.Fig.Real.lineAx.get_ylim()
    assert lo < 0 < 9 < hi                                         # limits from the finite values only
