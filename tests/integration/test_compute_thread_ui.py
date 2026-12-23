"""
The image calculations on the compute thread, in the app (performance plan, Phase 2): a fast
series of changes skips to the latest one, the final image is the one a direct calculation gives,
and results that no longer apply are dropped.
"""
import time

import numpy as np
import pytest

from conftest import set_mode, wait_until
from quant4d._debug import debug_logging
from quant4d.callbacks import compute
from quant4d.callbacks.compute_thread import ComputeThread

pytestmark = pytest.mark.ui


def _idle(win, qtbot):
    # processEvents, not qtbot.waitUntil: see tests/unit/test_compute_thread.py
    from PyQt5 import QtWidgets as qtw
    assert wait_until(qtw.QApplication.instance(), lambda: not win.computeThread.busy, 20)


def _direct(win, qapp, refresh):
    """The image as the synchronous calculation gives it for the current controls."""
    ComputeThread.synchronous = True
    try:
        refresh()
        win.UpdateImages.trigger()
        qapp.processEvents()
        return np.array(win.Fig.Real.Image, copy=True)
    finally:
        ComputeThread.synchronous = False


def test_debug_times_ui_callbacks_and_worker_calculations(loaded_app, qapp, qtbot,
                                                          threaded_compute, capsys):
    win = loaded_app
    _idle(win, qtbot)
    with debug_logging():
        set_mode(win, qapp, "VrApMod")
        _idle(win, qtbot)

    log = capsys.readouterr().err
    assert "[MainThread] quant4d.callbacks.detector.detectorModeCallbacks finished in " in log
    assert any("[quant4d-compute] ComputeThread calculation 'real'" in line
               and "finished in " in line for line in log.splitlines())

    win.VrApR.setValue(win.VrApR.value() + 1)
    _idle(win, qtbot)
    assert "ComputeThread calculation" not in capsys.readouterr().err


@pytest.fixture()
def slow(monkeypatch):
    """Each named calculation takes at least 40 ms, so that changes arrive while one runs."""
    def wrap(name):
        real = getattr(compute, name)

        def slowed(*a, **k):
            time.sleep(0.04)
            return real(*a, **k)
        monkeypatch.setattr(compute, name, slowed)
    return wrap


def test_virtual_aperture_drag_skips_to_the_latest(loaded_app, qapp, qtbot, threaded_compute, slow):
    win = loaded_app
    set_mode(win, qapp, "VrApMod")
    _idle(win, qtbot)
    slow("masked_sum")
    skipped = win.computeThread.skipped
    r0 = win.VrApR.value()
    for i in range(8):                               # eight changes faster than one calculation
        win.VrApR.setValue(r0 + 0.5 * (i + 1))
    assert win.computeThread.busy                    # the GUI thread did not wait
    _idle(win, qtbot)
    assert win.computeThread.skipped > skipped       # positions in between were skipped
    shown = np.array(win.Fig.Real.Image, copy=True)
    expected = _direct(win, qapp, lambda: setattr(win.Prev, "VrAp", None))
    np.testing.assert_allclose(shown, expected, rtol=1e-6)


def test_com_radius_uses_the_ring_moments(loaded_app, qapp, qtbot, threaded_compute, monkeypatch):
    win = loaded_app
    set_mode(win, qapp, "CoMMod")
    win.UpdateImages.trigger()
    _idle(win, qtbot)
    assert win.A.comMoments is not None              # built in the background after the first image

    calls = []
    real = compute.center_of_mass
    monkeypatch.setattr(compute, "center_of_mass", lambda *a, **k: calls.append(1) or real(*a, **k))
    ri, ro = win.AnnRi.value()
    win.AnnRi.setValue((ri, max(ri + 1, ro - 1)))
    qapp.processEvents()
    assert calls == [] and not win.computeThread.isPending("deflection")   # no pass over the data
    shown = np.array(win.Fig.CoMX.Image, copy=True)

    monkeypatch.setattr(win.A, "comMoments", None)
    ComputeThread.synchronous = True
    try:
        win.Prev.CoM_P = None
        compute.clear_cache()
        win.UpdateImages.trigger()
        qapp.processEvents()
    finally:
        ComputeThread.synchronous = False
    assert calls == [1]
    np.testing.assert_allclose(shown, win.Fig.CoMX.Image, rtol=1e-4, atol=1e-6)


def test_result_dropped_when_the_mode_changes(loaded_app, qapp, qtbot, threaded_compute, slow):
    win = loaded_app
    set_mode(win, qapp, "VrApMod")
    _idle(win, qtbot)
    slow("masked_sum")
    win.VrApR.setValue(win.VrApR.value() + 1)
    assert win.computeThread.isPending("real")
    set_mode(win, qapp, "AnnMod")                    # before the virtual image arrives
    _idle(win, qtbot)
    expected = win.adfImages[:, :, win.AnnRi.value()[0]: win.AnnRi.value()[1] + 1].sum(axis=2)
    np.testing.assert_allclose(win.Fig.Real.Image, expected, rtol=1e-6)   # not the virtual image
    set_mode(win, qapp, "VrApMod")                   # and back: the aperture image is computed again
    _idle(win, qtbot)
    expected = _direct(win, qapp, lambda: setattr(win.Prev, "VrAp", None))
    np.testing.assert_allclose(win.Fig.Real.Image, expected, rtol=1e-6)


def test_roi_pattern_on_the_thread(loaded_app, qapp, qtbot, threaded_compute):
    win = loaded_app
    set_mode(win, qapp, "AnnMod")
    win.RealROIShape.setCurrentIndex(win.RealROIShape.findData("point"))
    qapp.processEvents()
    _idle(win, qtbot)
    win.FrameX.setValue(1)
    win.FrameY.setValue(2)
    _idle(win, qtbot)
    frame = 2 * win.D.NFrX + 1
    np.testing.assert_allclose(np.ravel(win.Fig.Diffraction.Image), win.Data[frame], rtol=1e-6)
    win.RealROIShape.setCurrentIndex(win.RealROIShape.findData("full"))
    qapp.processEvents()
    _idle(win, qtbot)
