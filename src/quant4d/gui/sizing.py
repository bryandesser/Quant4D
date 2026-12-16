"""Window sizing from the fonts in use rather than from fixed pixel counts.

A window's default width is the width its contents need at their minimum (``minimumSizeHint``): measured
with the running font and display scaling, so the same code gives a tight window on a 100 % display and on
a 150 % one.  Used by :func:`quant4d.callbacks.main_layout.compactWindows`.
"""
from __future__ import annotations

from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

__all__ = ["fitPopup", "compactCombo", "equalMinimumWidth", "layoutWidth", "gap", "describeDisplay"]


def gap(widget: qtw.QWidget) -> int:
    """A small gap that follows the font: the width of an 'M'."""
    return max(8, widget.fontMetrics().horizontalAdvance("M"))


def fitPopup(combo: qtw.QComboBox) -> None:
    """Open the drop-down list as wide as its longest item, whatever the combo's own width, and keep it so
    when items are added later."""
    def fit(*_):
        view = combo.view()
        if view is None:
            return
        fm = view.fontMetrics()
        text = max((fm.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())), default=0)
        icon = combo.iconSize().width() + 6 if any(not combo.itemIcon(i).isNull() for i in range(combo.count())) else 0
        view.setMinimumWidth(text + icon + 2 * view.frameWidth() + 32)       # padding and a scroll bar
    fit()
    model = combo.model()
    if model is None:
        return
    for signal in (model.rowsInserted, model.modelReset, model.dataChanged):
        signal.connect(fit)


def compactCombo(combo: qtw.QComboBox, chars: int) -> None:
    """A combo box only *chars* characters wide (a longer current item is cut off at its edge), with the full
    items in the drop-down list and the full current text as its tooltip when it has none of its own."""
    combo.setSizeAdjustPolicy(qtw.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    policy = combo.sizePolicy()
    policy.setHorizontalPolicy(qtw.QSizePolicy.Policy.Preferred)
    combo.setSizePolicy(policy)
    fitPopup(combo)


def equalMinimumWidth(buttons) -> int:
    """Give every button the width of the widest one's natural size; returns that width."""
    buttons = list(buttons)
    unit = max((b.sizeHint().width() for b in buttons), default=0)
    for b in buttons:
        b.setMinimumWidth(unit)
    return unit


def layoutWidth(window: qtw.QWidget) -> int:
    """The width *window* needs at its smallest: its layout's minimum plus the margins."""
    window.ensurePolished()
    lay = window.layout()
    if lay is not None:
        lay.activate()
    return window.minimumSizeHint().width()


def releaseWidth(window: qtw.QWidget) -> None:
    """Drop a fixed minimum width from the .ui form so the contents decide the smallest width."""
    window.setMinimumWidth(0)


def sizeTo(window: qtw.QWidget, width: int) -> None:
    window.resize(qtc.QSize(int(width), window.height()))


def describeDisplay(app: qtc.QCoreApplication | None) -> str:
    """Display scaling and the interface font in two lines, for ``quant4d --debug`` and for reports of
    mis-sized windows at 125 % / 150 % scaling."""
    import os
    if not isinstance(app, qtw.QApplication):
        return "Display: no QApplication"
    screen = app.primaryScreen()
    if screen is None:
        return "Display: no screen"
    font = app.font()
    return (f"Display: {screen.name()} | devicePixelRatio {screen.devicePixelRatio():.3f} | "
            f"logical DPI {screen.logicalDotsPerInch():.1f} | physical DPI {screen.physicalDotsPerInch():.1f} | "
            f"QT_SCALE_FACTOR={os.environ.get('QT_SCALE_FACTOR', '-')} | "
            f"QT_AUTO_SCREEN_SCALE_FACTOR={os.environ.get('QT_AUTO_SCREEN_SCALE_FACTOR', '-')} | "
            f"platform {app.platformName()}\n"
            f"Font: {font.family()} | {font.pointSizeF():g} pt | {font.pixelSize()} px | "
            f"text height {app.fontMetrics().height()} px")
