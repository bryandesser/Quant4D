"""Quant4D's icons: one monochrome vector set (qtawesome's Phosphor and Material Design Icons), tinted
from the theme, so icons stay sharp at any display scaling and follow light and dark themes.

Icons are assigned by object name (:data:`ICONS`) once the windows exist (:func:`apply`), so the
.ui files no longer carry PNG icon paths.  :func:`icon` makes one icon from a glyph name, e.g. for
buttons whose icon changes at run time (the scanning-direction lock).

Fonts: Phosphor (MIT) and Material Design Icons (Pictogrammers Free License / Apache 2.0), bundled
with qtawesome (MIT); all compatible with Quant4D's GPL-3.0.
"""
from __future__ import annotations

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["ICONS", "FORM_ICON", "SQUARE_BUTTON", "TOOLBAR_ICON", "icon", "colourWheelIcon", "apply",
           "sizeSquareButtons"]

FORM_ICON = 18          # px, icons inside forms
SQUARE_BUTTON = 30      # px, an icon-only button in a form (width and height)
TOOLBAR_ICON = 20       # px, the main window's toolbar

# object name -> glyph.  Actions and widgets share the namespace (object names are unique per window).
ICONS = {
    # main toolbar and menus
    "ShowImportWdw": "ph.folder-open",
    "ShowSaveWdw": "ph.floppy-disk",
    "AutoSaveImg": "ph.floppy-disk-back",
    "UpdateImages": "ph.arrows-clockwise",
    "actionBrightness_and_Contrast": "ph.sliders-horizontal",
    "ShowSettingsWdw": "ph.gear-six",
    "actionQuant4D_Manual": "ph.question",
    "actionCustom_Aperture_Maths": "mdi6.function-variant",
    "actionShow_Real_Space_Mask": "ph.aperture",
    "actionShow_Diffraction_Mask": "ph.aperture",
    # main window: real-space controls, alignment, scanning direction
    "RealROIInvert": "mdi6.invert-colors",
    "ShowRealMaskWdw": "ph.aperture",
    "AlignmentHelpIcon": "ph.question",
    "ScanDirUnlock": "ph.lock-simple",           # swapped for UNLOCK while unlocked (startup.unlockScanDir)
    "ScanDirYFlip": "ph.arrows-down-up",
    # virtual aperture
    "VrApReset": "ph.house",
    "VrApRotCCW": "ph.arrow-counter-clockwise",
    "VrApRotCW": "ph.arrow-clockwise",
    "VrApInvert": "mdi6.invert-colors",
    "VrApMirror": "mdi6.reflect-horizontal",
    # custom detectors
    "CDNewCircle": "ph.circle",
    "CDNewGrid": "ph.dots-nine",
    "CDNewGridNoCenter": "ph.circles-four",
    "CDNewBandpass": "mdi6.circle-double",
    "CDNewWedge": "ph.chart-pie-slice",
    "CDNewPolygon": "ph.polygon",
    "CDNewFromFile": "mdi6.file-image-outline",
    "CDNewMath": "mdi6.function-variant",
    "CDDelMask": "ph.trash",
    "CDDuplicate": "ph.copy",
    "ShowDfrnMaskWdw": "ph.aperture",
    "CDRotCCW": "ph.arrow-counter-clockwise",
    "CDRotCW": "ph.arrow-clockwise",
    "CDFlipHorz": "mdi6.flip-vertical",          # across the horizontal axis: y -> -y
    "CDFlipVert": "mdi6.flip-horizontal",        # across the vertical axis: x -> -x
    "CDTranspose": "ph.swap",
    "CDAxis": "ph.crosshair-simple",
    "CDMirror": "mdi6.reflect-horizontal",
    "CDInvert": "mdi6.invert-colors",
    "CDColor": "ph.eyedropper",
    # settings window
    "ShowImageWdw": "ph.app-window",
    "DispLock": "ph.push-pin",
    "DispCMapInvert": "mdi6.invert-colors",
    "DispBrightnessReset": "ph.sun",
    "DispContrastReset": "ph.circle-half",
    "DispGammaReset": "mdi6.gamma",
    "DispMaskOpaReset": "ph.aperture",
    "DispVecColor": "ph.eyedropper",
    "ShowDfrnMaskWdw_2": "ph.aperture",
    "ShowRealMaskWdw_2": "ph.aperture",
    "ShowDfrnAxes": "mdi6.axis-arrow",
    "ShowRealAxes": "mdi6.axis-arrow",
    "RvsXDfrn": "ph.arrows-left-right",
    "RvsXReal": "ph.arrows-left-right",
    "RvsYDfrn": "ph.arrows-down-up",
    "RvsYReal": "ph.arrows-down-up",
    "MathHelpIcon": "ph.question",
    "LiveUpdateImageIcon": "ph.arrows-clockwise",
}
# drawn rather than taken from a font: the colour wheel is the point of the icon
COLOUR_WHEEL = ("actionShow_Colorwheel", "ShowColorWheelWdw_2")
LOCK, UNLOCK = "ph.lock-simple", "ph.lock-simple-open"


def _weighted(glyph: str) -> str:
    """Phosphor's bold weight where it exists: the regular strokes are too thin to read at 16 px."""
    import qtawesome as qta
    prefix, _, name = glyph.partition(".")
    if prefix == "ph" and not name.endswith(("-bold", "-fill", "-light", "-thin", "-duotone")):
        if f"{name}-bold" in qta._instance().charmap.get("ph", {}):
            return f"ph.{name}-bold"
    return glyph


def icon(glyph: str) -> qtg.QIcon:
    """*glyph* in the theme's ink; disabled in the disabled ink, and in the text-on-accent colour when
    its button is checked (the accent fill)."""
    import qtawesome as qta
    from .theme import tokens
    t = tokens()
    return qta.icon(_weighted(glyph), color=t["ink"], color_disabled=t["ink_disabled"],
                    color_on=t["on_highlight"], color_active=t["ink"])


def colourWheelIcon(size: int = 32) -> qtg.QIcon:
    """A hue wheel (the phase colour wheel's colours), drawn at 2x for high-DPI displays."""
    ratio = 2.0
    pm = qtg.QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(qtc.Qt.GlobalColor.transparent)
    p = qtg.QPainter(pm)
    p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    centre = qtc.QPointF(size / 2, size / 2)
    grad = qtg.QConicalGradient(centre, 0)
    for k in range(7):
        grad.setColorAt(k / 6, qtg.QColor.fromHsvF((k / 6) % 1.0, 0.85, 0.95))
    p.setPen(qtc.Qt.PenStyle.NoPen)
    p.setBrush(qtg.QBrush(grad))
    r = size / 2 - 2
    p.drawEllipse(centre, r, r)
    p.end()
    return qtg.QIcon(pm)


def _targets(tops):
    for top in tops:
        yield top
        yield from top.findChildren(qtc.QObject)


def apply(*tops: qtw.QWidget) -> None:
    """Give every widget and action named in :data:`ICONS` under *tops* its icon."""
    wheel = colourWheelIcon()
    for obj in _targets(tops):
        name = obj.objectName()
        if not name:
            continue
        if name in ICONS:
            ico = icon(ICONS[name])
        elif name in COLOUR_WHEEL:
            ico = wheel
        else:
            continue
        if isinstance(obj, (qtw.QAbstractButton, qtw.QAction)):
            obj.setIcon(ico)


def _iconOnly(button) -> bool:
    if isinstance(button, qtw.QToolButton) and button.toolButtonStyle() == qtc.Qt.ToolButtonStyle.ToolButtonIconOnly:
        return True
    return button.text() == ""


def sizeSquareButtons(*tops: qtw.QWidget) -> None:
    """Every icon-only button named in :data:`ICONS` (not those in toolbars): a :data:`SQUARE_BUTTON` square
    with a :data:`FORM_ICON` icon, so they are all one comfortable size.  Call before laying out pages."""
    for obj in _targets(tops):
        if not isinstance(obj, qtw.QAbstractButton) or obj.objectName() not in ICONS:
            continue
        if isinstance(obj.parent(), qtw.QToolBar) or not _iconOnly(obj):
            continue
        obj.setFixedSize(SQUARE_BUTTON, SQUARE_BUTTON)
        obj.setIconSize(qtc.QSize(FORM_ICON, FORM_ICON))
