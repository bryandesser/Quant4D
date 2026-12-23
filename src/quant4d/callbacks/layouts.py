"""Window > Layouts: named arrangements of the windows.

A layout is where every window is (main, Settings, Import, Save and each image window), which image
windows are shown, and whether the diffraction and real-space windows are grouped into tabs.  The
layouts are kept in Quant4D's settings (``layouts``, JSON), so they are there in every session on
this computer.  **Default** is the arrangement Quant4D makes at the first import.

The window part uses the ``windows`` section of the analysis state (:mod:`callbacks.state`), so a
session file and a layout describe windows the same way.
"""
from __future__ import annotations

import json

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["layoutNames", "captureLayout", "saveLayout", "applyLayout", "deleteLayout",
           "connectLayoutsMenu", "DEFAULT"]

DEFAULT = "Default"
_KEY = "layouts"


def _settings():
    from ..gui.theme import settings
    return settings()


def _load() -> dict:
    try:
        data = json.loads(_settings().value(_KEY, "{}", type=str) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _store(layouts: dict) -> None:
    _settings().setValue(_KEY, json.dumps(layouts))


def layoutNames() -> list[str]:
    """The saved layouts, sorted (Default is not among them: it is built in)."""
    return sorted(_load(), key=str.lower)


def captureLayout(self) -> dict:
    from .state import capture_windows
    groups = getattr(self, "windowGroups", {}) or {}
    return dict(windows=capture_windows(self), grouped={s: s in groups for s in ("Diffraction", "Real")})


def saveLayout(self, name: str) -> str:
    name = str(name).strip()
    if not name or name == DEFAULT:
        raise ValueError(f"A layout cannot be called {name!r}")
    layouts = _load()
    layouts[name] = captureLayout(self)
    _store(layouts)
    _refreshMenu(self)
    return name


def deleteLayout(self, name: str) -> None:
    layouts = _load()
    if layouts.pop(name, None) is not None:
        _store(layouts)
    _refreshMenu(self)


def applyLayout(self, name: str) -> bool:
    """Arrange the windows as layout *name* (or :data:`DEFAULT`)."""
    from .state import apply_windows
    from .window_manager import placeImageWindows, placeMainAndSettings
    if name == DEFAULT:
        placeMainAndSettings(self)              # main top-left of its monitor, Settings beside it
        self._imageWindowsPlaced = False
        placeImageWindows(self)
        return True
    layout = _load().get(name)
    if not layout:
        return False
    sw = self.SettingsWindow
    for space, box in (("Diffraction", sw.GroupDiffraction), ("Real", sw.GroupReal)):
        want = bool((layout.get("grouped") or {}).get(space, False))
        if box.isChecked() != want:
            box.setChecked(want)               # groups or floats the windows (window_groups)
    apply_windows(self, layout.get("windows") or {}, shown=self.D is not None)
    return True


def _askName(self) -> None:
    name, ok = qtw.QInputDialog.getText(self, "Save Layout", "Name of this layout:")
    if not ok or not name.strip():
        return
    name = name.strip()
    if name == DEFAULT:
        from . import utils
        utils.notifDLG(self, self, "warn", f"“{DEFAULT}” is the built-in layout; choose another name.",
                       "Save Layout")
        return
    saveLayout(self, name)


def _refreshMenu(self) -> None:
    menu = getattr(self, "menuLayouts", None)
    if menu is None:
        return
    menu.clear()
    default = menu.addAction(DEFAULT, lambda: applyLayout(self, DEFAULT))
    default.setShortcut(qtg.QKeySequence("Ctrl+Home"))     # from any window (feedback 2026-12-23)
    default.setShortcutContext(qtc.Qt.ShortcutContext.ApplicationShortcut)
    names = layoutNames()
    for name in names:
        menu.addAction(name, lambda n=name: applyLayout(self, n))
    menu.addSeparator()
    menu.addAction("Save Current Layout", lambda: _askName(self))
    delete = menu.addMenu("Delete Layout")
    delete.setEnabled(bool(names))
    for name in names:
        delete.addAction(name, lambda n=name: deleteLayout(self, n))


def connectLayoutsMenu(self) -> None:
    """Add Window > Layouts; called once from ``slotsSignals``."""
    menu = qtw.QMenu("Layouts", self.menuWindow)
    menu.setObjectName("menuLayouts")
    self.menuLayouts = menu
    actions = self.menuWindow.actions()
    anchor = self.actionShow_All_Windows if self.actionShow_All_Windows in actions else None
    if anchor is not None:
        self.menuWindow.insertMenu(anchor, menu)
        self.menuWindow.insertSeparator(anchor)
    else:
        self.menuWindow.addMenu(menu)
    _refreshMenu(self)
