"""The app and window icons: the SVG masters, the two app drawings by size, and the Windows .ico."""
import os

import numpy as np
import pytest
from PyQt5 import QtCore as qtc

from quant4d.gui import window_icons as wi


def _pixels(image):
    image = image.convertToFormat(image.Format.Format_RGBA8888)
    ptr = image.constBits()
    ptr.setsize(image.byteCount())
    return np.frombuffer(ptr, np.uint8).reshape(image.height(), image.width(), 4).copy()


@pytest.mark.parametrize("kind", wi.KINDS)
def test_every_kind_renders(qapp, kind):
    assert os.path.isfile(wi.svgPath(kind))
    px = _pixels(wi.render(kind, 32))
    assert px[..., 3].max() == 255 and px[0, 0, 3] == 0          # a tile with transparent corners
    assert len(np.unique(px.reshape(-1, 4), axis=0)) > 3          # a glyph on it, not a blank tile


def test_app_icon_small_drawing_up_to_small_max(qapp):
    assert wi.svgPath("app", small=True).endswith("app-small.svg")
    assert wi.svgPath("settings", small=True) == wi.svgPath("settings")
    for size in (wi.SMALL_MAX, wi.SMALL_MAX + 8):
        own = _pixels(wi.render("app", size)).astype(int)
        from PyQt5 import QtSvg, QtGui
        other = "app.svg" if size <= wi.SMALL_MAX else "app-small.svg"
        img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(qtc.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(img)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        QtSvg.QSvgRenderer(os.path.join(wi.ICON_DIR, other)).render(painter)
        painter.end()
        assert np.abs(own - _pixels(img).astype(int)).mean() > 5     # not the other drawing


def test_icon_has_every_size_and_is_cached(qapp):
    icon = wi.icon("app")
    sizes = sorted(s.width() for s in icon.availableSizes())
    assert sizes == sorted(wi.SIZES)
    assert wi.icon("app").cacheKey() == icon.cacheKey()
    with pytest.raises(KeyError):
        wi.icon("nope")


def test_image_ids_map_to_kinds(qapp):
    assert wi.imageIcon("Diffraction").cacheKey() == wi.icon("diffraction").cacheKey()
    assert wi.imageIcon("RealMask").cacheKey() == wi.icon("mask").cacheKey()
    assert wi.imageIcon("CoMPh").cacheKey() == wi.icon("com").cacheKey()
    assert wi.imageIcon("").cacheKey() == wi.icon("app").cacheKey()
    assert set(wi.IMAGE_KINDS.values()) <= set(wi.KINDS)


def test_ico_holds_every_size():
    PIL = pytest.importorskip("PIL.Image")
    ico = PIL.open(os.path.join(wi.ICON_DIR, "quant4d.ico"))
    assert sorted(ico.info["sizes"]) == sorted((s, s) for s in wi.SIZES)


def test_set_app_id_is_harmless():
    wi.setAppId()           # no-op off Windows; must never raise
