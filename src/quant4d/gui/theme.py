"""Quant4D's look: colour tokens for the light and dark themes, and the palette and stylesheet built from them.

One place for every colour the interface uses, so a theme is a swap of token values:

* :func:`apply` sets the Fusion style, a palette and ``quant4d.qss`` (with the tokens filled in) on the
  application.  It is idempotent and is called by :class:`~quant4d.callbacks.guiClass.MainWindow`, so the
  launcher, ``quant4d.show()``, the tests and the docs capture all get the same look.
* :func:`set_state` marks a widget ``ok`` / ``warn`` / ``error`` / ``attention`` / ``locked``; the stylesheet
  colours it.  Use it instead of an inline ``setStyleSheet`` so colours follow the theme.
* :func:`enable_high_dpi` must run before the ``QApplication`` exists.

Colour swatches that show a user's choice (vector-field colour, mask colours) stay inline: they are data,
not theme.
"""
from __future__ import annotations

import os
from string import Template

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["LIGHT", "DARK", "tokens", "apply", "polish_roles", "set_state", "enable_high_dpi", "STATES"]

_QSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quant4d.qss")

# The accent is the yellow-green of a TEM phosphor viewing screen: distinct from the red and magenta of
# the detector overlays.  "phosphor" is a fill (dark text on it), "phosphor_ink" is accent text/lines.
LIGHT = dict(
    window="#EEF0F2",        # window and panel background
    field="#FFFFFF",         # spinboxes, line edits, tables
    field_alt="#F5F6F7",     # alternate table rows
    button="#F7F8F9",
    rule="#C9CED4",          # borders, section rules, slider grooves
    ink="#1D2329",           # text
    ink_muted="#5B6570",     # units, hints
    ink_disabled="#9AA3AC",
    phosphor="#9CC31A",
    phosphor_hover="#AFD13A",
    phosphor_ink="#4A6400",
    highlight="#9CC31A",     # selection background and slider fill (dark text on it)
    on_highlight="#1D2329",
    ok="#2E7D32",
    warn="#B26A00",
    error="#C62828",
    attention_bg="#FBE3B8",  # a panel or control that needs the user's attention
    image_surround="#1A1D21",
)

DARK = dict(
    window="#1F2328",
    field="#2A2F35",
    field_alt="#262B30",
    button="#30363D",
    rule="#3B424A",
    ink="#E4E8EC",
    ink_muted="#9AA4AE",
    ink_disabled="#5E6770",
    phosphor="#A8CF2A",
    phosphor_hover="#BADC48",
    phosphor_ink="#B8DA4A",
    highlight="#7FA516",
    on_highlight="#111417",
    ok="#66BB6A",
    warn="#FFB74D",
    error="#EF5350",
    attention_bg="#5A4214",
    image_surround="#111417",
)

STATES = ("ok", "warn", "error", "attention", "locked")

_current: dict = {}


def tokens() -> dict:
    """The tokens of the theme in use (LIGHT before :func:`apply` has run)."""
    return dict(_current or LIGHT)


def enable_high_dpi() -> None:
    """Scale layouts and icons with the display (Qt 5 does not by default). Call before creating the
    ``QApplication``; a no-op afterwards."""
    if qtw.QApplication.instance() is not None:
        return
    qtw.QApplication.setAttribute(qtc.Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
    qtw.QApplication.setAttribute(qtc.Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)
    if hasattr(qtg.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):     # Qt >= 5.14: crisp 125/150 %
        qtg.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(qtc.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def _palette(t: dict) -> qtg.QPalette:
    c = qtg.QColor
    pal = qtg.QPalette(c(t["button"]), c(t["window"]))      # derives light/mid/dark/shadow from these
    roles = {
        qtg.QPalette.Window: t["window"], qtg.QPalette.WindowText: t["ink"],
        qtg.QPalette.Base: t["field"], qtg.QPalette.AlternateBase: t["field_alt"],
        qtg.QPalette.Text: t["ink"], qtg.QPalette.Button: t["button"], qtg.QPalette.ButtonText: t["ink"],
        qtg.QPalette.Highlight: t["highlight"], qtg.QPalette.HighlightedText: t["on_highlight"],
        qtg.QPalette.ToolTipBase: t["field"], qtg.QPalette.ToolTipText: t["ink"],
        qtg.QPalette.Link: t["phosphor_ink"], qtg.QPalette.PlaceholderText: t["ink_muted"],
        qtg.QPalette.BrightText: t["error"],
    }
    for role, colour in roles.items():
        pal.setColor(role, c(colour))
    for role in (qtg.QPalette.WindowText, qtg.QPalette.Text, qtg.QPalette.ButtonText):
        pal.setColor(qtg.QPalette.Disabled, role, c(t["ink_disabled"]))
    return pal


def stylesheet(t: dict) -> str:
    with open(_QSS, encoding="utf-8") as f:
        return Template(f.read()).substitute(t)


def apply(app: qtw.QApplication | None = None, theme: dict | None = None) -> None:
    """Give *app* (default: the running application) the Fusion style, the palette and the stylesheet of
    *theme* (default: LIGHT).  Safe to call more than once."""
    inst = app if app is not None else qtw.QApplication.instance()
    if not isinstance(inst, qtw.QApplication):
        return
    app = inst
    t = dict(theme or LIGHT)
    if _current == t and app.property("quant4dTheme"):
        return
    app.setStyle("Fusion")
    app.setPalette(_palette(t))
    app.setStyleSheet(stylesheet(t))
    _matplotlibFont(app)
    app.setProperty("quant4dTheme", True)
    _current.clear()
    _current.update(t)


def _matplotlibFont(app: qtw.QApplication) -> None:
    """Text drawn by matplotlib on the images (scale bar, axis arrows) in the interface's font, when
    matplotlib has that font; otherwise its default stays (no 'font not found' warnings)."""
    try:
        import matplotlib
        from matplotlib import font_manager
    except ImportError:
        return
    family = app.font().family()
    known = {f.name for f in font_manager.fontManager.ttflist}
    sans = list(matplotlib.rcParams["font.sans-serif"])
    if family in known and (not sans or sans[0] != family):
        matplotlib.rcParams["font.sans-serif"] = [family] + [f for f in sans if f != family]
        matplotlib.rcParams["font.family"] = "sans-serif"


def polish_roles(*tops: qtw.QWidget) -> None:
    """Re-apply the stylesheet to every widget with a ``role`` property under *tops*. Qt can polish a
    widget before ``setupUi`` has set its dynamic properties, which leaves role rules unapplied."""
    for top in tops:
        for w in [top, *top.findChildren(qtw.QWidget)]:
            if w.property("role"):
                _repolish(w)


def _repolish(widget: qtw.QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def set_state(widget: qtw.QWidget, state: str | None) -> None:
    """Mark *widget* with one of :data:`STATES` (or ``None`` to clear) and re-apply the stylesheet to it."""
    if state is not None and state not in STATES:
        raise ValueError(f"unknown state {state!r}; expected one of {STATES}")
    if widget.property("state") == state:
        return
    widget.setProperty("state", state)
    _repolish(widget)
