"""File > Open Recent and the import settings remembered for each file (callbacks.recent_files)."""
import os

import numpy as np
import pytest

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, import_raw
from quant4d.callbacks import recent_files as rf

pytestmark = pytest.mark.ui


@pytest.fixture()
def fresh(app, qapp):
    rf.clearRecent()
    yield app
    rf.clearRecent()


def test_import_is_remembered_with_its_settings(fresh, qapp, sample_raw_file):
    win = fresh
    import_raw(win, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    entries = rf.recentFiles()
    assert len(entries) == 1
    e = entries[0]
    assert os.path.samefile(e["path"], sample_raw_file)
    assert e["import"]["detector"] == [DET_X, DET_Y] and e["import"]["scan"] == [SCAN_X, SCAN_Y]
    assert e["import"]["data_type"] == "f4"
    texts = [a.text() for a in win.menuOpenRecent.actions()]
    assert os.path.basename(str(sample_raw_file)) in texts and "Clear Recent" in texts


def test_open_recent_fills_the_import_window(fresh, qapp, sample_raw_file):
    win = fresh
    import_raw(win, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    iw = win.ImportWindow
    for name in ("DNPxX", "DNPxY", "DNFrX", "DNFrY"):        # what auto-detection might have guessed
        getattr(iw, name).setValue(2)
    assert rf.openRecent(win, str(sample_raw_file))
    qapp.processEvents()
    assert (iw.DNPxX.value(), iw.DNPxY.value(), iw.DNFrX.value(), iw.DNFrY.value()) == (DET_X, DET_Y, SCAN_X, SCAN_Y)
    assert iw.ImpDataType.currentData() == "f4"
    assert "last import" in iw.ImpNotes.toPlainText()


def test_a_changed_file_is_not_given_old_settings(fresh, qapp, sample_raw_file, tmp_path):
    win = fresh
    path = tmp_path / "copy.raw"
    path.write_bytes(sample_raw_file.read_bytes())
    import_raw(win, qapp, path, SCAN_X, SCAN_Y, DET_X, DET_Y)
    assert rf.rememberedImport(str(path)) is not None
    with open(path, "ab") as f:                             # another file under the same name
        f.write(np.zeros(4, np.float32).tobytes())
    assert rf.rememberedImport(str(path)) is None


def test_list_is_newest_first_without_repeats_and_capped(fresh, qapp, tmp_path):
    for i in range(rf.MAX_RECENT + 3):
        p = tmp_path / f"f{i}.raw"
        p.write_bytes(b"x")
        entries = rf.recentFiles()
        rf._save([{"path": str(p), "size_bytes": 1, "mtime": None, "import": {}}] + entries)
    rf._save([{"path": str(tmp_path / "f0.raw"), "size_bytes": 1, "mtime": None, "import": {}}]
             + [e for e in rf.recentFiles() if not e["path"].endswith("f0.raw")])
    entries = rf.recentFiles()
    assert len(entries) == rf.MAX_RECENT
    assert entries[0]["path"].endswith("f0.raw")


def test_missing_file_is_greyed_out(fresh, qapp, tmp_path):
    win = fresh
    rf._save([{"path": str(tmp_path / "gone.raw"), "size_bytes": 1, "mtime": None, "import": {}}])
    rf._refreshMenu(win)
    action = next(a for a in win.menuOpenRecent.actions() if a.text() == "gone.raw")
    assert not action.isEnabled()
    assert not rf.openRecent(win, str(tmp_path / "gone.raw"))
