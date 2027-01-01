"""Fixes of the 2026-12 review: sessions and batches on other files, uncaught errors, HDF5 datasets that
cannot be imported, auto-alignment of large discs, and what a batch may overwrite."""
import csv
import json
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, import_raw, set_mode, wait_until
from dm_writer import _DMWriter
from quant4d import _excepthook
from quant4d.callbacks import batch as bt
from quant4d.callbacks import recent_files as rf
from quant4d.callbacks import session, utils
from quant4d.callbacks import state as st
from quant4d.callbacks.alignment import autoAlign, findBeam
from quant4d.callbacks.import_io import importSelectFile

pytestmark = pytest.mark.ui

DETECTOR = [(0.57, "mrad", 0.0), (0.57, "mrad", 0.0)]


def _dm(path, cube, name="SI", step=0.5, voltage=200e3, code="f4"):
    cals = DETECTOR + [(step, "nm", 0.0), (step, "nm", 0.0)]
    path.write_bytes(_DMWriter(4, True).file([(name, cube, code, cals, voltage)]))
    return path


@pytest.fixture()
def cube(synthetic_data):
    return synthetic_data.reshape(SCAN_Y, SCAN_X, DET_Y, DET_X)


def _import(win, qapp, path):
    if not win.ImportWindow.isVisible():
        win.ShowImportWdw.trigger()
    importSelectFile(win, path=str(path))
    win._afterImport = [lambda: done.append(1)]
    done = []
    win.ImportWindow.ImportDataButton.click()
    assert wait_until(qapp, lambda: bool(done)), "import did not finish"


def _session_of(win, path):
    return session.writeSession(str(path), st.capture(win))


def _log(out):
    with open(out / bt.LOG_NAME, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------------------
# (1) A session's import settings on another file
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["a longer name of the image", "SI-2 "])    # shifted by any / by whole pixels
def test_batch_reads_each_dm_header(app, qapp, tmp_path, cube, name):
    _import(app, qapp, _dm(tmp_path / "a.dm4", cube, voltage=300e3))
    template = _session_of(app, tmp_path / "s.q4d.json")
    other = _dm(tmp_path / "b.dm4", cube[::-1], name=name, step=0.25, voltage=200e3)
    rows = bt.runBatch(app, template, [str(other)], str(tmp_path / "out"))
    assert rows[0]["status"] == "ok", rows
    assert np.array_equal(app.Data, cube[::-1].reshape(app.Data.shape))
    assert app.D.kV == pytest.approx(200) and (app.D.ScanStep, app.D.ScanUnits) == (pytest.approx(0.25), "nm")
    assert "200 kV (session: 300 kV)" in rows[0]["message"] and "0.25 nm (session: 0.5 nm)" in rows[0]["message"]
    saved = session.readSession(str(tmp_path / "out" / "b.q4d.json"))
    assert saved["calibration"]["kV"] == pytest.approx(200)


def test_batch_file_without_voltage_takes_the_sessions(app, qapp, tmp_path, cube):
    _import(app, qapp, _dm(tmp_path / "a.dm4", cube, voltage=300e3))
    template = _session_of(app, tmp_path / "s.q4d.json")
    app.ImportWindow.ImpAccVolt.setValue(80)
    other = _dm(tmp_path / "b.dm4", cube, name="another image", voltage=None)
    rows = bt.runBatch(app, template, [str(other)], str(tmp_path / "out"))
    assert rows[0]["status"] == "ok" and app.D.kV == pytest.approx(300)
    assert "voltage" not in rows[0]["message"]


def test_session_on_another_dm_file_keeps_crop_and_binning(app, qapp, tmp_path, cube):
    win, iw = app, app.ImportWindow
    win.ShowImportWdw.trigger()
    importSelectFile(win, path=str(_dm(tmp_path / "a.dm4", cube)))
    iw.ImpPxPart.setChecked(True)
    iw.ImpPxPart.clicked.emit(True)
    iw.IPxD.setValue(2)
    done = []
    win._afterImport = [lambda: done.append(1)]
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: bool(done))
    path = _session_of(win, tmp_path / "s.q4d.json")
    # another data type, scan size and offset
    data = np.random.default_rng(1).integers(0, 900, (3, 5, DET_Y, DET_X)).astype("u2")
    other = _dm(tmp_path / "b.dm4", data, name="another image", step=0.1, code="u2")
    assert session.openSession(win, path, dataset=str(other), ask=False)
    assert wait_until(qapp, lambda: win.Data is not None and not getattr(win, "_afterImport", []))
    want = data.reshape(15, DET_Y // 2, 2, DET_X // 2, 2).sum((2, 4))
    assert np.array_equal(np.asarray(win.Data).reshape(want.shape), want)
    assert (win.D.NFrX, win.D.NFrY, win.D.ScanStep) == (5, 3, pytest.approx(0.1))


def test_the_sessions_own_file_restores_everything(app, qapp, tmp_path, cube):
    win, iw = app, app.ImportWindow
    path = _dm(tmp_path / "a.dm4", cube)
    win.ShowImportWdw.trigger()
    importSelectFile(win, path=str(path))
    iw.ImpAccVolt.setValue(80)                             # the user knows better than the header
    iw.DNFrX.setValue(SCAN_X - 1)
    imp = {"kV": 80.0, "scan": [SCAN_X - 1, SCAN_Y], "detector": [DET_X, DET_Y], "offset": 100}
    stat = os.stat(path)
    ds = {"path": "C:\\data\\A.dm4", "size_bytes": stat.st_size, "mtime": int(stat.st_mtime)}   # moved; MATLAB's time
    assert rf.sameDataset(ds, str(path))
    assert not rf.sameDataset({**ds, "mtime": stat.st_mtime - 60}, str(path))
    assert not rf.sameDataset({**ds, "path": "/data/b.dm4"}, str(path))
    importSelectFile(win, path=str(path))
    rf.applyImportSettings(win, imp, own=True)
    assert (iw.ImpAccVolt.value(), iw.DNFrX.value(), iw.DataOffset.value()) == (80, SCAN_X - 1, 100)
    rf.applyImportSettings(win, imp, own=False)
    assert (iw.ImpAccVolt.value(), iw.DNFrX.value()) == (200, SCAN_X) and iw.DataOffset.value() != 100


def test_dm_axis_order_is_applied_to_the_header_sizes(app, tmp_path, cube):
    win, iw = app, app.ImportWindow
    importSelectFile(win, path=str(_dm(tmp_path / "a.dm4", cube)))
    # on disk (fastest first) 24, 16, 6, 4: the scan first in this order
    rf.applyImportSettings(win, {"axis_order": "rk", "scan": [9, 9], "detector": [9, 9]}, own=False)
    assert [w.value() for w in (iw.DNFrX, iw.DNFrY, iw.DNPxX, iw.DNPxY)] == [DET_X, DET_Y, SCAN_X, SCAN_Y]


def _mib(path, n):
    head = "MQ1,000001,00384,01,0024,0016,U16,   1x1,01,2026-12-24,0.001,0,0,0,"
    head = (head + " " * 384)[:384 - 3] + ",12"          # the last field but one is the bit depth
    head = head[:-4] + ",12,"
    frame = head.encode("latin1") + np.zeros((16, 24), ">u2").tobytes()
    path.write_bytes(frame * n)


def _mrc(path, n, ext):
    head = np.zeros(1024, np.uint8)
    head[:16] = np.array([24, 16, n, 2], "<i4").view(np.uint8)
    head[92:96] = np.array([ext], "<i4").view(np.uint8)
    head[208:216] = list(b"MAP ") + [68, 68, 0, 0]
    path.write_bytes(head.tobytes() + b"\0" * ext + np.zeros((n, 16, 24), "<f4").tobytes())


@pytest.mark.parametrize("kind", ["mib", "mrc"])
def test_stacks_take_the_sessions_scan_only_with_as_many_frames(app, tmp_path, kind):
    win, iw = app, app.ImportWindow
    imp = {"offset": 7, "frame_header": 7, "frame_footer": 7, "detector": [99, 98], "scan": [12, 2],
           "data_type": "f8", "byte_order": "l", "kV": 80.0, "scan_step": 0.3, "scan_units": "nm"}
    for n, scan in ((24, (12, 2)), (30, (5, 6))):
        path = tmp_path / f"s{n}.{kind}"
        _mib(path, n) if kind == "mib" else _mrc(path, n, 2048)
        importSelectFile(win, path=str(path))
        rf.applyImportSettings(win, imp, own=False)
        assert (iw.DNPxX.value(), iw.DNPxY.value()) == (24, 16)
        assert (iw.DNFrX.value(), iw.DNFrY.value()) == scan
        assert (iw.DataOffset.value(), iw.FrHead.value(), iw.FrFoot.value()) == (
            (0, 384, 0) if kind == "mib" else (3072, 0, 0))
        assert iw.ImpDataType.currentData() == ("u2" if kind == "mib" else "f4")
        assert iw.ImpAccVolt.value() == 80 and iw.ImpScanStep.value() == pytest.approx(0.3)     # not in the header
        assert ("scan" in rf.importDifferences(win, imp).split("detector")[1]) == (n == 30)


def test_hdf5_keeps_its_own_layout_and_the_sub_image_picked(app, tmp_path):
    h5py = pytest.importorskip("h5py")
    path = tmp_path / "b.h5"
    with h5py.File(path, "w") as f:
        f["big"] = np.zeros((4, 6, 16, 24), "f4")
        f["small"] = np.zeros((3, 5, 8, 10), ">u2")
    win, iw = app, app.ImportWindow
    importSelectFile(win, path=str(path))
    rf.applyImportSettings(win, {"sub_image": "/small", "offset": 5, "data_type": "f4", "byte_order": "l",
                                 "detector": [24, 16], "scan": [6, 4]}, own=False)
    assert iw.ImpSubImg.currentText() == "/small"
    assert [w.value() for w in (iw.DNPxX, iw.DNPxY, iw.DNFrX, iw.DNFrY)] == [10, 8, 5, 3]
    assert (iw.ImpDataType.currentData(), iw.ImpByteOrder.currentData()) == ("u2", "b") and iw.DataOffset.value() > 5


def test_empad_footer_is_detected_and_headerless_raw_keeps_the_layout(app, tmp_path, sample_raw_file):
    win, iw = app, app.ImportWindow
    imp = {"offset": 0, "frame_header": 0, "frame_footer": 0, "detector": [128, 128], "scan": [2, 3],
           "data_type": "f4", "byte_order": "l"}
    empad = tmp_path / "scan_x3_y2.raw"
    empad.write_bytes(bytes(6 * (128 * 128 * 4 + 1024)))
    importSelectFile(win, path=str(empad))
    rf.applyImportSettings(win, imp, own=False)
    assert (iw.FrFoot.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (1024, 3, 2)       # 3 x 2 is in its name

    importSelectFile(win, path=str(sample_raw_file))
    rf.applyImportSettings(win, {**imp, "offset": 16, "detector": [5, 6], "data_type": "u2"}, own=False)
    assert (iw.DataOffset.value(), iw.DNPxX.value(), iw.DNPxY.value()) == (16, 5, 6)
    assert iw.ImpDataType.currentData() == "u2"


def test_raw_file_of_empad_size_keeps_the_session_layout(app, tmp_path):
    """EMPAD files have no header and are known by their size only.  A uint16 file of 128 x 128 pixels has such
    a size too: with a session of another file it was read as half as many float32 patterns."""
    win, iw = app, app.ImportWindow
    imp = {"offset": 0, "frame_header": 0, "frame_footer": 0, "detector": [128, 128], "scan": [6, 4],
           "data_type": "u2", "byte_order": "l"}
    other = tmp_path / "other.raw"
    other.write_bytes(bytes(6 * 4 * 128 * 128 * 2))
    importSelectFile(win, path=str(other))
    assert win.T.fileKind == "empad"
    assert rf.applyImportSettings(win, imp, own=False) is False
    assert iw.ImpDataType.currentData() == "u2"
    assert [w.value() for w in (iw.DNPxX, iw.DNPxY, iw.DNFrX, iw.DNFrY)] == [128, 128, 6, 4]

    importSelectFile(win, path=str(other))                      # a layout of another size: EMPAD after all
    assert rf.applyImportSettings(win, {**imp, "scan": [5, 4]}, own=False) is True
    assert iw.ImpDataType.currentData() == "f4"


# ---------------------------------------------------------------------------
# (6a) Uncaught errors
# ---------------------------------------------------------------------------
@pytest.fixture()
def dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(utils, "notifDLG", lambda self, parent, icon="", msg="", ttl="", opt=[]: shown.append(msg))
    return shown


@pytest.fixture()
def hook(monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    restore = _excepthook.install()
    yield sys.excepthook
    restore()
    assert sys.excepthook is sys.__excepthook__


def _raise(hook, exc):
    try:
        raise exc
    except BaseException as e:
        hook(type(e), e, e.__traceback__)


def test_uncaught_error_is_reported_saved_and_not_repeated(loaded_app, qapp, hook, dialogs, monkeypatch, capfd):
    saved = []
    monkeypatch.setattr(session, "autosave", lambda win: saved.append(win))
    for _ in range(3):                                     # e.g. at every mouse move
        _raise(hook, ZeroDivisionError("oops"))
    assert dialogs == []                                   # not inside the failing slot
    qapp.processEvents()
    assert len(dialogs) == 1 and "oops" in dialogs[0] and len(saved) == 1
    err = capfd.readouterr().err
    assert err.count("ZeroDivisionError: oops") == 3 and "Traceback" in err
    _raise(hook, KeyError("another"))
    qapp.processEvents()
    assert len(dialogs) == 2


def test_errors_while_the_message_is_shown_open_no_other(loaded_app, qapp, hook, monkeypatch):
    shown = []

    def modal(self, parent, icon="", msg="", ttl="", opt=[]):
        shown.append(msg)
        for i in range(3):
            _raise(hook, RuntimeError(str(i)))
        qapp.processEvents()                               # as a modal dialog's event loop
        raise ValueError("the dialog fails too")
    monkeypatch.setattr(utils, "notifDLG", modal)
    _raise(hook, ZeroDivisionError("first"))
    qapp.processEvents()
    assert len(shown) == 1


def test_keyboard_interrupt_passes_and_a_custom_hook_stays(qapp, hook, dialogs, monkeypatch, capfd):
    quits = []
    monkeypatch.setattr("PyQt5.QtWidgets.QApplication.exit", lambda code=0: quits.append(code))
    _raise(hook, KeyboardInterrupt())
    qapp.processEvents()
    assert dialogs == [] and quits == [130] and "KeyboardInterrupt" in capfd.readouterr().err
    own = lambda *exc: None                                # noqa: E731  (as IPython's or pytest's)
    monkeypatch.setattr(sys, "excepthook", own)
    _excepthook.install()
    assert sys.excepthook is own
    monkeypatch.setattr(sys, "excepthook", hook)


_APP = """
import sys, matplotlib
matplotlib.use = lambda *a, **k: None          # Qt5Agg needs a display
from PyQt5 import QtCore, QtWidgets
from quant4d import app
from quant4d.callbacks import guiClass, utils
utils.notifDLG = lambda *a, **k: print("SHOWN", a[3].split("\\n")[2], flush=True)
make = guiClass.MainWindow
def window(**k):
    win = make(**k)
    QtCore.QTimer.singleShot(0, lambda: 1 / 0)
    QtCore.QTimer.singleShot(1500, lambda: (print("ALIVE", flush=True), QtWidgets.QApplication.exit(0)))
    return win
guiClass.MainWindow = type("MainWindow", (make,), {"__new__": lambda cls, **k: window(**k)})
app.main([])
"""


def test_the_app_survives_an_error_in_a_slot(tmp_path):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "XDG_CONFIG_HOME": str(tmp_path)}
    if sys.platform == "win32":
        env["QT_QPA_PLATFORM"] = "windows"      # the error's QMessageBox crashes offscreen there (as in test_no_crash)
    run = subprocess.run([sys.executable, "-c", _APP], capture_output=True, text=True, timeout=120, env=env)
    assert run.returncode == 0, run.stderr
    assert "ZeroDivisionError" in run.stderr and "ALIVE" in run.stdout


@pytest.mark.parametrize("content", [b"\x89PNG\r\n\x1a\n\xff\xfe\x00", b"[1, 2]", b""])
def test_a_file_that_is_no_session_is_refused(app, tmp_path, dialogs, content):
    p = tmp_path / "x.png"
    p.write_bytes(content)
    with pytest.raises(st.StateError):
        session.readSession(str(p))
    assert session.openSession(app, str(p), ask=False) is False
    assert "Not a Quant4D session" in dialogs[0]


def test_hdf5_datasets_that_cannot_be_imported(app, qapp, tmp_path, monkeypatch):
    h5py = pytest.importorskip("h5py")
    import quant4d.callbacks.import_io as io
    shown = []
    monkeypatch.setattr(io, "notifDLG", lambda *a, **k: shown.append(a[3]))
    path = tmp_path / "mixed.h5"
    with h5py.File(path, "w") as f:
        f["data"] = np.ones((4, 6, 16, 24), "u1")
        f["dim0"] = np.arange(5000.0)
        f["five"] = np.zeros((2, 4, 6, 16, 24), "f4")     # larger than the one that can be read
        f["half"] = np.zeros((2, 2, 4, 4), "f2")
        f["bool"] = np.zeros((2, 2, 4, 4), bool)
        f["scalar"] = 3.0
        f["nothing"] = h5py.Empty("f4")
        f["type"] = np.dtype("f4")
    iw = app.ImportWindow
    importSelectFile(app, path=str(path))
    assert iw.ImpSubImg.currentText() == "/data" and iw.ImpDataType.currentData() == "u1" and not shown
    assert {iw.ImpSubImg.itemText(i) for i in range(iw.ImpSubImg.count())} == {"/data", "/half", "/bool"}
    for name, why in (("half", "float16"), ("bool", "bool")):
        shown.clear()
        iw.ImpSubImg.setCurrentText("/" + name)
        assert len(shown) == 1 and why in shown[0], (name, shown)
        assert iw.ImpDataType.currentData() == "unknown"
    iw.ImpSubImg.setCurrentText("/data")
    assert (iw.DNPxX.value(), iw.DNFrX.value(), iw.ImpDataType.currentData()) == (24, 6, "u1")
    with h5py.File(tmp_path / "empty.h5", "w"):
        pass
    shown.clear()
    importSelectFile(app, path=str(tmp_path / "empty.h5"))
    assert set(shown) == {"No 2-, 3- or 4-D dataset in this file"}


# ---------------------------------------------------------------------------
# (7) Auto-alignment
# ---------------------------------------------------------------------------
def _pattern(n, ratio, seed=0, offset=0.03, neighbours=0.0, counts=200.0):
    """A disc of radius ratio * n, off centre, with six fainter discs around it, background and shot noise."""
    rng = np.random.default_rng(seed)
    r = ratio * n
    c = n / 2 + rng.uniform(-1, 1, 2) * offset * n
    yy, xx = np.mgrid[:n, :n]

    def disc(x, y):
        return 1 / (1 + np.exp(np.clip((np.hypot(xx - x, yy - y) - r) / 0.3, -50, 50)))
    p = disc(*c) + 0.03 + 0.1 * np.exp(-np.hypot(xx - c[0], yy - c[1]) / (0.3 * n))
    for a in np.arange(6) * np.pi / 3 + 0.2:
        p = p + neighbours * disc(c[0] + 2.3 * r * np.cos(a), c[1] + 2.3 * r * np.sin(a))
    return rng.poisson(counts * p).astype(float), (*c, r)


def _error(found, true):
    assert found is not None, true
    return max(np.hypot(found[0] - true[0], found[1] - true[1]), abs(found[2] - true[2]))


@pytest.mark.parametrize("n", [128, 256])
@pytest.mark.parametrize("ratio", [0.05, 0.1, 0.15, 0.2, 0.24, 0.27, 0.32, 0.38, 0.45])
def test_beam_of_any_size(n, ratio):
    for kw in ({}, dict(offset=0.1), dict(neighbours=0.5)):
        pattern, true = _pattern(n, ratio, **kw)
        assert _error(findBeam(pattern), true) < 0.35 + 0.002 * n, (kw, true)
    pattern, true = _pattern(n, ratio, counts=8)
    assert _error(findBeam(pattern), true) < 0.6 + 0.008 * n


@pytest.mark.parametrize("ratio", [0.05, 0.12, 0.2, 0.24])
def test_small_discs_are_found_as_well_as_before(ratio):
    from quant4d.callbacks.imfindcircles import imfindcircles
    now, before = [], []
    for seed in range(5):
        pattern, true = _pattern(128, ratio, seed)
        c, r, _ = imfindcircles(pattern, [1, 32])
        before.append(_error((*c[0], r[0]), true))
        now.append(_error(findBeam(pattern), true))
    assert np.mean(now) <= np.mean(before) + 0.05


def test_beam_despite_a_wrong_radius_and_hot_pixels():
    pattern, true = _pattern(128, 0.38)
    for radius in (0.57 * true[2], true[2], 1.8 * true[2]):  # a circle inside the disc, as was found before
        assert _error(findBeam(pattern, radius), true) < 0.6
    pattern[[3, 100, 64, 0], [90, 5, 64, 0]] = 5000
    assert _error(findBeam(pattern), true) < 0.6


def test_no_beam_in_noise():
    rng = np.random.default_rng(0)
    assert findBeam(np.ones((64, 64))) is None
    assert all(findBeam(rng.poisson(50, (128, 128))) is None for _ in range(5))


def test_auto_align_large_disc_and_failure_in_the_app(app, qapp, tmp_path, dialogs):
    pattern, true = _pattern(128, 0.38)
    path = tmp_path / "disc.raw"
    np.tile(pattern.astype("<f4").ravel(), (6, 1)).tofile(path)
    import_raw(app, qapp, path, 3, 2, 128, 128)
    set_mode(app, qapp, "AlignMod")

    def beam():
        return app.TBX.value(), app.TBY.value(), app.TBR.value()
    assert _error(beam(), true) < 0.6
    app.TBAutoAlign.click()                                 # again, about the radius found
    assert _error(beam(), true) < 0.6 and dialogs == []
    # double-clicking the disc finds it too
    app.TBR.setValue(20)
    assert autoAlign(app, near=(true[0] + 5, true[1])) and _error(beam(), true) < 1

    from quant4d.callbacks import alignment
    app.TBX.setValue(50)
    app.TBR.setValue(30)
    old = beam()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(alignment, "_alignmentPattern", lambda self: np.random.default_rng(0).poisson(50, (128, 128)))
        app.TBAutoAlign.click()
    assert beam() == old and "not found" in dialogs[0]


# ---------------------------------------------------------------------------
# (8) Batch outputs and relative paths
# ---------------------------------------------------------------------------
@pytest.fixture()
def analysis(loaded_app, qapp, sample_raw_file, tmp_path):
    if loaded_app.Data is None:
        import_raw(loaded_app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    set_mode(loaded_app, qapp, "AnnMod")
    return _session_of(loaded_app, tmp_path / "scan.q4d.json")


def _copies(sample_raw_file, *paths):
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(sample_raw_file, p)
    return [str(p) for p in paths]


def test_output_stems(tmp_path):
    f = [str(tmp_path / p) for p in ("day1/scan.raw", "day2/scan.raw", "x/day1/scan.dm4", "day1_scan.raw", "b.raw")]
    out = str(tmp_path / "out")
    assert bt.outputStems(f, out, ["Real"], f) == ["day1_scan_2", "day2_scan", "day1_scan_3", "day1_scan", "b"]
    # a dataset that an image or the session of another would replace
    f = [str(tmp_path / "out" / p) for p in ("scan.raw", "scan_Real.tif")]
    assert bt.outputStems(f, out, ["Real"], f)[0] == "out_scan"


def test_same_names_do_not_overwrite_each_other(loaded_app, analysis, sample_raw_file, tmp_path):
    files = _copies(sample_raw_file, tmp_path / "day1" / "scan.raw", tmp_path / "day2" / "scan.raw")
    out = tmp_path / "out"
    for _ in range(2):                                      # running again replaces the outputs
        rows = bt.runBatch(loaded_app, analysis, files, str(out), images=["Real"])
        assert [r["status"] for r in rows] == ["ok", "ok"]
    assert sorted(p.name for p in out.iterdir()) == [
        "batch_log.csv", "day1_scan.q4d.json", "day1_scan_Real.tif", "day2_scan.q4d.json", "day2_scan_Real.tif"]


def test_the_session_file_is_never_overwritten(loaded_app, analysis, sample_raw_file, tmp_path):
    before = open(analysis, "rb").read()
    files = _copies(sample_raw_file, tmp_path / "data" / "scan.raw")
    rows = bt.runBatch(loaded_app, analysis, files, str(tmp_path), images=["Real"])
    assert rows[0]["status"] == "ok" and "data_scan.q4d.json" in rows[0]["outputs"]
    assert open(analysis, "rb").read() == before
    log = tmp_path / "log" / bt.LOG_NAME
    _copies(sample_raw_file, log)
    with pytest.raises(ValueError):
        bt.runBatch(loaded_app, analysis, [str(log)], str(tmp_path / "log"))


def test_cli_with_relative_paths(qapp, analysis, sample_raw_file, tmp_path, monkeypatch, capsys):
    _copies(sample_raw_file, tmp_path / "b" / "day1" / "one.raw", tmp_path / "b" / "two.raw", tmp_path / "three.raw")
    monkeypatch.chdir(tmp_path)
    code = bt.cli(["scan.q4d.json", "b/day1/*.raw", "b/two.raw", "three.raw", "--out", "results", "--images", "Real"])
    assert code == 0, capsys.readouterr()
    assert os.path.samefile(os.getcwd(), tmp_path)
    assert [r["status"] for r in _log(tmp_path / "results")] == ["ok"] * 3
    saved = json.loads((tmp_path / "results" / "three.q4d.json").read_text(encoding="utf-8"))
    assert os.path.isabs(saved["dataset"]["path"])


def test_opening_a_file_leaves_the_current_folder(app, qapp, sample_raw_file, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    shutil.copy(sample_raw_file, tmp_path / "local.raw")
    import_raw(app, qapp, "local.raw", SCAN_X, SCAN_Y, DET_X, DET_Y)
    assert os.path.samefile(os.getcwd(), tmp_path)
    assert os.path.isabs(app.D.filePath) and app.SaveWindow.SaveDir.text() == str(tmp_path)


# ---------------------------------------------------------------------------
# Errors during a batch run, a missing image, large detectors
# ---------------------------------------------------------------------------
def test_an_error_in_one_file_does_not_stop_the_batch(app, qapp, tmp_path, cube, monkeypatch):
    from quant4d.callbacks.io import file_reader
    first, second = (_dm(tmp_path / f"{n}.dm4", cube) for n in "ab")
    _import(app, qapp, first)
    set_mode(app, qapp, "AnnMod")
    path = _session_of(app, tmp_path / "s.q4d.json")
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    restore = _excepthook.install(replace=True, dialog=False)
    prepare, calls = file_reader.prepareData, []

    def failing(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("injected")
        return prepare(*args, **kwargs)
    monkeypatch.setattr(file_reader, "prepareData", failing)
    try:
        rows = bt.runBatch(app, path, [first, second], str(tmp_path / "out"), timeout=20)
    finally:
        restore()
    assert [r["status"] for r in rows] == ["error", "ok"] and "injected" in rows[0]["message"]
    assert float(rows[0]["seconds"]) < 10 and app.ImportWindow.isEnabled() and app.DetrMode.isEnabled()
    assert _excepthook.listeners == []


def test_a_failed_import_leaves_the_detector_controls_off(app, qapp, tmp_path, cube, dialogs):
    from quant4d.callbacks.io import file_reader
    _import(app, qapp, _dm(tmp_path / "a.dm4", cube))
    file_reader.importFailed(app, "injected")
    assert app.Data is None and app.ImportWindow.isEnabled() and not app.DetrMode.isEnabled()


def _run_with_hook(app, *args):
    old = sys.excepthook
    sys.excepthook = sys.__excepthook__
    restore = _excepthook.install(replace=True, dialog=False)
    try:
        return bt.runBatch(app, *args, timeout=20)
    finally:
        restore()
        sys.excepthook = old


def test_batch_of_a_scan_after_a_line_scan(app, qapp, tmp_path):
    h5py = pytest.importorskip("h5py")
    rng, files = np.random.default_rng(0), []
    for i, scan in enumerate(((1, 9), (5, 6), (5, 5))):
        files.append(tmp_path / f"{i}.h5")
        with h5py.File(files[-1], "w") as f:
            f["d"] = rng.random((*scan, 16, 16)).astype("f4")
    _import(app, qapp, files[1])
    set_mode(app, qapp, "CoMMod")
    rows = _run_with_hook(app, _session_of(app, tmp_path / "s.q4d.json"), files, str(tmp_path / "out"))
    assert [r["status"] for r in rows] == ["ok"] * 3, [r["message"] for r in rows]


def test_tiny_beam_on_a_large_detector():
    yy, xx = np.mgrid[:512, :512]
    for seed in range(4):
        disc = 200 / (1 + np.exp(np.clip((np.hypot(xx - 250.3, yy - 261.6) - 1.3) / 0.3, -50, 50)))
        pattern = np.random.default_rng(seed).poisson(disc + 1).astype(float)
        assert _error(findBeam(pattern), (250.3, 261.6, 1.3)) < 0.7
    assert all(findBeam(np.random.default_rng(s).poisson(1.0, (512, 512))) is None for s in range(3))


def test_an_uncaught_error_during_a_batch_is_logged(app, qapp, tmp_path, cube, monkeypatch, dialogs):
    file = _dm(tmp_path / "a.dm4", cube)
    _import(app, qapp, file)
    set_mode(app, qapp, "AnnMod")
    path = _session_of(app, tmp_path / "s.q4d.json")
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    restore = _excepthook.install(replace=True)
    from PyQt5 import QtCore
    QtCore.QTimer.singleShot(0, lambda: 1 / 0)
    try:
        rows = bt.runBatch(app, path, [file, file], str(tmp_path / "out"), timeout=20)
    finally:
        restore()
    assert [r["status"] for r in rows] == ["error", "ok"] and "ZeroDivisionError" in rows[0]["message"]
    assert dialogs == []


def test_a_missing_image_is_reported(app, tmp_path):
    h5py = pytest.importorskip("h5py")
    path = tmp_path / "x.h5"
    with h5py.File(path, "w") as f:
        f["other"], f["zbig"] = np.zeros((2, 2, 8, 8), "f4"), np.zeros((3, 3, 8, 8), "f4")
    importSelectFile(app, path=str(path))
    imp = {"sub_image": "/small", "axis_order": "kr"}
    assert rf.applyImportSettings(app, imp, own=False)
    assert "no image '/small'" in rf.importDifferences(app, imp) and "/zbig" in rf.importDifferences(app, imp)
    imp["sub_image"] = "/other"
    rf.applyImportSettings(app, imp, own=False)
    assert "image" not in rf.importDifferences(app, imp)


@pytest.mark.parametrize("n, ratio", [(512, 0.008), (512, 0.05), (512, 0.2), (512, 0.4), (1024, 0.1), (1024, 0.38)])
def test_beam_on_a_large_detector(n, ratio):
    for counts in (200, 8):
        pattern, true = _pattern(n, ratio, counts=counts)
        assert _error(findBeam(pattern), true) < (0.35 + 0.002 * n if counts > 100 else 0.6 + 0.008 * n)
