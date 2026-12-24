from typing import Any
from matplotlib.backend_bases import MouseButton, MouseEvent
from matplotlib.backend_tools import Cursors
from PyQt5 import QtCore as qtc
import numpy as np
from ._keys import set_key_target


class InteractivePoint(qtc.QObject):
    """
    Wraps an existing matplotlib scatter artist to make it draggable.

    Parameters
    ----------
    point : matplotlib PathCollection (scatter artist)
        The artist to make interactive.  The artist must already be added
        to an axes before constructing InteractivePoint.

    Signal
    ------
    positionChanged
        Emitted whenever the point moves (on_motion).  Replaces the
        previously mis-named ``redrawCircle`` signal.
    """
    positionChanged = qtc.pyqtSignal()
    rightClick = qtc.pyqtSignal(MouseEvent)      # a right click on the point (for a context menu)
    doubleClick = qtc.pyqtSignal(MouseEvent)     # a left double-click on the point

    lock = None  # only one can be animated at a time

    def __init__(self, point):
        super().__init__()
        self.point = point
        self.press = None
        self.idx = 0
        self.background = None
        self.radius = 1
        # Artists that move with this point (e.g. the DPC segment lines, the scan-direction arrows):
        # a callable returning them, blitted with the point while it is dragged.
        self.companions: Any = None
        self.isAxis = False     # a custom mask's centre axis (customDetectorCallbacks)
        self.snapToPixels = False   # moves land on whole pixels (the real-space point ROI: one frame)
        self.bounds: Any = None     # ((xmin, xmax), (ymin, ymax)): moves stay inside (the scan's frames)

    def _placed(self, new) -> np.ndarray:
        """*new* (x, y) as the point may take it: on whole pixels if it snaps, inside its bounds."""
        new = np.asarray(new, float)
        if self.snapToPixels:
            new = np.round(new)
        if self.bounds is not None:
            (x0, x1), (y0, y1) = self.bounds
            new = np.array([min(max(new[0], x0), x1), min(max(new[1], y0), y1)])
        return new

    def disconnect(self):
        """Stop listening to the mouse.  A removed annotation that kept its handlers went on reacting
        to every hover/click on the canvas (drawing artists no longer in a figure, emitting moves)."""
        canvas = getattr(self, "_canvas", None)
        for name in ('cidpress', 'cidrelease', 'cidmotion'):
            cid = getattr(self, name, None)
            if cid is not None and canvas is not None:
                canvas.mpl_disconnect(cid)
            setattr(self, name, None)
        self._stopDrawHandler()
        if InteractivePoint.lock is self:
            InteractivePoint.lock = None

    def _stopDrawHandler(self):
        handler = getattr(self, "_ciddraw", None)
        if handler is not None:
            canvas, cid = handler
            canvas.mpl_disconnect(cid)
        self._ciddraw = None

    def remove(self):
        'remove the point from the plot and stop listening to the mouse'
        self.disconnect()
        self.point.remove()

    def connect(self):
        'connect to all the events we need'
        self._canvas = self.point.figure.canvas      # kept: point.figure is None once removed
        self.cidpress = self._canvas.mpl_connect('button_press_event', self.on_press)
        self.cidrelease = self._canvas.mpl_connect('button_release_event', self.on_release)
        self.cidmotion = self._canvas.mpl_connect('motion_notify_event', self.on_motion)

    def on_press(self, event):
        if event.inaxes != self.point.axes:
            return
        if InteractivePoint.lock is not None:
            return
        if not self.point.get_visible():        # hidden (e.g. a disabled custom mask): not interactive
            return

        # check that mouse press contains one of the InteractivePoints
        contains, attrd = self.point.contains(event)

        if not contains:
            return
        if event.button == MouseButton.RIGHT:   # a menu, not a drag
            self.rightClick.emit(event)
            return
        if event.button == MouseButton.LEFT and getattr(event, "dblclick", False):
            self.doubleClick.emit(event)        # an action, not a drag
            return
        # if the point is contained, save point index (i.e. adfInner or adfOuter)
        self.idx = attrd["ind"][0]

        # save info to the self.press
        # a copy: get_offsets() is the artist's own array, which the drag writes to (a view here made
        # every motion add its move to an already-moved start, so points ran ahead of the mouse)
        self.press = np.array(self.point.get_offsets()[attrd["ind"][0]], dtype=float), event.xdata, event.ydata

        InteractivePoint.lock = self
        set_key_target(self.point.figure.canvas, self)     # the arrow keys move it now

        # Blit while dragging: draw everything but the point, keep that as the background.  Any full
        # redraw during the drag (e.g. one the move itself triggers) would leave the animated point
        # out, so a draw_event handler takes the new background and paints the point back on.
        canvas = self.point.figure.canvas
        self.point.set_animated(True)
        for art in self._companionArtists():
            art.set_animated(True)
        self._ciddraw = (canvas, canvas.mpl_connect('draw_event', self._on_draw))
        canvas.draw()                   # → _on_draw: background + point

        # update cursor
        canvas.set_cursor(Cursors.HAND)
        canvas.blit(self.point.axes.bbox)

    def _on_draw(self, event):
        """A full redraw while dragging: new background, and the point painted back on top."""
        if self.press is None or self.point.axes is None:
            return
        canvas = self.point.figure.canvas
        self.background = canvas.copy_from_bbox(self.point.axes.bbox)
        self._drawArtists()

    def _companionArtists(self):
        try:
            return [a for a in (self.companions() if self.companions is not None else []) if a is not None]
        except (AttributeError, TypeError):
            return []

    def _drawArtists(self):
        axes = self.point.axes
        for art in self._companionArtists():
            if art.get_visible() and art.axes is axes:
                axes.draw_artist(art)
        axes.draw_artist(self.point)

    def restoreBackground(self):
        """While dragged: the saved background, the point and its companions, put on screen;
        otherwise a normal redraw."""
        canvas = self.point.figure.canvas
        if self.press is None or self.background is None:
            canvas.draw_idle()
            return
        canvas.restore_region(self.background)
        self._drawArtists()
        canvas.blit(self.point.axes.bbox)

    def on_motion(self, event):
        # monitor mouse location, if hovering over a Draggable point,
        # change the cursor to HAND, if not, return to standard pointer
        if self.point.figure is None:       # removed by another handler of this same event
            return
        contains, _ = self.point.contains(event)  # ,radius=self.radius)
        if contains:
            self.point.figure.canvas.set_cursor(Cursors.HAND)
        else:
            self.point.figure.canvas.set_cursor(Cursors.POINTER)

        if InteractivePoint.lock is not self:
            return
        if event.inaxes != self.point.axes:
            return

        if self.press is None:
            return
        self.point.center, xpress, ypress = self.press
        dx = event.xdata - xpress
        dy = event.ydata - ypress
        centers = self.point.get_offsets()
        new = np.array([self.point.center[0] + dx, self.point.center[1] + dy])
        centers[self.idx] = self._placed(new)

        self.point.set_offsets(centers)

        # restore the background region, draw the point (and its companions) and put it on screen
        self.restoreBackground()

        # notify listeners (e.g. associated circle/annulus or ROI callback)
        self.positionChanged.emit()

    def on_release(self, event):
        'on release we reset the press data'
        if InteractivePoint.lock is not self:
            return

        self.press = None
        InteractivePoint.lock = None
        self._stopDrawHandler()

        # update cursor
        self.point.figure.canvas.set_cursor(Cursors.POINTER)

        # turn off the rect animation property and reset the background
        self.point.set_animated(False)
        for art in self._companionArtists():
            art.set_animated(False)
        self.background = None

        # redraw the full figure
        self.point.figure.canvas.draw()

        # the drag is over: a final update (the Reduced calculation policy waits for this one)
        self.positionChanged.emit()

    def nudge(self, dx: float, dy: float) -> bool:
        """Move by (dx, dy) data units (the arrow keys), as a drag would (whole pixels for a point
        that snaps to them)."""
        centers = np.asarray(self.point.get_offsets(), float).copy()
        new = centers[self.idx] + (dx, dy)
        centers[self.idx] = self._placed(new)
        self.point.set_offsets(centers)
        self.point.figure.canvas.draw_idle()
        self.positionChanged.emit()
        return True

    @property
    def dragging(self) -> bool:
        """True while the user is dragging this point."""
        return self.press is not None

    def setPointPickerRadius(self, radius):
        self.radius = radius / 2
        self.point.set_sizes(2 * [self.radius / 2])

    # ------------------------------------------------------------------
    # Convenience API for standalone ROI use
    # ------------------------------------------------------------------

    @property
    def position(self):
        """Current (x, y) position as a 1-D NumPy array (a copy: not tied to the artist's offsets)."""
        return np.array(self.point.get_offsets()[self.idx], dtype=float)

    @position.setter
    def position(self, xy):
        """Move the point to *xy* = (x, y) without triggering a signal."""
        offsets = self.point.get_offsets().copy()
        offsets[self.idx] = xy
        self.point.set_offsets(offsets)

    def redraw(self):
        """Refresh the artist after an external position change."""
        self.point.figure.canvas.draw_idle()
