"""Quant4D's app icon and window icons.

The app icon is a Q drawn as a diffraction disc, with "4D" in the disc.  Two drawings: ``app.svg``
for sizes above :data:`SMALL_MAX` and ``app-small.svg`` (the plain disc, no "4D") up to it, where
the letters would be unreadable.  Every other window gets a glyph for what it shows, on the same
tile, so its taskbar entry can be told apart from the other image windows.

The colours are fixed, not taken from the theme: an app icon looks the same in light and dark
themes.  The SVG masters are in ``appicons/``; ``tools/build_icons.py`` makes the Windows
``quant4d.ico`` from them.
"""
from __future__ import annotations

import functools
import os
import sys

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtSvg

__all__ = ["ICON_DIR", "SMALL_MAX", "SIZES", "KINDS", "IMAGE_KINDS", "svgPath", "render", "icon",
           "imageIcon", "setAppId"]

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "appicons")
SMALL_MAX = 24          # px; the app icon up to this size is the plain disc (title bars, small taskbar)
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)      # px, pre-rendered (Qt picks the closest)
KINDS = ("app", "settings", "import", "export", "diffraction", "realspace", "mask", "com")

# image window id (also a window group's space) -> icon kind
IMAGE_KINDS = {
    "Diffraction": "diffraction", "Preview": "diffraction",
    "Real": "realspace",
    "DiffractionMask": "mask", "RealMask": "mask",
    "iCoM": "com", "dCoM": "com", "CoMX": "com", "CoMY": "com", "CoMMag": "com", "CoMPh": "com",
    "CoMPhMag": "com", "ColorWheel": "com",
}

APP_ID = "Quant4D.Quant4D"      # Windows AppUserModelID


def svgPath(kind: str, small: bool = False) -> str:
    """The SVG master of *kind* (the plain-disc app icon when *small*)."""
    if kind not in KINDS:
        raise KeyError(f"no window icon {kind!r}")
    return os.path.join(ICON_DIR, "app-small.svg" if kind == "app" and small else f"{kind}.svg")


def render(kind: str, size: int) -> qtg.QImage:
    """*kind* drawn at *size* × *size* px, from the drawing meant for that size."""
    renderer = QtSvg.QSvgRenderer(svgPath(kind, size <= SMALL_MAX))
    image = qtg.QImage(size, size, qtg.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(qtc.Qt.GlobalColor.transparent)
    painter = qtg.QPainter(image)
    painter.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    return image


@functools.lru_cache(maxsize=None)
def icon(kind: str = "app") -> qtg.QIcon:
    """The window icon for *kind* (one of :data:`KINDS`), with a pixmap per size in :data:`SIZES`."""
    out = qtg.QIcon()
    for size in SIZES:
        out.addPixmap(qtg.QPixmap.fromImage(render(kind, size)))
    return out


def imageIcon(id: str) -> qtg.QIcon:
    """The icon of image window (or window group) *id*: the app icon for ids not in :data:`IMAGE_KINDS`."""
    return icon(IMAGE_KINDS.get(id, "app"))


def setAppId() -> None:
    """On Windows, give Quant4D its own taskbar button and icon instead of Python's.  Call before the
    first window opens; does nothing on other systems."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        getattr(ctypes, "windll").shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass
