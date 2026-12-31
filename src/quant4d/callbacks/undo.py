"""Edit > Undo / Redo for the analysis settings.

What can be undone is the analysis geometry of :data:`callbacks.state.GEOMETRY_SECTIONS`: the
calibration (beam centre, scale, scan direction), the detector mode and the annular, virtual
aperture and custom detector settings, and the real-space ROI.  Display settings and window
positions are not part of the history.

The history is a list of snapshots of that state.  A snapshot is taken whenever the state has
settled: it is checked a few times a second, but never while a mouse button is down, so dragging a
detector ring is one step however long the drag.  Undo puts the previous snapshot back through
:func:`callbacks.state.apply`.  The history holds the last :data:`LIMIT` steps and starts again
when another dataset is loaded.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

from .beam_fit import dataVersion, following
from .signals import slot
from .state import GEOMETRY_SECTIONS, apply, capture, dumps, loads

__all__ = ["History", "record", "undo", "redo", "connectUndo", "paused", "LIMIT"]

LIMIT = 50
POLL_MS = 400

_LABELS = dict(calibration="Calibration", mode="Detector Mode", annular="Annular Detector",
               virtual="Virtual Aperture", custom="Custom Detectors", roi="Real-space ROI")


class History:
    def __init__(self, limit: int = LIMIT):
        self.limit = limit
        self.undo: list[str] = []
        self.redo: list[str] = []
        self.current: str | None = None
        self.dataset: str | None = None

    def reset(self, current: str | None = None, dataset: str | None = None) -> None:
        self.undo.clear()
        self.redo.clear()
        self.current, self.dataset = current, dataset

    def push(self, text: str) -> bool:
        if text == self.current:
            return False
        if self.current is not None:
            self.undo.append(self.current)
            del self.undo[:-self.limit]
        self.redo.clear()
        self.current = text
        return True


def _history(self) -> History:
    h = self.__dict__.get("history")
    if h is None:
        h = self.history = History()
    return h


def _snapshot(self) -> tuple[str, str]:
    """The undoable state as JSON text, and which dataset it belongs to."""
    state = capture(self, GEOMETRY_SECTIONS)
    ds = state.pop("dataset", None) or {}
    state.pop("app_version", None)
    # (positions on the pattern mean something else once its axes are swapped: the history starts again)
    dataset = json.dumps([{k: ds.get(k) for k in ("path", "size_bytes", "mtime")}, self.D.SwappedXY[1]], default=str)
    # the limits of the bandpass filter count cycles per scan width, which Swap Real X/Y changes
    current: dict = dict(import_=dict(scan=[int(self.D.NFrX), int(self.D.NFrY)]))
    fit = state["calibration"].get("beam_fit")
    if fit and "fit" in fit:                    # a surface fitted to the data as they are now
        current["data_version"] = dataVersion(self)
    elif fit:                                   # still being made: a step when it is there
        del state["calibration"]["beam_fit"]
    state["dataset"] = current
    return dumps(state), dataset


@contextmanager
def paused(self):
    """No step is recorded inside: the state is on its way from one that makes sense to another."""
    before, self._undoPaused = getattr(self, "_undoPaused", False), True
    try:
        yield
    finally:
        self._undoPaused = before


def record(self) -> bool:
    """Take a snapshot if the state changed (and has settled); True when one was added."""
    if self.D is None or self.Data is None or getattr(self, "_restoring", False):
        return False
    if getattr(self, "_undoPaused", False):
        return False
    if qtw.QApplication.mouseButtons() != qtc.Qt.MouseButton.NoButton:
        return False                       # a drag in progress: wait for it to end
    if self.P.BeamFit is not None and following(self) is None:
        return False                       # the data are being changed (is the byte order right?)
    try:
        text, dataset = _snapshot(self)
    except Exception:                      # mid-update (e.g. an import replacing everything)
        return False
    h = _history(self)
    if dataset != h.dataset:
        h.reset(text, dataset)
        _updateActions(self)
        return False
    added = h.push(text)
    if added:
        _updateActions(self)
    return added


def _restore(self, text: str) -> None:
    state = loads(text)
    self._restoring = True
    try:
        apply(self, state, GEOMETRY_SECTIONS)
    finally:
        self._restoring = False
    h = _history(self)
    try:
        h.current, _ = _snapshot(self)     # as the app has it now (rounding may differ slightly)
    except Exception:
        h.current = text


def undo(self) -> bool:
    record(self)                           # a change not yet recorded is the step to undo
    h = _history(self)
    if not h.undo or h.current is None:
        return False
    h.redo.append(h.current)
    target = h.undo.pop()
    _restore(self, target)
    _updateActions(self)
    return True


def redo(self) -> bool:
    record(self)
    h = _history(self)
    if not h.redo or h.current is None:
        return False
    h.undo.append(h.current)
    target = h.redo.pop()
    _restore(self, target)
    _updateActions(self)
    return True


def _changed(a: str | None, b: str | None) -> str:
    """The name of the first section that differs between snapshots *a* and *b*."""
    if not a or not b:
        return ""
    sa, sb = json.loads(a), json.loads(b)
    for key in GEOMETRY_SECTIONS:
        if sa.get(key) != sb.get(key):
            return _LABELS.get(key, key)
    return ""


def _updateActions(self) -> None:
    u, r = getattr(self, "actionUndo", None), getattr(self, "actionRedo", None)
    if u is None or r is None:
        return
    h = _history(self)
    u.setEnabled(bool(h.undo))
    r.setEnabled(bool(h.redo))
    what = _changed(h.undo[-1], h.current) if h.undo else ""
    u.setText(f"Undo {what}".strip())
    what = _changed(h.current, h.redo[-1]) if h.redo else ""
    r.setText(f"Redo {what}".strip())


def connectUndo(self) -> None:
    """Add the Edit menu (Undo, Redo) after File and start watching for changes."""
    menu = qtw.QMenu("&Edit", self.menubar)
    menu.setObjectName("menuEdit")
    self.menuEdit = menu
    self.menubar.insertMenu(self.menuSettings.menuAction(), menu)
    undoAction, redoAction = menu.addAction("Undo"), menu.addAction("Redo")
    assert undoAction is not None and redoAction is not None
    self.actionUndo, self.actionRedo = undoAction, redoAction
    undoAction.setObjectName("actionUndo")
    undoAction.setShortcut(qtg.QKeySequence("Ctrl+Z"))
    redoAction.setObjectName("actionRedo")
    redoAction.setShortcuts([qtg.QKeySequence("Ctrl+Shift+Z"), qtg.QKeySequence("Ctrl+Y")])
    for action in (undoAction, redoAction):
        # every Quant4D window; a text box with the focus still gets its own Ctrl+Z first
        action.setShortcutContext(qtc.Qt.ShortcutContext.ApplicationShortcut)
        action.setToolTip("Detector, calibration and ROI settings (not display settings or windows)")
    undoAction.triggered.connect(slot(undo, self))
    redoAction.triggered.connect(slot(redo, self))
    _updateActions(self)
    self.undoTimer = qtc.QTimer(self)
    self.undoTimer.setInterval(POLL_MS)
    self.undoTimer.timeout.connect(slot(record, self))
    self.undoTimer.start()
