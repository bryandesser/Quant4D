"""Zoom and pan for the plot windows (FFT, line profile), as on the image windows
(feedback 2026-12-22): the mouse wheel zooms about the cursor, a left-drag pans, a double-click
shows the whole plot again.  The view never goes beyond the whole plot, and it is kept (in
proportion) when the plot is drawn again with new limits, e.g. while the region is dragged.

``lock_y`` (the line profile, feedback 2026-12-23): the wheel and the drag act on x alone, the
y limits stay.  Ctrl+drag scales the axes about the press: right / up zooms x / y in, left / down
out (with ``lock_y`` too: the one way to change y there)."""
from __future__ import annotations

import math

ZOOM_STEP = 1.25
PAN_THRESHOLD_PX = 4
SCALE_PX = 120          # Ctrl+drag: this many pixels scale an axis by e


def _clamp(lim, full):
    """*lim* (a, b) inside *full*, with *lim*'s direction kept and its span at most *full*'s."""
    a, b = lim
    lo_f, hi_f = sorted(full)
    span = min(abs(b - a), hi_f - lo_f)
    lo = min(max(min(a, b), lo_f), hi_f - span)
    return (lo, lo + span) if a <= b else (lo + span, lo)


class PlotZoom:
    def __init__(self, ax, canvas, lock_y: bool = False):
        self.ax, self.canvas = ax, canvas
        self.lock_y = lock_y
        self.full = None                 # ((x0, x1), (y0, y1)): the whole plot
        self._press = None
        canvas.mpl_connect("scroll_event", self._scroll)
        canvas.mpl_connect("button_press_event", self._down)
        canvas.mpl_connect("motion_notify_event", self._move)
        canvas.mpl_connect("button_release_event", self._up)

    @property
    def zoomed(self) -> bool:
        if self.full is None:
            return False
        return (tuple(self.ax.get_xlim()), tuple(self.ax.get_ylim())) != self.full

    def setFull(self, xlim, ylim) -> None:
        """The plot's limits are now *xlim*, *ylim*: show them all, or keep a zoom in proportion."""
        new = (tuple(map(float, xlim)), tuple(map(float, ylim)))
        if self.full is not None and self.zoomed:
            frac = []
            for cur, old in zip((self.ax.get_xlim(), self.ax.get_ylim()), self.full):
                span = (old[1] - old[0]) or 1.0
                frac.append(((cur[0] - old[0]) / span, (cur[1] - old[0]) / span))
            self.full = new
            for (f0, f1), full, setter in zip(frac, new, (self.ax.set_xlim, self.ax.set_ylim)):
                span = full[1] - full[0]
                setter(_clamp((full[0] + f0 * span, full[0] + f1 * span), full))
        else:
            self.full = new
            self.ax.set_xlim(*new[0])
            self.ax.set_ylim(*new[1])

    def reset(self) -> None:
        if self.full is not None:
            self.ax.set_xlim(*self.full[0])
            self.ax.set_ylim(*self.full[1])
            self.canvas.draw_idle()

    def zoom(self, factor: float, centre=None) -> None:
        """Zoom in by *factor* (> 1) or out (< 1) about *centre* (data x, y; default: the view's centre)."""
        if self.full is None:
            return
        for k, (lim, full, setter) in enumerate(zip((self.ax.get_xlim(), self.ax.get_ylim()), self.full,
                                                    (self.ax.set_xlim, self.ax.set_ylim))):
            if k == 1 and self.lock_y:
                continue
            c = (lim[0] + lim[1]) / 2 if centre is None else centre[k]
            setter(_clamp((c + (lim[0] - c) / factor, c + (lim[1] - c) / factor), full))
        self.canvas.draw_idle()

    def scale(self, fx: float, fy: float, centre) -> None:
        """Zoom x by *fx* and y by *fy* (> 1 in) about *centre* (data x, y), from the current view."""
        if self.full is None:
            return
        for lim, full, f, c, setter in zip((self.ax.get_xlim(), self.ax.get_ylim()), self.full, (fx, fy), centre,
                                           (self.ax.set_xlim, self.ax.set_ylim)):
            setter(_clamp((c + (lim[0] - c) / f, c + (lim[1] - c) / f), full))
        self.canvas.draw_idle()

    def _scroll(self, event) -> None:
        if event.inaxes is not self.ax or event.xdata is None:
            return
        self.zoom(ZOOM_STEP ** float(event.step), (event.xdata, event.ydata))

    def _down(self, event) -> None:
        if event.inaxes is not self.ax or event.button != 1:
            return
        if getattr(event, "dblclick", False):
            self.reset()
            return
        ctrl = "ctrl" in (event.key or "") or "control" in (event.key or "")
        self._press = (event.x, event.y, self.ax.get_xlim(), self.ax.get_ylim(), False)
        self._scaling = (event.xdata, event.ydata) if ctrl else None

    def _move(self, event) -> None:
        if self._press is None or self.full is None or event.x is None:
            return
        x0, y0, xlim, ylim, panning = self._press
        if not panning and abs(event.x - x0) + abs(event.y - y0) < PAN_THRESHOLD_PX:
            return
        self._press = (x0, y0, xlim, ylim, True)
        if getattr(self, "_scaling", None) is not None:
            # from the limits at the press, so the scale follows the pointer back and forth
            self.ax.set_xlim(*xlim)
            self.ax.set_ylim(*ylim)
            self.scale(math.exp((event.x - x0) / SCALE_PX), math.exp((event.y - y0) / SCALE_PX), self._scaling)
            return
        inv = self.ax.transData.inverted()
        (ax0, ay0), (ax1, ay1) = inv.transform((x0, y0)), inv.transform((event.x, event.y))
        # limits as at the press, so the grabbed point stays under the pointer
        self.ax.set_xlim(_clamp((xlim[0] - (ax1 - ax0), xlim[1] - (ax1 - ax0)), self.full[0]))
        if not self.lock_y:
            self.ax.set_ylim(_clamp((ylim[0] - (ay1 - ay0), ylim[1] - (ay1 - ay0)), self.full[1]))
        self.canvas.draw_idle()

    def _up(self, event) -> None:
        self._press = None
        self._scaling = None
