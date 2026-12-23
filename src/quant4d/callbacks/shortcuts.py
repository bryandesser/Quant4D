"""Help > Keyboard Shortcuts: a searchable list of every key Quant4D answers to.

The list is built, not typed: the menu actions' own shortcuts are read from the app when the window
opens, and the keys that are not menu actions (image windows, line profiles, drawing tools) are in
:data:`OTHER_KEYS`, the one place they are described.  The documentation's table
(docs/source/graphical_user_interface.rst, "Keyboard shortcuts") is checked against both by the tests.
"""
from __future__ import annotations

import sys

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from .signals import slot

__all__ = ["OTHER_KEYS", "shortcutList", "showShortcuts", "connectShortcutsMenu", "closeOnCtrlW", "toolKeys"]


def closeOnCtrlW(window: qtw.QWidget) -> qtw.QShortcut:
    """Ctrl+W closes *window* (as its title bar's close button does) while it has the focus, as on
    the image windows."""
    sc = qtw.QShortcut(qtg.QKeySequence("Ctrl+W"), window)
    sc.setContext(qtc.Qt.ShortcutContext.WidgetWithChildrenShortcut)
    sc.activated.connect(slot(window.close))
    window._closeShortcut = sc
    return sc


def toolKeys(window: qtw.QWidget, reset=None) -> None:
    """The keys of a tool window (line profile, FFT, Measure, Region Statistics; feedback
    2026-12-23): Delete closes it, which takes its line or rectangle off the image too, and Home
    calls *reset* (the whole plot again).  A number being edited keeps both keys for its text."""
    keys = [(qtc.Qt.Key.Key_Delete, window.close)]
    if reset is not None:
        keys.append((qtc.Qt.Key.Key_Home, reset))
    window._toolKeys = []
    for key, what in keys:
        sc = qtw.QShortcut(qtg.QKeySequence(key), window)
        sc.setContext(qtc.Qt.ShortcutContext.WindowShortcut)
        sc.activated.connect(lambda what=what: what())
        window._toolKeys.append(sc)


#: Keys that are not menu actions: (keys, what they do, where they work)
OTHER_KEYS: tuple[tuple[str, str, str], ...] = (
    ("Ctrl++ / Ctrl+=", "Zoom in", "Image windows"),
    ("Ctrl+-", "Zoom out", "Image windows"),
    ("Mouse wheel", "Zoom about the cursor", "Image windows"),
    ("Home", "Reset view", "Image windows"),
    ("Ctrl+W", "Close the window", "Image, Settings, Import, Save, Keyboard Shortcuts and tool windows"),
    ("Ctrl+F", "FFT of Region on this image", "Image windows"),
    ("Ctrl+L", "Line Profile on this image", "Image windows"),
    ("Ctrl+M", "Measure on this image", "Image windows"),
    ("Delete", "Delete the selected real-space ROI, line profile or custom mask", "Image windows, custom mask table"),
    ("+ / =", "Line profile one pixel wider", "Image windows with a line profile"),
    ("- / _", "Line profile one pixel narrower", "Image windows with a line profile"),
    ("Shift+drag", "Snap a line-profile end to 45° steps", "Image windows with a line profile"),
    ("Arrow keys", "Move the annotation last clicked one pixel (Shift: ten)", "Image windows"),
    ("Shift+rotate", "Turn a real-space ROI in 45° steps", "Real-space windows"),
    ("Esc", "Cancel drawing a polygon", "Diffraction and real-space windows"),
    ("Esc", "Close the window", "Import Data, Export Data and tool windows"),
    ("Home", "Show the whole plot", "Line profile and FFT windows"),
    ("Delete", "Close the window and remove its line or rectangle",
     "Line profile, FFT, Measure and Region Statistics windows"),
)


def _native(seq: qtg.QKeySequence) -> str:
    return seq.toString(qtg.QKeySequence.SequenceFormat.NativeText)


def shortcutList(self) -> list[tuple[str, str, str]]:
    """``[(keys, action, where), ...]``: the menu actions with a shortcut, then :data:`OTHER_KEYS`."""
    rows = []
    seen = set()
    menus = [m for m in self.menuBar().findChildren(qtw.QMenu)]
    for action in self.findChildren(qtw.QAction):
        keys = [s for s in action.shortcuts() if not s.isEmpty()]
        name = action.text().replace("&", "").rstrip(".… ")
        if not keys or not name or "debug" in name.lower() or action.objectName() == "enableAllUIs":
            continue
        menu = next((m.title().replace("&", "") for m in menus if action in m.actions()), "")
        key = " / ".join(_native(s) for s in keys)
        if (key, name) in seen:
            continue
        seen.add((key, name))
        rows.append((key, name, f"{menu} menu, any window" if menu else "Any window"))
    rows.sort(key=lambda r: (r[2], r[0]))
    cmd = sys.platform == "darwin"
    for keys, what, where in OTHER_KEYS:
        rows.append((keys.replace("Ctrl+", "⌘") if cmd else keys, what, where))
    return rows


class ShortcutsWindow(qtw.QDialog):
    """The searchable table of :func:`shortcutList`."""

    def __init__(self, app):
        super().__init__(app)
        self.setWindowTitle("Keyboard Shortcuts")
        self.setObjectName("ShortcutsWindow")
        self.setWindowFlag(qtc.Qt.WindowType.WindowContextHelpButtonHint, False)   # no dead "?" button
        closeOnCtrlW(self)
        layout = qtw.QVBoxLayout(self)
        self.search = qtw.QLineEdit(self)
        self.search.setPlaceholderText("Search keys or actions")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.table = qtw.QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels(["Keys", "Action", "Where"])
        rows, columns = self.table.verticalHeader(), self.table.horizontalHeader()
        assert rows is not None and columns is not None
        rows.setVisible(False)
        columns.setStretchLastSection(True)
        self.table.setEditTriggers(qtw.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(qtw.QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)
        self.search.textChanged.connect(self.filter)
        esc = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), self)
        esc.activated.connect(slot(self.close))
        self.fill(shortcutList(app))
        self.resize(640, 480)

    def fill(self, rows) -> None:
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.table.setItem(r, c, qtw.QTableWidgetItem(text))
        self.table.resizeColumnsToContents()

    def filter(self, text: str) -> None:
        words = text.casefold().split()
        for r in range(self.table.rowCount()):
            cells = (self.table.item(r, c) for c in range(3))
            line = " ".join(cell.text() for cell in cells if cell is not None).casefold()
            self.table.setRowHidden(r, not all(w in line for w in words))

    def visibleRows(self) -> int:
        return sum(not self.table.isRowHidden(r) for r in range(self.table.rowCount()))


def showShortcuts(self) -> ShortcutsWindow:
    win = getattr(self, "shortcutsWindow", None)
    if win is None:
        win = self.shortcutsWindow = ShortcutsWindow(self)
    else:
        win.fill(shortcutList(self))
    win.search.clear()
    win.show()
    win.raise_()
    win.activateWindow()
    return win


def connectShortcutsMenu(self) -> None:
    """Help > Keyboard Shortcuts (Ctrl+/); called once from ``slotsSignals``."""
    action = qtw.QAction("Keyboard Shortcuts", self)
    action.setObjectName("actionKeyboard_Shortcuts")
    action.setShortcut(qtg.QKeySequence("Ctrl+/"))
    action.setShortcutContext(qtc.Qt.ShortcutContext.ApplicationShortcut)
    action.triggered.connect(lambda *_: showShortcuts(self))
    self.actionKeyboard_Shortcuts = action
    actions = self.menuHelp.actions()
    if self.actionQuant4D_Manual in actions and actions.index(self.actionQuant4D_Manual) + 1 < len(actions):
        self.menuHelp.insertAction(actions[actions.index(self.actionQuant4D_Manual) + 1], action)
    else:
        self.menuHelp.addAction(action)
