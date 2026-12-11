"""
Lazy loading (Virtual Mapping) of more formats (performance plan, Phase 3b): integer data, frame
headers/footers (EMPAD v1) and the non-native byte order are mapped, not read into memory, and give
the same images as the same file imported into memory.
"""
import numpy as np
import pytest

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, set_mode, wait_until
from quant4d.callbacks import datasetOptCallbacks as dso

pytestmark = pytest.mark.ui

HEADER, FOOTER = 8, 1024


@pytest.fixture(scope="module")
def odd_file(tmp_path_factory, synthetic_data):
    """The synthetic dataset as big-endian uint16 with an 8-byte header and a 1024-byte footer per frame."""
    counts = np.round(synthetic_data * 1000).astype(">u2")
    path = tmp_path_factory.mktemp("lazy") / "odd.raw"
    with open(path, "wb") as fh:
        for frame in counts:
            fh.write(b"\x11" * HEADER + frame.tobytes() + b"\x22" * FOOTER)
    return path, counts.astype(np.uint16)


def _import(win, qapp, path, lazy):
    iw = win.ImportWindow
    win.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(path))
    iw.ImpFilePath.editingFinished.emit()
    iw.CustomButton.click()
    qapp.processEvents()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("u2"))
    iw.ImpByteOrder.setCurrentIndex(iw.ImpByteOrder.findData("b"))
    iw.DataOffset.setValue(0)
    iw.FrHead.setValue(HEADER)
    iw.FrFoot.setValue(FOOTER)
    for name, val in (("DNPxX", DET_X), ("DNPxY", DET_Y), ("DNFrX", SCAN_X), ("DNFrY", SCAN_Y)):
        getattr(iw, name).setValue(val)
    qapp.processEvents()
    assert iw.ImpMemType.isEnabled(), "Virtual Mapping is offered for integer data with headers/footers"
    iw.ImpMemType.setCurrentIndex(1 if lazy else 0)
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: win.Data is not None and win.Data.shape == (SCAN_X * SCAN_Y, DET_X * DET_Y)
                      and win.Fig.Dfrn.Image is not None)


@pytest.fixture(scope="module")
def pair(qapp, odd_file):
    """The same file imported into memory and mapped lazily, in two windows."""
    from quant4d.callbacks.guiClass import MainWindow
    from quant4d.callbacks.window_manager import showAllWindows
    wins = {}
    for lazy in (False, True):
        win = MainWindow()
        win.show()
        _import(win, qapp, odd_file[0], lazy)
        showAllWindows(win)
        wins[lazy] = win
    yield wins
    for win in wins.values():
        win.close()
    qapp.processEvents()


def test_mapped_not_read(pair, odd_file):
    lazy, memory = pair[True].Data, pair[False].Data
    assert isinstance(lazy, np.memmap) and not lazy.flags.writeable
    assert memory.dtype == np.uint16 and memory.dtype.isnative and not isinstance(memory, np.memmap)
    np.testing.assert_array_equal(np.asarray(lazy), odd_file[1])
    np.testing.assert_array_equal(memory, odd_file[1])


@pytest.mark.parametrize("mode, images", [
    ("AnnMod", ["Real", "Dfrn"]),
    ("CoMMod", ["CoMX", "CoMY", "iCoM"]),
    ("DPCMod", ["CoMX", "CoMY"]),
    ("VrApMod", ["Real"]),
])
def test_same_images_as_in_memory(pair, qapp, mode, images):
    for win in pair.values():
        set_mode(win, qapp, mode)
        win.UpdateImages.trigger()
        qapp.processEvents()
    for name in images:
        a = np.asarray(pair[True].Fig[name].Image, dtype=float)
        b = np.asarray(pair[False].Fig[name].Image, dtype=float)
        np.testing.assert_allclose(a, b, rtol=1e-5, atol=1e-6 * np.abs(b).max(), err_msg=f"{mode}: {name}")


def test_nans_to_zero_is_refused_politely(pair, qapp, monkeypatch):
    """The mapped file is never written to: Set NaNs to 0 explains that instead of failing."""
    win = pair[True]
    messages = []
    monkeypatch.setattr(dso, "checkNaN", lambda *a, **k: "Set NaNs to 0")
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: messages.append(a[3]) or "")
    dso.checkDataNaN(win)       # (not datasetOptCallbacks: its sender() is undefined outside a slot)
    assert len(messages) == 1 and "cannot be set to 0" in messages[0]
    assert isinstance(win.Data, np.memmap)
