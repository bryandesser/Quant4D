"""Batch processing: one analysis (a session file) run over many datasets.

For each file: import it with the session's import settings, find the transmitted beam again (by
default; the detectors keep their place relative to it), apply the session's analysis, save the
chosen images and a session file of the result.  A CSV log lists every file with its outcome, and
a file that fails is skipped (or stops the run, if asked) without a dialog.

Three ways in, all running :func:`runBatch`:

* **File > Batch Process** in the app (the current analysis, or a session file);
* ``quant4d batch analysis.q4d.json scans/*.raw --out results`` on the command line;
* ``quant4d.batch("analysis.q4d.json", files, "results")`` from Python.

Outputs, in the output folder, for ``scan_01.raw``: ``scan_01_<image>.tif`` / ``.png`` (the
image ids, e.g. ``scan_01_Real.tif``), ``scan_01.q4d.json``, and ``batch_log.csv`` for the run.
Datasets of the same name get their folder's name in front (:func:`outputStems`).
MATLAB Quant4D's ``quant4d.batch`` writes the same files.
"""
from __future__ import annotations

import csv
import glob
import os
import sys
import time
from collections import Counter
from contextlib import contextmanager
from typing import Callable, Iterable, Optional

from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from .. import _excepthook
from .session import SUFFIX, importedCalibration, readSession, writeSession
from .beam_fit import outcome as beamFitOutcome
from .signals import slot
from .state import StateError

__all__ = ["runBatch", "LOG_NAME", "LOG_COLUMNS", "outputName", "outputStems", "BatchDialog", "connectBatchMenu", "cli"]

LOG_NAME = "batch_log.csv"
LOG_COLUMNS = ("file", "status", "seconds", "beam_x", "beam_y", "outputs", "message")
FORMATS = ("tif", "png")


class BatchError(RuntimeError):
    """A file of the batch that could not be processed."""


def outputName(stem: str, id: str, ext: str) -> str:
    """``<stem>_<image id>.<ext>`` (*stem* from :func:`outputStems`)."""
    return f"{stem}_{id}.{ext}"


def _key(path: str) -> str:
    """*path* for comparison: links resolved, and case ignored (as Windows and macOS do)."""
    return os.path.realpath(path).casefold()


def outputStems(files: list[str], out: str, ids: Iterable[str], keep: Iterable[str]) -> list[str]:
    """What the outputs of each of *files* are named after: the dataset's name without extension.

    Datasets that share a name get their folder's name in front (``day1_scan``, ``day2_scan``), and a
    number if that is still taken.  The same is done when an output in *out* (an image of *ids* or the
    session) would be one of the files to *keep*: the datasets and the session file of the run."""
    kept = {_key(f) for f in keep}
    ids = list(ids)
    plain = [_stem(f) for f in files]
    count = Counter(s.casefold() for s in plain)

    def free(stem: str) -> bool:
        names = [outputName(stem, id, ext) for id in ids for ext in FORMATS] + [stem + SUFFIX]
        return stem.casefold() not in taken and not any(_key(os.path.join(out, n)) in kept for n in names)

    taken: set[str] = set()
    stems = {i: s for i, s in enumerate(plain) if count[s.casefold()] == 1 and free(s)}
    taken.update(s.casefold() for s in stems.values())
    for i, f in enumerate(files):
        if i in stems:
            continue
        folder = os.path.basename(os.path.dirname(os.path.abspath(f)))
        base = stem = f"{folder}_{plain[i]}" if folder else plain[i]
        n = 1
        while not free(stem):
            n += 1
            stem = f"{base}_{n}"
        stems[i] = stem
        taken.add(stem.casefold())
    return [stems[i] for i in range(len(files))]


def _stem(path: str) -> str:
    name = os.path.basename(path)
    for ext in (".q4d.json",):
        if name.endswith(ext):
            return name[: -len(ext)]
    return os.path.splitext(name)[0]


# ---------------------------------------------------------------------------
# Dialogs: none while a batch runs, the messages go to the log
# ---------------------------------------------------------------------------
@contextmanager
def _quietDialogs(messages: list):
    """Replace every module's ``notifDLG`` by one that records the message instead of asking."""
    def record(self, parent, icon="", msg="", ttl="", opt=[]):
        messages.append(f"{ttl}: {msg}".strip(": ").replace("\n", " "))
        return None if icon == "list" else ""

    # every module's own binding (``from .utils import notifDLG``), whatever it currently is
    patched = []
    for name, mod in list(sys.modules.items()):
        own = vars(mod).get("notifDLG") if mod is not None else None   # not a module __getattr__ alias
        if name.startswith("quant4d") and callable(own):
            patched.append((mod, mod.notifDLG))
            setattr(mod, "notifDLG", record)
    try:
        yield
    finally:
        for mod, own in patched:
            setattr(mod, "notifDLG", own)


# ---------------------------------------------------------------------------
# One file
# ---------------------------------------------------------------------------
def _process_events_until(condition: Callable[[], bool], timeout: float) -> bool:
    app = qtw.QApplication.instance()
    deadline = time.time() + timeout
    while not condition():
        if time.time() > deadline:
            return False
        if app is not None:
            app.processEvents(qtc.QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.005)
    return True


def _import(self, state: dict, dataset: str, timeout: float, messages: list, errors: list) -> dict:
    """Import *dataset* with the session's import settings and wait for it.  A file with a header
    keeps its own layout, voltage and scan step: returns *state* with those."""
    from .import_io import importSelectFile
    from .recent_files import applyImportSettings, importDifferences, sameDataset
    iw = self.ImportWindow
    if not iw.isVisible():
        self.ShowImportWdw.trigger()
    importSelectFile(self, path=dataset)
    ds = state.get("dataset") or {}
    imp = ds.get("import_") or ds.get("import") or {}                        # a dict read as plain JSON
    from_header = applyImportSettings(self, imp, own=sameDataset(ds, dataset))
    differences = importDifferences(self, imp)
    if differences:
        messages.append(differences)
    done = [False]

    def finished():
        done[0] = True

    self._afterImport = list(getattr(self, "_afterImport", [])) + [finished]
    before = len(messages)
    idle = [0.0]

    def failed():
        # a message, and no import running any more (e.g. the reader failed: Import Failed)
        thread = getattr(self, "workerThread", None)
        running = thread is not None and thread.isRunning()
        if errors and not running:          # an error nobody caught: what still runs is given a moment
            idle[0] = idle[0] or time.time()
            return time.time() - idle[0] > 2.0
        return len(messages) > before and not running and self.Data is None

    iw.ImportDataButton.click()
    # the Import window closes when the import starts; still open: it was refused (e.g. settings
    # this file cannot have), and the reason is in the messages
    started = _process_events_until(lambda: done[0] or not iw.isVisible(), 2.0)
    ok = started and _process_events_until(lambda: done[0] or failed(), timeout) and done[0]
    self._afterImport = [h for h in getattr(self, "_afterImport", []) if h is not finished]
    if not ok:
        if errors:                          # the windows were left as the error found them
            from .io.file_reader import importFailed
            importFailed(self, errors[-1])
        raise BatchError(messages[-1] if len(messages) > before else "the import did not finish (check the session's import "
                                                       "settings against this file)")
    return importedCalibration(self, state) if from_header else state


def _images(self, wanted: Optional[Iterable[str]]) -> list[str]:
    """The images to save: *wanted*, or every image the Save window lists that has been computed."""
    from .save_export import _item_id
    if wanted:
        ids = [str(i) for i in wanted]
    else:
        lst = self.SaveWindow.SaveImgList
        ids = [_item_id(lst.item(i)) for i in range(lst.count())]
    return [i for i in ids if i in self.Fig and self.Fig[i] is not None and self.Fig[i].Image is not None]


def _save(self, stem: str, out: str, ids: list[str], formats: Iterable[str]) -> list[str]:
    from .figure_export import pngMetadata, stateText
    from .io import export as ex
    from .plotting import plotImage
    state = stateText(self)
    written = []
    for id in ids:
        if "tif" in formats:
            path = os.path.join(out, outputName(stem, id, "tif"))
            ex.save_tiff(path, self.Fig[id].Image, description=state)
            written.append(path)
        if "png" in formats:
            plotImage(self, id)
            path = os.path.join(out, outputName(stem, id, "png"))
            ex.save_png(path, ex.rgb_as_displayed(self.ImageAx[id]), metadata=pngMetadata(self, id))
            written.append(path)
    return written


def _processOne(self, state: dict, dataset: str, out: str, stem: str, *, images, formats, refind_beam: bool,
                timeout: float, messages: list, errors: list) -> dict:
    from .alignment import autoAlign
    from .state import apply, capture, rescale
    if not os.path.isfile(dataset):
        raise BatchError("file not found")
    from .session import orientDataset
    use = state = _import(self, state, dataset, timeout, messages, errors)
    try:
        orientDataset(self, state)
    except StateError as exc:
        raise BatchError(str(exc)) from exc
    cal = state.get("calibration") or {}
    if refind_beam and cal.get("beam_centre_px") is not None:
        if autoAlign(self):
            # the same scale, the beam where it is in this file: the detectors move with it
            found = [float(self.TBX.value()), float(self.TBY.value())]
            use = rescale(state, float(cal.get("mrad_per_px") or 0), beam_centre_px=found)
            use["calibration"]["beam_centre_px"] = found
        else:
            messages.append("beam not found: the session's beam centre was used")
    saved = (use.get("calibration") or {}).get("beam_fit")
    if saved:                                   # the beam's position over the scan is fitted in every file
        use = {**use, "calibration": {**use["calibration"], "beam_fit": {k: v for k, v in saved.items() if k != "fit"}}}
    try:
        apply(self, use)
    except StateError as exc:
        raise BatchError(str(exc)) from exc
    if saved:
        messages.append(beamFitOutcome(self))
    qtw.QApplication.processEvents()
    ids = _images(self, images)
    if not ids:
        raise BatchError("no images were computed")
    written = _save(self, stem, out, ids, formats)
    session = os.path.join(out, stem + SUFFIX)
    writeSession(session, capture(self))
    written.append(session)
    return dict(beam_x=f"{self.TBX.value():.3f}", beam_y=f"{self.TBY.value():.3f}",
                outputs=";".join(os.path.basename(p) for p in written))


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------
def runBatch(self, session, files: Iterable[str], out: str, *, images: Optional[Iterable[str]] = None,
             formats: Iterable[str] = ("tif",), refind_beam: bool = True, on_error: str = "skip",
             timeout: float = 600.0,
             progress: Optional[Callable[[int, int, str], bool]] = None) -> list[dict]:
    """Run the analysis *session* (a session file or a state dict) over *files*, into folder *out*.

    *images*: image ids to save (default: every image of the session's mode that is computed);
    *formats*: ``"tif"`` (raw 32-bit float) and/or ``"png"`` (as displayed); *refind_beam*: find
    the transmitted beam in each file and keep the detectors where they are relative to it;
    *on_error*: ``"skip"`` the file (default) or ``"stop"`` the run; *progress(i, n, file)* is
    called before each file and may return False to cancel.  The outputs of an earlier run are
    replaced, but never one of *files* or the session file (:func:`outputStems`).

    Returns the log rows (also written to ``batch_log.csv`` in *out*), one per file processed."""
    from .compute_thread import ComputeThread
    if on_error not in ("skip", "stop"):
        raise ValueError("on_error must be 'skip' or 'stop'")
    formats = tuple(f.lower().lstrip(".").replace("tiff", "tif") for f in formats)
    if not formats or any(f not in FORMATS for f in formats):
        raise ValueError(f"formats must be some of {FORMATS}")
    state = readSession(os.fspath(session)) if isinstance(session, (str, os.PathLike)) else dict(session)
    files = [os.path.abspath(f) for f in files]
    out = os.path.abspath(out)
    keep = files + ([os.path.abspath(session)] if isinstance(session, (str, os.PathLike)) else [])
    if _key(os.path.join(out, LOG_NAME)) in {_key(f) for f in keep}:
        raise ValueError(f"the log would replace {os.path.join(out, LOG_NAME)}: choose another output folder")
    stems = outputStems(files, out, self.Fig, keep)
    os.makedirs(out, exist_ok=True)

    rows: list[dict] = []
    sync = ComputeThread.synchronous
    ComputeThread.synchronous = True            # each image is ready when the call returns
    try:
        for i, dataset in enumerate(files):
            if progress is not None and progress(i, len(files), dataset) is False:
                break
            messages: list[str] = []
            errors: list[str] = []               # those nobody caught (raised in a slot)
            _excepthook.listeners.append(errors.append)
            row = dict.fromkeys(LOG_COLUMNS, "")
            row["file"] = dataset
            start = time.perf_counter()
            with _quietDialogs(messages):
                try:
                    row.update(_processOne(self, state, dataset, out, stems[i], images=images, formats=formats,
                                           refind_beam=refind_beam, timeout=timeout, messages=messages, errors=errors))
                    if errors:
                        raise BatchError("an error occurred, the results may be incomplete: "
                                         + errors[0].replace("\n", " "))
                    row["status"] = "ok"
                except Exception as exc:          # any failure: logged, and the next file goes on
                    row["status"] = "error"
                    messages.insert(0, str(exc) or type(exc).__name__)
                finally:
                    _excepthook.listeners.remove(errors.append)
            row["seconds"] = f"{time.perf_counter() - start:.2f}"
            row["message"] = " | ".join(dict.fromkeys(m for m in messages if m))
            rows.append(row)
            if row["status"] == "error" and on_error == "stop":
                break
    finally:
        ComputeThread.synchronous = sync
        writeLog(os.path.join(out, LOG_NAME), rows)
    if progress is not None:
        progress(len(files), len(files), "")
    return rows


def writeLog(path: str, rows: list[dict]) -> str:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in LOG_COLUMNS})
    return path


def expandFiles(patterns: Iterable[str]) -> list[str]:
    """File names, with glob patterns expanded (Windows shells leave them to the program)."""
    out = []
    for p in patterns:
        hits = sorted(glob.glob(p)) if any(c in p for c in "*?[") else [p]
        out.extend(hits)
    return out


# ---------------------------------------------------------------------------
# Command line: quant4d batch
# ---------------------------------------------------------------------------
def cli(argv: list[str]) -> int:
    """``quant4d batch SESSION FILE... --out DIR``; exit status 0 when every file was processed."""
    import argparse
    parser = argparse.ArgumentParser(
        prog="quant4d batch",
        description="Run a saved Quant4D analysis (session file) over many datasets.")
    parser.add_argument("session", help="session file (.q4d.json) with the analysis to run")
    parser.add_argument("files", nargs="+", help="datasets (glob patterns are expanded)")
    parser.add_argument("--out", "-o", required=True, help="output folder")
    parser.add_argument("--images", help="image ids to save, comma separated (default: all computed)")
    parser.add_argument("--format", default="tif", help="tif, png or tif,png (default tif)")
    parser.add_argument("--keep-beam", action="store_true",
                        help="use the session's beam centre instead of finding the beam in each file")
    parser.add_argument("--stop-on-error", action="store_true", help="stop at the first file that fails")
    parser.add_argument("--timeout", type=float, default=600.0, help="seconds allowed for one import")
    args = parser.parse_args(argv)
    files = expandFiles(args.files)
    if not files:
        print("quant4d batch: no files", file=sys.stderr)
        return 2

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")      # no windows on screen
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    app = qtw.QApplication.instance() or qtw.QApplication(["quant4d"])  # noqa: F841
    from .guiClass import MainWindow
    win = MainWindow()
    restore = _excepthook.install(replace=True, dialog=False)  # an error in a slot fails its file, not the run

    def report(i, n, f):
        if f:
            print(f"[{i + 1}/{n}] {f}", flush=True)
        return True

    try:
        rows = runBatch(win, args.session, files, args.out,
                        images=[s.strip() for s in args.images.split(",")] if args.images else None,
                        formats=args.format.split(","), refind_beam=not args.keep_beam,
                        on_error="stop" if args.stop_on_error else "skip", timeout=args.timeout,
                        progress=report)
    except (OSError, StateError, ValueError) as exc:
        print(f"quant4d batch: {exc}", file=sys.stderr)
        return 2
    finally:
        restore()
        win.close()
    failed = [r for r in rows if r["status"] != "ok"]
    for r in failed:
        print(f"failed: {r['file']}: {r['message']}", file=sys.stderr)
    print(f"{len(rows) - len(failed)} of {len(files)} processed; log: {os.path.join(args.out, LOG_NAME)}")
    return 1 if failed or len(rows) < len(files) else 0


# ---------------------------------------------------------------------------
# File > Batch Process
# ---------------------------------------------------------------------------
class BatchDialog(qtw.QDialog):
    """The batch settings: analysis, files, output folder, images, formats, beam and errors."""

    def __init__(self, main):
        super().__init__(main)
        from .save_export import _item_id
        self.main = main
        self.setWindowTitle("Batch Process")
        self.setObjectName("BatchDialog")
        self.setWindowFlag(qtc.Qt.WindowType.WindowContextHelpButtonHint, False)   # no dead "?" button
        from .shortcuts import closeOnCtrlW
        closeOnCtrlW(self)
        form = qtw.QFormLayout(self)

        self.Analysis = qtw.QComboBox()
        if main.D is not None and main.Data is not None:
            self.Analysis.addItem("The current analysis", "")
        self.Analysis.addItem("A session file…", "file")
        self.SessionPath = qtw.QLineEdit()
        self.SessionPath.setPlaceholderText("analysis.q4d.json")
        browse = qtw.QPushButton("Browse…")
        browse.clicked.connect(self._pickSession)
        row = qtw.QHBoxLayout()
        row.addWidget(self.Analysis)
        row.addWidget(self.SessionPath, 1)
        row.addWidget(browse)
        form.addRow("Analysis", row)
        self.Analysis.currentIndexChanged.connect(self._enable)

        self.Files = qtw.QListWidget()
        self.Files.setSelectionMode(qtw.QAbstractItemView.ExtendedSelection)
        add = qtw.QPushButton("Add Files…")
        add.clicked.connect(self._addFiles)
        remove = qtw.QPushButton("Remove")
        remove.clicked.connect(slot(self._removeFiles))
        col = qtw.QVBoxLayout()
        col.addWidget(add)
        col.addWidget(remove)
        col.addStretch(1)
        row = qtw.QHBoxLayout()
        row.addWidget(self.Files, 1)
        row.addLayout(col)
        form.addRow("Datasets", row)

        self.OutDir = qtw.QLineEdit(main.SaveWindow.SaveDir.text())
        pick = qtw.QPushButton("Browse…")
        pick.clicked.connect(self._pickOut)
        row = qtw.QHBoxLayout()
        row.addWidget(self.OutDir, 1)
        row.addWidget(pick)
        form.addRow("Output folder", row)

        self.Images = qtw.QListWidget()
        self.Images.setSelectionMode(qtw.QAbstractItemView.MultiSelection)
        lst = main.SaveWindow.SaveImgList
        for i in range(lst.count()):
            item = qtw.QListWidgetItem(lst.item(i).text())
            item.setData(qtc.Qt.ItemDataRole.UserRole, _item_id(lst.item(i)))
            self.Images.addItem(item)
            item.setSelected(lst.item(i).isSelected())
        self.Images.setToolTip("None selected: every image of the analysis's mode")
        self.Images.setMaximumHeight(110)
        form.addRow("Images", self.Images)

        self.Tif = qtw.QCheckBox("TIFF (raw)")
        self.Tif.setChecked(True)
        self.Png = qtw.QCheckBox("PNG (as displayed)")
        row = qtw.QHBoxLayout()
        row.addWidget(self.Tif)
        row.addWidget(self.Png)
        row.addStretch(1)
        form.addRow("Formats", row)
        self.RefindBeam = qtw.QCheckBox("Find the transmitted beam in each file")
        self.RefindBeam.setChecked(True)
        self.RefindBeam.setToolTip("The detectors keep their place relative to the beam")
        form.addRow("", self.RefindBeam)
        self.StopOnError = qtw.QCheckBox("Stop at the first file that fails (else skip it)")
        form.addRow("", self.StopOnError)

        buttons = qtw.QDialogButtonBox(qtw.QDialogButtonBox.Cancel)
        self.RunButton = buttons.addButton("Run", qtw.QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._enable()

    def _enable(self):
        self.SessionPath.setEnabled(self.Analysis.currentData() == "file")

    def _pickSession(self):
        from .session import FILTER
        path, _ = qtw.QFileDialog.getOpenFileName(self, "Analysis", self.SessionPath.text(), FILTER)
        if path:
            self.SessionPath.setText(path)
            self.Analysis.setCurrentIndex(self.Analysis.findData("file"))

    def _removeFiles(self):
        for item in self.Files.selectedItems():
            self.Files.takeItem(self.Files.row(item))

    def _fileList(self) -> list[str]:
        items = (self.Files.item(i) for i in range(self.Files.count()))
        return [item.text() for item in items if item is not None]

    def _addFiles(self):
        paths, _ = qtw.QFileDialog.getOpenFileNames(self, "Datasets")
        self.addFiles(paths)

    def addFiles(self, paths):
        have = set(self._fileList())
        for p in paths:
            if p not in have:
                self.Files.addItem(p)
                have.add(p)

    def _pickOut(self):
        path = qtw.QFileDialog.getExistingDirectory(self, "Output folder", self.OutDir.text())
        if path:
            self.OutDir.setText(path)

    def settings(self) -> dict:
        """What :func:`runBatch` is called with."""
        from .state import capture
        session = self.SessionPath.text() if self.Analysis.currentData() == "file" else capture(self.main)
        images = [i.data(qtc.Qt.ItemDataRole.UserRole) for i in self.Images.selectedItems()] or None
        formats = [f for f, box in (("tif", self.Tif), ("png", self.Png)) if box.isChecked()]
        return dict(session=session, files=self._fileList(),
                    out=self.OutDir.text(), images=images, formats=formats,
                    refind_beam=self.RefindBeam.isChecked(),
                    on_error="stop" if self.StopOnError.isChecked() else "skip")


def runFromDialog(self, settings: dict) -> Optional[list[dict]]:
    """Run *settings* (:meth:`BatchDialog.settings`) with a progress dialog; tell the result."""
    from . import utils
    s = dict(settings)
    if not s["files"]:
        utils.notifDLG(self, self, "warn", "Add the datasets to process.", "Batch Process")
        return None
    if not s["out"]:
        utils.notifDLG(self, self, "warn", "Choose the output folder.", "Batch Process")
        return None
    if not s["formats"]:
        utils.notifDLG(self, self, "warn", "Tick TIFF or PNG.", "Batch Process")
        return None
    dlg = qtw.QProgressDialog("Batch processing…", "Cancel", 0, len(s["files"]), self)
    dlg.setWindowTitle("Batch Process")
    dlg.setWindowModality(qtc.Qt.WindowModality.WindowModal)
    dlg.setMinimumDuration(0)

    def progress(i, n, f):
        dlg.setValue(i)
        if f:
            dlg.setLabelText(f"{i + 1} of {n}: {os.path.basename(f)}")
        qtw.QApplication.processEvents()
        return not dlg.wasCanceled()

    try:
        rows = runBatch(self, s.pop("session"), s.pop("files"), s.pop("out"), progress=progress, **s)
    except (OSError, StateError, ValueError) as exc:
        dlg.close()
        utils.notifDLG(self, self, "warn", f"The batch could not run:\n{exc}", "Batch Process")
        return None
    dlg.close()
    ok = sum(r["status"] == "ok" for r in rows)
    failed = [r for r in rows if r["status"] != "ok"]
    text = f"{ok} of {len(settings['files'])} datasets processed."
    if failed:
        text += "\n\nFailed:\n" + "\n".join(f"{os.path.basename(r['file'])}: {r['message']}" for r in failed[:10])
    text += f"\n\nLog: {os.path.join(settings['out'], LOG_NAME)}"
    utils.notifDLG(self, self, "warn" if failed else "none", text, "Batch Process")
    return rows


def batchDialog(self) -> Optional[list[dict]]:
    dlg = BatchDialog(self)
    if dlg.exec_() != qtw.QDialog.Accepted:
        return None
    return runFromDialog(self, dlg.settings())


def connectBatchMenu(self) -> None:
    """File > Batch Process, after the session items; called once."""
    menu = self.menuFile
    act = qtw.QAction("Batch Process", self)
    act.setObjectName("BatchProcess")
    act.setStatusTip("Run an analysis over many datasets")
    act.triggered.connect(slot(batchDialog, self))
    actions = menu.actions()
    anchor = getattr(self, "actionRestore_Autosave", None)
    if anchor in actions and actions.index(anchor) + 1 < len(actions):
        menu.insertAction(actions[actions.index(anchor) + 1], act)
    else:
        menu.addAction(act)
    self.BatchProcess = act
