"""The cursor readout of the image windows, in calibrated units.

Each image window's toolbar shows the pixel under the cursor and its value (``guiClass``); this adds
where that pixel is in physical units:

* diffraction windows: the scattering vector from the beam centre in mrad (its x and y, length and
  direction) and the lattice spacing it corresponds to (Å, from the accelerating voltage), once the
  pattern is calibrated (Alignment done or a file calibration) and Settings > Detector coordinates
  is in mrad;
* real-space windows: the probe position in the scan step's unit, once a scan step is set.

Nothing is added while there is no calibration: the pixel numbers already say everything.
"""
from __future__ import annotations

import numpy as np

__all__ = ["calibratedText", "installReadout"]

_DIFFRACTION = ("Diffraction", "DiffractionMask")
_NONE = ("Preview", "ColorWheel")


def _g(v: float) -> str:
    return f"{v:.4g}"


def calibratedText(self, id: str, x: float, y: float) -> str:
    """The calibrated position of the image pixel (*x*, *y*) of window *id*, or "" (not calibrated)."""
    from .scale_bar import diffractionScale, realScale
    from .scan_step import _text
    if self.D is None or id in _NONE or x is None or y is None:
        return ""
    if id in _DIFFRACTION:
        sc = diffractionScale(self)
        if sc is None or sc[1] != "mrad":
            return ""
        b0 = np.asarray(self.B0, float)
        kx, ky = (float(x) - b0[0]) * sc[0], (float(y) - b0[1]) * sc[0]
        k = float(np.hypot(kx, ky))
        text = f"k=({_g(kx)}, {_g(ky)}) mrad  |k|={_g(k)} mrad  φ={np.degrees(np.arctan2(ky, kx)):.1f}°"
        if k > 0 and getattr(self.D, "kV", 0):
            from .io.emd import electron_wavelength_A
            d = electron_wavelength_A(float(self.D.kV)) / (k * 1e-3)       # small angles: d = λ/θ
            text += f"  d={_g(d)} Å"
        return text
    sc = realScale(self)
    if sc is None or sc[1] == "px":
        return ""
    return f"r=({_g(float(x) * sc[0])}, {_g(float(y) * sc[0])}) {_text(sc[1])}"


def installReadout(self) -> None:
    """Give every image window its calibrated readout; called once from ``slotsSignals``."""
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is not None:
            fig.readoutCalibration = (lambda x, y, _id=id: calibratedText(self, _id, x, y))
