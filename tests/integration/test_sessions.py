"""Sessions, layouts and undo (callbacks.session, callbacks.layouts, callbacks.undo)."""
import json
import os

import pytest

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y, import_raw, set_mode, wait_until
from quant4d.callbacks import layouts, session, undo
from quant4d.callbacks import state as st

pytestmark = pytest.mark.ui


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def test_save_and_reopen_on_the_loaded_dataset(loaded_app, qapp, tmp_path):
    win = loaded_app
    set_mode(win, qapp, "VrApMod")
    win.VrApR.setValue(3.0)
    qapp.processEvents()
    path = session.saveSession(win, str(tmp_path / "analysis"))
    assert path.endswith(session.SUFFIX) and os.path.isfile(path)
    raw = json.loads(open(path, encoding="utf-8").read())
    assert raw["mode"] == "VrApMod" and "import" in raw["dataset"]

    set_mode(win, qapp, "AnnMod")
    win.VrApR.setValue(5.0)
    assert session.openSession(win, path)
    qapp.processEvents()
    assert win.DetrMode.currentData() == "VrApMod"
    assert st.capture(win, ["virtual"])["virtual"]["radius_px"] == pytest.approx(3.0)


def test_opening_imports_the_sessions_dataset(app, qapp, sample_raw_file, tmp_path):
    # make a session on one window, open it in a fresh one (nothing loaded)
    from quant4d.callbacks.guiClass import MainWindow
    first = MainWindow()
    first.show()
    try:
        import_raw(first, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
        set_mode(first, qapp, "VrApMod")
        first.VrApR.setValue(2.5)
        qapp.processEvents()
        path = session.saveSession(first, str(tmp_path / "s.q4d.json"))
    finally:
        first.close()
    win = app
    # the auto-detected sizes would be wrong: the session's import settings must be used
    assert session.openSession(win, path, ask=False)
    assert wait_until(qapp, lambda: win.Data is not None and win.DetrMode.currentData() == "VrApMod")
    qapp.processEvents()
    assert (win.D.NPxX, win.D.NPxY) == (DET_X, DET_Y)
    assert st.capture(win, ["virtual"])["virtual"]["radius_px"] == pytest.approx(2.5)
    assert not getattr(win, "_afterImport", [])


def test_moved_dataset_is_found_beside_the_session(app, qapp, sample_raw_file, tmp_path):
    folder = tmp_path / "moved"
    folder.mkdir()
    data = folder / sample_raw_file.name
    data.write_bytes(sample_raw_file.read_bytes())
    s = json.loads(open(os.path.join(os.path.dirname(__file__), "..", "fixtures", "sessions",
                                     "annular_v1.q4d.json"), encoding="utf-8").read())
    s["dataset"]["path"] = str(tmp_path / "elsewhere" / sample_raw_file.name)
    path = folder / "a.q4d.json"
    path.write_text(json.dumps(s), encoding="utf-8")
    assert session._findDataset(app, str(path), s["dataset"]["path"], ask=False) == str(data)


def test_not_a_session_is_refused(app, tmp_path):
    p = tmp_path / "x.q4d.json"
    p.write_text("{\"hello\": 1}", encoding="utf-8")
    with pytest.raises(st.StateError):
        session.readSession(str(p))
    assert session.openSession(app, str(p), ask=False) is False


def test_autosave_writes_only_on_change(loaded_app, qapp):
    win = loaded_app
    win._autosaved = None
    assert session.autosave(win)
    assert os.path.isfile(session.autosavePath())
    assert not session.autosave(win)                        # nothing changed
    win.VrApR.setValue(win.VrApR.value() + 1)
    qapp.processEvents()
    assert session.autosave(win)


def test_session_and_recent_files_work_before_an_import(app):
    """At first launch a session or a recent file can be opened, and batches run; Save waits."""
    win = app
    assert win.D is None
    assert win.actionOpen_Session.isEnabled()
    assert win.menuOpenRecent.menuAction().isEnabled()
    assert win.BatchProcess.isEnabled()
    assert win.actionKeyboard_Shortcuts.isEnabled()
    assert not win.actionSave_Session.isEnabled()


def test_file_menu_has_the_session_actions(loaded_app):
    names = [a.objectName() for a in loaded_app.menuFile.actions()]
    for n in ("actionOpen_Session", "actionSave_Session", "actionRestore_Autosave"):
        assert n in names
    assert names.index("actionOpen_Session") < names.index("ShowSaveWdw")


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------
@pytest.fixture()
def no_layouts():
    layouts._store({})
    yield
    layouts._store({})


def test_layout_save_apply_delete(loaded_app, qapp, no_layouts):
    win = loaded_app
    fig = win.Fig.Real
    g = fig.geometry()
    win.SettingsWindow.GroupDiffraction.setChecked(False)
    fig.setGeometry(g.x() + 40, g.y() + 30, g.width(), g.height())
    qapp.processEvents()
    want = fig.geometry()
    layouts.saveLayout(win, "Mine")
    assert layouts.layoutNames() == ["Mine"]
    assert "Mine" in [a.text() for a in win.menuLayouts.actions()]
    fig.setGeometry(g)
    qapp.processEvents()
    assert layouts.applyLayout(win, "Mine")
    qapp.processEvents()
    assert (fig.geometry().x(), fig.geometry().y()) == (want.x(), want.y())
    layouts.deleteLayout(win, "Mine")
    assert layouts.layoutNames() == []
    with pytest.raises(ValueError):
        layouts.saveLayout(win, layouts.DEFAULT)
    assert layouts.applyLayout(win, layouts.DEFAULT)


# ---------------------------------------------------------------------------
# Undo / redo
# ---------------------------------------------------------------------------
@pytest.fixture
def no_undo_timer(loaded_app):
    """The test takes the snapshots itself: on a slow machine the app's timer could take one first."""
    loaded_app.undoTimer.stop()
    yield
    loaded_app.undoTimer.start()


def test_undo_and_redo_a_detector_change(loaded_app, qapp, no_undo_timer):
    win = loaded_app
    set_mode(win, qapp, "VrApMod")
    win.VrApR.setValue(2.0)
    qapp.processEvents()
    undo.record(win)
    win.history.reset()                 # start from here
    undo.record(win)                    # (the dataset is new to the history: the first snapshot)
    undo.record(win)
    assert not win.actionUndo.isEnabled()
    win.VrApR.setValue(4.0)
    qapp.processEvents()
    assert undo.record(win)
    assert win.actionUndo.isEnabled() and "Virtual" in win.actionUndo.text()
    win.actionUndo.trigger()
    qapp.processEvents()
    assert st.capture(win, ["virtual"])["virtual"]["radius_px"] == pytest.approx(2.0)
    assert win.actionRedo.isEnabled()
    assert not undo.record(win)         # applying a snapshot is not a new step
    win.actionRedo.trigger()
    qapp.processEvents()
    assert st.capture(win, ["virtual"])["virtual"]["radius_px"] == pytest.approx(4.0)


def test_history_is_capped():
    h = undo.History(limit=3)
    for i in range(6):
        h.push(str(i))
    assert h.undo == ["2", "3", "4"] and h.current == "5"
    h.push("5")
    assert len(h.undo) == 3            # no change, no step


def test_undo_is_listed_with_its_shortcut(loaded_app):
    from quant4d.callbacks.shortcuts import shortcutList
    rows = shortcutList(loaded_app)
    assert any(r[1].startswith("Undo") and "Z" in r[0] for r in rows)
    titles = [a.text().replace("&", "") for a in loaded_app.menubar.actions()]
    assert titles.index("Edit") == titles.index("File") + 1
