"""Line profile tool: draw a line on an image, read the intensity along it in its own window.

Right-click an image > **Line profile**, then drag on the image to draw the line (a click makes a default
horizontal line).  The profile window shows the mean intensity across the line's width against distance along
it, updating as the line is moved or the image changes.

* **+ / -** (also = / _), without Ctrl, change the width by one pixel; there is no limit.  Ctrl with
  the same keys still zooms the image.
* Dragging an end moves that end; **Shift** snaps the line to multiples of 45°.  Dragging the line or its
  band moves the whole line.  The line is never shorter than a pixel.
* The distance is calibrated (nm, mrad, ...) when the dataset has a scale; the box in the profile window
  switches to pixels.
* The window copies the profile (tab-separated, for a spreadsheet) or saves it as CSV or NumPy ``.npy``.
* Closing the profile window removes the line.  One line per image window.  Not available on the line plot
  that replaces a one-probe-position-wide real-space image, nor on the import preview and the colour wheel.

The maths is in :mod:`quant4d.callbacks.compute.profile`; the line is
:class:`~quant4d.annotationsClasses.interactiveProfileLine.ProfileLine`.  Orientation (flips, rotation of the
view) is a display transform, so the line, drawn in data coordinates, turns with the image and the profile
is unchanged.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import numpy as np
from matplotlib.backend_bases import MouseButton
from matplotlib.backend_tools import Cursors
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from ..annotationsClasses.interactiveLine import InteractiveLine
from ..annotationsClasses.interactiveProfileLine import ProfileLine
from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
from . import compute
from .signals import slot
from .utils import saved

__all__ = ["toolImage", "axisScale", "arm", "armLineProfile", "disarm", "LineProfileTool", "ProfileWindow",
           "addToolActions", "refreshTools", "closeTools"]

EXCLUDED = ("Preview", "ColorWheel")        # not images of the dataset
_LINE = "#4fc3f7"
_TEXT = "#d0d0d0"
_LINE_COLOR = "r"


# ---------------------------------------------------------------------------
# What the tools can work on
# ---------------------------------------------------------------------------
def toolImage(self, id) -> Optional[np.ndarray]:
    """The 2-D image of window *id* the tools work on (the data, not the display scaling), or None."""
    from .line_scan import isLineScan
    if id in EXCLUDED or id not in self.Fig:
        return None
    fig = self.Fig[id]
    if fig is None or fig.Image is None:
        return None
    img = np.asarray(fig.Image)
    if img.ndim != 2 or img.size == 0 or isLineScan(img):
        return None
    return img


def axisScale(self, id) -> tuple[float, str]:
    """``(pixel size, units)`` of window *id*'s image: the scale bar's, ``(1.0, "px")`` when not calibrated.
    The units are as shown to the user (``Å``, ``µm``), not the codes stored in files (``A``, ``um``)."""
    from .scale_bar import diffractionScale, realScale
    from .scan_step import _text
    fig = self.Fig[id]
    scale = diffractionScale(self) if fig.space == "Diffraction" else realScale(self)
    return (scale[0], _text(scale[1])) if scale is not None else (1.0, "px")


# ---------------------------------------------------------------------------
# The profile window
# ---------------------------------------------------------------------------
class ProfileWindow(qtw.QWidget):
    """The window with the profile plot, the width box, the units box and the export buttons."""
    closed = qtc.pyqtSignal()

    def __init__(self, title: str):
        super().__init__(None, qtc.Qt.WindowType.Window)
        from .shortcuts import closeOnCtrlW, toolKeys
        closeOnCtrlW(self)
        self.setWindowTitle(title)
        self.resize(560, 400)
        layout = qtw.QVBoxLayout(self)
        self.fig = Figure(figsize=(5.6, 3.4))
        self.fig.set_facecolor("black")
        self.ax = self.fig.add_axes((0.12, 0.16, 0.85, 0.78))
        self.ax.set_facecolor("black")
        for side in self.ax.spines.values():
            side.set_color(_TEXT)
        self.ax.tick_params(colors=_TEXT, labelsize=8)
        self.ax.xaxis.label.set_color(_TEXT)
        self.ax.yaxis.label.set_color(_TEXT)
        self.ax.set_ylabel("Intensity")
        (self.curve,) = self.ax.plot([], [], color=_LINE, lw=1.2)
        self.canvas = FigureCanvas(self.fig)
        self.canvas.setToolTip("Wheel: zoom along the line.  Drag: pan.  Ctrl+drag: scale the axes "
                               "(right / up: in).  Double-click or Home: whole profile.")
        # the window opens with the plot focused, so + / - change the width (not typed into the box)
        self.canvas.setFocusPolicy(qtc.Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self.canvas, 1)
        from .plot_zoom import PlotZoom
        self.zoom = PlotZoom(self.ax, self.canvas, lock_y=True)
        toolKeys(self, self.zoom.reset)

        row = qtw.QHBoxLayout()
        row.addWidget(qtw.QLabel("Width"))
        self.widthBox = qtw.QSpinBox()
        self.widthBox.setRange(1, 1_000_000)
        self.widthBox.setSuffix(" px")
        self.widthBox.setToolTip("Pixels averaged across the line.  + / - change it too (Ctrl+ / Ctrl- zoom).")
        row.addWidget(self.widthBox)
        self.unitsBox = qtw.QCheckBox("Calibrated")
        self.unitsBox.setChecked(True)
        self.unitsBox.setToolTip("Distance in the calibrated units (off: pixels)")
        row.addWidget(self.unitsBox)
        row.addStretch(1)
        self.copyButton = qtw.QPushButton("Copy")
        self.copyButton.setToolTip("Copy the profile to the clipboard (tab-separated)")
        self.csvButton = qtw.QPushButton("CSV...")
        self.npyButton = qtw.QPushButton("NPY...")
        for b in (self.copyButton, self.csvButton, self.npyButton):
            row.addWidget(b)
        layout.addLayout(row)
        self.info = qtw.QLabel()
        layout.addWidget(self.info)

        shortcut = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), self)
        shortcut.setContext(qtc.Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(slot(self.close))
        self._esc = shortcut
        # + / - (also = / _) change the width here too, as on the image
        self._widthKeys = []
        for key, step in (("+", 1), ("=", 1), ("-", -1), ("_", -1)):
            sc = qtw.QShortcut(qtg.QKeySequence(key), self)
            sc.setContext(qtc.Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(lambda step=step: self.widthBox.stepBy(step))
            self._widthKeys.append(sc)
        # the width box steps on + / - too (it takes a whole number: they are never typed)
        self.widthBox.installEventFilter(self)
        self.setFocusProxy(self.canvas)

    _STEP_KEYS = {qtc.Qt.Key.Key_Plus: 1, qtc.Qt.Key.Key_Equal: 1,
                  qtc.Qt.Key.Key_Minus: -1, qtc.Qt.Key.Key_Underscore: -1}

    def eventFilter(self, obj, event):          # noqa: N802 (Qt)
        """+ / - in the width box step it (a line edit would otherwise take them as text)."""
        if obj is self.widthBox and event.type() in (qtc.QEvent.Type.ShortcutOverride, qtc.QEvent.Type.KeyPress):
            step = self._STEP_KEYS.get(event.key())
            if step is not None and not (event.modifiers() & qtc.Qt.KeyboardModifier.ControlModifier):
                if event.type() == qtc.QEvent.Type.KeyPress:
                    self.widthBox.stepBy(step)
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def setWidth(self, width: int) -> None:
        old = self.widthBox.blockSignals(True)
        self.widthBox.setValue(int(width))
        self.widthBox.blockSignals(old)

    def setProfile(self, x, y, xlabel: str, info: str) -> None:
        x = np.asarray(x, float)
        y = np.asarray(y, float)
        self.curve.set_data(x, y)
        self.curve.set_marker("o" if len(x) == 1 else "None")
        self.ax.set_xlabel(xlabel)
        if len(x) == 1:
            xlim = (x[0] - 0.5, x[0] + 0.5)
        else:
            xlim = (float(x.min()), float(x.max()))
        ylim = self.ax.get_ylim()
        finite = y[np.isfinite(y)]
        if finite.size:
            lo, hi = float(finite.min()), float(finite.max())
            pad = 0.05 * (hi - lo) if hi > lo else max(abs(hi) * 0.05, 0.5)
            ylim = (lo - pad, hi + pad)
        self.zoom.setFull(xlim, ylim)          # the whole profile, or the user's zoom kept
        self.info.setText(info)
        self.canvas.draw_idle()

    def closeEvent(self, a0) -> None:
        self.closed.emit()
        super().closeEvent(a0)


# ---------------------------------------------------------------------------
# The tool: line + window + export
# ---------------------------------------------------------------------------
class LineProfileTool(qtc.QObject):
    """The line on one image window and its profile window."""

    def __init__(self, app, id, ends, width: int = 1):
        super().__init__()
        self.app = app
        self.id = id
        self.fig = app.Fig[id]
        image = toolImage(app, id)
        assert image is not None
        self.shape = image.shape
        self.x = np.zeros(1)
        self.y = np.zeros(1)
        self.xlabel = "Distance (px)"
        self._closing = False
        self._fromClick = False

        self.line = ProfileLine(self.fig.ax, ends, color=_LINE_COLOR, width=width, selected=True)
        self.line.connect()
        self.window = ProfileWindow(f"Line profile - {self.fig.name}")
        self.window.setWidth(width)

        self.line.updateLine.connect(self.refresh)
        self.line.widthChanged.connect(self.window.setWidth)
        self.window.widthBox.valueChanged.connect(self._setWidth)
        self.window.unitsBox.toggled.connect(self.refresh)
        self.window.closed.connect(self.close)
        self.window.copyButton.clicked.connect(slot(self.copy))
        self.window.csvButton.clicked.connect(slot(self.save, "csv"))
        self.window.npyButton.clicked.connect(slot(self.save, "npy"))
        self.fig.lineTool = self
        self.refresh()

    # ------------------------------------------------------------------ profile
    def _setWidth(self, value: int) -> None:
        self.line.width = value

    def refresh(self, *_) -> None:
        """Recompute the profile from the image as it is now (or end the tool if the image is gone or resized)."""
        if self._closing:
            return
        image = toolImage(self.app, self.id)
        if image is None or image.shape != self.shape:
            self.close()
            return
        ends = self.line.ends
        px, y = compute.line_profile(image, ends[0], ends[1], self.line.width)
        size, units = axisScale(self.app, self.id)
        calibrated_possible = units != "px"
        self.window.unitsBox.setEnabled(calibrated_possible)
        use = calibrated_possible and self.window.unitsBox.isChecked()
        self.x = px * size if use else px
        self.y = y
        self.xlabel = f"Distance ({units})" if use else "Distance (px)"
        length = self.line.length
        self.window.setProfile(self.x, self.y, self.xlabel,
                               f"Width {self.line.width} px, length {length:.1f} px"
                               + (f" = {length * size:.4g} {units}" if use else ""))

    # ------------------------------------------------------------------ export
    def comments(self) -> list:
        (x0, y0), (x1, y1) = self.line.ends
        return [f"Quant4D line profile of {self.fig.name}",
                f"line from (x, y) = ({x0:.3f}, {y0:.3f}) to ({x1:.3f}, {y1:.3f}) pixels, 0-based",
                f"width {self.line.width} px, mean across the width; zero outside the image"]

    def copy(self) -> str:
        """Copy the profile to the clipboard (header row, then tab-separated values); returns the text."""
        text = compute.profile_text(self.x, self.y, self.xlabel, "Intensity", sep="\t")
        clipboard = qtw.QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        return text

    def save(self, kind: str = "csv", path: Any = None) -> Optional[str]:
        """Save as CSV (with the line's end points and width in comment lines) or NumPy ``.npy`` (an N x 2
        array of distance, intensity).  Without *path* the file dialog asks; returns the path or None."""
        kind = "npy" if kind == "npy" else "csv"
        if path is None:
            start = os.path.join(os.getcwd(), f"line_profile_{self.id}.{kind}")
            flt = "NumPy array (*.npy)" if kind == "npy" else "CSV (*.csv)"
            path, _ = qtw.QFileDialog.getSaveFileName(self.window, "Save line profile", start, flt)
            if not path:
                return None
        path = str(path)
        if not path.lower().endswith("." + kind):
            path += "." + kind

        def write() -> None:
            compute.save_profile(path, self.x, self.y, self.xlabel, "Intensity", self.comments())
        return path if saved(self.app, self.window, write) else None

    # ------------------------------------------------------------------ drawing and closing
    def drawnFrom(self, event) -> None:
        """The line was just started by the press *event*: a release without a drag makes a default line."""
        self._fromClick = True
        self._click = np.array([event.xdata, event.ydata], float)
        self.line.finished.connect(self._drawn)

    def _drawn(self) -> None:
        if self._fromClick and self.line.length <= 1.0 + 1e-9:
            half = max(4.0, self.shape[1] / 8.0)
            self.line.set_ends([self._click - [half, 0.0], self._click + [half, 0.0]])
        self._fromClick = False
        self.line.finished.disconnect(self._drawn)
        self.window.show()
        self.window.raise_()
        self.window.canvas.setFocus(qtc.Qt.FocusReason.OtherFocusReason)    # + / - step the width at once

    def close(self) -> None:
        """Remove the line and close the profile window."""
        if self._closing:
            return
        self._closing = True
        try:
            self.window.closed.disconnect(self.close)
        except TypeError:
            pass
        self.line.remove()
        self.window.close()
        if getattr(self.fig, "lineTool", None) is self:
            self.fig.lineTool = None


# ---------------------------------------------------------------------------
# Drawing a new line
# ---------------------------------------------------------------------------
def disarm(self) -> None:
    """Stop waiting for the press that starts a line."""
    state = getattr(self, "_toolArm", None)
    self._toolArm = None
    if state is not None:
        canvas = self.Fig[state["id"]].canvas
        for cid in state["cids"]:
            canvas.mpl_disconnect(cid)
        canvas.set_cursor(Cursors.POINTER)


def arm(self, id, start) -> bool:
    """Wait for a left press inside image window *id*, then call ``start(app, id, event)`` (which creates the tool
    and starts dragging it).  False if the image takes no tools (nothing loaded, a line plot, the preview).
    Esc, or a press that cannot start a tool (another annotation is being dragged), ends the wait."""
    disarm(self)
    if toolImage(self, id) is None:
        return False
    canvas = self.Fig[id].canvas
    state = {"id": id, "cids": []}
    state["cids"].append(canvas.mpl_connect("button_press_event", lambda e: _armedPress(self, state, e, start)))
    state["cids"].append(canvas.mpl_connect(
        "key_press_event", lambda e: disarm(self) if (e.key or "") == "escape" else None))
    canvas.set_cursor(Cursors.SELECT_REGION)
    self._toolArm = state
    return True


def _armedPress(self, state, event, start) -> None:
    fig = self.Fig[state["id"]]
    if (event.button != MouseButton.LEFT or event.inaxes is not fig.ax or event.xdata is None
            or getattr(event, "dblclick", False)):
        return
    disarm(self)
    if toolImage(self, state["id"]) is None or InteractiveLine.lock is not None \
            or InteractiveRectangle.lock is not None:
        return
    start(self, state["id"], event)


def _startLine(self, id, event) -> None:
    fig = self.Fig[id]
    if getattr(fig, "lineTool", None) is not None:
        fig.lineTool.close()                    # one line per image: this one replaces it
    start = np.array([event.xdata, event.ydata], float)
    tool = LineProfileTool(self, id, [start, start.copy()])
    tool.drawnFrom(event)
    tool.line.startDrag(event, 1)


def armLineProfile(self, id) -> bool:
    """Wait for a press on image window *id*; the drag from there draws the line."""
    return arm(self, id, _startLine)


def connectProfileShortcut(self) -> None:
    """**Ctrl+L** (Cmd+L on macOS) in any image or diffraction window arms the line profile on that
    image, as **Line Profile** in its right-click menu does, and **Ctrl+M** the measuring line
    (**Measure**); called once from ``slotsSignals``."""
    from .measure_tools import armMeasure  # noqa: E402
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is None:
            continue
        shortcut = qtw.QShortcut(qtg.QKeySequence("Ctrl+L"), fig)
        shortcut.setContext(qtc.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(slot(armLineProfile, self, id))
        fig.profileShortcut = shortcut
        shortcut = qtw.QShortcut(qtg.QKeySequence("Ctrl+M"), fig)
        shortcut.setContext(qtc.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(slot(armMeasure, self, id))
        fig.measureShortcut = shortcut


# ---------------------------------------------------------------------------
# Hooks used by the rest of the app
# ---------------------------------------------------------------------------
def addToolActions(self, id, menu) -> None:
    """The tool entries of the image's right-click menu."""
    from .fft_tools import armFFT  # noqa: E402
    menu.addSeparator()
    enabled = toolImage(self, id) is not None
    action = menu.addAction("Line Profile")
    assert action is not None
    action.setEnabled(enabled)
    action.setToolTip("Draw a line on the image and plot the intensity along it (+/- change its width)")
    action.setShortcut(qtg.QKeySequence("Ctrl+L"))          # shown in the menu (the window's shortcut acts)
    action.triggered.connect(lambda *_: armLineProfile(self, id))
    action = menu.addAction("FFT of Region")
    assert action is not None
    action.setEnabled(enabled)
    action.setToolTip("Draw a rectangle on the image and show the FFT of what is inside it")
    action.setShortcut(qtg.QKeySequence("Ctrl+F"))
    action.triggered.connect(lambda *_: armFFT(self, id))
    from .measure_tools import armMeasure, armRegionStats  # noqa: E402
    action = menu.addAction("Measure")
    assert action is not None
    action.setEnabled(enabled)
    action.setToolTip("Draw a line on the image: its length (calibrated), direction and, in mrad, the lattice spacing")
    action.setShortcut(qtg.QKeySequence("Ctrl+M"))
    action.triggered.connect(lambda *_: armMeasure(self, id))
    action = menu.addAction("Region Statistics")
    assert action is not None
    action.setEnabled(enabled)
    action.setToolTip("Draw a rectangle on the image: pixel count, area, sum, mean, std, median, min and max inside it")
    action.triggered.connect(lambda *_: armRegionStats(self, id))


def _tools(fig) -> list:
    return [t for t in (getattr(fig, name, None) for name in ("lineTool", "fftTool", "measureTool", "statsTool"))
            if t is not None]


def refreshTools(self, id) -> None:
    """Window *id*'s image changed: update its tools (they end if the image went or changed size)."""
    fig = self.Fig[id] if id in self.Fig else None
    if fig is None:
        return
    for tool in _tools(fig):
        tool.refresh()


def showToolWindows(self, shown: bool) -> None:
    """Hide the line profile, FFT and measurement windows (Hide All, the Import window opening), or
    bring back the ones hidden that way."""
    for fig in list(self.Fig.values()):
        for tool in _tools(fig) if fig is not None else ():
            w = tool.window
            if not shown and w.isVisible():
                w._hiddenWithAll = True
                w.hide()
            elif shown and getattr(w, "_hiddenWithAll", False):
                w._hiddenWithAll = False
                w.show()
    w = self.beamFitWindow                      # the beam-position maps, not on an image window
    if w is not None and not shown and w.isVisible():
        w._hiddenWithAll = True
        w.hide()
    elif w is not None and shown and getattr(w, "_hiddenWithAll", False):
        w._hiddenWithAll = False
        w.show()


def closeTools(self) -> None:
    """End every tool (a dataset is being unloaded)."""
    disarm(self)
    for fig in list(self.Fig.values()):
        if fig is None:
            continue
        for tool in _tools(fig):
            tool.close()
    if self.beamFitWindow is not None:
        self.beamFitWindow.close()
