"""Build ``src/quant4d/gui/appicons/quant4d.ico`` from the SVG masters.

Run after changing ``app.svg`` or ``app-small.svg``::

    python tools/build_icons.py

Needs PyQt5 (for the SVG renderer) and Pillow.  The .ico holds every size in
:data:`quant4d.gui.window_icons.SIZES`, each from the drawing meant for it.
"""
import io
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from PIL import Image  # noqa: E402
from PyQt5 import QtCore as qtc  # noqa: E402
from PyQt5 import QtGui as qtg  # noqa: E402

from quant4d.gui import window_icons  # noqa: E402


def png(kind, size):
    image = window_icons.render(kind, size)
    data = qtc.QByteArray()
    buffer = qtc.QBuffer(data)
    buffer.open(qtc.QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


def main():
    app = qtg.QGuiApplication.instance() or qtg.QGuiApplication(sys.argv[:1])   # noqa: F841
    sizes = sorted(window_icons.SIZES, reverse=True)
    frames = [png("app", s) for s in sizes]
    out = os.path.join(window_icons.ICON_DIR, "quant4d.ico")
    frames[0].save(out, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[1:])
    print(out)


if __name__ == "__main__":
    main()
