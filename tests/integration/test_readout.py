"""Calibrated cursor readout of the image windows (callbacks.readout)."""
import numpy as np
import pytest

from conftest import set_mode
from quant4d.callbacks.io.emd import electron_wavelength_A
from quant4d.callbacks.readout import calibratedText

pytestmark = pytest.mark.ui


def test_diffraction_readout_in_mrad_from_the_beam_centre(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "AnnMod")                 # alignment done: the pattern is calibrated
    sw = win.SettingsWindow
    sw.DCUnit.setCurrentIndex(sw.DCUnit.findData("mrad"))
    s = win.mradPx.value()
    b0 = np.asarray(win.B0, float)
    text = calibratedText(win, "Diffraction", b0[0] + 3, b0[1])
    assert f"|k|={3 * s:.4g} mrad" in text
    assert "φ=0.0°" in text
    d = electron_wavelength_A(win.D.kV) / (3 * s * 1e-3)
    assert f"d={d:.4g} Å" in text
    assert "d=" not in calibratedText(win, "Diffraction", b0[0], b0[1])      # no spacing at the centre


def test_diffraction_readout_off_in_pixels(loaded_app, qapp):
    win = loaded_app
    sw = win.SettingsWindow
    sw.DCUnit.setCurrentIndex(sw.DCUnit.findData("px"))
    assert calibratedText(win, "Diffraction", 3, 3) == ""
    sw.DCUnit.setCurrentIndex(sw.DCUnit.findData("mrad"))


def test_real_space_readout_follows_the_scan_step(loaded_app, qapp):
    win = loaded_app
    units, step = win.D.ScanUnits, win.D.ScanStep
    try:
        win.D.ScanUnits, win.D.ScanStep = "pixels", 1.0
        assert calibratedText(win, "Real", 2, 1) == ""
        win.D.ScanUnits, win.D.ScanStep = "nm", 0.5
        assert calibratedText(win, "Real", 2, 1) == "r=(1, 0.5) nm"
        assert calibratedText(win, "Preview", 2, 1) == ""
    finally:
        win.D.ScanUnits, win.D.ScanStep = units, step


def test_toolbar_shows_the_calibrated_line(loaded_app, qapp):
    win = loaded_app
    fig = win.Fig.Real
    units, step = win.D.ScanUnits, win.D.ScanStep
    win.D.ScanUnits, win.D.ScanStep = "nm", 2.0
    try:
        fig.canvas.draw()
        ax = fig.ax
        xy = ax.transData.transform((1, 1))
        from matplotlib.backend_bases import MouseEvent
        event = MouseEvent("motion_notify_event", fig.canvas, *xy)
        msg = fig.toolbar._mouse_event_to_message(event)
        assert "r=(2, 2) nm" in msg
    finally:
        win.D.ScanUnits, win.D.ScanStep = units, step
