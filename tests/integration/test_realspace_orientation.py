"""Real-space images follow the microscope: probe position (0, 0) at the top left, the fast scan direction
(x, along a row of the file) left to right, the slow one (y) top to bottom; every pixel of a real-space
image is the probe position whose diffraction pattern it integrates."""
import numpy as np

from conftest import wait_until

NX, NY, PX, PY = 6, 4, 8, 8


def _dataset():
    """Every pattern uniform, at 1 + x + 10 y for probe position (x, y): frames stored x fastest."""
    y, x = np.mgrid[0:NY, 0:NX]
    level = (1 + x + 10 * y).astype("<f4")                       # (NY, NX)
    return np.repeat(level.reshape(NY * NX, 1), PX * PY, axis=1)   # (frames, pixels), frame = y * NX + x


def _load(app, qapp, tmp_path):
    path = tmp_path / "orient.raw"
    _dataset().tofile(path)
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name, val in (("DNPxX", PX), ("DNPxY", PY), ("DNFrX", NX), ("DNFrY", NY)):
        getattr(iw, name).setValue(val)
    qapp.processEvents()
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: app.Data is not None and app.Fig.Real.Image is not None)


def test_image_array_is_rows_of_the_slow_scan(app, qapp, tmp_path):
    _load(app, qapp, tmp_path)
    real = np.asarray(app.Fig.Real.Image)
    assert real.shape == (NY, NX)
    level = _dataset()[:, 0].reshape(NY, NX)
    ratio = real / level                                   # the same pixel count in every frame
    assert np.allclose(ratio, ratio[0, 0])


def test_first_probe_position_is_drawn_top_left(app, qapp, tmp_path):
    _load(app, qapp, tmp_path)
    fig = app.Fig.Real
    fig.canvas.draw()
    ax = fig.ax
    # data (0, 0) and (NX-1, NY-1) in display pixels: (0, 0) must be up and left of the last position
    first = ax.transData.transform((0, 0))
    last = ax.transData.transform((NX - 1, NY - 1))
    assert first[0] < last[0], "fast scan (x) runs left to right"
    assert first[1] > last[1], "slow scan (y) runs top to bottom (display y grows upwards)"
