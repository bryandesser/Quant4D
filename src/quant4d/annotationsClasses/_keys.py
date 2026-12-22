"""Arrow keys move the annotation last pressed on a canvas (one pixel; Shift: ten).

Each annotation class has ``nudge(dx, dy)`` (data units), which moves it as a drag would and
emits the same change signal.  Pressing an annotation makes it its canvas's keyboard target."""
from __future__ import annotations

import numpy as np

ARROWS = {"left": (-1, 0), "right": (1, 0), "up": (0, 1), "down": (0, -1)}


def set_key_target(canvas, annotation) -> None:
    if canvas is not None:
        canvas._annotationKeyTarget = annotation


def key_target(canvas):
    return getattr(canvas, "_annotationKeyTarget", None)


def clear_key_target(canvas, annotation) -> None:
    if canvas is not None and getattr(canvas, "_annotationKeyTarget", None) is annotation:
        canvas._annotationKeyTarget = None


def arrow_step(ax, key: str | None):
    """The data-space move for arrow *key* (``"left"``, ``"shift+up"``, ...) on *ax*, as seen on
    screen (whatever the axes' orientation and zoom): one data pixel, ten with Shift; None for any
    other key."""
    if not key:
        return None
    parts = key.split("+")
    arrow = parts[-1]
    if arrow not in ARROWS or any(p not in ("shift",) for p in parts[:-1]):
        return None
    size = 10.0 if "shift" in parts[:-1] else 1.0
    inv = ax.transData.inverted()
    centre = np.array(ax.transAxes.transform((0.5, 0.5)))
    d = np.asarray(inv.transform(centre + ARROWS[arrow])) - np.asarray(inv.transform(centre))
    norm = float(np.hypot(*d))
    if norm == 0 or not np.isfinite(norm):
        return None
    d = d / norm
    d = np.where(np.abs(d) < 1e-9, 0.0, d)      # an axis-aligned view moves along one axis exactly
    return d * size
