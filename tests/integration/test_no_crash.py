"""Entries and files that used to raise in a slot (which ends the program), and the guard for the rest."""
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

import h5py
import numpy as np
import pytest
from matplotlib.figure import Figure

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, import_raw, wait_until


@pytest.fixture()
def told(monkeypatch):
    """The messages shown in dialogs."""
    from quant4d.callbacks import importCallbacks, import_io, utils
    messages = []

    def notify(self, parent, icon="", msg="", ttl="", opt=[]):
        messages.append(msg)
        return ""
    for module in (utils, import_io, importCallbacks):
        monkeypatch.setattr(module, "notifDLG", notify)
    return messages


# ---------------------------------------------------------------------- saving
@pytest.mark.parametrize("annotated", [False, True])
@pytest.mark.parametrize("prefix", ["5/3_", "x" * 300])
def test_save_images_with_an_impossible_name(loaded_app, qapp, tmp_path, told, prefix, annotated):
    sw = loaded_app.SaveWindow
    old = sw.SaveDir.text(), sw.SaveImgPrefix.text(), sw.SaveImgPNG.isChecked(), sw.SaveImgPNGAnnot.isChecked()
    try:
        sw.SaveDir.setText(str(tmp_path))
        sw.SaveImgPrefix.setText(prefix)
        sw.SaveImgPNG.setChecked(True)
        sw.SaveImgPNGAnnot.setChecked(annotated)
        sw.SaveTabGroup.setCurrentIndex(0)
        sw.SaveImgList.selectAll()
        sw.SaveExport.click()
        qapp.processEvents()
        assert len(told) == 1 and "could not be saved" in told[0]
        assert sw.SaveImgAnnotDPI.minimum() >= 10
    finally:
        sw.SaveDir.setText(old[0])
        sw.SaveImgPrefix.setText(old[1])
        sw.SaveImgPNG.setChecked(old[2])
        sw.SaveImgPNGAnnot.setChecked(old[3])
        sw.SaveImgList.clearSelection()


@pytest.mark.parametrize("template", ["{image.foo}", "{image[foo]}", "{image:99999999999}", "{image:1000}",
                                      "{image:.99999999999}", "{", "{0}"])
def test_odd_labels_stay_as_typed(template):
    from quant4d.callbacks.figure_export import formatLabel
    assert formatLabel(template, {"image": "Real"}) == template


def test_a_tool_that_cannot_write_its_file_says_so(qapp, tmp_path, told):
    from quant4d.callbacks.fft_tools import FFTTool
    from quant4d.callbacks.measure_tools import MeasureTool, RegionStatsTool
    from quant4d.callbacks.profile_tools import LineProfileTool
    path = str(tmp_path / "missing" / "file")
    tool: Any = SimpleNamespace(app=None, kind="Measure", rows=[("Length", 1.0, "px")], x=np.arange(3.0), y=np.arange(3.0),
                                xlabel="Distance", comments=lambda: [], F=np.zeros((4, 4)),
                                fig=SimpleNamespace(name="Real"), window=SimpleNamespace(fig=Figure()))
    for save in (lambda: MeasureTool.save(tool, path), lambda: RegionStatsTool.save(tool, path),
                 lambda: LineProfileTool.save(tool, "csv", path), lambda: LineProfileTool.save(tool, "npy", path),
                 lambda: FFTTool.save(tool, "png", path), lambda: FFTTool.save(tool, "npy", path)):
        assert save() is None
        assert told.pop().startswith("The file could not be saved")


# ---------------------------------------------------------------------- importing
def _enter(w, qapp, path):
    iw = w.ImportWindow
    w.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    qapp.processEvents()
    return iw


@pytest.fixture()
def importer(app, qapp, sample_raw_file, told):
    folder = os.getcwd()
    import_raw(app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    told.clear()
    yield app
    os.chdir(folder)
    app.ImportWindow.hide()


def test_a_bare_file_name(importer, qapp, sample_raw_file):
    os.chdir(os.path.dirname(sample_raw_file))
    iw = _enter(importer, qapp, os.path.basename(sample_raw_file))
    assert os.path.samefile(iw.ImpFilePath.text(), sample_raw_file) and os.path.isabs(iw.ImpFilePath.text())


def test_a_folder_keeps_the_dataset(importer, qapp, tmp_path, told):
    iw = _enter(importer, qapp, tmp_path)
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    iw.ImportDataButton.click()
    qapp.processEvents()
    assert importer.Data is not None and "path is invalid" in told[-1]


def test_absurd_sizes_in_a_file_name(importer, qapp, tmp_path):
    for name in ("a_99999999999x99999999999x9x9.raw", "a_x99999999999_y3.raw"):
        (tmp_path / name).write_bytes(bytes(64))
        _enter(importer, qapp, tmp_path / name)


@pytest.mark.parametrize("name", ["empty.dm3", "empty.dm4"])
def test_an_empty_dm_file(importer, qapp, tmp_path, name):
    (tmp_path / name).write_bytes(b"")
    assert "Could not read" in _enter(importer, qapp, tmp_path / name).ImpFileMetaNotes.toPlainText()


@pytest.mark.parametrize("data", [None, 5.0, "text", np.zeros(7), np.zeros((2,) * 5), h5py.Empty("f4")])
def test_hdf5_without_a_usable_dataset(importer, qapp, tmp_path, data, told):
    with h5py.File(tmp_path / "a.h5", "w") as f:
        if data is not None:
            f["x"] = data
    iw = _enter(importer, qapp, tmp_path / "a.h5")
    assert "No 2-, 3- or 4-D dataset" in iw.ImpFileMetaNotes.toPlainText()
    iw.ImportDataButton.click()
    qapp.processEvents()
    assert importer.Data is not None and "data type" in told[-1]


def test_hdf5_skips_a_larger_dataset_of_another_shape(importer, qapp, tmp_path):
    with h5py.File(tmp_path / "b.h5", "w") as f:
        f["axis"] = np.zeros(100_000, "f4")
        f["data"] = np.zeros((3, 4, 5, 6), "f4")
    iw = _enter(importer, qapp, tmp_path / "b.h5")
    assert [iw.ImpSubImg.itemText(i) for i in range(iw.ImpSubImg.count())] == ["/data"]
    assert (iw.DNPxX.value(), iw.DNPxY.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (6, 5, 4, 3)


@pytest.mark.parametrize("dtype", ["u1", "i1"])
def test_8_bit_hdf5_imports(importer, qapp, tmp_path, dtype, told):
    data = np.random.default_rng(0).integers(0, 100, (SCAN_Y, SCAN_X, DET_Y, DET_X)).astype(dtype)
    with h5py.File(tmp_path / "c.h5", "w") as f:
        f["data"] = data
    iw = _enter(importer, qapp, tmp_path / "c.h5")
    assert iw.ImpDataType.currentData() == dtype and not told
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: importer.Data is not None and importer.Fig.Diffraction.Image is not None)
    np.testing.assert_allclose(np.asarray(importer.Data, float).ravel(), data.ravel())


@pytest.mark.parametrize("dtype", ["f2", "c8", "?", [("a", "f4"), ("b", "f4")]])
def test_hdf5_of_an_unsupported_type(importer, qapp, tmp_path, dtype, told):
    with h5py.File(tmp_path / "d.h5", "w") as f:
        f["data"] = np.zeros((3, 4, 5, 6), dtype)
    iw = _enter(importer, qapp, tmp_path / "d.h5")
    assert "not supported" in told[-1]
    iw.ImportDataButton.click()
    qapp.processEvents()
    assert "Select the correct data type" in told[-1] and importer.Data is not None


# ---------------------------------------------------------------------- sessions and formulas
@pytest.mark.parametrize("content", [b"\xe9\xff", b"[1, 2]", b"3", b'{"schema_version": [1]}', b"[" * 100_000])
def test_a_json_file_that_is_no_session(tmp_path, content):
    from quant4d.callbacks.session import readSession
    from quant4d.callbacks.state import StateError
    (tmp_path / "a.json").write_bytes(content)
    with pytest.raises(StateError):
        readSession(str(tmp_path / "a.json"))


@pytest.mark.parametrize("formula", ["(" * 3000 + "A" + ")" * 3000, "-" * 5000 + "A"])
def test_a_very_deep_formula(formula):
    from quant4d.callbacks.compute.mask_math import MaskMathError, evaluate_mask_formula
    with pytest.raises(MaskMathError):
        evaluate_mask_formula(formula, {"A": np.ones((4, 5))}, (4, 5))


# ---------------------------------------------------------------------- the guard for anything else
_SCRIPT = """
import sys
import weakref
from PyQt5 import QtCore as qtc, QtWidgets as qtw
from quant4d import error_guard
from quant4d.callbacks import window_manager

enabled = []
window_manager.enableWindows = lambda w, sw=True: enabled.append(sw)


class Main(qtw.QMainWindow):
    pass


def boom():
    raise RuntimeError("a bug")


def interrupt():
    raise KeyboardInterrupt


def leave():
    sys.exit(7)                         # as MainWindow.closeEvent


def errors(app, w):
    button = qtw.QPushButton(w)
    button.clicked.connect(lambda: boom())
    for _ in range(3):
        button.click()

    def check():
        boxes = [b for b in app.topLevelWidgets() if isinstance(b, qtw.QMessageBox)]
        print(len(boxes), boxes[0].text(), "boom" in boxes[0].detailedText(), boxes[0].isModal(), boxes[0].isVisible(),
              enabled, w.statusBar.currentMessage(), flush=True)
        app.quit()                      # with the error's window still open
    qtc.QTimer.singleShot(0, check)


def launch(how):                        # as quant4d.app._launch
    app = qtw.QApplication(["quant4d"])
    w = Main()
    w.statusBar = qtw.QStatusBar(w)
    w.show()
    windows.append(weakref.ref(w))
    if how != "bare":
        error_guard.install(w)
    app.aboutToQuit.connect(lambda: print("quit", flush=True))
    qtc.QTimer.singleShot(0, {"interrupt": interrupt, "exit": leave}.get(how, lambda: errors(app, w)))
    qtc.QTimer.singleShot(20000, lambda: app.exit(5))
    return app.exec()


windows = []
code = launch(sys.argv[1])
print("window kept alive" if windows[0]() is not None else "window gone", flush=True)
sys.exit(code)
"""


def _run(how):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    if sys.platform == "win32":
        env["QT_QPA_PLATFORM"] = "windows"      # a QMessageBox crashes offscreen there (see MainWindow.closeEvent)
    return subprocess.run([sys.executable, "-X", "faulthandler", "-c", _SCRIPT, how], capture_output=True, text=True,
                          timeout=100, env=env)


def test_an_unexpected_error_does_not_end_the_program():
    done = _run("errors")
    assert done.stdout.splitlines() == [
        "1 RuntimeError: a bug True False True [True, True, True] Error: RuntimeError: a bug", "quit", "window gone",
    ], done.stderr
    assert done.stderr.count("RuntimeError: a bug") == 3            # the traceback is still printed
    assert done.returncode == 0, done.stderr


def test_without_the_guard_an_error_ends_the_program():
    done = _run("bare")
    assert done.returncode != 0 and not done.stdout


def test_ctrl_c_still_quits():
    done = _run("interrupt")
    assert done.stdout.splitlines() == ["quit", "window gone"], done.stderr
    assert done.returncode == 130, done.stderr


def test_quitting_from_a_window_still_works():
    done = _run("exit")
    assert done.returncode == 7 and "Error" not in done.stderr, done.stderr


def test_an_unexpected_error_saves_the_analysis_or_goes_to_a_batch_log(loaded_app, qapp, monkeypatch):
    from quant4d import _excepthook, error_guard
    from quant4d.callbacks import session
    saved, logged = [], []
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    monkeypatch.setattr(session, "autosave", saved.append)
    monkeypatch.setattr(error_guard.qtw.QMessageBox, "show", lambda self: self.deleteLater())
    error_guard.install(loaded_app)

    def fail():
        try:
            raise RuntimeError("a bug")
        except RuntimeError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)
        qapp.processEvents()
    fail()
    assert saved == [loaded_app]
    _excepthook.listeners.append(logged.append)
    try:
        fail()
    finally:
        _excepthook.listeners.remove(logged.append)
    assert logged == ["RuntimeError: a bug"] and saved == [loaded_app]
