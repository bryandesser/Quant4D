"""Swap Diffraction X/Y on a square detector: the patterns, the detectors and what is saved are all transposed."""
import numpy as np
import pytest

import quant4d.callbacks.datasetOptCallbacks as dso
from conftest import import_raw, set_mode, wait_until
from quant4d.callbacks import batch, compute, session, state as st, undo

SCAN, N = (6, 5), 20            # (x, y) positions; detector pixels


def _data(seed=0):
    """Discs off the diagonal, moving with the scan, and nothing symmetric about them."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:N, :N]
    ry, rx = (a.ravel()[:, None, None] for a in np.mgrid[:SCAN[1], :SCAN[0]])
    disc = np.hypot(xx - (12.2 + 0.2 * rx), yy - (7.4 + 0.1 * ry)) < 4
    return (10.0 * disc * (1 + 0.03 * xx) + rng.random(disc.shape)).astype("<f4").reshape(-1, N * N)


def _turned(data):
    return data.reshape(-1, N, N).transpose(0, 2, 1).reshape(-1, N * N)


@pytest.fixture()
def raw(tmp_path):
    path = tmp_path / "square.raw"
    _data().tofile(path)
    return path


@pytest.fixture()
def win(app, qapp, raw, monkeypatch):
    import_raw(app, qapp, raw, *SCAN, N, N)
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: "Yes")
    app.TBR.setValue(4.0)
    app.TBX.setValue(12.5)
    app.TBY.setValue(7.5)
    return app


def _swap(win, qapp):
    win.SettingsWindow.SwapDiffractionXY.click()
    qapp.processEvents()
    win.computeThread.waitIdle()
    qapp.processEvents()


def _images(win, qapp, mode):
    win.computeThread.waitIdle()
    qapp.processEvents()
    ids = ["Real"] + (["CoMX", "CoMY", "iCoM", "dCoM"] if mode in ("CoMMod", "DPCMod") else [])
    return {i: np.array(win.Fig[i].Image, float) for i in ids}


def _prepare(win, qapp, mode):
    set_mode(win, qapp, mode)
    if mode == "VrApMod":
        win.VrApSymm.setCurrentIndex(win.VrApSymm.count() - 1)
        win.P.VrApXY = np.array([15.0, 6.0])
        win.VrApR.setValue(2.0)
    elif mode == "CustMod":
        file_mask = np.zeros((N, N))
        file_mask[2:5, 9:17] = 1
        blank = dict(enabled=True, shown=True, weight=1.0, mirrored=False, inverted=False, intra="Union", color=[1, 0, 0],
                     formula="1", p1=None, p2=None, r1=None, r2=None, vertices=None, file_mask=None, axis=None, axisFree=False)
        masks = [dict(blank, id="A", type="Circle", label="A", p1=[15.0, 5.0], r1=2.0, mirrored=True),
                 dict(blank, id="B", type="Wedge", label="B", p1=[17.0, 8.3], p2=[15.0, 12.1]),
                 dict(blank, id="C", type="Polygon", label="C", vertices=np.array([[1.2, 1.1], [9.3, 2.2], [4.3, 8.6]])),
                 dict(blank, id="D", type="File", label="D", file_mask=file_mask),
                 dict(blank, id="E", type="Math", label="E", formula="A | C")]
        st.apply_custom(win, dict(combine="Additive", masks=masks))
    else:
        win.AnnRi.setValue((1, 6))
        win.ScanDir.setValue(25.0)
        win.DetRot.setValue(20.0)
    qapp.processEvents()


@pytest.mark.parametrize("mode", ["AnnMod", "CoMMod", "DPCMod", "VrApMod", "CustMod"])
def test_the_real_space_images_stay_as_they_were(win, qapp, mode):
    """The pattern, the beam and the detectors turn together, so no image of the specimen may change."""
    _prepare(win, qapp, mode)
    before, mask = _images(win, qapp, mode), np.array(win.Fig.DiffractionMask.Image)
    pattern, b0 = np.array(win.Fig.Diffraction.Image), np.array(win.B0, float)
    _swap(win, qapp)
    assert win.DetrMode.currentData() == mode and win.D.Transposed
    np.testing.assert_array_equal(win.Data, _turned(_data()))
    np.testing.assert_allclose(win.Fig.Diffraction.Image, pattern.T, rtol=1e-6)
    np.testing.assert_allclose(win.B0, b0[::-1])
    if mode != "CustMod":                           # (an image of the masks' colours there)
        np.testing.assert_array_equal(win.Fig.DiffractionMask.Image, mask.T)
    for id, image in _images(win, qapp, mode).items():
        scale = np.ptp(before[id]) or 1.0
        np.testing.assert_allclose(image, before[id], atol=2e-4 * scale, err_msg=id)
    _swap(win, qapp)                                # and back
    np.testing.assert_array_equal(win.Data, _data())
    assert not win.D.Transposed


def test_align_again_finds_the_beam_of_the_turned_pattern(win, qapp, monkeypatch):
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: "No. Align Again")
    _swap(win, qapp)
    assert win.DetrMode.currentData() == "AlignMod"
    assert win.B0[0] == pytest.approx(7.6, abs=0.8) and win.B0[1] == pytest.approx(12.7, abs=0.8)


def test_a_formula_that_uses_positions_is_named(win, qapp, monkeypatch):
    _prepare(win, qapp, "CustMod")
    said = []
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: said.append(a[3]) or "Yes")
    _swap(win, qapp)
    assert "formula" not in said[-1]
    win.A.Custom["E"].formula = "fliplr(A)"
    _swap(win, qapp)
    assert "The formula of mask E uses positions" in said[-1]


def test_a_mapped_dataset_is_left_as_it_is(app, qapp, raw, monkeypatch):
    import_raw(app, qapp, raw, *SCAN, N, N)
    app.Data = np.memmap(raw, "<f4", "r", shape=app.Data.shape)
    compute.release_device_data()
    set_mode(app, qapp, "AnnMod")
    b0, said = np.array(app.B0, float), []
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: said.append(a[4]))
    app.SettingsWindow.SwapDiffractionXY.click()
    assert said == ["Dataset Is Read-Only"] and not app.D.Transposed
    assert app.DetrMode.currentData() == "AnnMod" and np.allclose(app.B0, b0)


def test_a_session_brings_the_swap_back(win, qapp, raw, tmp_path):
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((0, 3))
    plain = session.saveSession(win, str(tmp_path / "plain.q4d.json"))
    _swap(win, qapp)
    image, b0 = np.array(win.Fig.Real.Image), np.array(win.B0, float)
    path = session.saveSession(win, str(tmp_path / "swapped.q4d.json"))
    assert session.openSession(win, plain, ask=False)                   # the dataset in memory is turned back
    assert not win.D.Transposed and np.allclose(win.B0, b0[::-1])
    np.testing.assert_array_equal(win.Data, _data())
    import_raw(win, qapp, raw, *SCAN, N, N)                             # the file again, as it is
    assert not win.D.Transposed
    assert session.openSession(win, path, ask=False)
    assert win.D.Transposed and np.allclose(win.B0, b0)
    np.testing.assert_array_equal(win.Data, _turned(_data()))
    np.testing.assert_allclose(win.Fig.Real.Image, image, rtol=1e-5)


def test_a_cropped_import_is_recorded_as_in_the_file(win, qapp):
    d = win.D
    d.DNPxX, d.DNPxY, d.PxX1, d.PxY1 = 40, 30, 12, 3
    before = st.capture_dataset(win)["import_"]
    d.swapDiff()
    d.SwappedXY = (False, True)
    after = st.capture_dataset(win)["import_"]
    assert after.pop("transposed") is True and after == before


def test_batch_turns_every_file(win, qapp, tmp_path):
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((0, 3))
    _swap(win, qapp)
    path = session.saveSession(win, str(tmp_path / "s.q4d.json"))
    other = tmp_path / "other.raw"
    _data(1).tofile(other)
    rows = batch.runBatch(win, path, [str(other)], str(tmp_path / "out"), timeout=20)
    assert rows[0]["status"] == "ok", rows[0]["message"]
    np.testing.assert_array_equal(win.Data, _turned(_data(1)))


def test_swap_dataset_turns_the_next_one(win, qapp, tmp_path):
    set_mode(win, qapp, "AnnMod")
    _swap(win, qapp)
    b0, old = np.array(win.B0, float), win.Data
    other = tmp_path / "other.raw"
    _data(1).tofile(other)
    win.actionSwap_Dataset.trigger()
    iw = win.ImportWindow
    iw.ImpFilePath.setText(str(other))
    iw.ImpFilePath.editingFinished.emit()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name, v in zip(("DNPxX", "DNPxY", "DNFrX", "DNFrY"), (N, N, *SCAN)):
        getattr(iw, name).setValue(v)
    iw.ImpKeepP.setChecked(True)
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: win.Data is not None and win.Data is not old and win.DetrMode.currentData() == "AnnMod")
    np.testing.assert_array_equal(win.Data, _turned(_data(1)))
    assert win.D.Transposed and np.allclose(win.B0, b0)


@pytest.mark.parametrize("answer", ["No. Align Again", None])
def test_the_masks_go_with_the_patterns_whatever_the_answer(win, qapp, monkeypatch, answer):
    _prepare(win, qapp, "CustMod")
    before = {k: np.array(m.mask) for k, m in win.A.Custom.items()}
    monkeypatch.setattr(dso, "notifDLG", lambda *a, **k: answer)
    _swap(win, qapp)
    assert win.DetrMode.currentData() == "AlignMod"
    set_mode(win, qapp, "CustMod")
    for k in "CD":                                  # (the others also depend on the beam found again)
        np.testing.assert_array_equal(win.A.Custom[k].mask, before[k].T)


def test_swap_dataset_to_a_mapped_one_turns_the_detectors_back(win, qapp, raw):
    _prepare(win, qapp, "CustMod")
    image, b0 = np.array(win.Fig.Real.Image), np.array(win.B0, float)
    _swap(win, qapp)
    old = win.Data
    win.actionSwap_Dataset.trigger()
    iw = win.ImportWindow
    iw.ImpFilePath.setText(str(raw))
    iw.ImpFilePath.editingFinished.emit()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name, v in zip(("DNPxX", "DNPxY", "DNFrX", "DNFrY"), (N, N, *SCAN)):
        getattr(iw, name).setValue(v)
    iw.ImpKeepP.setChecked(True)
    iw.ImpMemType.setCurrentIndex(1)
    iw.ImportDataButton.click()
    assert wait_until(qapp, lambda: win.Data is not None and win.Data is not old and win.DetrMode.currentData() == "CustMod")
    assert dso.isMapped(win) and not win.D.Transposed
    np.testing.assert_allclose(win.B0, b0)
    np.testing.assert_allclose(win.Fig.Real.Image, image, rtol=1e-5)


@pytest.mark.parametrize("sections", [None, ["virtual"]])
def test_apply_state_turns_the_dataset(win, qapp, sections):
    _prepare(win, qapp, "VrApMod")
    state, image = win.state(), np.array(win.Fig.Real.Image)
    _swap(win, qapp)
    win.apply_state(state, sections)
    assert not win.D.Transposed
    np.testing.assert_allclose(win.Fig.Real.Image, image, rtol=1e-5)
    win.apply_state(win.state(["display"]))
    assert not win.D.Transposed


def test_a_swapped_session_imports_a_mapped_dataset_again(win, qapp, raw, tmp_path):
    set_mode(win, qapp, "AnnMod")
    _swap(win, qapp)
    path = session.saveSession(win, str(tmp_path / "s.q4d.json"))
    import_raw(win, qapp, raw, *SCAN, N, N)
    win.Data = np.memmap(raw, "<f4", "r", shape=win.Data.shape)
    compute.release_device_data()
    assert session.openSession(win, path, ask=False)
    assert wait_until(qapp, lambda: win.Data is not None and win.D is not None and win.D.Transposed)
    np.testing.assert_array_equal(win.Data, _turned(_data()))


def test_undo_does_not_go_back_across_a_swap(win, qapp, monkeypatch):
    steps = []

    def answer(*a, **k):                            # the undo timer runs while the question is open
        steps.append(undo.record(win))
        steps.append(win.history.undo[:])
        return "Yes"
    monkeypatch.setattr(dso, "notifDLG", answer)
    set_mode(win, qapp, "AnnMod")
    undo.record(win)
    win.AnnRi.setValue((0, 3))
    undo.record(win)
    _swap(win, qapp)
    b0 = np.array(win.B0, float)
    undo.record(win)
    assert steps[0] is False and steps[1] and not win.history.undo, "one step was recorded half way"
    undo.undo(win)
    assert np.allclose(win.B0, b0)


def test_a_notebooks_array_is_not_changed_and_gets_its_own_origin(win, qapp):
    from types import SimpleNamespace
    from quant4d.callbacks.py4dstem_bridge import loadDataCube
    from quant4d.callbacks.results import apply_calibration
    cube = _data().reshape(SCAN[1], SCAN[0], N, N).copy()
    loadDataCube(win, cube, copy=False)
    win.TBX.setValue(12.5)
    win.TBY.setValue(7.5)
    _swap(win, qapp)
    np.testing.assert_array_equal(cube.reshape(-1, N * N), _data())
    np.testing.assert_array_equal(win.Data, _turned(_data()))
    set_mode(win, qapp, "AnnMod")
    win.AnnRi.setValue((0, 3))
    np.testing.assert_allclose((cube * win.mask()).sum((2, 3)), win.image("Real"), rtol=1e-5)
    np.testing.assert_allclose(win.image("Diffraction"), cube.mean((0, 1)), rtol=1e-5)
    assert (win.calibration()["qx0_mean"], win.calibration()["qy0_mean"]) == (7.5, 12.5)

    class Calibration:
        def __getattr__(self, name):
            if name.startswith("get_"):
                raise AttributeError(name)
            return lambda value: self.__dict__.__setitem__(name[4:], value)
    dc = SimpleNamespace(data=cube, calibration=Calibration())
    apply_calibration(win, dc)
    assert np.allclose(dc.calibration.qx0, 7.5) and np.allclose(dc.calibration.qy0, 12.5)     # rows, columns


def test_transpose_patterns_in_blocks(monkeypatch):
    from quant4d.callbacks.compute import backend
    monkeypatch.setattr(backend, "COMPUTE_CHUNK_BYTES", 3 * N * N * 4)
    data = _data().copy()
    compute.transpose_patterns(data)
    np.testing.assert_array_equal(data, _turned(_data()))
    with pytest.raises(ValueError):
        compute.transpose_patterns(np.zeros((2, 12)))
