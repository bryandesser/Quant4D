"""Small helpers shared by the rotatable annotations (ellipse, rectangle, polygon)."""
from __future__ import annotations

import numpy as np

# Pick radius for handles in screen pixels: independent of the shape's size, the zoom and
# the orientation of the view (reversed axes, rotated view).
HANDLE_PICK_PX = 8.0

# Rectangles and polygons rotate as MATLAB's images.roi shapes do: just outside a corner/vertex
# (beyond HANDLE_PICK_PX, up to this many screen pixels, and outside the shape) the cursor turns
# into a rotation arrow and dragging turns the shape about its centre.
ROTATE_PICK_PX = 22.0


def rotation_matrix(deg: float) -> np.ndarray:
    """Rotation by *deg* from +x towards +y (data coordinates)."""
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[c, -s], [s, c]])


def to_local(points, center, deg: float) -> np.ndarray:
    """Data points in the shape's own frame (origin at *center*, axes rotated by *deg*)."""
    return (np.atleast_2d(np.asarray(points, float)) - np.asarray(center, float)) @ rotation_matrix(deg)


def nearest_handle(axis, points, event):
    """``(index, distance in screen pixels)`` of the handle nearest to a mouse *event*."""
    pts = np.atleast_2d(np.asarray(points, float))
    if pts.size == 0 or event.x is None or event.y is None:
        return -1, np.inf
    px = axis.transData.transform(pts)
    d = np.hypot(px[:, 0] - event.x, px[:, 1] - event.y)
    i = int(np.argmin(d))
    return i, float(d[i])


def corner_action(axis, corners, event, inside: bool, rotatable: bool = True) -> tuple[str | None, int]:
    """What a press at *event* does to a shape with these *corners* (vertices):
    ``('corner', i)`` on corner *i*, ``('rotate', i)`` just outside it (and outside the shape),
    otherwise ``(None, -1)``."""
    i, d = nearest_handle(axis, corners, event)
    if d <= HANDLE_PICK_PX:
        return 'corner', i
    if rotatable and d <= ROTATE_PICK_PX and not inside:
        return 'rotate', i
    return None, -1


def turn(center, press, now) -> float:
    """Degrees turned about *center* from the point *press* to the point *now* (data coordinates)."""
    a0 = np.arctan2(press[1] - center[1], press[0] - center[0])
    a1 = np.arctan2(now[1] - center[1], now[0] - center[0])
    return float((np.degrees(a1 - a0) + 180.0) % 360.0 - 180.0)    # in [-180, 180)


def snap_angle(angle: float, step: float = 45.0) -> float:
    """*angle* to the nearest multiple of *step* degrees (Shift while rotating)."""
    return float(np.round(float(angle) / step) * step)


def shift_held(event) -> bool:
    """True if Shift is held during a mouse *event* (resizing then keeps the aspect ratio)."""
    mods = getattr(event, "modifiers", None) or ()          # matplotlib >= 3.8
    return "shift" in mods or "shift" in str(getattr(event, "key", None) or "")


# ---------------------------------------------------------------------------- rotation cursor
ROTATE_CURSOR_STEP = 15                 # degrees: the cursor turns in steps of this, one cached cursor per step
_rotate_cursors: dict = {}


def _cursor_ratio() -> float:
    """Device pixels per cursor pixel: at least 2 so the cursor stays sharp at 125-200 % display scaling."""
    from PyQt5 import QtGui as qtg
    screens = qtg.QGuiApplication.screens()
    return float(max([2.0] + [float(np.ceil(s.devicePixelRatio())) for s in screens]))


def _make_rotate_cursor(angle_deg: float = 45.0):
    """A quarter arc with an arrowhead at each end, bulging towards *angle_deg* (degrees anticlockwise from
    screen right): the corner being turned, so the arc wraps around it.  The hot spot is the middle of the
    arc.  None without a Qt GUI application."""
    try:
        from PyQt5 import QtCore as qtc, QtGui as qtg, QtWidgets as qtw
    except ImportError:         # pragma: no cover
        return None
    if not isinstance(qtw.QApplication.instance(), qtw.QApplication):
        return None
    size, r, half = 32, 11.0, 34.0                    # logical px; arc radius; half the arc's span, degrees
    ratio = _cursor_ratio()
    pm = qtg.QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(qtc.Qt.GlobalColor.transparent)
    a = np.radians(angle_deg)
    hot = np.array([size / 2.0, size / 2.0])
    cx, cy = hot - r * np.array([np.cos(a), -np.sin(a)])          # the arc's centre, inside the shape

    def point(deg, radius=r):
        t = np.radians(deg)
        return qtc.QPointF(cx + radius * np.cos(t), cy - radius * np.sin(t))

    def arrowhead(deg, direction, length, width):
        """Head at the arc end *deg*, pointing along the arc (direction +1: anticlockwise)."""
        tip = point(deg + direction * np.degrees(length / r))
        return qtg.QPolygonF([tip, point(deg, r + width), point(deg, r - width)])

    p = qtg.QPainter(pm)
    p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    lo, hi = angle_deg - half, angle_deg + half
    for colour, pen, grow in ((qtc.Qt.GlobalColor.white, 4.2, 1.2), (qtc.Qt.GlobalColor.black, 1.8, 0.0)):
        p.setPen(qtg.QPen(colour, pen, qtc.Qt.PenStyle.SolidLine, qtc.Qt.PenCapStyle.RoundCap,
                          qtc.Qt.PenJoinStyle.RoundJoin))
        p.setBrush(qtc.Qt.BrushStyle.NoBrush)
        p.drawArc(qtc.QRectF(cx - r, cy - r, 2 * r, 2 * r), int(lo * 16), int(2 * half * 16))
        p.setBrush(colour)
        p.drawPolygon(arrowhead(lo, -1.0, 5.5 + grow, 3.6 + 0.6 * grow))
        p.drawPolygon(arrowhead(hi, 1.0, 5.5 + grow, 3.6 + 0.6 * grow))
    p.end()
    return qtg.QCursor(pm, int(hot[0]), int(hot[1]))


def rotate_cursor_angle(axis, center, event) -> float:
    """Screen direction (degrees anticlockwise from right) from *center* (data coordinates) to the mouse."""
    cx, cy = axis.transData.transform(center)
    return float(np.degrees(np.arctan2(event.y - cy, event.x - cx)))     # display y points up, as here


def set_rotate_cursor(canvas, angle_deg: float = 45.0) -> None:
    """Show the rotation cursor, turned towards *angle_deg* (the corner under the mouse), on a Qt canvas
    (the hand cursor on other canvases)."""
    if hasattr(canvas, "setCursor"):
        step = int(round(angle_deg / ROTATE_CURSOR_STEP)) % (360 // ROTATE_CURSOR_STEP)
        if step not in _rotate_cursors:
            _rotate_cursors[step] = _make_rotate_cursor(step * ROTATE_CURSOR_STEP)
        cursor = _rotate_cursors[step]
        if cursor is not None:
            canvas.setCursor(cursor)
            return
    from matplotlib.backend_tools import Cursors
    canvas.set_cursor(Cursors.HAND)
