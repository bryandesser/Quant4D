"""
Numbers for the real-space ROI (2026-12-17).

The Real-space controls row has an **Edit** button next to the shape list.  It flaps out a panel
underneath with every number of the ROI: its centre (a point: its position), its size (rectangle:
width and height; ellipse: axis 1 and axis 2, full lengths) and angle, a polygon's vertices, and a
**Calibrated units** tick box.  Without a scan step the box is greyed out, and a link opens the
scan step field (Settings > Windows > Real-space).

The point's Frame X / Y spin boxes are no longer shown (the flap has the position) but stay as the
point ROI's state, which the rest of the app reads.

Conventions (the same in the MATLAB version)
---------------------------------------------
* Units: frames (default) or, ticked, the scan step's units (nm, Å, ...): positions as the frame
  number times the step, so both versions show the same calibrated numbers (MATLAB's first frame is
  1, Python's 0; calibrated, both are 0).
* Sizes are measured between the outer **edges** of the frames covered: a rectangle over frames
  10 to 19 is 10 wide; calibrated, the field of view (frames × step).  A frame is inside when its
  centre is.
* Angle: degrees from the scan's +x towards +y, as the scan rotation of CoM/DPC (clockwise on
  the screen with y pointing down), shown 0 to 360.
"""
from __future__ import annotations

from typing import cast

import numpy as np
import PyQt5.QtCore as qtc
import PyQt5.QtWidgets as qtw

from .signals import signals_blocked
from .utils import clearNotChanged, tableNumber

_SIZE_NAMES = {"rectangle": ("Width", "Height"), "ellipse": ("Axis 1", "Axis 2")}
_SIGNALS = ("updateRect", "updateEllipse", "positionChanged", "updatePoly")


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------
def _spin(name, tip, angle=False):
    s = qtw.QDoubleSpinBox()
    s.setObjectName(name)
    s.setKeyboardTracking(False)            # apply a typed number when it is finished
    s.setButtonSymbols(qtw.QAbstractSpinBox.ButtonSymbols.NoButtons)
    s.setAlignment(cast(qtc.Qt.Alignment, qtc.Qt.AlignmentFlag.AlignRight | qtc.Qt.AlignmentFlag.AlignVCenter))
    s.setToolTip(tip)
    if angle:
        s.setRange(-720.0, 720.0)
        s.setDecimals(1)
        s.setSuffix("°")
        s.setWrapping(False)
    else:
        s.setRange(-1e9, 1e9)
        s.setDecimals(2)
    return s


def setup(self) -> None:
    """Add the Edit button to the Real-space row and the flap underneath."""
    row = self.findChild(qtw.QHBoxLayout, "RealSpaceRow")
    grid = self.RealSpacePanelGrid
    self.RoiEdit = qtw.QToolButton()
    self.RoiEdit.setObjectName("RoiEdit")
    self.RoiEdit.setText("Edit")
    self.RoiEdit.setCheckable(True)
    self.RoiEdit.setToolTip("Every number of the ROI: centre, size, angle, polygon vertices, units")
    row.insertWidget(row.indexOf(self.FrameY) + 1, self.RoiEdit)
    # a short read-only summary of the ROI between the list and Edit: (x, y), (h, w, θ) or (a₁, a₂, θ)
    self.RoiStatus = qtw.QLabel("")
    self.RoiStatus.setObjectName("RoiStatus")
    self.RoiStatus.setTextInteractionFlags(qtc.Qt.TextInteractionFlag.NoTextInteraction)
    font = self.RoiStatus.font()
    font.setPointSizeF(font.pointSizeF() * 0.9)
    self.RoiStatus.setFont(font)
    self.RoiStatus.setProperty("role", "subheading")       # the muted text colour
    self.RoiStatus.setMinimumWidth(0)
    self.RoiStatus.setSizePolicy(qtw.QSizePolicy.Policy.Ignored, qtw.QSizePolicy.Policy.Preferred)
    combo = self.RealROIShape
    combo.setToolTip("The real-space region whose diffraction patterns are combined:\n"
                     "Full Image: every scan position\n"
                     "Point: one position (x, y)\n"
                     "Ellipse: axis 1, axis 2 and angle; Rectangle: height, width and angle\n"
                     "Draw Polygon: click its vertices on the real-space image\n"
                     "From File: a mask image")
    at = row.indexOf(combo)
    row.setStretch(at, 0)                                    # the list only as wide as "Draw Polygon"
    combo.setFixedWidth(combo.fontMetrics().horizontalAdvance("Draw Polygon") + 36)
    combo.setSizePolicy(qtw.QSizePolicy.Policy.Fixed, combo.sizePolicy().verticalPolicy())   # (was Ignored: the row gave it no room)
    row.insertWidget(at + 2, self.RoiStatus, 1)              # after the list and its spacing
    # one height for the row: the list, Edit and the square invert / mask buttons (SQUARE_BUTTON)
    from ..gui.icons import SQUARE_BUTTON  # noqa: E402
    for w in (self.RealROIShape, self.RoiEdit):
        w.setFixedHeight(SQUARE_BUTTON)
    self.RoiEdit.setSizePolicy(qtw.QSizePolicy.Policy.Fixed, qtw.QSizePolicy.Policy.Fixed)
    row.setAlignment(qtc.Qt.AlignmentFlag.AlignVCenter)
    for w in (self.FrameXLabel, self.FrameX, self.FrameYLabel, self.FrameY):
        w.hide()                            # the point's position is in the flap

    # the flap
    flap = self.RoiEditFlap = qtw.QFrame()
    flap.setObjectName("RoiEditFlap")
    flap.setFrameShape(qtw.QFrame.Shape.StyledPanel)
    lay = qtw.QGridLayout(flap)
    lay.setContentsMargins(6, 4, 6, 4)
    self.RoiCalibrated = qtw.QCheckBox("Calibrated units")
    self.RoiCalibrated.setObjectName("RoiCalibrated")
    self.RoiCalibrated.setToolTip("Show the numbers in the scan step's units instead of frames")
    self.RoiUnitsNote = qtw.QLabel("")
    self.RoiUnitsNote.setTextFormat(qtc.Qt.TextFormat.RichText)
    self.RoiUnitsNote.setTextInteractionFlags(qtc.Qt.TextInteractionFlag.LinksAccessibleByMouse)
    self.RoiUnitsNote.linkActivated.connect(lambda *_: openScanStep(self))
    lay.addWidget(self.RoiCalibrated, 0, 0, 1, 2)
    lay.addWidget(self.RoiUnitsNote, 0, 2, 1, 2)
    self.RoiCxLabel, self.RoiCyLabel = qtw.QLabel("Centre X"), qtw.QLabel("Y")
    self.RoiCx = _spin("RoiCx", "X of the ROI's centre (a point: its position)")
    self.RoiCy = _spin("RoiCy", "Y of the ROI's centre")
    self.RoiWLabel, self.RoiHLabel = qtw.QLabel("Width"), qtw.QLabel("Height")
    self.RoiW = _spin("RoiW", "Width of the ROI (between the outer edges of the frames it covers)")
    self.RoiH = _spin("RoiH", "Height of the ROI")
    self.RoiAngleLabel = qtw.QLabel("Angle")
    self.RoiAngle = _spin("RoiAngle", "Angle: degrees from +x towards +y, as the scan rotation", angle=True)
    for r, (la, wa, lb, wb) in enumerate(((self.RoiCxLabel, self.RoiCx, self.RoiCyLabel, self.RoiCy),
                                          (self.RoiWLabel, self.RoiW, self.RoiHLabel, self.RoiH)), start=1):
        lay.addWidget(la, r, 0)
        lay.addWidget(wa, r, 1)
        lay.addWidget(lb, r, 2)
        lay.addWidget(wb, r, 3)
    lay.addWidget(self.RoiAngleLabel, 3, 0)
    lay.addWidget(self.RoiAngle, 3, 1)
    self.RoiVertices = qtw.QTableWidget(0, 2)
    self.RoiVertices.setObjectName("RoiVertices")
    self.RoiVertices.setHorizontalHeaderLabels(["X", "Y"])
    header = self.RoiVertices.horizontalHeader()
    if header is not None:
        header.setSectionResizeMode(qtw.QHeaderView.ResizeMode.Stretch)
    self.RoiVertices.setMaximumHeight(130)
    self.RoiVertices.setToolTip("The polygon's vertices: edit a number to move one")
    lay.addWidget(self.RoiVertices, 4, 0, 1, 4)
    self.RoiNoNumbers = qtw.QLabel("This ROI has no numbers to edit.")
    lay.addWidget(self.RoiNoNumbers, 5, 0, 1, 4)
    lay.setColumnStretch(1, 1)
    lay.setColumnStretch(3, 1)
    grid.addWidget(flap, 1, 0, 1, 4)
    flap.hide()

    # the panel takes only the height it needs, flap open or closed (it used to keep the open flap's
    # height after Edit was released, the extra space left empty)
    m = grid.contentsMargins()                     # little above and below the row: the panel title is enough
    grid.setContentsMargins(m.left(), 2, m.right(), 2)
    policy = self.RealSpacePanel.sizePolicy()
    policy.setVerticalPolicy(qtw.QSizePolicy.Policy.Fixed)
    self.RealSpacePanel.setSizePolicy(policy)
    self.RoiEdit.toggled.connect(lambda on: _toggleFlap(self, on))
    self.RoiCalibrated.toggled.connect(lambda *_: refresh(self))
    for s, which in ((self.RoiCx, "centre"), (self.RoiCy, "centre"), (self.RoiW, "size"),
                     (self.RoiH, "size"), (self.RoiAngle, "angle")):
        s.valueChanged.connect(lambda *_, w=which: apply(self, w))
    self.RoiVertices.itemChanged.connect(lambda *_: apply(self, "vertices"))
    refresh(self)


def _toggleFlap(self, on: bool) -> None:
    """Show or hide the flap; the main window grows by its height and gives it back when it closes."""
    before = self.RealSpacePanel.sizeHint().height()
    self.RoiEditFlap.setVisible(on)
    refresh(self)
    self.RealSpacePanel.updateGeometry()
    change = self.RealSpacePanel.sizeHint().height() - before
    if change and not self.isMaximized() and not self.isFullScreen():
        self.resize(self.width(), max(self.minimumSizeHint().height(), self.height() + change))


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def openScanStep(self) -> None:
    """The scan step field: Settings (shown if closed) > Windows > Real-space, the field focused."""
    sw = self.SettingsWindow
    sw.show()
    sw.raise_()
    sw.activateWindow()
    sw.SettingsTabGroup.setCurrentWidget(sw.WindowsTab)
    if not sw.WindowResizeRealButton.isChecked():
        sw.WindowResizeRealButton.click()
    if (sw.RsUnits.currentData() or "pixels") == "pixels":
        sw.RsUnits.setFocus()               # a unit first: the step field stays greyed out in pixels
    else:
        sw.RsStep.setFocus()
        sw.RsStep.selectAll()


def units(self) -> tuple[float, str]:
    """(units per frame, unit text) of the numbers shown: frames, or the scan step when ticked."""
    from .scale_bar import realScale
    from .scan_step import _text
    if getattr(self, "RoiCalibrated", None) is not None and self.RoiCalibrated.isChecked():
        sc = realScale(self)
        if sc is not None and sc[1] != "px":
            return float(sc[0]), _text(sc[1])
    return 1.0, "fr"


def _roi(self):
    rois = getattr(self.A, "RealROI", None) or {}
    return rois.get("Real") or next((r for r in rois.values() if r is not None), None)


def geometry(self) -> dict | None:
    """The current ROI's numbers in frames: centre (x, y), size (full lengths), angle (deg),
    vertices; None when the shape has no numbers (full image, from file) or there is no ROI."""
    typ = self.RealROIShape.currentData()
    roi = _roi(self)
    if roi is None or typ not in ("point", "rectangle", "ellipse", "poly"):
        return None
    try:
        if typ == "point":
            return dict(center=np.asarray(roi.position, float).copy())
        if typ == "rectangle":
            return dict(center=np.asarray(roi.center, float).copy(), size=np.asarray(roi.size, float).copy(),
                        angle=float(roi.rotation) % 360.0)
        if typ == "ellipse":
            return dict(center=np.asarray(roi.center, float).copy(), size=2.0 * np.asarray(roi.semiaxes, float),
                        angle=float(roi.rotation) % 360.0)
        v = np.asarray(roi.vertices, float).copy()
        return dict(center=v.mean(axis=0), vertices=v)
    except (AttributeError, TypeError, ValueError):
        return None


def status(typ, g, step: float, unit: str) -> str:
    """The row's summary: a point (x, y); a rectangle (h, w, θ); an ellipse (a₁, a₂, θ); a polygon's
    vertex count; nothing for the full image or a file."""
    if g is None:
        return ""
    u = "" if unit == "fr" else " " + unit
    f = (lambda v: f"{v * step:.4g}")
    if typ == "point":
        return f"({f(g['center'][0])}, {f(g['center'][1])}){u}"
    if typ == "rectangle":
        return f"({f(g['size'][1])}, {f(g['size'][0])}{u}, {g['angle']:.4g}°)"
    if typ == "ellipse":
        return f"({f(g['size'][0])}, {f(g['size'][1])}{u}, {g['angle']:.4g}°)"
    if typ == "poly":
        return f"{len(g['vertices'])} vertices"
    return ""


def refresh(self) -> None:
    """Show the current ROI's numbers (signals blocked) and the fields its shape has."""
    if not hasattr(self, "RoiEdit"):
        return
    typ = self.RealROIShape.currentData()
    g = geometry(self)
    step, unit = units(self)
    sized = typ in _SIZE_NAMES
    self.RoiStatus.setText(status(typ, g, step, unit))
    self.RoiStatus.setToolTip({"point": "Position (x, y)", "rectangle": "Height, width, angle",
                               "ellipse": "Axis 1, axis 2, angle", "poly": "Vertices of the polygon"}.get(typ, ""))
    if sized:
        self.RoiWLabel.setText(_SIZE_NAMES[typ][0])
        self.RoiHLabel.setText(_SIZE_NAMES[typ][1])
    self.RoiEdit.setEnabled(g is not None)
    if g is None and self.RoiEdit.isChecked():
        self.RoiEdit.setChecked(False)
    # the flap
    self.RoiCxLabel.setText("X" if typ == "point" else "Centre X")
    for w in (self.RoiCxLabel, self.RoiCx, self.RoiCyLabel, self.RoiCy):
        w.setVisible(g is not None)
    for w in (self.RoiWLabel, self.RoiW, self.RoiHLabel, self.RoiH, self.RoiAngleLabel, self.RoiAngle):
        w.setVisible(sized and g is not None)
    self.RoiVertices.setVisible(typ == "poly" and g is not None)
    self.RoiNoNumbers.setVisible(g is None)
    sc = None
    from .scale_bar import realScale
    sc = realScale(self) if self.D is not None else None
    can_calibrate = sc is not None and sc[1] != "px"
    self.RoiCalibrated.setEnabled(can_calibrate)
    if sc is None or not can_calibrate:
        self.RoiUnitsNote.setText('<a href="scanstep">No scan step: set one…</a>')
        self.RoiUnitsNote.setToolTip("Opens Settings > Windows > Real-space at the scan step")
    else:
        self.RoiUnitsNote.setText(f"(frames × {sc[0]:g} {unit})" if unit != "fr" else "")
        self.RoiUnitsNote.setToolTip("")
    decimals = 2 if unit == "fr" else 3
    suffix = " " + unit
    fields = (self.RoiCx, self.RoiCy, self.RoiW, self.RoiH)
    with signals_blocked(*fields, self.RoiAngle, self.RoiVertices):
        for s in fields:
            s.setDecimals(decimals)
            s.setSuffix(suffix)
            s.setSingleStep(step)
        # a point is on the scan: frames 0 .. n-1 (feedback 2026-12-23: it took any number)
        if typ == "point" and self.D is not None:
            self.RoiCx.setRange(0.0, (int(self.D.NFrX) - 1) * step)
            self.RoiCy.setRange(0.0, (int(self.D.NFrY) - 1) * step)
        else:
            self.RoiCx.setRange(-1e9, 1e9)
            self.RoiCy.setRange(-1e9, 1e9)
        if g is None:
            return
        self.RoiCx.setValue(g["center"][0] * step)
        self.RoiCy.setValue(g["center"][1] * step)
        if sized:
            self.RoiW.setValue(g["size"][0] * step)
            self.RoiH.setValue(g["size"][1] * step)
            self.RoiAngle.setValue(g["angle"])
        if typ == "poly":
            v = g["vertices"]
            self.RoiVertices.setRowCount(len(v))
            for r, (x, y) in enumerate(v):
                for c, val in enumerate((x, y)):
                    item = qtw.QTableWidgetItem(f"{val * step:.{decimals}f}")
                    item.setTextAlignment(qtc.Qt.AlignmentFlag.AlignRight | qtc.Qt.AlignmentFlag.AlignVCenter)
                    self.RoiVertices.setItem(r, c, item)


def set_geometry(self, g: dict) -> bool:
    """Set the current ROI from numbers in frames, as :func:`geometry` returns them (a saved session,
    undo), then update as a drag would.  False when the shape has no numbers or there is no ROI."""
    typ = self.RealROIShape.currentData()
    roi = _roi(self)
    if roi is None or typ not in ("point", "rectangle", "ellipse", "poly") or not g:
        return False
    center = np.asarray(g.get("center"), float) if g.get("center") is not None else None
    try:
        if typ == "point":
            if center is None:
                return False
            roi.position = np.round(center).astype(float)
        elif typ == "rectangle":
            roi.center = center
            roi.size = np.maximum(np.asarray(g["size"], float), 1e-3)
            roi.rotation = float(g.get("angle", 0.0)) % 360.0
        elif typ == "ellipse":
            roi.center = center
            roi.semiaxes = np.maximum(np.asarray(g["size"], float), 2e-3) / 2.0
            roi.rotation = float(g.get("angle", 0.0)) % 360.0
        elif typ == "poly":
            roi.vertices = np.asarray(g["vertices"], float)
        roi.redraw()
    except (AttributeError, TypeError, ValueError, KeyError):
        return False
    for name in _SIGNALS:
        signal = getattr(roi, name, None)
        if signal is not None:
            signal.emit()
            break
    refresh(self)
    return True


def apply(self, which: str) -> None:
    """Set the ROI from the fields (*which* says which group changed), then update as a drag would."""
    typ = self.RealROIShape.currentData()
    roi = _roi(self)
    g = geometry(self)
    if roi is None or g is None:
        return
    step, unit = units(self)
    if which in ("size", "angle"):
        size = np.array([self.RoiW.value(), self.RoiH.value()]) / step
        angle = self.RoiAngle.value()
    else:
        size, angle = g.get("size"), float(g.get("angle") or 0.0)
    center = g["center"]
    if which == "centre":
        center = np.array([self.RoiCx.value(), self.RoiCy.value()]) / step
    try:
        if typ == "point":
            p = np.round(center).astype(float)                  # a point is a whole frame
            if getattr(roi, "_placed", None) is not None:
                p = np.asarray(roi._placed(p), float)           # on the scan
            roi.position = p
        elif typ == "rectangle":
            roi.center = np.asarray(center, float)
            roi.size = np.maximum(np.asarray(size, float), 1e-3)
            roi.rotation = float(angle) % 360.0
        elif typ == "ellipse":
            roi.center = np.asarray(center, float)
            roi.semiaxes = np.maximum(np.asarray(size, float), 2e-3) / 2.0
            roi.rotation = float(angle) % 360.0
        elif typ == "poly":
            if which == "vertices":
                v, decimals = np.array(g["vertices"], float), 2 if unit == "fr" else 3
                try:
                    for r, c in np.ndindex(v.shape):        # those not edited keep their exact value
                        text = self.RoiVertices.item(r, c).text()
                        if text != f"{v[r, c] * step:.{decimals}f}":
                            v[r, c] = tableNumber(text) / step
                except ValueError as exc:
                    self.statusBar.showMessage(f"Not changed: {exc}", 8000)
                    raise
                clearNotChanged(self)
            else:
                v = g["vertices"] + (np.asarray(center, float) - g["center"])
            roi.vertices = v
        roi.redraw()
    except (AttributeError, TypeError, ValueError):
        refresh(self)                       # e.g. an unreadable number in the vertex table
        return
    for name in _SIGNALS:                   # recompute the pattern and copy to the other windows, as a drag does
        signal = getattr(roi, name, None)
        if signal is not None:
            signal.emit()
            break
