"""Sessions: the whole analysis in one ``.q4d.json`` file (File > Save Session / Open Session).

A session is the analysis state of :mod:`callbacks.state` (calibration, detector mode and its
settings, custom masks, real-space ROI, display settings and window positions) together with the
dataset it was made on: its path, size, modification time and the settings it was imported with.
The dataset itself is not in the file.

Opening a session:

* the session's dataset is already loaded: the state is applied at once;
* otherwise the dataset is imported with the session's import settings (another file than the
  session's keeps the layout, voltage and scan step in its own header), and the state is applied
  once the import has finished (``self._afterImport``).  If the file has moved, Quant4D looks beside
  the session file, then asks where it is.

The same files are written and read by MATLAB Quant4D (``Quant4D.capture_state``/``apply_state``).

While a dataset is loaded the analysis is also saved every two minutes to ``autosave.q4d.json``
beside Quant4D's settings file; File > Restore Autosaved Session opens it, e.g. after a crash.
"""
from __future__ import annotations

import json
import os

from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from .recent_files import sameDataset
from .signals import slot
from .state import StateError, apply, capture, dumps, loads
from .undo import paused

__all__ = ["SUFFIX", "saveSession", "openSession", "readSession", "writeSession", "autosave",
           "autosavePath", "connectSessionMenu"]

SUFFIX = ".q4d.json"
FILTER = "Quant4D session (*.q4d.json);;JSON (*.json);;All files (*)"
AUTOSAVE_MS = 120_000


def _settings():
    from ..gui.theme import settings
    return settings()


def _warn(self, text: str, title: str) -> None:
    from . import utils
    utils.notifDLG(self, self, "warn", text, title)


def writeSession(path: str, state: dict) -> str:
    """Write *state* to *path* (all or nothing: a half-written file never replaces a good one)."""
    path = os.fspath(path)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(dumps(state))
    os.replace(tmp, path)
    return path


def readSession(path: str) -> dict:
    """The state in session file *path*; raises :class:`StateError` for a file that is not one."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if not text.lstrip().startswith("{"):
            raise ValueError("it does not hold a JSON object")
        return loads(text)
    except ValueError as exc:            # UnicodeDecodeError, JSONDecodeError and StateError are all ValueErrors
        if isinstance(exc, StateError):
            raise
        raise StateError(f"Not a Quant4D session: {exc}") from exc


def _defaultName(self) -> str:
    from .state import capture_dataset
    folder = _settings().value("session/lastDir", "", type=str)
    ds = capture_dataset(self) if self.D is not None else None
    stem = "session"
    if ds and ds.get("path"):
        folder = folder or os.path.dirname(ds["path"])
        stem = os.path.splitext(os.path.basename(ds["path"]))[0]
    return os.path.join(folder, stem + SUFFIX)


def saveSession(self, path: str | None = None) -> str | None:
    """Save the analysis to *path* (asks where when it is not given); returns the path written."""
    if self.D is None:
        _warn(self, "Import a dataset first: a session is the analysis of a dataset.", "No Dataset")
        return None
    if path is None:
        path, _ = qtw.QFileDialog.getSaveFileName(self, "Save Session", _defaultName(self), FILTER)
        if not path:
            return None
    path = os.fspath(path)
    if not path.lower().endswith(".json"):
        path += SUFFIX
    try:
        writeSession(path, capture(self))
    except OSError as exc:
        _warn(self, f"The session could not be saved:\n{exc}", "Save Session")
        return None
    _settings().setValue("session/lastDir", os.path.dirname(os.path.abspath(path)))
    self.sessionPath = path
    return path


def _sameFile(a: str | None, b: str | None) -> bool:
    try:
        return a is not None and b is not None and bool(a and b) and os.path.samefile(a, b)
    except OSError:
        return False


#: What makes two imports of one file different datasets (sizes, part, binning, frame of a stack)
_SHAPE_KEYS = ("detector", "scan", "detector_part", "scan_part", "sub_image", "axis_order")


def _sameImport(loaded: dict, recorded: dict) -> bool:
    """Whether the dataset loaded now was imported as the session's was (a partial import of the
    same file, e.g. 256 x 200 of 256 x 256 frames, is another dataset: it is imported again).  A
    session with no import settings recorded takes the loaded dataset as it is."""
    want = recorded.get("import_") or recorded.get("import")
    if not want:
        return True
    have = loaded.get("import_") or {}

    def norm(v):
        return json.loads(json.dumps(v)) if v is not None else None
    return all(norm(have.get(k)) == norm(want.get(k)) for k in _SHAPE_KEYS if k in want)


def _findDataset(self, session_path: str, recorded: str | None, ask: bool) -> str | None:
    """The session's dataset: where it was, beside the session file, or where the user says."""
    if recorded and os.path.isfile(recorded):
        return recorded
    if recorded:
        beside = os.path.join(os.path.dirname(os.path.abspath(session_path)), os.path.basename(recorded))
        if os.path.isfile(beside):
            return beside
    if not ask:
        return None
    name = os.path.basename(recorded) if recorded else "the dataset"
    path, _ = qtw.QFileDialog.getOpenFileName(
        self, f"Where is {name}?", os.path.dirname(os.path.abspath(session_path)), "All files (*)")
    return path or None


def openSession(self, path: str | None = None, *, dataset: str | None = None, ask: bool = True) -> bool:
    """Open session file *path* (asks which when not given).

    *dataset* replaces the dataset path stored in the session (e.g. the same analysis on another
    scan).  Returns True when the state was applied or an import was started for it."""
    if path is None:
        folder = _settings().value("session/lastDir", "", type=str)
        path, _ = qtw.QFileDialog.getOpenFileName(self, "Open Session", folder, FILTER)
        if not path:
            return False
    try:
        state = readSession(path)
    except (OSError, StateError) as exc:
        _warn(self, f"The session could not be opened:\n{exc}", "Open Session")
        return False
    _settings().setValue("session/lastDir", os.path.dirname(os.path.abspath(path)))
    ds = state.get("dataset") or {}
    target = dataset or ds.get("path")

    from .datasetOptCallbacks import isMapped
    from .state import capture_dataset
    loaded = capture_dataset(self) if self.D is not None and self.Data is not None else None
    if (loaded and _sameFile(loaded.get("path"), target) and _sameImport(loaded, ds)
            and (dataset is None or sameDataset(ds, dataset))
            # (patterns mapped from the file cannot be transposed: import it again, into memory)
            and not (isMapped(self) and (ds.get("import_") or ds.get("import") or {}).get("transposed"))):
        return _applyNow(self, state, path)

    target = dataset if dataset and os.path.isfile(dataset) else _findDataset(self, path, target, ask)
    if not target:
        _warn(self, f"The session's dataset was not found:\n{ds.get('path') or '(none recorded)'}",
              "Open Session")
        return False
    return _importFor(self, state, target, path)


def orientDataset(self, state: dict, keep: bool = False) -> None:
    """Transpose the patterns if *state* was saved with the diffraction axes the other way round (Swap
    Diffraction X/Y on a square detector); raises StateError if they cannot be.  *keep* transposes the
    detectors in use with them (for a state that sets only some of them)."""
    from .datasetOptCallbacks import swapDiffractionAxes, swapDiffractionXY
    ds = state.get("dataset") or {}
    imp = ds.get("import_") or ds.get("import")
    if not imp or self.D is None or self.Data is None or bool(imp.get("transposed")) == self.D.Transposed:
        return
    if int(self.D.NPxX) != int(self.D.NPxY):
        raise StateError("The session's diffraction axes were swapped, which needs a square detector")
    if not (swapDiffractionXY(self, ask=False) if keep else swapDiffractionAxes(self)):
        raise StateError("The diffraction axes could not be swapped as in the session")


def _applyNow(self, state: dict, path: str) -> bool:
    try:
        with paused(self):
            orientDataset(self, state)
            apply(self, state)
    except StateError as exc:
        _warn(self, f"The session does not fit the dataset:\n{exc}", "Open Session")
        return False
    self.sessionPath = path
    return True


def importedCalibration(self, state: dict) -> dict:
    """*state* with the voltage and scan step of the dataset just imported (from its own header)."""
    cal = dict(state.get("calibration") or {})
    if not cal:
        return state
    cal["kV"] = float(self.D.kV)
    if self.D.ScanUnits != "pixels":
        cal["scan_step"], cal["scan_units"] = float(self.D.ScanStep), self.D.ScanUnits
    return {**state, "calibration": cal}


def _importFor(self, state: dict, dataset: str, path: str) -> bool:
    """Import *dataset* with the session's import settings, then apply the session."""
    from .import_io import importSelectFile
    from .recent_files import applyImportSettings
    iw = self.ImportWindow
    if not iw.isVisible():
        self.ShowImportWdw.trigger()
    importSelectFile(self, path=dataset)
    ds = state.get("dataset") or {}
    from_header = applyImportSettings(self, ds.get("import_") or {}, own=sameDataset(ds, dataset))

    def finish():
        _applyNow(self, importedCalibration(self, state) if from_header else state, path)

    self._afterImport = list(getattr(self, "_afterImport", [])) + [finish]
    iw.ImportDataButton.click()
    if iw.isVisible():               # the import did not start (e.g. settings the file cannot have)
        self._afterImport = [h for h in self._afterImport if h is not finish]
        _warn(self, "The session's dataset could not be imported with the session's settings; "
                    "check them in the Import window.", "Open Session")
        return False
    return True


# ---------------------------------------------------------------------------
# Autosave
# ---------------------------------------------------------------------------
def autosavePath() -> str:
    """``autosave.q4d.json`` beside Quant4D's settings file."""
    return os.path.join(os.path.dirname(os.path.abspath(_settings().fileName())), "autosave" + SUFFIX)


def autosave(self) -> bool:
    """Save the analysis to :func:`autosavePath` if it changed since the last autosave."""
    if self.D is None or self.Data is None:
        return False
    try:
        text = dumps(capture(self))
        if text == getattr(self, "_autosaved", None):
            return False
        path = autosavePath()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception as exc:          # autosave must never interrupt the work
        print(f"Quant4D: autosave failed: {exc}")
        return False
    self._autosaved = text
    return True


def restoreAutosave(self) -> bool:
    path = autosavePath()
    if not os.path.isfile(path):
        _warn(self, "There is no autosaved session.", "Restore Autosaved Session")
        return False
    return openSession(self, path)


def connectSessionMenu(self) -> None:
    """File > Open Session, Save Session and Restore Autosaved Session; the autosave timer."""
    menu = self.menuFile
    actions = menu.actions()
    anchor = self.ShowSaveWdw if self.ShowSaveWdw in actions else None
    before = None
    if anchor is not None:
        i = actions.index(anchor)
        before = actions[i - 1] if i > 0 and actions[i - 1].isSeparator() else anchor
    self.actionOpen_Session = qtw.QAction("Open Session", self)
    self.actionOpen_Session.setObjectName("actionOpen_Session")
    self.actionOpen_Session.setToolTip("Open a saved analysis (.q4d.json), importing its dataset if needed")
    self.actionSave_Session = qtw.QAction("Save Session", self)
    self.actionSave_Session.setObjectName("actionSave_Session")
    self.actionSave_Session.setToolTip("Save the analysis (calibration, detectors, masks, ROI, display, "
                                       "windows) and where its dataset is")
    self.actionRestore_Autosave = qtw.QAction("Restore Autosaved Session", self)
    self.actionRestore_Autosave.setObjectName("actionRestore_Autosave")
    separator = qtw.QAction(self)
    separator.setSeparator(True)
    for action in (separator, self.actionOpen_Session, self.actionSave_Session, self.actionRestore_Autosave):
        if before is not None:
            menu.insertAction(before, action)
        else:
            menu.addAction(action)
    self.actionOpen_Session.triggered.connect(slot(openSession, self))
    self.actionSave_Session.triggered.connect(slot(saveSession, self))
    self.actionRestore_Autosave.triggered.connect(slot(restoreAutosave, self))
    menu.aboutToShow.connect(lambda: _enableSessionActions(self))
    _enableSessionActions(self)

    self.autosaveTimer = qtc.QTimer(self)
    self.autosaveTimer.setInterval(AUTOSAVE_MS)
    self.autosaveTimer.timeout.connect(slot(autosave, self))
    self.autosaveTimer.start()
    app = qtw.QApplication.instance()
    if app is not None:
        # a weak reference: the application outlives the window, and must not keep it (and every
        # image window it holds) alive after it is closed
        import weakref
        ref = weakref.ref(self)

        def last_autosave():
            win = ref()
            if win is not None:
                try:
                    autosave(win)
                except RuntimeError:          # the window's Qt objects are gone already
                    pass

        app.aboutToQuit.connect(last_autosave)


def _enableSessionActions(self) -> None:
    self.actionSave_Session.setEnabled(self.D is not None and self.Data is not None)
    self.actionRestore_Autosave.setEnabled(os.path.isfile(autosavePath()))
