"""Every window carries its icon: the app icon on the main window, a glyph per window type elsewhere."""
import pytest

from quant4d.callbacks.window_groups import GroupWindow
from quant4d.gui import window_icons as wi


def _key(window):
    return window.windowIcon().cacheKey()


def test_main_and_panel_windows(loaded_app):
    win = loaded_app
    assert _key(win) == wi.icon("app").cacheKey()
    assert _key(win.SettingsWindow) == wi.icon("settings").cacheKey()
    assert _key(win.SaveWindow) == wi.icon("export").cacheKey()
    assert _key(win.ImportWindow) == wi.icon("import").cacheKey()


@pytest.mark.parametrize("id, kind", sorted(wi.IMAGE_KINDS.items()))
def test_image_windows(loaded_app, id, kind):
    assert _key(loaded_app.Fig[id]) == wi.icon(kind).cacheKey()


@pytest.mark.parametrize("space, kind", [("Diffraction", "diffraction"), ("Real", "realspace")])
def test_group_windows(loaded_app, qapp, space, kind):
    group = GroupWindow(loaded_app, space)
    try:
        assert _key(group) == wi.icon(kind).cacheKey()
    finally:
        group.deleteLater()
        qapp.processEvents()


def test_every_image_window_has_a_kind(loaded_app):
    from quant4d.callbacks.guiClass import ImageWindow
    ids = [i for i in loaded_app.Fig.keys() if isinstance(loaded_app.Fig[i], ImageWindow)]
    assert set(ids) <= set(wi.IMAGE_KINDS)


def test_export_window_title_and_escape(loaded_app, qapp, qtbot):
    from PyQt5 import QtCore as qtc
    for window, title in ((loaded_app.SaveWindow, "Export Data"), (loaded_app.ImportWindow, "Import Data")):
        assert window.windowTitle() == title
        window.show()
        window.activateWindow()
        qapp.processEvents()
        assert window.escShortcut.key().toString() == "Esc"
        assert window.escShortcut.context() == qtc.Qt.ShortcutContext.WindowShortcut
        window.escShortcut.activated.emit()
        qapp.processEvents()
        assert not window.isVisible()
