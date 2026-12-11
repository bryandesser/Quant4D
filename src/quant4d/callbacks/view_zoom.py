"""Zoom and view linking for the image windows.

* Left-drag on an image (not on an annotation, no toolbar mode active): pan.
* Mouse wheel: zoom in/out about the cursor.  Keys (as in Digital Micrograph): ``Ctrl++`` / ``Ctrl+=``
  zoom in, ``Ctrl+-`` zoom out (about the centre of the view), ``Home`` (also ``h``/``r``, matplotlib's)
  back to the whole image.  The plain ``+`` and ``-`` keys are not zoom keys: they change the width of a
  selected line profile.
* Zooming never goes beyond the whole image: zooming or panning out further (also with the
  toolbar) is clamped to the image, so no black margin appears and a real-space ROI cannot be
  placed off the scan.
* All the images of one space (the diffraction pattern and its mask; the real-space image, its mask
  and the CoM/DPC images) show the same view: zooming one zooms them all.
* The toolbar's Home goes back to the whole image of the current dataset (its view history was
  started before the dataset was loaded, so Home used to restore placeholder limits).
"""
from __future__ import annotations

from typing import Any

import matplotlib as mpl
import numpy as np
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

__all__ = ["connectZoom", "zoomDirection", "PAN_THRESHOLD_PX", "ensureLinked", "zoomView", "resetView", "imageExtent", "linkedFigures", "resetNavigation"]

ZOOM_STEP = 1.25            # per wheel notch or key press
PAN_THRESHOLD_PX = 4        # a press moves this far before it pans (a click or double-click doesn't)
_EXCLUDED = ("Preview", "ColorWheel")       # not linked to the other images of their space
# matplotlib's default keys that make no sense on an image window (log axes, grid, closing it)
_IGNORED_KEYMAPS = ("keymap.xscale", "keymap.yscale", "keymap.grid", "keymap.grid_minor",
                    "keymap.quit", "keymap.quit_all")


def imageExtent(self, id) -> Any:
    """``((x0, x1), (y0, y1))`` of the image shown in window *id* (x0 < x1, y0 < y1), or None."""
    image = self.ImageAx[id] if id in self.ImageAx else None
    if image is None:
        return None
    left, right, bottom, top = image.get_extent()
    return (min(left, right), max(left, right)), (min(bottom, top), max(bottom, top))


def linkedFigures(self, id) -> list:
    """The other windows showing the same space at the same size as *id*."""
    fig = self.Fig[id]
    ext = imageExtent(self, id)
    if id in _EXCLUDED or ext is None:
        return []
    out = []
    for other in self.G.ImgID:
        o = self.Fig[other]
        if other == id or other in _EXCLUDED or o is None or o.space != fig.space:
            continue
        if imageExtent(self, other) == ext:
            out.append(o)
    return out


def _clamp(lim, full):
    """Limits *lim* (in either order) kept within *full* = (lo, hi): no wider, and shifted inside."""
    lo, hi = sorted(lim)
    flo, fhi = full
    width = min(hi - lo, fhi - flo)
    centre = min(max((lo + hi) / 2, flo + width / 2), fhi - width / 2)
    new = (centre - width / 2, centre + width / 2)
    return new if lim[0] <= lim[1] else new[::-1]


def _onLimitsChanged(self, id) -> None:
    """A window's view changed (wheel, keys, toolbar zoom/pan/home): clamp it to the image and show
    the same view in the linked windows."""
    if getattr(self, "_syncingView", False):
        return
    ext = imageExtent(self, id)
    if ext is None:
        return
    self._syncingView = True
    try:
        ax = self.Fig[id].ax
        xlim, ylim = _clamp(ax.get_xlim(), ext[0]), _clamp(ax.get_ylim(), ext[1])
        if not (np.allclose(xlim, ax.get_xlim()) and np.allclose(ylim, ax.get_ylim())):
            ax.set_xlim(xlim)
            ax.set_ylim(ylim)
        for other in linkedFigures(self, id):
            if not (np.allclose(other.ax.get_xlim(), xlim) and np.allclose(other.ax.get_ylim(), ylim)):
                other.ax.set_xlim(xlim)
                other.ax.set_ylim(ylim)
                other.canvas.draw_idle()
    finally:
        self._syncingView = False


def zoomView(self, id, factor, centre=None) -> None:
    """Zoom window *id* by *factor* (< 1 zooms in) about *centre* (data x, y; default: the view's centre)."""
    ax = self.Fig[id].ax
    xlim, ylim = np.asarray(ax.get_xlim(), float), np.asarray(ax.get_ylim(), float)
    if centre is None:
        centre = (xlim.mean(), ylim.mean())
    cx, cy = centre
    ax.set_xlim(cx + (xlim - cx) * factor)      # the point under the cursor stays put
    ax.set_ylim(cy + (ylim - cy) * factor)
    self.Fig[id].canvas.draw_idle()


def resetView(self, id) -> None:
    """Show the whole image in window *id* (and its linked windows)."""
    ext = imageExtent(self, id)
    if ext is None:
        return
    ax = self.Fig[id].ax
    (x0, x1), (y0, y1) = ext
    ax.set_xlim((x0, x1) if ax.get_xlim()[0] <= ax.get_xlim()[1] else (x1, x0))
    ax.set_ylim((y0, y1) if ax.get_ylim()[0] <= ax.get_ylim()[1] else (y1, y0))
    self.Fig[id].canvas.draw_idle()


def resetNavigation(ax) -> None:
    """Start the toolbar's view history at the current (whole-image) view, so Home returns there."""
    toolbar = getattr(ax.figure.canvas, "toolbar", None)
    if toolbar is not None and hasattr(toolbar, "update") and hasattr(toolbar, "push_current"):
        toolbar.update()
        toolbar.push_current()


def _onScroll(self, id, event) -> None:
    if event.inaxes is not self.Fig[id].ax or event.xdata is None:
        return
    zoomView(self, id, 1 / ZOOM_STEP if event.step > 0 else ZOOM_STEP, (event.xdata, event.ydata))


_ZOOM_IN_KEYS = frozenset({"ctrl+=", "ctrl++", "cmd+=", "cmd++"})       # matplotlib's key strings for Ctrl+=, Ctrl++
_ZOOM_OUT_KEYS = frozenset({"ctrl+-", "ctrl+_", "cmd+-", "cmd+_"})
_QT_IN = (qtc.Qt.Key.Key_Plus, qtc.Qt.Key.Key_Equal)
_QT_OUT = (qtc.Qt.Key.Key_Minus, qtc.Qt.Key.Key_Underscore)


def zoomDirection(event) -> int:
    """+1 for the zoom-in chord (Ctrl++, Ctrl+=, also the numpad's), -1 for zoom-out (Ctrl+-), else 0.

    The Qt key event is read when there is one (independent of the keyboard layout and of how matplotlib
    spells the chord); a bare matplotlib event (tests, notebooks) is matched by its key string.  Without
    Ctrl (Cmd on macOS) a key is never a zoom key."""
    gui = getattr(event, "guiEvent", None)
    if gui is not None and hasattr(gui, "modifiers") and hasattr(gui, "key"):
        if gui.modifiers() & qtc.Qt.KeyboardModifier.ControlModifier:
            if gui.key() in _QT_IN:
                return 1
            if gui.key() in _QT_OUT:
                return -1
            return 0
        return 0
    key = event.key or ""
    return 1 if key in _ZOOM_IN_KEYS else -1 if key in _ZOOM_OUT_KEYS else 0


def handleKey(self, id, event) -> bool:
    """Zoom keys; returns True if *event* was one of them (or a key ignored on image windows)."""
    key = event.key or ""
    direction = zoomDirection(event)
    if direction:
        zoomView(self, id, 1 / ZOOM_STEP if direction > 0 else ZOOM_STEP)
        return True
    if key in mpl.rcParams["keymap.home"]:
        resetView(self, id)
        return True
    return any(key in mpl.rcParams[k] for k in _IGNORED_KEYMAPS)


def _annotationBusy(self) -> bool:
    """An annotation is being dragged, or a click tool (polygon drawing) is active.  (The cross-align
    lines only take presses on themselves: their lock says when one is dragged.)"""
    from ..annotationsClasses.interactiveCircle import InteractiveCircle
    from ..annotationsClasses.interactiveEllipse import InteractiveEllipse
    from ..annotationsClasses.interactiveLine import InteractiveLine
    from ..annotationsClasses.interactivePoint import InteractivePoint
    from ..annotationsClasses.interactivePolygon import InteractivePolygon
    from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
    if any(cls.lock is not None for cls in (InteractiveCircle, InteractiveEllipse, InteractiveLine, InteractivePoint,
                                            InteractivePolygon, InteractiveRectangle)):
        return True
    return any(getattr(obj, name, None) is not None
               for obj, name in ((self.A, "_tmp_selector"), (self, "_cdSelector")))


def _onPanPress(self, id, event) -> None:
    fig = self.Fig[id]
    toolbar = getattr(fig.canvas, "toolbar", None)
    if (event.button != 1 or event.inaxes is not fig.ax or event.xdata is None or event.dblclick
            or (toolbar is not None and getattr(toolbar, "mode", "")) or imageExtent(self, id) is None):
        self._pan = None
        return
    ax = fig.ax
    self._pan = {"id": id, "xy": (event.x, event.y), "inv": ax.transData.inverted().frozen(),
                 "xlim": ax.get_xlim(), "ylim": ax.get_ylim(), "active": False}


def _onPanMove(self, id, event) -> None:
    pan = getattr(self, "_pan", None)
    if pan is None or pan["id"] != id or event.x is None:
        return
    if not pan["active"]:
        if np.hypot(event.x - pan["xy"][0], event.y - pan["xy"][1]) < PAN_THRESHOLD_PX:
            return
        if _annotationBusy(self):           # the press picked an annotation: that is a drag, not a pan
            self._pan = None
            return
        pan["active"] = True
        from matplotlib.backend_tools import Cursors
        self.Fig[id].canvas.set_cursor(Cursors.MOVE)
    # the data point under the press follows the mouse (inverse transform frozen at the press)
    d0 = np.asarray(pan["inv"].transform(pan["xy"]))
    d1 = np.asarray(pan["inv"].transform((event.x, event.y)))
    shift = d0 - d1
    ax = self.Fig[id].ax
    ax.set_xlim(np.asarray(pan["xlim"]) + shift[0])
    ax.set_ylim(np.asarray(pan["ylim"]) + shift[1])
    self.Fig[id].canvas.draw_idle()


def _onPanRelease(self, id, event) -> None:
    pan = getattr(self, "_pan", None)
    self._pan = None
    if pan is not None and pan["active"]:
        from matplotlib.backend_tools import Cursors
        self.Fig[id].canvas.set_cursor(Cursors.POINTER)
        toolbar = getattr(self.Fig[id].canvas, "toolbar", None)
        if toolbar is not None and hasattr(toolbar, "push_current"):
            toolbar.push_current()          # the toolbar's back/forward know this view


def connectZoom(self) -> None:
    """Connect wheel zoom, zoom keys and view linking for every image window; called once from slotsSignals."""
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is None:
            continue
        fig.canvas.mpl_connect("scroll_event", lambda e, _id=id: _onScroll(self, _id, e))
        fig.canvas.mpl_connect("button_press_event", lambda e, _id=id: _onPanPress(self, _id, e))
        fig.canvas.mpl_connect("motion_notify_event", lambda e, _id=id: _onPanMove(self, _id, e))
        fig.canvas.mpl_connect("button_release_event", lambda e, _id=id: _onPanRelease(self, _id, e))
        fig.zoomKeys = lambda e, _id=id: handleKey(self, _id, e)
        fig.canvas.setContextMenuPolicy(qtc.Qt.ContextMenuPolicy.CustomContextMenu)
        fig.canvas.customContextMenuRequested.connect(lambda pos, _id=id: imageMenu(self, _id, pos))
        ensureLinked(self, id)


def imageMenu(self, id, pos) -> None:
    """Right-click on an image: **Reset view** (the whole image, as Home).  Not when the right click
    opened an annotation's own menu (a real-space ROI, the custom-detector centre axis)."""
    if qtw.QApplication.activePopupWidget() is not None:
        return
    fig = self.Fig[id]
    menu = qtw.QMenu(fig.canvas)
    action = menu.addAction("Reset view")
    assert action is not None
    action.setToolTip("Show the whole image (Home)")
    action.triggered.connect(lambda *_: resetView(self, id))
    from .profile_tools import addToolActions  # noqa: E402
    addToolActions(self, id, menu)              # Line profile, ...
    self._imageMenu = menu                      # keep a reference while it is shown
    menu.popup(fig.canvas.mapToGlobal(pos))


def ensureLinked(self, id) -> None:
    """Watch window *id*'s view limits (clamping and linking).  ``Axes.cla()`` replaces the axes'
    callback registry, so this is checked again whenever the image is drawn."""
    ax = self.Fig[id].ax
    if getattr(ax, "_q4dWatched", None) is ax.callbacks:
        return
    ax.callbacks.connect("xlim_changed", lambda _ax, _id=id: _onLimitsChanged(self, _id))
    ax.callbacks.connect("ylim_changed", lambda _ax, _id=id: _onLimitsChanged(self, _id))
    ax._q4dWatched = ax.callbacks
