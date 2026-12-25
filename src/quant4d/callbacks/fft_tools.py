"""FFT tool: draw a rectangle on an image, see the 2-D FFT of what is inside it in its own window.

Right-click an image > **FFT of region**, then drag on the image to draw the rectangle (a click makes a default
square).  The rectangle moves, resizes and *rotates* like the other rectangles (drag inside, drag a corner, drag
just outside a corner), and the FFT window follows it live, and follows the image as it changes.

* The FFT is of the image data (the virtual image or the diffraction pattern as computed), not the display scaling.
  The mean is subtracted and a Hann window applied first (both can be switched off in the FFT window).
* A rotated rectangle is cut out along its own axes, so the FFT is shown in the rectangle's frame.
* **Log** / linear modulus, or **Phase** (colour: hue is the phase, brightness the modulus); the shown values are
  clipped at the low and high percentiles (default 1 % and 99 %); **Bin** averages (or takes the maximum of)
  n x n pixels of the FFT to bring up weak spots.
* Axes are in cycles per pixel; for a real-space image with a scale the **Calibrated** box switches them to 1/nm.
  The diffraction-space FFT is always in cycles per pixel.
* Click in the FFT for its frequency, the spacing ``1/|k|`` and the angle; **PNG...** saves the picture shown,
  **NPY...** the complex FFT array (centred, before binning).
* One FFT per image window; closing the FFT window removes the rectangle.  The region is at least 8 x 8 pixels.

The maths is in :mod:`quant4d.callbacks.compute.fft`; the rectangle is the usual
:class:`~quant4d.annotationsClasses.interactiveRectangle.InteractiveRectangle` (a separate one from a real-space
ROI, so moving it never changes the diffraction pattern).
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
from . import compute
from .compute.fft import DEFAULT_CLIP, MIN_SIZE
from .profile_tools import arm, axisScale, toolImage
from .signals import slot
from .utils import saved

__all__ = ["FFTWindow", "FFTTool", "armFFT"]

_COLOR = "#00e5ff"
_TEXT = "#d0d0d0"
_MODES = (("Modulus", "mod"), ("Phase (colour)", "phase"))


def _inverse(units: str) -> str:
    """The units of 1/x for x in *units*: ``nm`` → ``1/nm``, ``1/Å`` → ``Å``."""
    return units[2:] if units.startswith("1/") else f"1/{units}"


def fftScale(app, id) -> tuple[float, "str | None"]:
    """``(pixel size, units)`` of window *id*'s image for its FFT, units None when not calibrated:
    a real-space image in the scan step's units; a diffraction pattern in mrad, or in 1/Å when the
    diffraction scale is shown so (Settings > Windows > Diffraction) and the voltage is known."""
    fig = app.Fig[id]
    if fig.space == "Real":
        size, units = axisScale(app, id)
        return (size, units) if units != "px" else (1.0, None)
    d, mrad = app.D, float(app.mradPx.value())
    calibrated = d is not None and mrad > 0 and (bool(app.P.TransBeamInit)
                                                 or (d.Calib is not None and d.Calib.q_units == "mrad"))
    if not calibrated:
        return 1.0, None
    if app.SettingsWindow.DfScaleUnits.currentData() == "invA":
        from .alignment import _invA_per_mrad
        f = _invA_per_mrad(app)
        if f:
            return mrad * f, "1/Å"
    return mrad, "mrad"


def openCalibration(app, space: str) -> None:
    """Where the calibration of *space* is set: the scan step (real space), or the diffraction scale
    (Settings > Windows > Diffraction)."""
    if space == "Real":
        from .realspace_roi_edit import openScanStep
        openScanStep(app)
        return
    sw = app.SettingsWindow
    sw.show()
    sw.raise_()
    sw.activateWindow()
    sw.SettingsTabGroup.setCurrentWidget(sw.WindowsTab)
    if not sw.WindowResizeDiffractionButton.isChecked():
        sw.WindowResizeDiffractionButton.click()
    sw.DfScaleUnits.setFocus()


class FFTWindow(qtw.QWidget):
    """The FFT picture with its controls."""
    closed = qtc.pyqtSignal()
    changed = qtc.pyqtSignal()           # a display control changed: draw again from the same FFT
    recompute = qtc.pyqtSignal()         # the window / mean-subtraction boxes changed: transform again

    def __init__(self, title: str, can_calibrate: bool):
        super().__init__(None, qtc.Qt.WindowType.Window)
        from .shortcuts import closeOnCtrlW, toolKeys
        closeOnCtrlW(self)
        self.setWindowTitle(title)
        self.resize(560, 620)
        layout = qtw.QVBoxLayout(self)
        self.fig = Figure(figsize=(5.6, 5.2))
        self.fig.set_facecolor("black")
        self.ax = self.fig.add_axes((0.12, 0.10, 0.85, 0.86))
        self.ax.set_facecolor("black")
        for side in self.ax.spines.values():
            side.set_color(_TEXT)
        self.ax.tick_params(colors=_TEXT, labelsize=8)
        self.ax.xaxis.label.set_color(_TEXT)
        self.ax.yaxis.label.set_color(_TEXT)
        self.image = self.ax.imshow(np.zeros((2, 2)), cmap="gray", vmin=0, vmax=1, interpolation="nearest")
        (self.marker,) = self.ax.plot([], [], "+", color="#ffd400", ms=12, mew=1.5)
        self.canvas = FigureCanvas(self.fig)
        self.canvas.setToolTip("Wheel: zoom.  Drag: pan.  Double-click or Home: whole FFT.")
        layout.addWidget(self.canvas, 1)
        from .plot_zoom import PlotZoom
        self.zoom = PlotZoom(self.ax, self.canvas)
        # the plot takes the focus (at first, and when clicked), so Home and Delete are not a box's
        self.canvas.setFocusPolicy(qtc.Qt.FocusPolicy.StrongFocus)
        self.setFocusProxy(self.canvas)
        toolKeys(self, self.zoom.reset)

        row = qtw.QHBoxLayout()
        self.modeBox = qtw.QComboBox()
        for text, key in _MODES:
            self.modeBox.addItem(text, key)
        self.logBox = qtw.QCheckBox("Log")
        self.logBox.setChecked(False)               # linear first (feedback 2026-12-22)
        self.windowBox = qtw.QCheckBox("Window")
        self.windowBox.setChecked(True)
        self.windowBox.setToolTip("Apply a Hann window before the FFT (removes the streaks from the region's edges)")
        self.meanBox = qtw.QCheckBox("Subtract mean")
        self.meanBox.setChecked(False)              # the mean kept (feedback 2026-12-22)
        self.meanBox.setToolTip("Remove the region's mean first (no bright centre pixel)")
        self.unitsBox = qtw.QCheckBox("Calibrated")
        self.unitsBox.setChecked(True)
        self.unitsBox.setToolTip("Frequencies in the image's calibrated units (off: cycles per pixel)")
        self.unitsBox.setEnabled(can_calibrate)
        # not calibrated: a link to where the calibration is set
        self.calibLink = qtw.QLabel("")
        self.calibLink.setTextFormat(qtc.Qt.TextFormat.RichText)
        self.calibLink.setTextInteractionFlags(qtc.Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.calibLink.setVisible(not can_calibrate)
        for w in (self.modeBox, self.logBox, self.windowBox, self.meanBox, self.unitsBox, self.calibLink):
            row.addWidget(w)
        row.addStretch(1)
        layout.addLayout(row)

        row = qtw.QHBoxLayout()
        row.addWidget(qtw.QLabel("Bin"))
        self.binBox = qtw.QSpinBox()
        self.binBox.setRange(1, 64)
        self.binBox.setToolTip("Combine n x n pixels of the FFT to make weak spots visible")
        self.binModeBox = qtw.QComboBox()
        self.binModeBox.addItem("mean", "mean")
        self.binModeBox.addItem("max", "max")
        row.addWidget(self.binBox)
        row.addWidget(self.binModeBox)
        row.addWidget(qtw.QLabel("Clip %"))
        self.lowBox = qtw.QDoubleSpinBox()
        self.highBox = qtw.QDoubleSpinBox()
        for box, value in ((self.lowBox, DEFAULT_CLIP[0]), (self.highBox, DEFAULT_CLIP[1])):
            box.setRange(0.0, 100.0)
            box.setDecimals(1)
            box.setSingleStep(0.5)
            box.setValue(value)
            box.setToolTip("Percentile of the shown values that is black (left) and white (right)")
            row.addWidget(box)
        row.addStretch(1)
        self.pngButton = qtw.QPushButton("PNG...")
        self.npyButton = qtw.QPushButton("NPY...")
        row.addWidget(self.pngButton)
        row.addWidget(self.npyButton)
        layout.addLayout(row)
        self.info = qtw.QLabel("Click the FFT for frequency, spacing and angle")
        layout.addWidget(self.info)

        for box in (self.logBox, self.unitsBox):
            box.toggled.connect(lambda *_: self.changed.emit())
        for box in (self.windowBox, self.meanBox):
            box.toggled.connect(lambda *_: self.recompute.emit())
        self.modeBox.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self.binModeBox.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self.binBox.valueChanged.connect(lambda *_: self.changed.emit())
        self.lowBox.valueChanged.connect(lambda *_: self.changed.emit())
        self.highBox.valueChanged.connect(lambda *_: self.changed.emit())

        shortcut = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), self)
        shortcut.setContext(qtc.Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(slot(self.close))
        self._esc = shortcut

    @property
    def mode(self) -> str:
        return self.modeBox.currentData()

    def closeEvent(self, a0) -> None:
        self.closed.emit()
        super().closeEvent(a0)


class FFTTool(qtc.QObject):
    """The rectangle on one image window and its FFT window."""

    def __init__(self, app, id, center, size, rotation: float = 0.0, drawing: bool = False):
        super().__init__()
        self.app = app
        self.id = id
        self.fig = app.Fig[id]
        image = toolImage(app, id)
        assert image is not None
        self.shape = image.shape
        self.F = np.zeros((MIN_SIZE, MIN_SIZE), complex)
        self.shown = None                       # the compute.fft.FFTImage on screen
        self.kunits = "cycles/px"
        self.dunits = "px"
        self._pending = False
        self._closing = False
        self._release_cid = None
        self._click = None
        self._drawing = drawing                 # the rectangle is being dragged out: no FFT until it is released

        self.rect = InteractiveRectangle(self.fig.ax, center, size, color=_COLOR, interactions="all",
                                         rotation=rotation)
        self.rect.patch.set_linestyle("--")
        self.rect.connect()
        self.window = FFTWindow(f"FFT - {self.fig.name}", can_calibrate=fftScale(app, id)[1] is not None)
        self.window.calibLink.linkActivated.connect(lambda *_: openCalibration(app, self.fig.space))
        self.rect.updateRect.connect(self.schedule)
        self.window.changed.connect(self.render)
        self.window.recompute.connect(self.refresh)
        self.window.closed.connect(self.close)
        self.window.pngButton.clicked.connect(slot(self.save, "png"))
        self.window.npyButton.clicked.connect(slot(self.save, "npy"))
        self.window.canvas.mpl_connect("button_press_event", self._onClick)
        self.fig.fftTool = self
        if not drawing:
            self.refresh()
            self.window.show()

    # ------------------------------------------------------------------ the FFT
    def schedule(self, *_) -> None:
        """Recompute on the next pass of the event loop (a drag emits many updates; one FFT per pass)."""
        if self._pending or self._closing:
            return
        self._pending = True
        qtc.QTimer.singleShot(0, self._run)

    def _run(self) -> None:
        self._pending = False
        if not self._closing:
            self.refresh()

    def _clamp(self) -> None:
        """The region is at least MIN_SIZE pixels each way."""
        if np.any(self.rect.size < MIN_SIZE):
            self.rect.size = np.maximum(self.rect.size, float(MIN_SIZE))
            self.rect._update_artists()
            self.rect.canvas.draw_idle()

    def refresh(self, *_) -> None:
        """Cut the region out of the image as it is now and transform it (the tool ends if the image is gone
        or resized)."""
        if self._closing or self._drawing:
            return
        image = toolImage(self.app, self.id)
        if image is None or image.shape != self.shape:
            self.close()
            return
        self._clamp()
        crop = compute.roi_crop(image, self.rect.center, self.rect.size, self.rect.rotation)
        self.F = compute.roi_fft(crop, window=self.window.windowBox.isChecked(),
                                 subtract_mean=self.window.meanBox.isChecked())
        self.render()

    def _pixelSize(self) -> tuple[float, str, str]:
        """``(pixel size, frequency units, spacing units)`` for the axes; the Calibrated box and the
        calibration link follow whether the image is calibrated now."""
        size, units = fftScale(self.app, self.id)
        w = self.window
        calibrated = units is not None
        w.unitsBox.setEnabled(calibrated)
        if not calibrated:
            what = "scan step" if self.fig.space == "Real" else "diffraction calibration"
            w.calibLink.setText(f'Not calibrated: <a href="#">set the {what}</a>')
        w.calibLink.setVisible(not calibrated)
        if calibrated and w.unitsBox.isChecked():
            return size, _inverse(units), units
        return 1.0, "cycles/px", "px"

    def render(self, *_) -> None:
        """Draw the FFT with the display controls as they are (no new transform)."""
        if self._closing:
            return
        w = self.window
        size, self.kunits, self.dunits = self._pixelSize()
        lo, hi = sorted((w.lowBox.value(), w.highBox.value()))
        n = min(w.binBox.value(), min(self.F.shape))
        out = compute.fft_display(self.F, mode=w.mode, log=w.logBox.isChecked(), clip=(lo, hi), bin=n,
                                  binning=w.binModeBox.currentData(), pixel_size=size)
        self.shown = out
        kx, ky = out.kx, out.ky
        dkx = float(kx[1] - kx[0]) if len(kx) > 1 else 1.0
        dky = float(ky[1] - ky[0]) if len(ky) > 1 else 1.0
        im = w.image
        im.set_data(out.image)
        im.set_cmap("gray")
        im.set_clim(0, 1)
        im.set_extent((kx[0] - dkx / 2, kx[-1] + dkx / 2, ky[-1] + dky / 2, ky[0] - dky / 2))
        w.zoom.setFull((kx[0] - dkx / 2, kx[-1] + dkx / 2), (ky[-1] + dky / 2, ky[0] - dky / 2))
        w.ax.set_aspect("equal", adjustable="box")          # the frequency axes to the same scale
        w.ax.set_xlabel(f"kx ({self.kunits})")
        w.ax.set_ylabel(f"ky ({self.kunits})")
        w.marker.set_data([], [])
        w.canvas.draw_idle()

    # ------------------------------------------------------------------ read-out and export
    def readout(self, kx: float, ky: float) -> str:
        """Frequency, spacing and angle of the point (kx, ky) of the FFT, as text."""
        k = float(np.hypot(kx, ky))
        angle = float(np.degrees(np.arctan2(ky, kx)))
        d = f"{1.0 / k:.4g} {self.dunits}" if k > 0 else "-"
        return f"kx = {kx:.4g}, ky = {ky:.4g} {self.kunits};  |k| = {k:.4g};  d = {d};  angle = {angle:.1f}\N{DEGREE SIGN}"

    def _onClick(self, event) -> None:
        if event.inaxes is not self.window.ax or event.xdata is None or event.button != 1:
            return
        self.window.marker.set_data([event.xdata], [event.ydata])
        self.window.info.setText(self.readout(float(event.xdata), float(event.ydata)))
        self.window.canvas.draw_idle()

    def save(self, kind: str = "png", path: Any = None) -> Optional[str]:
        """Save the picture shown (``png``) or the complex FFT array, centred and before binning (``npy``).
        Without *path* the file dialog asks; returns the path or None."""
        kind = "npy" if kind == "npy" else "png"
        if path is None:
            import os
            start = os.path.join(os.getcwd(), f"fft_{self.id}.{kind}")
            flt = "NumPy array (*.npy)" if kind == "npy" else "PNG image (*.png)"
            path, _ = qtw.QFileDialog.getSaveFileName(self.window, "Save FFT", start, flt)
            if not path:
                return None
        path = str(path)
        if not path.lower().endswith("." + kind):
            path += "." + kind

        def write() -> None:
            if kind == "npy":
                np.save(path, self.F)
            else:
                self.window.fig.savefig(path, facecolor=self.window.fig.get_facecolor(), dpi=150)
        return path if saved(self.app, self.window, write) else None

    # ------------------------------------------------------------------ drawing and closing
    def drawnFrom(self, event) -> None:
        """The rectangle was just started by the press *event*: when the button is released, a click makes a
        default square, a small drag the smallest region, and the FFT window opens."""
        self._click = np.array([event.xdata, event.ydata], float)
        self._release_cid = self.fig.canvas.mpl_connect("button_release_event", self._released)

    def _released(self, event) -> None:
        if self._release_cid is not None:
            self.fig.canvas.mpl_disconnect(self._release_cid)
            self._release_cid = None
        if self._closing:
            return
        self._drawing = False
        if self._click is not None and float(np.max(self.rect.size)) < 2.0:          # a click, not a drag
            side = float(max(MIN_SIZE, min(self.shape) // 2))
            self.rect.center = self._click.copy()
            self.rect.size = np.array([side, side])
        self._clamp()
        self.rect._update_artists()
        self.rect.canvas.draw_idle()
        self.refresh()
        self.window.show()
        self.window.raise_()

    def close(self) -> None:
        """Remove the rectangle and close the FFT window."""
        if self._closing:
            return
        self._closing = True
        if self._release_cid is not None:
            self.fig.canvas.mpl_disconnect(self._release_cid)
            self._release_cid = None
        try:
            self.window.closed.disconnect(self.close)
        except TypeError:
            pass
        self.rect.remove()
        self.window.close()
        if getattr(self.fig, "fftTool", None) is self:
            self.fig.fftTool = None


def _startFFT(self, id, event) -> None:
    fig = self.Fig[id]
    if getattr(fig, "fftTool", None) is not None:
        fig.fftTool.close()                     # one FFT per image: this one replaces it
    start = np.array([event.xdata, event.ydata], float)
    tool = FFTTool(self, id, start, (0.0, 0.0), drawing=True)
    tool.drawnFrom(event)
    tool.rect.startDrag(event, "resize_2")


def armFFT(self, id) -> bool:
    """Wait for a press on image window *id*; the drag from there draws the region."""
    return arm(self, id, _startFFT)


def _arm(self, id) -> None:
    armFFT(self, id)


def connectFFTShortcut(self) -> None:
    """**Ctrl+F** (Cmd+F on macOS) in any image or diffraction window arms the FFT-of-region tool on that image,
    as **FFT of Region** in its right-click menu does; called once from ``slotsSignals``."""
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is None:
            continue
        shortcut = qtw.QShortcut(qtg.QKeySequence("Ctrl+F"), fig)
        shortcut.setContext(qtc.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(lambda _id=id: _arm(self, _id))
        fig.fftShortcut = shortcut
