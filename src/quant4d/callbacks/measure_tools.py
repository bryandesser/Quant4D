"""Measure and Region Statistics: two more tools of the image windows' right-click menu.

* **Measure**: drag a line on the image; a small window gives its length (pixels and calibrated
  units), its direction, the change in x and y and, on a diffraction pattern in mrad, the lattice
  spacing a reflection that far from the centre comes from (d = λ/θ).  Dragging an end moves it;
  **Shift** snaps the line to multiples of 45°.
* **Region Statistics**: drag a rectangle (it can be moved, resized and turned); the window gives
  the number of pixels, the area, and the sum, mean, standard deviation, median, minimum and
  maximum of the image inside it.  The values follow the image as it changes.

Both windows copy their table to the clipboard (tab-separated) or save it as CSV.  Closing the
window removes the line or rectangle; one of each per image window.  The maths is in
:mod:`quant4d.callbacks.compute.measure`.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import numpy as np
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from ..annotationsClasses.interactiveProfileLine import ProfileLine
from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
from . import compute
from .profile_tools import arm, axisScale, toolImage
from .signals import slot
from .utils import saved

__all__ = ["MeasureTool", "RegionStatsTool", "armMeasure", "armRegionStats", "MeasureWindow"]

_COLOR = "#ffd54f"


def _g(v) -> str:
    return f"{v:.6g}" if isinstance(v, float) else str(v)


class MeasureWindow(qtw.QWidget):
    """A two-column table (quantity, value) with Copy and CSV buttons."""
    closed = qtc.pyqtSignal()

    def __init__(self, title: str):
        super().__init__(None, qtc.Qt.WindowType.Window)
        from .shortcuts import closeOnCtrlW, toolKeys
        closeOnCtrlW(self)
        toolKeys(self)
        self.setWindowTitle(title)
        self.resize(360, 300)
        layout = qtw.QVBoxLayout(self)
        self.table = qtw.QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Quantity", "Value"])
        rows, columns = self.table.verticalHeader(), self.table.horizontalHeader()
        assert rows is not None and columns is not None
        rows.setVisible(False)
        columns.setStretchLastSection(True)
        self.table.setEditTriggers(qtw.QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        row = qtw.QHBoxLayout()
        row.addStretch(1)
        self.copyButton = qtw.QPushButton("Copy")
        self.copyButton.setToolTip("Copy the table to the clipboard (tab-separated)")
        self.csvButton = qtw.QPushButton("CSV...")
        row.addWidget(self.copyButton)
        row.addWidget(self.csvButton)
        layout.addLayout(row)
        shortcut = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), self)
        shortcut.activated.connect(slot(self.close))
        self._esc = shortcut

    def setRows(self, rows) -> None:
        self.table.setRowCount(len(rows))
        for i, (name, value) in enumerate(rows):
            self.table.setItem(i, 0, qtw.QTableWidgetItem(name))
            self.table.setItem(i, 1, qtw.QTableWidgetItem(_g(value)))

    def closeEvent(self, a0) -> None:
        self.closed.emit()
        super().closeEvent(a0)


class _Tool(qtc.QObject):
    """What the two tools share: the window, export and closing."""
    attr = ""
    kind = ""

    def _setup(self, app, id) -> None:
        self.app, self.id = app, id
        self.fig = app.Fig[id]
        image = toolImage(app, id)
        assert image is not None
        self.shape = image.shape
        self.rows: list = []
        self._closing = False
        self.window = MeasureWindow(f"{self.kind} - {self.fig.name}")
        self.window.closed.connect(self.close)
        self.window.copyButton.clicked.connect(slot(self.copy))
        self.window.csvButton.clicked.connect(slot(self.save))

    def copy(self) -> str:
        text = compute.stats_text(self.rows, sep="\t")
        clipboard = qtw.QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        return text

    def save(self, path: Any = None) -> Optional[str]:
        if path is None:
            start = os.path.join(os.getcwd(), f"{self.kind.lower().replace(' ', '_')}_{self.id}.csv")
            path, _ = qtw.QFileDialog.getSaveFileName(self.window, f"Save {self.kind}", start, "CSV (*.csv)")
            if not path:
                return None
        path = str(path)
        if not path.lower().endswith(".csv"):
            path += ".csv"

        def write() -> None:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(f"# Quant4D {self.kind.lower()} of {self.fig.name}\n")
                f.write(compute.stats_text(self.rows, sep=","))
        return path if saved(self.app, self.window, write) else None

    def _image(self):
        image = toolImage(self.app, self.id)
        if image is None or image.shape != self.shape:
            self.close()
            return None
        return image

    def _show(self) -> None:
        self.window.show()
        self.window.raise_()

    def _removeArtist(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            self.window.closed.disconnect(self.close)
        except TypeError:
            pass
        self._removeArtist()
        self.window.close()
        if getattr(self.fig, self.attr, None) is self:
            setattr(self.fig, self.attr, None)


class MeasureTool(_Tool):
    """A line on one image window and the window with its length and direction."""
    attr = "measureTool"
    kind = "Measurement"

    def __init__(self, app, id, ends):
        super().__init__()
        self._setup(app, id)
        self.result: dict = {}
        self.line = ProfileLine(self.fig.ax, ends, color=_COLOR, width=1, selected=True)
        self.line.connect()
        self.line.updateLine.connect(self.refresh)
        setattr(self.fig, self.attr, self)
        self.refresh()

    def refresh(self, *_) -> None:
        if self._closing or self._image() is None:
            return
        (x0, y0), (x1, y1) = self.line.ends
        size, units = axisScale(self.app, self.id)
        kV = getattr(self.app.D, "kV", None) if self.app.D is not None else None
        r = self.result = compute.measure_line((x0, y0), (x1, y1), size, units, kV)
        rows = [("Start x, y (px)", f"{x0:.2f}, {y0:.2f}"), ("End x, y (px)", f"{x1:.2f}, {y1:.2f}"),
                ("Δx (px)", r["dx"]), ("Δy (px)", r["dy"]), ("Length (px)", r["length_px"])]
        if "length" in r:
            rows.append((f"Length ({units})", r["length"]))
            rows.append((f"Δx, Δy ({units})", f"{r['dx'] * size:.6g}, {r['dy'] * size:.6g}"))
        rows.append(("Angle (°, from +x towards +y)", r["angle_deg"]))
        if "d_A" in r:
            rows.append(("d = λ/θ (Å)", r["d_A"]))
        self.rows = rows
        self.window.setRows(rows)

    def drawnFrom(self, event) -> None:
        self._click = np.array([event.xdata, event.ydata], float)
        self.line.finished.connect(self._drawn)

    def _drawn(self) -> None:
        self.line.finished.disconnect(self._drawn)
        if self.line.length <= 1.0 + 1e-9:             # a click: a default line to adjust
            half = max(4.0, self.shape[1] / 8.0)
            self.line.set_ends([self._click - [half, 0.0], self._click + [half, 0.0]])
        self._show()

    def _removeArtist(self) -> None:
        self.line.remove()


class RegionStatsTool(_Tool):
    """A rectangle on one image window and the window with the statistics inside it."""
    attr = "statsTool"
    kind = "Region statistics"

    def __init__(self, app, id, center, size, rotation: float = 0.0, drawing: bool = False):
        super().__init__()
        self._setup(app, id)
        self.stats: dict = {}
        self._drawing = drawing
        self._pending = False
        self._release_cid = None
        self._click = None
        self.rect = InteractiveRectangle(self.fig.ax, center, size, color=_COLOR, interactions="all",
                                         rotation=rotation)
        self.rect.connect()
        self.rect.updateRect.connect(self.schedule)
        setattr(self.fig, self.attr, self)
        if not drawing:
            self.refresh()
            self._show()

    def schedule(self, *_) -> None:
        if self._pending or self._closing:
            return
        self._pending = True
        qtc.QTimer.singleShot(0, self._run)

    def _run(self) -> None:
        self._pending = False
        if not self._closing:
            self.refresh()

    def refresh(self, *_) -> None:
        if self._closing or self._drawing:
            return
        image = self._image()
        if image is None:
            return
        mask = compute.rect_mask(image.shape, self.rect.center, self.rect.size, self.rect.rotation)
        s = self.stats = compute.region_stats(image, mask)
        size, units = axisScale(self.app, self.id)
        cx, cy = self.rect.center
        w, h = np.abs(self.rect.size)
        rows = [("Centre x, y (px)", f"{cx:.2f}, {cy:.2f}"), ("Width × height (px)", f"{w:.2f} × {h:.2f}"),
                ("Rotation (°)", float(self.rect.rotation)), ("Pixels", s["pixels"])]
        if units != "px":
            rows.append((f"Area ({units}²)", s["pixels"] * size * size))
        rows += [(name.capitalize(), s[name]) for name in compute.STAT_NAMES if name != "pixels"]
        self.rows = rows
        self.window.setRows(rows)

    def drawnFrom(self, event) -> None:
        self._click = np.array([event.xdata, event.ydata], float)
        self._release_cid = self.fig.canvas.mpl_connect("button_release_event", self._released)

    def _released(self, event) -> None:
        if self._release_cid is not None:
            self.fig.canvas.mpl_disconnect(self._release_cid)
            self._release_cid = None
        if self._closing:
            return
        self._drawing = False
        if self._click is not None and float(np.max(np.abs(self.rect.size))) < 2.0:      # a click
            side = float(max(2, min(self.shape) // 4))
            self.rect.center = self._click.copy()
            self.rect.size = np.array([side, side])
        self.rect._update_artists()
        self.rect.canvas.draw_idle()
        self.refresh()
        self._show()

    def _removeArtist(self) -> None:
        if self._release_cid is not None:
            self.fig.canvas.mpl_disconnect(self._release_cid)
            self._release_cid = None
        self.rect.remove()


def _startMeasure(self, id, event) -> None:
    fig = self.Fig[id]
    if getattr(fig, "measureTool", None) is not None:
        fig.measureTool.close()
    start = np.array([event.xdata, event.ydata], float)
    tool = MeasureTool(self, id, [start, start.copy()])
    tool.drawnFrom(event)
    tool.line.startDrag(event, 1)


def _startStats(self, id, event) -> None:
    fig = self.Fig[id]
    if getattr(fig, "statsTool", None) is not None:
        fig.statsTool.close()
    start = np.array([event.xdata, event.ydata], float)
    tool = RegionStatsTool(self, id, start, (0.0, 0.0), drawing=True)
    tool.drawnFrom(event)
    tool.rect.startDrag(event, "resize_2")


def armMeasure(self, id) -> bool:
    """Wait for a press on image window *id*; the drag from there draws the line to measure."""
    return arm(self, id, _startMeasure)


def armRegionStats(self, id) -> bool:
    """Wait for a press on image window *id*; the drag from there draws the region."""
    return arm(self, id, _startStats)
