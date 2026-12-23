"""Clicking or tabbing into a number field selects the whole value, so typing replaces it.

One application-wide event filter covers every spin box (and line edit with a number validator) in
every window, including those made later (custom-detector table cells, tool windows)."""
from __future__ import annotations

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["SelectOnFocus", "installSelectOnFocus"]

_REASONS = (qtc.Qt.FocusReason.MouseFocusReason, qtc.Qt.FocusReason.TabFocusReason,
            qtc.Qt.FocusReason.BacktabFocusReason, qtc.Qt.FocusReason.ShortcutFocusReason)


def _numberEdit(obj) -> qtw.QLineEdit | None:
    """The line edit to select in *obj*, if it is a number field."""
    if isinstance(obj, qtw.QAbstractSpinBox):
        return obj.lineEdit() if not obj.isReadOnly() else None
    if isinstance(obj, qtw.QLineEdit) and not obj.isReadOnly():
        if isinstance(obj.parent(), qtw.QAbstractSpinBox):
            return obj
        if isinstance(obj.validator(), (qtg.QIntValidator, qtg.QDoubleValidator)):
            return obj
    return None


class SelectOnFocus(qtc.QObject):
    def eventFilter(self, obj, event):         # noqa: N802 (Qt)
        if event.type() == qtc.QEvent.Type.FocusIn and event.reason() in _REASONS:
            edit = _numberEdit(obj)
            if edit is not None:
                # after the press that gave the focus has placed the cursor
                qtc.QTimer.singleShot(0, edit.selectAll)
        return False


def installSelectOnFocus(self) -> SelectOnFocus:
    """Install the filter once per application (it serves every window, so a second main window,
    in a notebook or a test run, adds no second filter: each one sees every event)."""
    app = qtw.QApplication.instance()
    assert app is not None, "a QApplication is needed"
    f = getattr(app, "_quant4dSelectOnFocus", None)
    if f is None:
        f = SelectOnFocus(app)
        app.installEventFilter(f)
        setattr(app, "_quant4dSelectOnFocus", f)
    self.selectOnFocus = f
    return f
