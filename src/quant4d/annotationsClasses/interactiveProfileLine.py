"""
ProfileLine — the line of the line-profile tool: an :class:`InteractiveLine` that can be selected and has a width.

* click on the line (or its band)  → select it (drawn in the highlight colour); a click elsewhere on the image deselects
* ``+`` / ``-`` while selected      → the width grows / shrinks by one pixel (no limit; as in Digital Micrograph)
* drag an end point                 → move that end; **Shift** snaps the line to multiples of 45° (0, 45, 90, ...)
* drag the line or its band         → move the whole line; Shift has no effect
* the line is never shorter than one pixel

Signals (besides :class:`InteractiveLine`'s ``updateLine``)
-------
widthChanged(int) : the width in pixels
selectedChanged(bool)
finished          : a drag ended (released)

Public attributes
-----------------
width    : int (≥ 1), the number of pixels averaged across the line
selected : bool
band     : matplotlib.patches.Polygon — the shaded band, shown when the width is more than one pixel
"""
from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.backend_bases import MouseButton
from matplotlib.patches import FancyArrowPatch, Polygon as MplPolygon
from PyQt5 import QtCore as qtc

from ..callbacks.compute.profile import enforce_min_length, snap_angle
from ._geometry import shift_held
from .interactiveLine import LINE_TOL, InteractiveLine

SELECTED_COLOR = "#ffd400"
_WIDER_KEYS = ("+", "=")
_NARROWER_KEYS = ("-", "_")
from ._keys import set_key_target


class ProfileLine(InteractiveLine):
    widthChanged = qtc.pyqtSignal(int)
    selectedChanged = qtc.pyqtSignal(bool)
    finished = qtc.pyqtSignal()

    def __init__(self, axis, ends, color: Any = "r", width: int = 1, selected: bool = False):
        super().__init__(axis, ends, color)
        self.base_color = color
        self._width = 1
        self._selected = False
        self._key_cid = None
        self.band = axis.add_patch(MplPolygon(np.zeros((4, 2)), closed=True, facecolor=color, edgecolor="none",
                                              alpha=0.25, zorder=8, visible=False))
        self.direction = axis.add_patch(FancyArrowPatch(
            tuple(self.ends[0]), tuple(self.ends[1]), arrowstyle="-|>", mutation_scale=13,
            shrinkA=0, shrinkB=0, color=color, linewidth=1.5, zorder=10,
        ))
        self.width = width
        self._draw_ends()
        self.select(selected)

    # ------------------------------------------------------------------ state
    @property
    def width(self) -> int:
        return self._width

    @width.setter
    def width(self, value) -> None:
        w = max(1, int(round(float(value))))
        if w == self._width:
            return
        self._width = w
        self._update_band()
        self.canvas.draw_idle()
        self.widthChanged.emit(w)
        self.updateLine.emit()

    @property
    def selected(self) -> bool:
        return self._selected

    def select(self, on: bool = True) -> None:
        on = bool(on)
        color = SELECTED_COLOR if on else self.base_color
        self.line.set_color(color)
        self.line.set_markeredgecolor(color)
        self.band.set_facecolor(color)
        self.direction.set_color(color)
        changed = on != self._selected
        self._selected = on
        self.canvas.draw_idle()
        if changed:
            self.selectedChanged.emit(on)

    @property
    def length(self) -> float:
        d = self.ends[1] - self.ends[0]
        return float(np.hypot(d[0], d[1]))

    def set_ends(self, ends) -> None:
        """Move the line to *ends* (at least one pixel long) and tell the listeners."""
        e = np.asarray(ends, float).reshape(2, 2).copy()
        e[1] = enforce_min_length(e[0], e[1])
        self.ends = e
        self._draw_ends()
        self.canvas.draw_idle()
        self.updateLine.emit()

    # ------------------------------------------------------------------ drawing
    def _normal(self) -> np.ndarray:
        d = self.ends[1] - self.ends[0]
        length = float(np.hypot(d[0], d[1]))
        return np.array([-d[1], d[0]]) / length if length > 0 else np.array([0.0, 1.0])

    def _update_band(self) -> None:
        if self._width <= 1:
            self.band.set_visible(False)
            return
        n = self._normal() * self._width / 2.0
        a, b = self.ends
        self.band.set_xy(np.array([a + n, b + n, b - n, a - n]))
        self.band.set_visible(self.line.get_visible())

    def _draw_ends(self) -> None:
        super()._draw_ends()
        self._update_band()
        start, end = self.ends
        # Keep the tip clear of the endpoint handle.
        self.direction.set_positions(tuple(start), tuple(start + 0.82 * (end - start)))

    def remove(self):
        super().remove()
        try:
            self.band.remove()
            self.direction.remove()
        except (ValueError, NotImplementedError):
            pass

    # ------------------------------------------------------------------ hit testing
    def _line_tol(self) -> float:
        """Screen pixels from the line that still grab it: at least the usual, and the band's half width."""
        if self._width <= 1:
            return LINE_TOL
        mid = self.ends.mean(axis=0)
        a = self.axis.transData.transform(mid)
        b = self.axis.transData.transform(mid + self._normal() * self._width / 2.0)
        return max(LINE_TOL, float(np.hypot(*(b - a))))

    # ------------------------------------------------------------------ events
    def connect(self):
        super().connect()
        self._key_cid = self.canvas.mpl_connect("key_press_event", self.on_key)

    def disconnect(self):
        if self._key_cid is not None:
            self.canvas.mpl_disconnect(self._key_cid)
            self._key_cid = None
        super().disconnect()

    def startDrag(self, event, grab: int = 1) -> None:
        """Begin dragging an end of this (new) line from the mouse *event*, as if it had been pressed."""
        self._grab = grab
        self._press = (self.ends.copy(), event.xdata, event.ydata)
        InteractiveLine.lock = self
        set_key_target(self.canvas, self)     # the arrow keys move it now

    def on_press(self, event):
        if (event.button == MouseButton.LEFT and event.inaxes is self.axis and event.xdata is not None
                and self.line.get_visible() and InteractiveLine.lock is None):
            self.select(self._hit(event) is not None)
        super().on_press(event)

    def on_release(self, event):
        was_dragging = InteractiveLine.lock is self
        super().on_release(event)
        if was_dragging:
            self.finished.emit()

    def on_key(self, event):
        if not self.line.get_visible():            # any line profile on this window, selected or not
            return
        key = event.key or ""
        if key in _WIDER_KEYS:
            self.width = self._width + 1
        elif key in _NARROWER_KEYS:
            self.width = self._width - 1

    def _constrain(self, ends: np.ndarray, grab, event) -> np.ndarray:
        """An end dragged: Shift snaps the line to 45° steps; never shorter than a pixel.  Moving the
        whole line is not constrained."""
        if not isinstance(grab, int):
            return ends
        fixed, moving = ends[1 - grab], ends[grab]
        if shift_held(event):
            moving = snap_angle(fixed, moving)
        out = ends.copy()
        out[grab] = enforce_min_length(fixed, moving)
        return out
