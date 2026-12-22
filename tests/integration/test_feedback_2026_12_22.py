"""UI feedback of 2026-12-22 (Python items)."""
import pytest
from PyQt5 import QtCore as qtc

pytestmark = pytest.mark.ui


def _tip_at(widget):
    """The tooltip Qt shows over *widget*: its own, else the nearest parent's."""
    w = widget
    while w is not None:
        if w.toolTip():
            return w.toolTip()
        w = w.parentWidget()
    return ""


def test_custom_detector_lists_have_their_own_tooltips(app):
    splitter_tip = app.CDSplitter.handle(1).toolTip()
    assert "Drag" in splitter_tip
    assert app.CDSplitter.toolTip() == ""                 # not shown over the whole panel
    assert _tip_at(app.CDIntraMask).startswith("Combine the regions")
    assert _tip_at(app.CDInterMask).startswith("Combine the masks")
    assert "Point" in app.RealROIShape.toolTip()


def test_transpose_and_pin_tooltips(app):
    assert app.CDTranspose.toolTip() == "Transpose (x, y → y, x)"
    assert app.SettingsWindow.DispLock.toolTip() == ("Lock image selection: keep image statistics and histogram "
                                                     "tied to this image regardless of window selection")


def test_no_debug_breakpoint_action(app):
    assert not hasattr(app, "breakpoint")
    assert all("breakpoint" not in a.text() for a in app.menuDebug.actions())


def test_dialogs_have_no_help_button(app):
    from quant4d.callbacks.batch import BatchDialog
    from quant4d.callbacks.shortcuts import ShortcutsWindow
    for dialog in (BatchDialog(app), ShortcutsWindow(app)):
        assert not dialog.windowFlags() & qtc.Qt.WindowType.WindowContextHelpButtonHint
        dialog.deleteLater()
