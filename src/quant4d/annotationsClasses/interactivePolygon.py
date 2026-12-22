"""
InteractivePolygon — an editable, draggable, rotatable closed-polygon annotation.

After vertices are obtained from matplotlib's PolygonSelector (which handles
the interactive drawing), this class wraps the result in an editable patch,
used as MATLAB's ``images.roi.Polygon``:

* drag a vertex handle            → move that vertex
* drag just outside a vertex      → rotate about the centre (the mean of the vertices);
                                    the cursor shows a curved double arrow there
* drag inside                     → move the whole polygon

Signals
-------
updatePoly : emitted on every change while dragging, and once more on release
rightClick : emitted on right mouse button press

Public attributes
-----------------
vertices : np.ndarray, shape (N, 2)  — polygon vertices in data coordinates
rotation : float — degrees turned so far (informative; the vertices carry the shape)
patch    : matplotlib.patches.Polygon
handles  : PathCollection — one handle per vertex
"""

from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.backend_bases import MouseButton, MouseEvent
from matplotlib.backend_tools import Cursors
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.path import Path
from PyQt5 import QtCore as qtc

from ._geometry import (HANDLE_PICK_PX, nearest_handle, corner_action, rotation_matrix, rotate_cursor_angle,
                        set_rotate_cursor, shift_held, snap_angle, turn)
from ._keys import set_key_target


class InteractivePolygon(qtc.QObject):
    """
    Parameters
    ----------
    axis     : matplotlib.axes.Axes
    vertices : array-like, shape (N, 2)  — (x, y) in data units
    color    : matplotlib colour spec (default ``'r'``)
    """

    updatePoly = qtc.pyqtSignal()
    rightClick = qtc.pyqtSignal(MouseEvent)

    lock: 'InteractivePolygon | None' = None    # only one polygon is dragged at a time

    def __init__(self, axis, vertices, color: Any = 'r'):
        super().__init__()
        self.vertices = np.asarray(vertices, float).copy()
        self.rotation = 0.0
        self.color = color
        self.axis = axis
        self.canvas = axis.figure.canvas
        self._press = None      # (vertices0, rotation0, xpress, ypress) while dragging
        self._transform = None  # 'translate' | 'vertex_<i>' | 'rotate'

        self.patch = axis.add_patch(MplPolygon(
            self.vertices, closed=True, animated=False,
            linewidth=1.5, edgecolor=color, facecolor='none'))
        self.handles = axis.scatter(self.vertices[:, 0], self.vertices[:, 1], color=[color], s=30,
                                    zorder=5, animated=False)
        self.background = None  # taken when a drag starts
        self.companions: Any = None  # callable → artists that move with the polygon (drawn while dragged)
        self.canvas.draw_idle()

    # ------------------------------------------------------------------ geometry
    def _contains_point(self, x: float, y: float) -> bool:
        closed_verts = np.vstack([self.vertices, self.vertices[0]])
        return Path(closed_verts).contains_point((x, y))

    def _hit(self, event) -> str | None:
        """The action under the mouse: 'vertex_<i>', 'rotate', 'translate' or None."""
        inside = (event.xdata is not None and event.ydata is not None
                  and self._contains_point(event.xdata, event.ydata))
        if self.handles.get_visible():
            what, i = corner_action(self.axis, self.vertices, event, inside)
            if what == 'corner':
                return f'vertex_{i}'
            if what == 'rotate':
                return 'rotate'
        return 'translate' if inside else None

    def vertex_at(self, event) -> int | None:
        """Index of the vertex under the mouse *event* (within the handle's pick distance), or None."""
        i, d = nearest_handle(self.axis, self.vertices, event)
        return i if d <= HANDLE_PICK_PX else None

    def edge_at(self, event, tolerance: float = 6.0) -> tuple[int, np.ndarray] | None:
        """``(i, point)``: the outline's edge from vertex *i* to the next one that the mouse *event* is on
        (within *tolerance* screen pixels), and the nearest point on it in data coordinates, or None."""
        if event.x is None or event.y is None:
            return None
        px = self.axis.transData.transform(self.vertices)
        mouse = np.array([event.x, event.y], float)
        best = None
        for i in range(len(px)):
            a, b = px[i], px[(i + 1) % len(px)]
            ab = b - a
            length2 = float(ab @ ab)
            t = 0.0 if length2 == 0 else float(np.clip((mouse - a) @ ab / length2, 0.0, 1.0))
            dist = float(np.hypot(*(a + t * ab - mouse)))
            if dist <= tolerance and (best is None or dist < best[0]):
                best = (dist, i, t)
        if best is None:
            return None
        _, i, t = best
        a, b = self.vertices[i], self.vertices[(i + 1) % len(self.vertices)]
        return i, a + t * (b - a)

    def insertVertex(self, after: int, point) -> None:
        """Add a vertex at *point* between vertex *after* and the next one."""
        self.vertices = np.insert(self.vertices, after + 1, np.asarray(point, float), axis=0)
        self._resetHandles()

    def removeVertex(self, index: int) -> None:
        """Remove vertex *index* (a polygon keeps at least three)."""
        if len(self.vertices) <= 3:
            return
        self.vertices = np.delete(self.vertices, index, axis=0)
        self._resetHandles()

    def _resetHandles(self) -> None:
        # the handle collection has one colour per point: rebuild it for the new number of vertices
        visible = self.handles.get_visible()
        self.handles.remove()
        self.handles = self.axis.scatter(self.vertices[:, 0], self.vertices[:, 1], color=[self.color], s=30,
                                         zorder=5, animated=False)
        self.handles.set_visible(visible)
        self._update_artists()
        self.canvas.draw_idle()

    def _set_cursor(self, hit, event=None):
        if hit == 'rotate':
            angle = 45.0 if event is None else rotate_cursor_angle(self.axis, self.vertices.mean(axis=0), event)
            set_rotate_cursor(self.canvas, angle)          # turned to wrap around the corner
        else:
            self.canvas.set_cursor(Cursors.POINTER if hit is None else
                                   Cursors.MOVE if hit == 'translate' else Cursors.HAND)

    def _update_artists(self):
        self.patch.set_xy(self.vertices)
        self.handles.set_offsets(self.vertices)

    def _companionArtists(self):
        try:
            return [a for a in (self.companions() if self.companions is not None else []) if a is not None]
        except (AttributeError, TypeError):
            return []

    def _artists(self):
        own = [self.patch] + ([self.handles] if self.handles.get_visible() else [])
        return [a for a in self._companionArtists() if a.get_visible() and a.axes is self.axis] + own

    def _dragArtists(self):
        return self._artists()

    def _on_full_draw(self, event):
        """A full redraw while dragging (the image under the annotation changed: a new mask opacity, a
        new pattern): take the new background, or every motion would blit the one saved at the press
        and the old image would flicker back; and paint the animated artists back on top."""
        if not self.dragging or self.axis is None:
            return
        self.background = self.canvas.copy_from_bbox(self.axis.bbox)
        for art in self._dragArtists():
            self.axis.draw_artist(art)

    # ------------------------------------------------------------------ public API
    def connect(self):
        """Connect matplotlib mouse events."""
        self._cidpress = self.canvas.mpl_connect('button_press_event', self.on_press)
        self._cidrelease = self.canvas.mpl_connect('button_release_event', self.on_release)
        self._cidmotion = self.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self._ciddraw = self.canvas.mpl_connect('draw_event', self._on_full_draw)

    def disconnect(self):
        """Stop listening to the mouse.  A removed annotation that kept its handlers went on reacting
        to every hover/click on the canvas (drawing artists no longer in a figure, emitting moves)."""
        for name in ('_cidpress', '_cidrelease', '_cidmotion', '_ciddraw'):
            cid = getattr(self, name, None)
            if cid is not None and self.canvas is not None:
                self.canvas.mpl_disconnect(cid)
            setattr(self, name, None)
        if InteractivePolygon.lock is self:
            InteractivePolygon.lock = None

    def remove(self):
        """Remove the artists from the axes and stop listening to the mouse."""
        self.disconnect()
        self.patch.remove()
        self.handles.remove()

    def redraw(self):
        """Sync the artists to the current vertices and repaint."""
        self._update_artists()
        self.restoreBackground()

    def restoreBackground(self):
        # Outside a drag the saved background is stale (the image may have changed since it was
        # taken, e.g. brightness/contrast), so blitting it would paint the old image back: redraw.
        if not self.dragging:
            self.canvas.draw_idle()
            return
        self.canvas.restore_region(self.background)
        for a in self._artists():
            self.axis.draw_artist(a)
        self.canvas.blit(self.axis.bbox)

    def updateBackground(self):
        """Redraw the canvas (kept for compatibility; the background is taken when a drag starts)."""
        self.canvas.draw_idle()

    def nudge(self, dx: float, dy: float) -> bool:
        """Move by (dx, dy) data units (the arrow keys), as a drag would."""
        if self.interactions not in ('all', 'translate'):
            return False
        self.vertices = np.asarray(self.vertices, float) + (dx, dy)
        self._update_artists()
        self.canvas.draw_idle()
        self.updatePoly.emit()
        return True

    @property
    def dragging(self) -> bool:
        """True while the user is dragging this polygon."""
        return self._press is not None

    # ------------------------------------------------------------------ events
    def on_press(self, event):
        if event.button == MouseButton.RIGHT:
            self.rightClick.emit(event)
            return
        if (event.inaxes != self.axis or InteractivePolygon.lock is not None
                or event.xdata is None or event.ydata is None or not self.patch.get_visible()):
            return
        self._transform = self._hit(event)
        if self._transform is None:
            return
        self._press = (self.vertices.copy(), self.rotation, event.xdata, event.ydata)
        InteractivePolygon.lock = self
        set_key_target(self.canvas, self)     # the arrow keys move it now
        self._set_cursor(self._transform, event)
        # the companions (mask outline) are left out of the background too, or their old position
        # would stay painted there until the release
        for a in self._artists() + self._companionArtists():
            a.set_animated(True)
        self.background = None
        self.canvas.draw()                  # → _on_full_draw: the background, artists on top
        if self.background is None:         # (no draw_event: a canvas that only paints)
            self.background = self.canvas.copy_from_bbox(self.axis.bbox)
        self.restoreBackground()

    def on_motion(self, event):
        if event.inaxes != self.axis:
            return
        if InteractivePolygon.lock is not self:                     # hover feedback
            if event.xdata is None or event.ydata is None or InteractivePolygon.lock is not None \
                    or not self.patch.get_visible():
                return
            self._set_cursor(self._hit(event), event)
            return
        if self._press is None or event.xdata is None or event.ydata is None:
            return
        verts0, rotation0, xpress, ypress = self._press
        now = np.array([event.xdata, event.ydata])
        if self._transform == 'translate':
            self.vertices = verts0 + now - (xpress, ypress)
        elif self._transform == 'rotate':
            c = verts0.mean(axis=0)
            angle = turn(c, (xpress, ypress), now)
            if shift_held(event):                       # Shift: 45° steps
                angle = snap_angle(rotation0 + angle) - rotation0
            self.vertices = c + (verts0 - c) @ rotation_matrix(angle).T
            self.rotation = rotation0 + angle
            self._set_cursor('rotate', event)          # follows the corner round
        elif self._transform is not None and self._transform.startswith('vertex_'):
            self.vertices = verts0.copy()
            self.vertices[int(self._transform.split('_')[1])] += now - (xpress, ypress)
        self._update_artists()
        self.restoreBackground()
        self.updatePoly.emit()

    def on_release(self, event):
        if InteractivePolygon.lock is not self:
            return
        self._press = None
        self._transform = None
        InteractivePolygon.lock = None
        self.patch.set_animated(False)
        self.handles.set_animated(False)
        for a in self._companionArtists():
            a.set_animated(False)
        self.canvas.draw()
        self.updatePoly.emit()     # final update after the drag (Reduced calculation policy)
