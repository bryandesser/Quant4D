"""Custom detector mode (CustMod), ported from MATLAB Quant4D's
``custom_detector_callbacks``.

The user builds a detector from any number of masks, listed in the main
table ``CDT`` (ID, Type, Label, Enable, Show, weight μ):

* **Circle** – an aperture, optionally mirrored through the beam centre.
* **Grid** / **GridNoCenter** – a lattice of apertures spanned by two
  draggable basis apertures (GridNoCenter drops the transmitted beam and
  every second site).
* **Bandpass** – a ring between two radii.
* **Wedge** – a sector from the beam centre between two draggable handles,
  mirrored by default.
* **Polygon** – drawn by the user.
* **File** – a mask image loaded from disk.
* **Math** – a formula over the other masks (Settings window, Math tab).

The selected mask's geometry is shown and editable in the details table
``CDDTable`` in the current coordinate system (Cartesian/polar, absolute or
relative to the beam, pixels or mrad).  Masks are combined by the
inter-mask mode (Color Mix, Union, Intersection, Additive, Current-only);
the combined mask is shown in the DiffractionMask window and the real-space image
is that mask applied to every diffraction pattern.

The mask shapes themselves are computed in :mod:`callbacks.compute.custom`
and :mod:`callbacks.compute.mask_math`.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.widgets import PolygonSelector
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from ..annotationsClasses.interactiveCircle import InteractiveCircle
from ..annotationsClasses.interactivePoint import InteractivePoint
from ..annotationsClasses.interactivePolygon import InteractivePolygon
from . import compute
from .beam_fit import beamPath
from .compute import custom as cm
from .compute.mask_math import MaskMathError, evaluate_mask_formula
from .layout import diffraction_shape, real_shape
from .signals import signals_blocked
from .utils import clearNotChanged, tableNumber

__all__ = ["CustomMask", "customDetectorCallbacks", "connectCustomDetector", "resetCustomDetectors"]

_TYPES = ("Circle", "Grid", "GridNoCenter", "Bandpass", "Wedge", "Polygon", "File", "Math")
_COLS = ("ID", "Type", "Label", "✓", "👁", "μ")
_ENABLE, _SHOW, _WEIGHT, _LABEL = 3, 4, 5, 2


AXIS_TYPES = ("Circle", "Grid", "GridNoCenter", "Bandpass", "Wedge")    # masks with a centre axis
_MAX_POSITION = 1e6           # pixels: a coordinate or radius typed beyond this is a slip
GRID_TYPES = ("Grid", "GridNoCenter")
SNAP_TYPES = ("Circle",) + GRID_TYPES               # masks whose apertures snap to a diffraction disk


class CustomMask:
    """One custom detector mask: its settings, geometry, annotations and current mask."""

    def __init__(self, id, typ, color):
        self.id, self.type, self.label = id, typ, id
        self.enabled, self.shown, self.weight = True, True, 1.0
        self.color = tuple(float(c) for c in color)
        self.mirrored = typ == "Wedge"
        self.inverted = False
        self.intra = "Union"
        self.p1: Any = None             # (x, y) handles
        self.p2: Any = None
        self.r1: Any = None             # radii, pixels
        self.r2: Any = None
        self.vertices: Any = None       # polygon, (n, 2)
        self.file_mask: Any = None      # File type, (NPxY, NPxX)
        self.formula = "1"              # Math type
        self.axis: Any = None           # centre axis (mirror centre, grid origin, wedge apex); None: the beam centre
        self.axisFree = False           # the axis point is shown and can be dragged (CDAxis)
        self.mask: Any = None           # current (inverted, unweighted) mask
        self.handles: list = []         # interactive annotations
        self.artists: list = []         # passive matplotlib artists

    def points(self):
        """Geometry rows for the details table: list of ((x, y), r or None)."""
        if self.type == "Circle":
            return [(self.p1, self.r1)]
        if self.type in ("Grid", "GridNoCenter"):
            return [(self.p1, self.r1), (self.p2, self.r1)]
        if self.type == "Bandpass":
            return [(self.p1, self.r1), (self.p1, self.r2)]
        if self.type == "Wedge":
            return [(self.p1, None), (self.p2, None)]
        if self.type == "Polygon":
            return [(v, None) for v in self.vertices]
        return []


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------
def connectCustomDetector(self):
    """Set up the Custom Detector tab and connect its widgets; called once from ``slotsSignals``."""
    cb = lambda *_: customDetectorCallbacks(self)    # noqa: E731

    # "Grid without centre" was added to the MATLAB app after the .ui file was made
    if not hasattr(self, "CDNewGridNoCenter"):
        btn = qtw.QToolButton(self.CDNewGrid.parent())
        btn.setObjectName("CDNewGridNoCenter")
        btn.setIcon(self.CDNewGrid.icon())
        btn.setIconSize(self.CDNewGrid.iconSize())
        btn.setText("×")
        btn.setToolButtonStyle(qtc.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        btn.setToolTip("New grid of apertures without the transmitted beam (every 2nd lattice site)")
        layout = self.CDNewGrid.parent().layout()
        layout.insertWidget(layout.indexOf(self.CDNewGrid) + 1, btn) if isinstance(layout, qtw.QBoxLayout) \
            else self.CDNewMaskHGrid.insertWidget(self.CDNewMaskHGrid.indexOf(self.CDNewGrid) + 1, btn)
        self.CDNewGridNoCenter = btn
    if not hasattr(self, "CDDuplicate"):
        _addDuplicateButton(self)
    if not hasattr(self, "CDAxis"):
        _addAxisButton(self)
    tips = {"CDNewCircle": "New circular aperture", "CDNewGrid": "New grid of apertures",
            "CDNewBandpass": "New band-pass (ring)", "CDNewWedge": "New wedge",
            "CDNewPolygon": "Draw a polygon mask: click its vertices on the diffraction pattern, then the first "
                            "again to close it (Esc cancels)",
            "CDNewFromFile": "Mask from an image file", "CDNewMath": "Mask from a formula over other masks",
            "CDDelMask": "Delete the selected mask", "CDDuplicate": "Duplicate the selected mask (new ID, same settings)", "CDMirror": "Mirror through the centre axis (the beam centre unless moved)",
            "CDInvert": "Invert the mask", "CDColor": "Mask colour", "CDRotCCW": "Rotate anticlockwise",
            "CDRotCW": "Rotate clockwise", "CDFlipHorz": "Flip across the horizontal axis (y → -y)",
            "CDFlipVert": "Flip across the vertical axis (x → -x)", "CDTranspose": "Transpose (x, y → y, x)",
            "CDInterMask": "Combine the masks as:\n"
                           "Union: A ∪ B ∪ C\n"
                           "Intersection: A ∩ B ∩ C\n"
                           "Additive: A·wA + B·wB + C·wC\n"
                           "Current Only: the selected mask alone\n"
                           "Color Mix: each mask's image in its colour\n"
                           "Masks of weight 0 are left out. Weights do nothing in Union and Intersection, "
                           "and are not normalised in Additive and Current Only.",
            "CDIntraMask": "Combine the regions of the selected mask (its apertures, or a mask and its "
                           "mirror) as:\n"
                           "Union: A = A1 ∪ A2 ∪ A3\n"
                           "Intersection: A = A1 ∩ A2 ∩ A3\n"
                           "Additive: A = A1 + A2 + A3"}
    for name, tip in tips.items():
        getattr(self, name).setToolTip(tip)

    # narrow enough for the panel: no horizontal scroll bar (the tables and lists shrink instead)
    self.CDNewMaskHGrid.setSpacing(2)
    self.CDScrollArea.setHorizontalScrollBarPolicy(qtc.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    for name in ("CDNewCircle", "CDNewGrid", "CDNewGridNoCenter", "CDNewBandpass", "CDNewWedge", "CDNewPolygon",
                 "CDNewFromFile", "CDNewMath", "CDDelMask", "CDDuplicate", "CDColor", "CDRotCCW", "CDRotCW", "CDFlipHorz",
                 "CDFlipVert", "CDTranspose"):
        getattr(self, name).clicked.connect(cb)
    for name in ("CDMirror", "CDInvert", "CDAxis"):
        getattr(self, name).setCheckable(True)
        getattr(self, name).clicked.connect(cb)
    self.CDIntraMask.currentIndexChanged.connect(cb)
    self.CDInterMask.currentIndexChanged.connect(cb)
    self.SettingsWindow.MathEval.clicked.connect(cb)

    with signals_blocked(self.CDInterMask, self.CDRotStep):
        self.CDInterMask.clear()
        self.CDInterMask.addItems(list(cm.INTER_MODES))
        self.CDInterMask.setCurrentIndex(0)            # Color Mix, as in MATLAB
        self.CDRotStep.clear()
        for step in (180, 90, 60, 45, 30, 22.5, 10, 5, 2, 1, 0.5, 0.25):
            self.CDRotStep.addItem(f"{step:g}°", step)
        self.CDRotStep.setCurrentIndex(1)              # 90°

    t = self.CDT
    t.setColumnCount(len(_COLS))
    t.setHorizontalHeaderLabels(list(_COLS))
    t.setSelectionBehavior(qtw.QAbstractItemView.SelectRows)
    t.setSelectionMode(qtw.QAbstractItemView.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(qtw.QHeaderView.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(_LABEL, qtw.QHeaderView.Stretch)
    t.setRowCount(0)
    t.setItemDelegate(_SelectedRowDelegate(t))     # the label keeps its mask colour when selected
    t.itemSelectionChanged.connect(cb)
    t.itemChanged.connect(cb)

    d = self.CDDTable
    d.setColumnCount(3)
    d.verticalHeader().setVisible(False)
    d.horizontalHeader().setSectionResizeMode(qtw.QHeaderView.Stretch)
    d.setSelectionMode(qtw.QAbstractItemView.NoSelection)     # numbers to edit, never highlighted
    d.setRowCount(0)
    d.itemChanged.connect(cb)
    d.wheelStepper = _WheelStepper(self, d)        # the wheel steps a number, as on a spin box
    d.viewport().installEventFilter(d.wheelStepper)
    _updateDetailsUI(self)


class _WheelStepper(qtc.QObject):
    """The mouse wheel over a number in the details table steps it, like a spin box (feedback
    2026-12-22): one pixel per notch in the unit shown (one degree for a polar angle), ten with
    Shift.  The table scrolls as usual over an empty or read-only cell."""

    def __init__(self, win, table):
        super().__init__(table)
        self.win, self.table = win, table

    def eventFilter(self, obj, event):
        if event.type() != qtc.QEvent.Type.Wheel:
            return False
        index = self.table.indexAt(event.pos())
        item = self.table.item(index.row(), index.column()) if index.isValid() else None
        if item is None or not (item.flags() & qtc.Qt.ItemFlag.ItemIsEditable):
            return False
        try:
            value = float(item.text())
        except ValueError:
            return False
        notches = event.angleDelta().y() / 120.0
        if notches == 0:
            return True
        step = 1.0 if (_polar(self.win) and index.column() == 1) else float(self.win.DfPxR)
        if event.modifiers() & qtc.Qt.KeyboardModifier.ShiftModifier:
            step *= 10.0
        if self.table.state() == qtw.QAbstractItemView.State.EditingState:
            self.table.closePersistentEditor(item)
        self.table.setCurrentCell(index.row(), index.column())      # the row the edit belongs to
        item.setText(f"{value + notches * step:.6g}")              # itemChanged: applied to the mask
        return True


class _SelectedRowDelegate(qtw.QStyledItemDelegate):
    """Draws the selected mask's row with an outline and a faint tint instead of the selection colour,
    so the Label cell still shows the mask's own colour."""

    def paint(self, painter, option, index):
        from ..gui.theme import tokens
        opt = qtw.QStyleOptionViewItem(option)
        selected = bool(opt.state & qtw.QStyle.StateFlag.State_Selected)
        opt.state &= ~qtw.QStyle.StateFlag.State_Selected
        opt.state &= ~qtw.QStyle.StateFlag.State_HasFocus
        ink = qtg.QColor(tokens()["ink"])
        if painter is None:
            return
        if selected and index.column() != _LABEL:
            tint = qtg.QColor(ink)
            tint.setAlpha(28)
            painter.fillRect(opt.rect, tint)
        super().paint(painter, opt, index)
        if not selected:
            return
        painter.save()
        painter.setPen(qtg.QPen(ink, 2))
        r = opt.rect.adjusted(1, 1, -1, -1)
        painter.drawLine(r.topLeft(), r.topRight())
        painter.drawLine(r.bottomLeft(), r.bottomRight())
        if index.column() == 0:
            painter.drawLine(r.topLeft(), r.bottomLeft())
        model = index.model()
        if model is not None and index.column() == model.columnCount() - 1:
            painter.drawLine(r.topRight(), r.bottomRight())
        painter.restore()


def _addDuplicateButton(self):
    """A "duplicate mask" button beside Delete (not in the .ui file: a Quant4D addition)."""
    btn = qtw.QToolButton(self.CDDelMask.parentWidget())
    btn.setObjectName("CDDuplicate")
    size = 24
    pm = qtg.QPixmap(size, size)
    pm.fill(qtc.Qt.GlobalColor.transparent)
    p = qtg.QPainter(pm)
    p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    p.setPen(qtg.QPen(qtg.QColor(60, 60, 60), 1.6))
    p.setBrush(qtg.QColor(235, 235, 235))
    p.drawRoundedRect(qtc.QRectF(3, 3, 12, 12), 2, 2)          # two overlapping sheets: a copy
    p.drawRoundedRect(qtc.QRectF(9, 9, 12, 12), 2, 2)
    p.end()
    btn.setIcon(qtg.QIcon(pm))
    btn.setIconSize(self.CDDelMask.iconSize())
    for box in self.CDDelMask.parentWidget().findChildren(qtw.QBoxLayout):
        index = box.indexOf(self.CDDelMask)
        if index >= 0:
            box.insertWidget(index, btn)
            self.CDDuplicate = btn
            return
    layout = self.CDDelMask.parentWidget().layout()
    if isinstance(layout, qtw.QGridLayout):
        pos = layout.getItemPosition(layout.indexOf(self.CDDelMask))
        row, col = int(pos[0] or 0), int(pos[1] or 0)
        if row > 0 and layout.itemAtPosition(row - 1, col) is None:
            layout.addWidget(btn, row - 1, col)
        else:
            layout.addWidget(btn, row, col + 1)
    elif layout is not None:
        layout.addWidget(btn)
    self.CDDuplicate = btn


def _addAxisButton(self):
    """The centre-axis toggle, above Mirror (a Quant4D addition): a crosshair in a circle."""
    btn = qtw.QToolButton(self.CDMirror.parentWidget())
    btn.setObjectName("CDAxis")
    size = 24
    pm = qtg.QPixmap(size, size)
    pm.fill(qtc.Qt.GlobalColor.transparent)
    p = qtg.QPainter(pm)
    p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    p.setPen(qtg.QPen(qtg.QColor(60, 60, 60), 1.6))
    p.drawEllipse(qtc.QRectF(6, 6, 12, 12))
    p.drawLine(qtc.QPointF(12, 2), qtc.QPointF(12, 22))
    p.drawLine(qtc.QPointF(2, 12), qtc.QPointF(22, 12))
    p.end()
    btn.setIcon(qtg.QIcon(pm))
    btn.setIconSize(self.CDMirror.iconSize())
    btn.setToolTip("Free the centre axis: drag the + that appears to move the mask's centre (mirror centre, "
                   "grid origin, band-pass centre, wedge apex) off the beam centre; right-click the + to reset it "
                   "to the beam centre.  Untick to lock it there.")
    for layout in self.CDMirror.parentWidget().findChildren(qtw.QBoxLayout):
        index = layout.indexOf(self.CDMirror)
        if index >= 0:
            layout.insertWidget(index, btn)
            break
    else:
        btn.hide()
    self.CDAxis = btn


def _axis(self, cmask):
    """The centre axis of *cmask*: its own once moved (the band-pass centre is its axis), else the beam centre."""
    if cmask.type == "Bandpass":
        return np.asarray(cmask.p1, float)
    return np.asarray(cmask.axis if cmask.axis is not None else self.B0, float)


def _setAxisFree(self, cmask, free):
    """CDAxis: show the axis point (free) or hide it, the axis staying where it is (locked)."""
    cmask.axisFree = bool(free) and cmask.type in AXIS_TYPES
    if cmask.axisFree and cmask.type != "Bandpass":
        cmask.axis = _axis(self, cmask).copy()
    _draw(self, cmask)


def _onAxisMoved(self, cmask, handle, new=None):
    """The axis point was dragged (or reset to *new*): grids and wedges move with it (keeping their
    shape), the band-pass is centred on it, a circle keeps its place (only its mirror moves)."""
    if new is None:
        # a copy: the point's offsets array changes with the next motion, and the mask would then
        # alias it (the axis already "there", so nothing else moved after the first motion)
        new = np.array(handle.point.get_offsets()[0], dtype=float)
    else:
        new = np.array(new, dtype=float)
        handle.point.set_offsets([new])
    delta = new - _axis(self, cmask)
    if cmask.type == "Bandpass":
        cmask.p1 = new
    else:
        cmask.axis = new
        if cmask.type != "Circle":
            for attr in ("p1", "p2"):
                if getattr(cmask, attr) is not None:
                    setattr(cmask, attr, np.asarray(getattr(cmask, attr), float) + delta)
    for h in cmask.handles:                    # the interactive parts follow without being rebuilt
        if h is handle:
            continue
        if isinstance(h, InteractiveCircle) and (cmask.type != "Circle"):
            _shiftCircle(h, delta)
        elif isinstance(h, InteractivePoint):
            h.point.set_offsets(np.asarray(h.point.get_offsets(), float) + delta)
    _computeMask(self, cmask)
    _drawPassive(self, cmask)
    _fillDetailsTable(self, cmask)
    if new is not None:                 # a reset is a finished change; and toUpdateImage reads sender(),
        _plotCustom(self)               # which is unsafe outside a signal (a timer callback, a direct call)
        return
    from .plotting import toUpdateImage  # noqa: E402
    if toUpdateImage(self):
        _plotCustom(self)


def resetAxis(self, cmask):
    """Back to the beam centre: the mask moves as if its axis were dragged there, and the axis
    follows the beam again."""
    axis = next((h for h in cmask.handles if getattr(h, "isAxis", False)), None)
    b0 = np.asarray(self.B0, float)
    if axis is not None:
        _onAxisMoved(self, cmask, axis, new=b0)
    else:                                   # locked: shift the geometry the same way, then redraw
        delta = b0 - _axis(self, cmask)
        if cmask.type == "Bandpass":
            cmask.p1 = b0
        elif cmask.type != "Circle":
            for attr in ("p1", "p2"):
                if getattr(cmask, attr) is not None:
                    setattr(cmask, attr, np.asarray(getattr(cmask, attr), float) + delta)
    if cmask.type != "Bandpass":
        cmask.axis = None
    _update(self, cmask)


def axisMenu(self, cmask):
    """The right-click menu of a custom mask's centre axis (the + shown by the CDAxis button)."""
    menu = qtw.QMenu()
    menu.setToolTipsVisible(True)
    reset = menu.addAction("Reset to Beam Centre")
    assert reset is not None
    reset.setToolTip("Put the centre axis back on the transmitted beam (the mask moves with it)")
    reset.setEnabled(not np.allclose(_axis(self, cmask), np.asarray(self.B0, float)))
    reset.triggered.connect(lambda: resetAxis(self, cmask))
    return menu


def _showAxisMenu(self, cmask, event):
    self._axisMenu = axisMenu(self, cmask)          # keep a reference while it is shown
    self._axisMenu.popup(qtg.QCursor.pos())


def _apertureUnder(self, event):
    """The draggable aperture (of a Circle or Grid mask) under a mouse event, ``(mask, handle index)``:
    the selected mask's if several overlap, then the one whose centre is nearest.  None without one."""
    if event.xdata is None or event.inaxes is not self.Fig.Diffraction.ax:
        return None
    selected, found = _selected(self), []
    for cmask in self.A.Custom.values():
        if cmask.type not in SNAP_TYPES or not (cmask.enabled and cmask.shown):
            continue
        for k, h in enumerate(cmask.handles):
            if isinstance(h, InteractiveCircle):
                d = float(np.hypot(event.xdata - h.center[0], event.ydata - h.center[1]))
                if d <= float(h.radius[-1]):
                    found.append((cmask is not selected, d, cmask, k))
    return min(found, key=lambda f: f[:2])[2:] if found else None


def apertureMenu(snap_to_disk, fit_lattice=None):
    """The right-click menu of an aperture, custom or virtual; *snap_to_disk* is called by its entry,
    and *fit_lattice* by the one a Grid has as well."""
    menu = qtw.QMenu()
    menu.setToolTipsVisible(True)
    snap = menu.addAction("Snap to Disk")
    assert snap is not None
    snap.setToolTip("Centre the aperture on the diffraction disk under it (its radius stays)")
    snap.triggered.connect(lambda *_: snap_to_disk())
    if fit_lattice is not None:
        fit = menu.addAction("Fit Lattice")
        assert fit is not None
        fit.setToolTip("Fit the grid to all the diffraction disks that can be seen (place both apertures roughly first)")
        fit.triggered.connect(lambda *_: fit_lattice())
    return menu


def showApertureMenu(self, snap_to_disk, fit_lattice=None) -> None:
    self._apertureMenu = apertureMenu(snap_to_disk, fit_lattice)         # keep a reference while it is shown
    self._apertureMenu.popup(qtg.QCursor.pos())


def _showApertureMenu(self, cmask, k, event):
    # every circle hears every right click: only the aperture under it answers, and not when the
    # click opened the menu of a centre axis lying on it
    if qtw.QApplication.activePopupWidget() is not None or _apertureUnder(self, event) != (cmask, k):
        return
    if any(getattr(h, "isAxis", False) and h.point.contains(event)[0]
           for m in self.A.Custom.values() if m.enabled and m.shown for h in m.handles):
        return
    showApertureMenu(self, lambda: snapToDisk(self, cmask, k),
                     (lambda: fitLattice(self, cmask)) if cmask.type in GRID_TYPES else None)


def fitDiskAt(self, point):
    """The diffraction disk under *point*, or None (the status bar says so).  The fit starts from the
    transmitted beam's radius, which every disk shares."""
    if self.Fig.Diffraction.Image is None:
        return None
    image = np.asarray(self.Fig.Diffraction.Image, float).reshape(diffraction_shape(self.D))
    fit = compute.fit_disk(image, point, self.TBR.value())
    if not fit.found:
        self.statusBar.showMessage("No disk found here", 8000)
        return None
    return fit


def tellSnapped(self, old, fit) -> None:
    moved = float(np.hypot(*(fit.center - np.asarray(old, float))))
    self.statusBar.showMessage(f"Snapped to disk: moved {moved:.1f} px, disk radius {fit.radius:.1f} px", 8000)


def snapToDisk(self, cmask, k=0) -> bool:
    """Centre aperture *k* of a Circle (0) or Grid (0, 1) on the diffraction disk under it, keeping its
    radius.  Nothing moves when no disk is found; the status bar says which."""
    if cmask.type not in SNAP_TYPES:
        return False
    attr = "p2" if k == 1 else "p1"
    old = np.asarray(getattr(cmask, attr), float)
    fit = fitDiskAt(self, old)
    if fit is None:
        return False
    setattr(cmask, attr, fit.center)
    if _selected(self) is not cmask:
        _fillMainTable(self, select=cmask.id)
        _updateDetailsUI(self)
    _update(self, cmask)
    tellSnapped(self, old, fit)
    return True


def fitLattice(self, cmask) -> bool:
    """Fit a Grid's two vectors to all the diffraction disks that can be seen, starting from its two
    apertures; their radius stays.  The origin moves with a centre axis that is shown (CDAxis); else it
    stays, and the status bar says how far the disks' own centre is from it.  Nothing moves when no lattice is found."""
    if cmask.type not in GRID_TYPES or self.Fig.Diffraction.Image is None:
        return False
    image = np.asarray(self.Fig.Diffraction.Image, float).reshape(diffraction_shape(self.D))
    origin = _axis(self, cmask)
    qtw.QApplication.setOverrideCursor(qtc.Qt.CursorShape.WaitCursor)
    try:
        fit = compute.fit_lattice(image, origin, cmask.p1, cmask.p2, self.TBR.value())
    finally:
        qtw.QApplication.restoreOverrideCursor()
    if not fit.found:
        self.statusBar.showMessage("No lattice found here", 8000)
        return False
    off = ""
    if cmask.axisFree:
        origin = cmask.axis = fit.origin
    else:
        off = f", centre {np.hypot(*(fit.origin - origin)):.1f} px off"
    cmask.p1, cmask.p2 = origin + fit.a, origin + fit.b
    if _selected(self) is not cmask:
        _fillMainTable(self, select=cmask.id)
        _updateDetailsUI(self)
    _update(self, cmask)
    lengths = np.hypot(*fit.a), np.hypot(*fit.b)
    angle = np.degrees(np.arccos(np.clip(fit.a @ fit.b / (lengths[0] * lengths[1]), -1, 1)))
    self.statusBar.showMessage(f"Lattice fitted: {lengths[0]:.2f} and {lengths[1]:.2f} px, {angle:.1f}° "
                               f"({len(fit.disks)} disks{off})", 15000)
    return True


def _setCircleRadius(h, r):
    """Give a one-circle InteractiveCircle radius *r* (its outline, its handle and what it reacts to)."""
    h.radius = np.array([float(r)])
    c = np.asarray(h.center, float)
    h.circ[0].set_data(h.x * r + c[0], h.y * r + c[1])
    h.point.set_offsets([[c[0] + r, c[1]]])


def _shiftCircle(h, delta):
    h.center = np.asarray(h.center, float) + delta
    for circ in h.circ:
        circ.set_xdata(np.asarray(circ.get_xdata(), float) + delta[0])
        circ.set_ydata(np.asarray(circ.get_ydata(), float) + delta[1])
    h.point.set_offsets(np.asarray(h.point.get_offsets(), float) + delta)


def resetCustomDetectors(self):
    """Remove every custom mask (dataset unloaded)."""
    for cmask in list(getattr(self.A, "Custom", {}).values()):
        _removeArtists(cmask)
    self.A.Custom = {}
    with signals_blocked(self.CDT, self.CDDTable):
        self.CDT.setRowCount(0)
        self.CDDTable.setRowCount(0)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------
def customDetectorCallbacks(self, source=None):
    """Dispatcher for every widget of the Custom Detector tab (and Math → Evaluate)."""
    if self.blockAllSignals or self.D is None or self.Data is None:
        return
    if self.DetrMode.currentData() != "CustMod":
        return
    sender = source if source is not None else self.sender()
    sel = _selected(self)
    new = {self.CDNewCircle: "Circle", self.CDNewGrid: "Grid", self.CDNewGridNoCenter: "GridNoCenter",
           self.CDNewBandpass: "Bandpass", self.CDNewWedge: "Wedge", self.CDNewPolygon: "Polygon",
           self.CDNewFromFile: "File", self.CDNewMath: "Math"}

    if sender is self.DetrMode or sender is self.UpdateImages:
        _setDiffractionMaskCmap(self)
        _computeAll(self)                            # beam centre may have moved since
        for cmask in self.A.Custom.values():
            _draw(self, cmask)
        _updateDetailsUI(self)
        _plotCustom(self)
    elif sender in new:
        _newMask(self, new[sender])
    elif sender is self.SettingsWindow.DCSys:      # via detrCoordCallbacks: system/unit/reference changed
        _updateDetailsUI(self)
    elif sender is self.CDT:
        _syncFromMainTable(self)
        _updateDetailsUI(self)
        _plotCustom(self)
    elif sender is self.CDInterMask:
        _plotCustom(self)
    elif sel is None:
        return
    elif sender is self.CDDelMask:
        _deleteMask(self, sel)
    elif sender is self.CDDuplicate:
        _duplicateMask(self, sel)
    elif sender is self.CDAxis:
        _setAxisFree(self, sel, self.CDAxis.isChecked())
    elif sender in (self.CDMirror, self.CDInvert, self.CDIntraMask):
        sel.mirrored = self.CDMirror.isChecked()
        sel.inverted = self.CDInvert.isChecked()
        sel.intra = self.CDIntraMask.currentText()
        _update(self, sel)
    elif sender is self.CDColor:
        c = qtw.QColorDialog.getColor(qtg.QColor.fromRgbF(*sel.color), self, f"Colour of mask {sel.id}")
        if c.isValid():
            sel.color = (c.redF(), c.greenF(), c.blueF())
            _draw(self, sel)
            _fillMainTable(self)
            _updateDetailsUI(self)
            if self.CDInterMask.currentText() == "Color Mix":
                _plotCustom(self)
    elif sender in (self.CDFlipHorz, self.CDFlipVert, self.CDTranspose, self.CDRotCW, self.CDRotCCW):
        _transform(self, sel, sender)
    elif sender is self.CDDTable:
        _syncFromDetailsTable(self, sel)
    elif sender is self.SettingsWindow.MathEval:
        if sel.type == "Math":
            sel.formula = self.SettingsWindow.MathFormula.toPlainText().strip() or "1"
            _update(self, sel)


# ---------------------------------------------------------------------------
# Creating and deleting masks
# ---------------------------------------------------------------------------
def _nextId(self) -> str:
    """A, B, ..., Z, AA, AB, ... after the last mask's ID."""
    if not self.A.Custom:
        return "A"
    last = list(self.A.Custom)[-1]
    n = 0
    for ch in last:
        n = n * 26 + (ord(ch) - 64)
    n += 1
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _distinctColor(self, rng=None):
    """A bright colour for a new mask whose hue is as far as possible from the other masks' hues (the
    first is random), so no two masks look alike until there are many."""
    import colorsys
    used = []
    for m in self.A.Custom.values():
        h, sat, _ = colorsys.rgb_to_hsv(*m.color)
        if sat > 0.2:                               # greys have no hue to keep away from
            used.append(h)
    if not used:
        hue = float((rng or np.random.default_rng()).random())
    else:
        hues = np.arange(360) / 360.0
        d = np.abs(hues[:, None] - np.asarray(used)[None, :])
        hue = float(hues[np.argmax(np.minimum(d, 1.0 - d).min(axis=1))])
    return colorsys.hsv_to_rgb(hue, 0.8, 0.95)


def _newMask(self, typ):
    if len(self.A.Custom) and list(self.A.Custom)[-1] == "ZZ":
        _tell(self, "warn", "Mask ID can not go beyond 'ZZ'!", "Maximum Custom Detectors Reached")
        return
    cmask = CustomMask(_nextId(self), typ, _distinctColor(self))
    b0 = np.asarray(self.B0, float)
    r0 = float(self.TBR.value())
    ny, nx = diffraction_shape(self.D)

    if typ == "Circle":                      # identical to the transmitted beam
        cmask.p1, cmask.r1 = b0.copy(), r0
    elif typ in ("Grid", "GridNoCenter"):    # basis apertures a quarter of the pattern away
        cmask.p1, cmask.p2, cmask.r1 = b0 + [nx / 4, 0], b0 + [0, ny / 4], r0
    elif typ == "Bandpass":
        cmask.p1, cmask.r1, cmask.r2 = b0.copy(), r0, nx / 4 + r0 / 2
    elif typ == "Wedge":
        el = min(nx, ny) / 3
        cmask.p1, cmask.p2 = np.array([el, el]), np.array([el, 2 * el])
    elif typ == "File":
        from .import_io import importMask
        mask = importMask(self, "Diffraction")
        if mask is None:
            return
        cmask.file_mask = mask
    elif typ == "Math":
        self.SettingsWindow.MathFormula.setPlainText("1")
    elif typ == "Polygon":
        _drawPolygon(self, cmask)            # finishes asynchronously
        return
    _addMask(self, cmask)


def _addMask(self, cmask):
    self.A.Custom[cmask.id] = cmask
    _computeMask(self, cmask)
    _draw(self, cmask)
    _fillMainTable(self, select=cmask.id)
    _updateDetailsUI(self)
    _plotCustom(self)
    if cmask.type == "Math":                    # its formula is written on the (now shown) Math tab
        sw = self.SettingsWindow
        sw.show()
        sw.raise_()
        sw.SettingsTabGroup.setCurrentWidget(sw.MathTab)


def syncMathTab(self) -> None:
    """The Settings window's Math tab is shown only in Custom Detectors mode with a Math mask."""
    sw = self.SettingsWindow
    on = self.DetrMode.currentData() == "CustMod" and any(m.type == "Math" for m in self.A.Custom.values())
    sw.SettingsTabGroup.setTabVisible(sw.SettingsTabGroup.indexOf(sw.MathTab), on)


def _drawPolygon(self, cmask):
    """Let the user click the polygon on the diffraction pattern; Esc cancels."""
    ax = self.Fig.Diffraction.ax
    self.Fig.Diffraction.show()
    self.Fig.Diffraction.activateWindow()

    def done(vertices):
        sel = getattr(self, "_cdSelector", None)
        if sel is not None:             # the selector's outline and handles go; the mask's polygon replaces them
            sel.disconnect_events()
            for art in sel.artists:
                art.remove()
        self._cdSelector = None
        ax.figure.canvas.mpl_disconnect(esc_cid[0])
        ax.figure.canvas.draw_idle()
        if vertices is None or len(vertices) < 3:
            return
        cmask.vertices = np.asarray(vertices, float)
        _addMask(self, cmask)

    def on_key(event):
        if event.key == "escape":
            done(None)

    esc_cid = [ax.figure.canvas.mpl_connect("key_press_event", on_key)]
    # matplotlib's stub types onselect as (x, y); PolygonSelector actually passes the vertex list
    self._cdSelector = PolygonSelector(ax, done, props=dict(color=cmask.color, linewidth=1.5))  # pyright: ignore[reportArgumentType]


def _duplicateMask(self, cmask):
    """A copy of *cmask* under the next free ID: same type, geometry, colour and settings."""
    if len(self.A.Custom) and list(self.A.Custom)[-1] == "ZZ":
        _tell(self, "warn", "Mask ID can not go beyond 'ZZ'!", "Maximum Custom Detectors Reached")
        return
    new = CustomMask(_nextId(self), cmask.type, cmask.color)
    for name in ("enabled", "shown", "weight", "mirrored", "inverted", "intra", "formula",
                 "p1", "p2", "r1", "r2", "vertices", "file_mask", "axis"):
        value = getattr(cmask, name)
        setattr(new, name, value.copy() if isinstance(value, np.ndarray) else value)
    new.label = new.id if cmask.label == cmask.id else cmask.label
    _addMask(self, new)


def deleteSelectedMask(self) -> bool:
    """The Delete key (diffraction window or mask table): delete the selected custom mask, as the
    trash button does.  False when there is none (custom mode off, nothing selected)."""
    if self.DetrMode.currentData() != "CustMod" or _selected(self) is None or not self.CDDelMask.isEnabled():
        return False
    self.CDDelMask.click()
    return True


def connectDeleteKey(self) -> None:
    """Delete removes the selected custom mask: on the diffraction window and in the mask table
    (not while a cell is being edited: there it edits the text)."""
    fig = self.Fig.Diffraction
    fig.deleteSelectedROI = lambda: deleteSelectedMask(self)
    sc = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Delete), self.CDT)
    sc.setContext(qtc.Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def delete() -> None:
        if self.CDT.state() != qtw.QAbstractItemView.State.EditingState:
            deleteSelectedMask(self)
    sc.activated.connect(delete)
    self.CDT.deleteShortcut = sc


def _deleteMask(self, cmask):
    _removeArtists(cmask)
    ids = list(self.A.Custom)
    row = ids.index(cmask.id)
    del self.A.Custom[cmask.id]
    remaining = list(self.A.Custom)
    _fillMainTable(self, select=remaining[min(row, len(remaining) - 1)] if remaining else None)
    _updateDetailsUI(self)
    _updateMathMasks(self, cmask, tell=True)     # a formula that used it can no longer be evaluated: say so
    _plotCustom(self)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def _selected(self):
    rows = self.CDT.selectionModel().selectedRows() if self.CDT.selectionModel() else []
    if not rows:
        return None
    item = self.CDT.item(rows[0].row(), 0)
    return self.A.Custom.get(item.text()) if item is not None else None


def _fontColor(color):
    """Black or white text, whichever reads better on *color*."""
    lum = np.dot(np.square(color), [0.299, 0.587, 0.114])
    return qtg.QColor("white") if lum < 0.25 else qtg.QColor("black")


def _fillMainTable(self, select=None):
    t = self.CDT
    sel = _selected(self)
    current = select if select is not None else (sel.id if sel is not None else None)
    with signals_blocked(t):
        t.setRowCount(len(self.A.Custom))
        for row, cmask in enumerate(self.A.Custom.values()):
            fixed = qtc.Qt.ItemFlags(qtc.Qt.ItemFlag.ItemIsSelectable) | qtc.Qt.ItemFlag.ItemIsEnabled
            for col, text in ((0, cmask.id), (1, cmask.type)):
                item = qtw.QTableWidgetItem(text)
                item.setFlags(fixed)
                t.setItem(row, col, item)
            label = qtw.QTableWidgetItem(cmask.label)
            label.setBackground(qtg.QColor.fromRgbF(*cmask.color))
            label.setForeground(_fontColor(cmask.color))
            t.setItem(row, _LABEL, label)
            for col, state in ((_ENABLE, cmask.enabled), (_SHOW, cmask.shown)):
                item = qtw.QTableWidgetItem()
                item.setFlags(qtc.Qt.ItemFlags(fixed | qtc.Qt.ItemFlag.ItemIsUserCheckable))
                item.setCheckState(qtc.Qt.CheckState.Checked if state else qtc.Qt.CheckState.Unchecked)
                t.setItem(row, col, item)
            t.setItem(row, _WEIGHT, qtw.QTableWidgetItem(f"{cmask.weight:g}"))
            if cmask.id == current:
                t.selectRow(row)
        if current is None:
            t.clearSelection()
    syncMathTab(self)                           # a Math mask added or deleted


def _syncFromMainTable(self):
    """Read Label/Enable/Show/weight edits back into the masks."""
    t = self.CDT
    clearNotChanged(self)
    for row, cmask in enumerate(self.A.Custom.values()):
        if t.item(row, _LABEL) is None:
            continue
        cmask.label = t.item(row, _LABEL).text()
        cmask.enabled = t.item(row, _ENABLE).checkState() == qtc.Qt.CheckState.Checked
        cmask.shown = t.item(row, _SHOW).checkState() == qtc.Qt.CheckState.Checked
        try:
            cmask.weight = tableNumber(t.item(row, _WEIGHT).text())
        except ValueError as exc:                   # _fillMainTable below puts the old weight back
            self.statusBar.showMessage(f"Not changed: {exc}", 8000)
        _setVisible(self, cmask)
    _fillMainTable(self)


def _units(self):
    return " " + (self.SettingsWindow.DCUnit.currentData() or "px")


def _polar(self):
    return self.SettingsWindow.DCSys.currentText() == "Polar"


def _toTable(self, p):
    """Pixel (x, y) -> table coordinates (relative/absolute, px/mrad, Cartesian/polar)."""
    q = (np.asarray(p, float) - np.asarray(self.RB0, float)) * self.DfPxR
    if _polar(self):
        return np.array([np.hypot(*q), np.degrees(np.arctan2(q[1], q[0])) % 360.0])
    return q


def _fromTable(self, a, b):
    q = np.array([a * np.cos(np.radians(b)), a * np.sin(np.radians(b))]) if _polar(self) else np.array([a, b])
    return q / self.DfPxR + np.asarray(self.RB0, float)


def _fillDetailsTable(self, cmask):
    d = self.CDDTable
    unit = _units(self)
    labels = ["ρ" + unit, "θ °", "R" + unit] if _polar(self) else ["X" + unit, "Y" + unit, "R" + unit]
    rows = cmask.points() if cmask is not None else []
    with signals_blocked(d):
        d.setHorizontalHeaderLabels(labels)
        d.setRowCount(len(rows))
        for row, (p, r) in enumerate(rows):
            a, b = _toTable(self, p)
            values = (a, b, None if r is None else r * self.DfPxR)
            for col, v in enumerate(values):
                item = qtw.QTableWidgetItem("" if v is None else f"{v:.4g}")
                if v is None:
                    item.setFlags(qtc.Qt.ItemFlag.ItemIsEnabled)
                d.setItem(row, col, item)


def _syncFromDetailsTable(self, cmask):
    """Apply an edit of the details table to the selected mask's geometry; an entry that makes no
    sense is put back, and the status bar says why.  Cells that were not edited keep their exact
    value (the table shows four digits)."""
    d = self.CDDTable
    shape = diffraction_shape(self.D)
    pts, radii, edited = [], [], set()
    try:
        for row, (p, r) in enumerate(cmask.points()):
            values = [*_toTable(self, p), None if r is None else r * self.DfPxR]
            for col, old in enumerate(values):
                item = d.item(row, col)
                if old is None or item is None or item.text() == f"{old:.4g}":
                    continue
                values[col] = tableNumber(item.text())
                edited.add((row, col))
            if edited and not self.DfPxR > 0:
                raise ValueError("The diffraction scale is 0: set the mrad per pixel first")
            if (row, 2) in edited and values[2] < 0:
                raise ValueError("A radius cannot be negative")
            pts.append(_fromTable(self, values[0], values[1]) if edited & {(row, 0), (row, 1)}
                       else np.asarray(p, float))
            radii.append(values[2] / self.DfPxR if (row, 2) in edited else r)
            if np.max(np.abs(pts[-1])) > _MAX_POSITION or (radii[-1] or 0) > _MAX_POSITION:
                raise ValueError("That is too far from the pattern")
            if cmask.type in ("Grid", "GridNoCenter") and (row, 2) in edited and radii[-1] > np.hypot(*shape):
                raise ValueError("The apertures of a grid cannot be larger than the pattern")
    except ValueError as exc:
        _fillDetailsTable(self, cmask)
        self.statusBar.showMessage(f"Not changed: {exc}", 8000)
        return

    if cmask.type == "Circle":
        cmask.p1, cmask.r1 = pts[0], radii[0]
    elif cmask.type in ("Grid", "GridNoCenter"):
        cmask.p1, cmask.p2 = pts[0], pts[1]
        cmask.r1 = radii[1] if (1, 2) in edited else radii[0]
    elif cmask.type == "Bandpass":
        cmask.p1 = pts[1] if edited & {(1, 0), (1, 1)} else pts[0]
        cmask.r1, cmask.r2 = radii[0], radii[1]
    elif cmask.type == "Wedge":
        cmask.p1, cmask.p2 = pts[0], pts[1]
    elif cmask.type == "Polygon":
        cmask.vertices = np.array(pts)
    _update(self, cmask)
    clearNotChanged(self)


def _updateDetailsUI(self):
    """Enable and fill the details panel for the selected mask."""
    sel = _selected(self)
    widgets = (self.CDAxis, self.CDMirror, self.CDInvert, self.CDColor, self.CDIntraMask, self.CDRotCW, self.CDRotCCW,
               self.CDRotStep, self.CDFlipHorz, self.CDFlipVert, self.CDTranspose, self.CDDTable, self.CDDelMask,
               self.CDDuplicate)
    for w in widgets:
        w.setEnabled(sel is not None)
    _fillDetailsTable(self, sel)
    if sel is None:
        return
    with signals_blocked(self.CDAxis, self.CDMirror, self.CDInvert, self.CDIntraMask, self.CDRotStep):
        self.CDAxis.setChecked(sel.axisFree)
        self.CDAxis.setEnabled(sel.type in AXIS_TYPES)
        self.CDMirror.setChecked(sel.mirrored)
        self.CDInvert.setChecked(sel.inverted)
        self.CDIntraMask.setCurrentIndex(max(0, self.CDIntraMask.findText(sel.intra)))
        self.CDMirror.setEnabled(sel.type in ("Circle", "Wedge"))
        self.CDIntraMask.setEnabled(sel.type in ("Grid", "GridNoCenter") or (sel.type == "Circle" and sel.mirrored))
        square = self.D.NPxX == self.D.NPxY
        if sel.type == "File":
            self.CDTranspose.setEnabled(square)
            self.CDRotStep.setCurrentIndex(self.CDRotStep.findData(90 if square else 180))
            self.CDRotStep.setEnabled(False)
        elif sel.type == "Math":
            for w in (self.CDRotCW, self.CDRotCCW, self.CDRotStep, self.CDFlipHorz, self.CDFlipVert, self.CDTranspose):
                w.setEnabled(False)
        elif sel.type == "Bandpass":
            for w in (self.CDFlipHorz, self.CDFlipVert, self.CDTranspose):     # a ring: nothing to flip
                w.setEnabled(False)
    if sel.type == "Math":
        self.SettingsWindow.MathFormula.setPlainText(sel.formula)


# ---------------------------------------------------------------------------
# Geometry changes
# ---------------------------------------------------------------------------
def _transform(self, cmask, sender):
    """Flip, transpose or rotate the selected mask about its centre axis (the beam centre unless moved)."""
    b0 = _axis(self, cmask) if cmask.type in AXIS_TYPES else np.asarray(self.B0, float)
    if sender in (self.CDRotCW, self.CDRotCCW):
        from .axis_direction import clockwise_angle  # noqa: E402
        step = float(self.CDRotStep.currentData())
        angle = clockwise_angle(self, step, sender is self.CDRotCW)     # clockwise as displayed
    if cmask.type == "File":
        m = cmask.file_mask
        if sender is self.CDFlipVert:
            m = np.fliplr(m)
        elif sender is self.CDFlipHorz:
            m = np.flipud(m)
        elif sender is self.CDTranspose:
            m = m.T
        else:
            if m.shape[0] != m.shape[1] and step % 180:
                return
            m = np.rot90(m, -int(round(angle / 90)))      # rot90 is anticlockwise on screen for positive k
        cmask.file_mask = np.ascontiguousarray(m)
        _update(self, cmask)
        return

    from .axis_direction import rotate_about  # noqa: E402

    def apply(p):
        q = np.asarray(p, float) - b0
        if sender is self.CDFlipVert:
            q = q * [-1, 1]
        elif sender is self.CDFlipHorz:
            q = q * [1, -1]
        elif sender is self.CDTranspose:
            q = q[..., ::-1]
        else:
            return rotate_about(q + b0, b0, angle)
        return q + b0

    for attr in ("p1", "p2", "vertices"):
        if getattr(cmask, attr) is not None:
            setattr(cmask, attr, apply(getattr(cmask, attr)))
    _update(self, cmask)


def _update(self, cmask):
    """The mask's settings or geometry changed: recompute, redraw, refresh tables and images."""
    _computeMask(self, cmask)
    _draw(self, cmask)
    _fillDetailsTable(self, cmask)
    _plotCustom(self)


def _onHandleMoved(self, cmask, handle_index):
    """An annotation was dragged: read its geometry back."""
    h = cmask.handles[handle_index]
    if cmask.type == "Circle":
        cmask.p1, cmask.r1 = np.array(h.center, float), float(h.radius[-1])
    elif cmask.type in ("Grid", "GridNoCenter"):
        p = np.array(h.center, float)
        if handle_index == 0:
            cmask.p1 = p
        else:
            cmask.p2 = p
        cmask.r1 = float(h.radius[-1])
        for other in cmask.handles:             # one radius for every site: the other basis aperture too
            if other is not h and isinstance(other, InteractiveCircle) and not getattr(other, "isAxis", False):
                _setCircleRadius(other, cmask.r1)
    elif cmask.type == "Bandpass":
        cmask.p1 = np.array(h.center, float)
        cmask.r1, cmask.r2 = float(h.radius[0]), float(h.radius[-1])
    elif cmask.type == "Wedge":
        p = np.asarray(h.position, float).ravel()
        if handle_index == 0:
            cmask.p1 = p
        else:
            cmask.p2 = p
    elif cmask.type == "Polygon":
        cmask.vertices = np.asarray(h.vertices, float)
    if _selected(self) is not cmask:
        _fillMainTable(self, select=cmask.id)
        _updateDetailsUI(self)
    _computeMask(self, cmask)
    _drawPassive(self, cmask)
    _fillDetailsTable(self, cmask)
    from .plotting import toUpdateImage  # noqa: E402
    if toUpdateImage(self):
        _plotCustom(self)


# ---------------------------------------------------------------------------
# Masks
# ---------------------------------------------------------------------------
def _computeMask(self, cmask):
    """The mask of *cmask* from its settings, then the Math masks whose formulas use it."""
    if _evaluateMask(self, cmask):
        _updateMathMasks(self, cmask)


def _computeAll(self):
    """Every mask from its settings: the Math masks last, each after the ones its formula uses."""
    masks = list(self.A.Custom.values())
    for cmask in masks:
        if cmask.type != "Math":
            _evaluateMask(self, cmask)
    for cmask in _mathOrder([m for m in masks if m.type == "Math"]):
        _evaluateMask(self, cmask)


def _idsUsed(cmask):
    """The IDs in a Math mask's formula (none for the other types)."""
    return set(_idsIn(cmask.formula)) if cmask.type == "Math" else set()


def _mathOrder(masks):
    """Math *masks* ordered so each comes after those its formula uses (in a circle of formulas,
    which has no such order, as they are listed)."""
    left, out = list(masks), []
    while left:
        waiting = {m.id for m in left}
        ready = [m for m in left if not _idsUsed(m) & (waiting - {m.id})] or left[:1]
        out += ready
        left = [m for m in left if m not in ready]
    return out


def _dependents(self, cmask):
    """The Math masks whose formulas use *cmask*, directly or through other Math masks, in the order
    to evaluate them (without *cmask* itself, in a circle)."""
    found = {cmask.id}
    maths = [m for m in self.A.Custom.values() if m.type == "Math" and m is not cmask]
    while True:
        new = [m for m in maths if m.id not in found and _idsUsed(m) & found]
        if not new:
            return _mathOrder([m for m in maths if m.id in found])
        found |= {m.id for m in new}


def _updateMathMasks(self, cmask, tell=False):
    """*cmask* changed: evaluate the Math masks that depend on it again and redraw their outlines.
    A formula that fails leaves its mask as it was, silently unless *tell* (this runs during drags)."""
    for m in _dependents(self, cmask):
        if _evaluateMask(self, m, tell):
            _drawPassive(self, m, moving=cmask)


def _evaluateMask(self, cmask, tell=True) -> bool:
    """Compute ``cmask.mask``; False (the mask unchanged) if its formula cannot be evaluated."""
    shape = diffraction_shape(self.D)
    t = cmask.type
    if t not in ("File", "Math"):
        mask = _shapeDetector(self, cmask)(0.0)
    elif t == "File":
        mask = cmask.file_mask
    else:                                                 # Math
        others = {k: v.mask for k, v in self.A.Custom.items() if k != cmask.id and v.mask is not None}
        if cmask.id in _idsIn(cmask.formula):
            if tell:
                _tell(self, "warn", f"The formula refers to the mask itself ({cmask.id}).", "Evaluation Failed")
            return False
        try:
            mask = evaluate_mask_formula(cmask.formula, others, shape)
        except MaskMathError as exc:
            if tell:
                _tell(self, "warn", f"Calculation failed!\n{exc}", "Evaluation Failed")
            return False
    mask = np.asarray(mask, float)
    cmask.mask = cm.invert_mask(mask) if cmask.inverted else mask
    return True


def _shapeDetector(self, cmask, reach=0.0):
    """The mask of a shape (not inverted) as a function of how far ``(dx, dy)`` it is moved, by up to *reach*
    pixels each way.  The settings are copied: the function also runs on the compute thread."""
    shape, t, mirrored, intra = diffraction_shape(self.D), cmask.type, cmask.mirrored, cmask.intra
    b0 = np.array(_axis(self, cmask), float)
    p1, p2, vertices = (None if v is None else np.array(v, float) for v in (cmask.p1, cmask.p2, cmask.vertices))
    r1, r2 = cmask.r1, cmask.r2
    if t == "Circle":
        return lambda d: cm.circle_detector(shape, p1 + d, r1, b0 + d, mirrored, intra)
    if t in ("Grid", "GridNoCenter"):
        # the lattice once, with the sites that come into the pattern when it is moved
        pad = int(np.ceil(reach))
        assert p1 is not None and p2 is not None, "a grid has two handles"
        pts = cm.grid_points((shape[0] + 2 * pad, shape[1] + 2 * pad), b0 + pad, p1 + pad, p2 + pad, r1,
                             no_center=(t == "GridNoCenter")) - pad
        return lambda d: cm.grid_detector(shape, pts + d, r1, intra)
    if t == "Bandpass":
        return lambda d: cm.bandpass_detector(shape, p1 + d, r1, r2)
    if t == "Wedge":
        return lambda d: cm.wedge_detector(shape, b0 + d, p1 + d, p2 + d, mirrored)
    return lambda d: cm.polygon_detector(shape, vertices + d)


def _followingMask(self, cmask, reach):
    """``cmask.mask`` as a function of how far ``(dx, dy)`` the beam is from its mean position.

    A shape is drawn again at its new place.  A mask from a file or a formula is an image, which is moved:
    evaluating a formula with moved masks would move it the wrong way where it flips or shifts them.  It moves by
    whole pixels: :func:`callbacks.compute.smooth_edges` then gives the mean of these positions."""
    if cmask.type in ("File", "Math"):
        image = np.array(cmask.mask, float)
        return lambda d: compute.shift_mask(image, *np.round(d))
    shape = _shapeDetector(self, cmask, reach)
    if not cmask.inverted:
        return lambda d: np.asarray(shape(d), float)
    top = float(np.max(shape(0.0)))

    def inverted(d):
        mask = np.asarray(shape(d), float)
        return max(top, mask.max()) - mask          # (a shape moved off the pattern: everything, not nothing)
    return inverted


def _idsIn(formula):
    from .compute.mask_math import mask_ids
    return mask_ids(formula)


def _plotCustom(self):
    """Combine the enabled masks and update the DiffractionMask and Real images."""
    shape = diffraction_shape(self.D)
    active = [c for c in self.A.Custom.values() if c.enabled and c.weight != 0 and c.mask is not None]
    mode = self.CDInterMask.currentText()
    sel = _selected(self)
    if active:
        combined = cm.combine_masks([c.mask for c in active], [c.weight for c in active], mode,
                                    ids=[c.id for c in active], current=sel.id if sel else None, shape=shape)
    else:
        combined = np.zeros(shape)
    self.Fig.DiffractionMask.Image = combined

    # the images: on the compute thread (a fast drag skips to the latest masks), shown when done
    data, device, shape_r = self.Data, self.D.GPU, real_shape(self.D)
    mix = None
    if mode == "Color Mix" and active:
        mix = ([np.array(c.mask, copy=True) for c in active], [c.weight for c in active], [c.color for c in active])
    path = beamPath(self)
    if path is not None and active:
        reach = float(np.abs(path.shifts).max()) + 1           # (and the sub-pixel positions of smooth_edges)
        parts = [_followingMask(self, c, reach) for c in active]
        weights, ids, b0 = [c.weight for c in active], [c.id for c in active], np.array(self.B0, float)
        current = sel.id if sel else None

    def follow(path):
        """The images with every mask moved with the beam (a colour mix needs one per mask)."""
        def together(center):
            masks = [part(center - b0) for part in parts]
            return cm.combine_masks(masks, weights, mode, ids=ids, current=current, shape=shape)

        detectors = [together]
        if mix is not None:
            detectors += [lambda center, part=part, w=w: w * part(center - b0) for part, w in zip(parts, weights)]
        detectors = [compute.smooth_edges(d) for d in detectors]       # (after they are combined: a union is of whole pixels)
        images = np.asarray(compute.follow_project(data, detectors, shape, b0, path, device), float)
        rgb = None if mix is None else cm.color_mix(data, *mix, device, images=images[:, 1:])
        return images[:, 0].reshape(shape_r), rgb

    def run():
        if path is not None and active:
            real, rgb = follow(path)
        else:
            real, rgb = ordinary()
        if rgb is None:
            return real, None, None
        rgb_mask, rgb_real = rgb
        top = rgb_mask.max()
        return real, (rgb_mask / top if top > 0 else rgb_mask), rgb_real.reshape(*shape_r, 3)

    def ordinary():
        real = np.asarray(compute.project(data, combined.ravel(), device), float).reshape(shape_r)
        return real, None if mix is None else cm.color_mix(data, *mix, device)

    from .plotting import plotAllPatterns, plotImage

    def show(result):
        self.Fig.Real.Image, self.Fig.DiffractionMask.ColorMix, self.Fig.Real.ColorMix = result
        plotAllPatterns(self)

    if not self.computeThread.submit("real", run, show):
        plotImage(self, "DiffractionMask")             # the detector straight away; the image follows


def _setDiffractionMaskCmap(self):
    for id in ("DiffractionMask", "Real"):
        if not hasattr(self.Fig[id], "ColorMix"):
            self.Fig[id].ColorMix = None


# ---------------------------------------------------------------------------
# Annotations
# ---------------------------------------------------------------------------
def _removeArtists(cmask):
    for obj in cmask.handles + cmask.artists:
        try:
            obj.remove()
        except (ValueError, AttributeError, NotImplementedError):
            pass
    cmask.handles, cmask.artists = [], []


def _setVisible(self, cmask):
    visible = cmask.enabled and cmask.shown
    for h in cmask.handles:
        for art in (getattr(h, "circ", None) or []) + [getattr(h, a, None) for a in ("point", "patch", "handles")]:
            if art is not None:
                art.set_visible(visible)
        if isinstance(h, InteractivePoint):
            h.point.set_visible(visible)
    for art in cmask.artists:
        art.set_visible(visible)
    from .utils import refreshCanvas  # noqa: E402
    refreshCanvas(self.Fig.Diffraction.canvas, *cmask.handles)


def _draw(self, cmask):
    """(Re)create the interactive annotations of a mask, then its passive outline."""
    _removeArtists(cmask)
    ax = self.Fig.Diffraction.ax
    color = cmask.color
    hs = []
    if cmask.type == "Circle":
        hs.append(InteractiveCircle(ax, center=cmask.p1, radius=cmask.r1, color=color, interactions="all"))
    elif cmask.type in ("Grid", "GridNoCenter"):
        hs.append(InteractiveCircle(ax, center=cmask.p1, radius=cmask.r1, color=color, interactions="all"))
        hs.append(InteractiveCircle(ax, center=cmask.p2, radius=cmask.r1, color=color, interactions="all"))
    elif cmask.type == "Bandpass":         # centred on its axis: moved with the CDAxis point, not dragged
        hs.append(InteractiveCircle(ax, center=cmask.p1, radius=[cmask.r1, cmask.r2], color=color, interactions="resize"))
    elif cmask.type == "Wedge":
        for p in (cmask.p1, cmask.p2):
            hs.append(InteractivePoint(ax.scatter([p[0]], [p[1]], color=[color], s=60, zorder=8)))
    elif cmask.type == "Polygon":
        hs.append(InteractivePolygon(ax, vertices=cmask.vertices, color=color))
    axis = None
    if cmask.axisFree and cmask.type in AXIS_TYPES:
        # the centre axis: a + to drag; the rest of the mask is blitted with it.  Connected before
        # the other handles, so a press on it is not also taken by an aperture lying under it
        c = _axis(self, cmask)
        axis = InteractivePoint(ax.scatter([c[0]], [c[1]], marker="P", s=110, color=[color],
                                           edgecolors="k", linewidths=0.8, zorder=9))
        axis.isAxis = True
        axis.connect()
        axis.positionChanged.connect(lambda *_, _c=cmask, _h=axis: _onAxisMoved(self, _c, _h))
        axis.rightClick.connect(lambda ev, _c=cmask: _showAxisMenu(self, _c, ev))
        # double-click the + to put it back on the beam centre (as right-click > Reset); later, once
        # the first click's press and release are over
        axis.doubleClick.connect(lambda ev, _c=cmask: qtc.QTimer.singleShot(0, lambda: resetAxis(self, _c)))
        others = list(hs)
        axis.companions = lambda _c=cmask, _o=others: _outlines(self, _c) + [
            a for h in _o for a in ((getattr(h, "circ", None) or []) + [getattr(h, "point", None), getattr(h, "patch", None)])]
    for k, h in enumerate(hs):
        # the annotation classes start animated (blitting); they animate themselves while dragged,
        # so leave them as ordinary artists in between, otherwise full redraws would drop them
        for art in (getattr(h, "circ", None) or []) + [getattr(h, a, None) for a in ("point", "patch", "handles")]:
            if art is not None:
                art.set_animated(False)
        h.connect()
        signal = getattr(h, "updateCircle", None) or getattr(h, "updatePoly", None) or h.positionChanged
        signal.connect(lambda *_, _c=cmask, _k=k: _onHandleMoved(self, _c, _k))
        if cmask.type in SNAP_TYPES:
            h.rightClick.connect(lambda ev, _c=cmask, _k=k: _showApertureMenu(self, _c, _k, ev))
    for h in hs:
        # the passive outline (mirrored copy, grid sites, wedge, contour) moves with the dragged handle,
        # and so do the mask's other handles (a grid's other basis aperture takes the new radius)
        others = [o for o in hs if o is not h]
        h.companions = lambda _c=cmask, _o=others: _outlines(self, _c) + [
            a for o in _o for a in ((getattr(o, "circ", None) or []) + [getattr(o, "point", None)])]
    if axis is not None:
        hs.append(axis)
    cmask.handles = hs
    _drawPassive(self, cmask)
    _setVisible(self, cmask)


def _outlines(self, cmask):
    """The passive artists that change with *cmask*: its own, and the outlines of the Math masks using it."""
    return [a for m in (cmask, *_dependents(self, cmask)) for a in m.artists]


def _drawPassive(self, cmask, moving=None):
    """Non-interactive parts: mirrored copy, grid circles, wedge sector, mask outline.  *moving* is the
    mask being changed, if it is another one (a Math mask's outline follows the masks in its formula)."""
    for art in cmask.artists:
        try:
            art.remove()
        except (ValueError, AttributeError, NotImplementedError):
            pass
    cmask.artists = []
    ax = self.Fig.Diffraction.ax
    b0 = _axis(self, cmask)
    ny, nx = diffraction_shape(self.D)
    t = np.linspace(0, 2 * np.pi, 73)
    color = cmask.color

    def ring(c, r, **kw):
        line, = ax.plot(c[0] + r * np.cos(t), c[1] + r * np.sin(t), color=color, linewidth=1, **kw)
        cmask.artists.append(line)

    if cmask.type == "Circle" and cmask.mirrored:
        ring(2 * b0 - cmask.p1, cmask.r1, linestyle="--")
    elif cmask.type in ("Grid", "GridNoCenter"):
        pts = cm.grid_points((ny, nx), b0, cmask.p1, cmask.p2, cmask.r1, no_center=(cmask.type == "GridNoCenter"))
        xs = (pts[:, 0:1] + cmask.r1 * np.cos(t)[None, :]).T
        ys = (pts[:, 1:2] + cmask.r1 * np.sin(t)[None, :]).T
        if xs.size:
            cmask.artists.extend(ax.plot(xs, ys, color=color, linewidth=0.8))
    elif cmask.type == "Wedge":
        far = 2 * max(nx, ny)
        d = np.array([cmask.p1, cmask.p2]) - b0
        a = np.sort(np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 360)
        if a[1] - a[0] > 180:
            a = np.array([a[1], a[0] + 360])
        for off in ((0, 180) if cmask.mirrored else (0,)):
            th = np.radians(np.linspace(a[0] + off, a[1] + off, 30))
            poly = np.vstack([b0, b0 + far * np.column_stack([np.cos(th), np.sin(th)])])
            cmask.artists.append(ax.add_patch(MplPolygon(poly, closed=True, facecolor=color, edgecolor=color,
                                                         alpha=0.25, linewidth=1)))
    if cmask.type in ("File", "Math", "Polygon", "Bandpass", "Wedge") and cmask.mask is not None \
            and cmask.mask.max() > cmask.mask.min():
        cs = ax.contour(np.arange(nx), np.arange(ny), (cmask.mask > 0).astype(float), levels=[0.5],
                        colors=[color], linewidths=0.8, linestyles=":")
        cmask.artists.append(cs)
    # while one of its handles is dragged (blitting), the rebuilt outline is animated too: as an
    # ordinary artist a full redraw mid-drag baked it into the saved background, and that frozen copy
    # trailed behind the mask as a phantom until the release
    handles = (moving or cmask).handles
    dragging = any(getattr(h, "dragging", False) for h in handles)
    for art in cmask.artists:
        art.set_visible(cmask.enabled and cmask.shown)
        art.set_animated(dragging)
    # (the axes limits used to be reset to the whole pattern here, undoing the user's zoom on every
    # drag; the image axes no longer autoscale, so the contour cannot change them either)
    ax.set_autoscale_on(False)
    from .utils import refreshCanvas  # noqa: E402
    refreshCanvas(self.Fig.Diffraction.canvas, *handles)


def _tell(self, icon, msg, title):
    from .utils import notifDLG
    notifDLG(self, self, icon, msg, title)
