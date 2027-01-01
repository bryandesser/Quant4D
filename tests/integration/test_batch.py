"""Batch processing (callbacks.batch): one session over many datasets, the log, the CLI."""
import csv
import json
import shutil

import numpy as np
import pytest
from PIL import Image

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, import_raw, set_mode
from quant4d.callbacks import batch as bt
from quant4d.callbacks import state as st
from quant4d.callbacks import utils

pytestmark = pytest.mark.ui


@pytest.fixture()
def analysis(loaded_app, qapp, tmp_path):
    set_mode(loaded_app, qapp, "AnnMod")
    qapp.processEvents()
    path = tmp_path / "analysis.q4d.json"
    from quant4d.callbacks.session import writeSession
    writeSession(str(path), st.capture(loaded_app))
    return path


@pytest.fixture()
def datasets(sample_raw_file, tmp_path):
    folder = tmp_path / "scans"
    folder.mkdir()
    a = folder / sample_raw_file.name
    b = folder / sample_raw_file.name.replace("sample", "second")
    shutil.copy(sample_raw_file, a)
    shutil.copy(sample_raw_file, b)
    return [a, b]


def _log(out):
    with open(out / bt.LOG_NAME, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_runs_every_file_and_skips_a_failure(loaded_app, analysis, datasets, tmp_path):
    out = tmp_path / "out"
    missing = tmp_path / "scans" / "missing.raw"
    reference = loaded_app.Fig.Real.Image.copy()
    rows = bt.runBatch(loaded_app, str(analysis), [str(datasets[0]), str(missing), str(datasets[1])], str(out),
                       images=["Real", "Diffraction"], formats=("tif", "png"))
    assert [r["status"] for r in rows] == ["ok", "error", "ok"]
    assert "not found" in rows[1]["message"]
    for d in datasets:
        stem = d.name[:-4]
        tif = np.array(Image.open(out / f"{stem}_Real.tif"))
        assert tif.shape == (SCAN_Y, SCAN_X) and np.allclose(tif, reference)
        png = Image.open(out / f"{stem}_Real.png")
        assert "Quant4D" in png.text
        saved = json.loads((out / f"{stem}.q4d.json").read_text(encoding="utf-8"))
        assert saved["mode"] == "AnnMod" and saved["dataset"]["path"].endswith(d.name)
    log = _log(out)
    assert [r["status"] for r in log] == ["ok", "error", "ok"]
    assert log[0]["outputs"].split(";")[-1].endswith(".q4d.json")


def test_stop_on_error(loaded_app, analysis, datasets, tmp_path):
    out = tmp_path / "out"
    rows = bt.runBatch(loaded_app, str(analysis), [str(tmp_path / "nope.raw"), str(datasets[0])], str(out),
                       on_error="stop")
    assert len(rows) == 1 and rows[0]["status"] == "error"
    assert len(_log(out)) == 1


def test_cancel_and_bad_arguments(loaded_app, analysis, datasets, tmp_path):
    rows = bt.runBatch(loaded_app, str(analysis), [str(d) for d in datasets], str(tmp_path / "out"),
                       progress=lambda i, n, f: i == 0)
    assert len(rows) == 1
    with pytest.raises(ValueError):
        bt.runBatch(loaded_app, str(analysis), [], str(tmp_path / "out"), formats=("jpg",))
    with pytest.raises(ValueError):
        bt.runBatch(loaded_app, str(analysis), [], str(tmp_path / "out"), on_error="ignore")


def test_beam_is_found_again(loaded_app, qapp, analysis, datasets, tmp_path):
    state = json.loads(analysis.read_text(encoding="utf-8"))
    state["calibration"]["beam_centre_px"] = [x + 2 for x in state["calibration"]["beam_centre_px"]]
    rows = bt.runBatch(loaded_app, state, [str(datasets[0])], str(tmp_path / "a"), images=["Real"])
    kept = bt.runBatch(loaded_app, state, [str(datasets[0])], str(tmp_path / "b"), images=["Real"],
                       refind_beam=False)
    assert rows[0]["status"] == kept[0]["status"] == "ok"
    moved = (float(kept[0]["beam_x"]), float(kept[0]["beam_y"]))
    assert moved == pytest.approx(tuple(state["calibration"]["beam_centre_px"]), abs=0.01)   # 2 decimals
    if "beam not found" not in rows[0]["message"]:
        found = (float(rows[0]["beam_x"]), float(rows[0]["beam_y"]))
        assert np.hypot(*np.subtract(found, moved)) > 1.0       # found again, not the shifted centre


def test_menu_and_dialog(loaded_app, analysis, datasets, tmp_path):
    assert loaded_app.BatchProcess in loaded_app.menuFile.actions()
    dlg = bt.BatchDialog(loaded_app)
    dlg.addFiles([str(d) for d in datasets] + [str(datasets[0])])
    dlg.OutDir.setText(str(tmp_path / "out"))
    dlg.Png.setChecked(True)
    s = dlg.settings()
    assert s["files"] == [str(d) for d in datasets]
    assert s["formats"] == ["tif", "png"] and s["refind_beam"] and s["on_error"] == "skip"
    assert isinstance(s["session"], dict) and s["session"]["mode"] == loaded_app.DetrMode.currentData()
    dlg.Analysis.setCurrentIndex(dlg.Analysis.findData("file"))
    dlg.SessionPath.setText(str(analysis))
    assert dlg.settings()["session"] == str(analysis)
    dlg.close()


@pytest.mark.parametrize("call", ["python", "cli"])
def test_closes_its_window_without_asking(qapp, analysis, datasets, tmp_path, monkeypatch, call):
    """On a screen (not the offscreen platform) closing the app's main window asks, and Yes ends Python."""
    import quant4d
    from PyQt5 import QtWidgets as qtw
    asked = []
    monkeypatch.setenv("QT_QPA_PLATFORM", "")
    monkeypatch.setattr(qtw.QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or qtw.QMessageBox.No)
    out = tmp_path / "out"
    if call == "python":
        rows = quant4d.batch(str(analysis), [str(datasets[0])], str(out), images=["Real"])
        assert [r["status"] for r in rows] == ["ok"]
    else:
        assert bt.cli([str(analysis), str(datasets[0]), "--out", str(out), "--images", "Real"]) == 0
    assert not asked


def test_cli(qapp, analysis, datasets, tmp_path, capsys):
    out = tmp_path / "cli"
    pattern = str(datasets[0].parent / "*.raw")
    code = bt.cli([str(analysis), pattern, "--out", str(out), "--images", "Real", "--format", "tif,png"])
    assert code == 0, capsys.readouterr()
    assert len(_log(out)) == 2
    assert sorted(p.name for p in out.glob("*_Real.tif")) == sorted(d.name[:-4] + "_Real.tif" for d in datasets)
    assert bt.cli([str(analysis), str(tmp_path / "none.raw"), "--out", str(out)]) == 1


def test_dialogs_are_quiet_and_restored(loaded_app, qapp, analysis, sample_raw_file, tmp_path):
    # last: the failed import leaves no dataset loaded (re-imported below for later modules)
    import quant4d.callbacks.import_io as imp
    original, own = utils.notifDLG, imp.notifDLG
    bad = tmp_path / "bad.raw"
    bad.write_bytes(b"\0" * 10)                       # too small for the session's import settings
    rows = bt.runBatch(loaded_app, str(analysis), [str(bad)], str(tmp_path / "out"))
    assert rows[0]["status"] == "error" and rows[0]["message"]
    assert utils.notifDLG is original and imp.notifDLG is own
    import_raw(loaded_app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
