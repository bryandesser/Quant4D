"""Parity with the MATLAB app (checked 2026-12-16): window shortcuts, F5, Ctrl+F, menu wording."""
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

# MATLAB's order: Ctrl+3 CoM X, 4 CoM Y, 5 iCoM, 6 dCoM, 7 |CoM| φ, 8 |CoM|, 9 CoM φ, 0 colour wheel
COM_SHORTCUTS = (("actionShow_Center_of_Mass_X", "Ctrl+3"), ("actionShow_Center_of_Mass_Y", "Ctrl+4"),
                 ("actionShow_Integrated_Center_of_Mass_iCoM", "Ctrl+5"),
                 ("actionShow_Differential_Center_of_Mass_dCoM", "Ctrl+6"),
                 ("actionShow_Phase_Magnitude", "Ctrl+7"), ("actionShow_Center_of_Mass_Magnitude_CoM", "Ctrl+8"),
                 ("actionShow_Phase_Vector_Image", "Ctrl+9"), ("actionShow_Colorwheel", "Ctrl+0"))


def test_com_window_shortcuts_follow_the_matlab_app(app):
    for name, keys in COM_SHORTCUTS:
        assert getattr(app, name).shortcut().toString() == keys, name


def test_com_menu_lists_the_images_in_the_matlab_order(app):
    names = [a.objectName() for a in app.menuCenter_of_Mass.actions() if not a.isSeparator()]
    assert names == [name for name, _ in COM_SHORTCUTS]


def test_settings_window_buttons_follow_the_matlab_grid(app):
    sw = app.SettingsWindow
    grid = {}
    for name in ("ShowCoMXWdw", "ShowCoMYWdw", "ShowiCoMWdw", "ShowdCoMWdw",
                 "ShowCoMPhMagWdw", "ShowCoMMagWdw", "ShowCoMPhWdw", "ShowColorWheelWdw_2"):
        button = getattr(sw, name)
        layout = button.parentWidget().layout()
        assert isinstance(layout, qtw.QGridLayout), name
        grid[name] = layout.getItemPosition(layout.indexOf(button))[:2]
    rows = sorted({r for r, _ in grid.values()})
    assert len(rows) == 2
    first = sorted((c, n) for n, (r, c) in grid.items() if r == rows[0])
    second = sorted((c, n) for n, (r, c) in grid.items() if r == rows[1])
    assert [n for _, n in first] == ["ShowCoMXWdw", "ShowCoMYWdw", "ShowiCoMWdw", "ShowdCoMWdw"]
    assert [n for _, n in second] == ["ShowCoMPhMagWdw", "ShowCoMMagWdw", "ShowCoMPhWdw", "ShowColorWheelWdw_2"]


def test_f5_updates_the_images_from_every_window(app):
    keys = [k.toString() for k in app.UpdateImages.shortcuts()]
    assert keys == ["Ctrl+R", "F5"]
    assert app.UpdateImages.shortcutContext() == qtc.Qt.ApplicationShortcut


def test_ctrl_f_arms_the_fft_tool_on_any_image_window(loaded_app):
    from quant4d.callbacks.profile_tools import disarm
    w = loaded_app
    for id in ("Diffraction", "Real"):
        fig = w.Fig[id]
        shortcut = fig.fftShortcut
        assert shortcut.key() == qtg.QKeySequence("Ctrl+F")
        assert shortcut.context() == qtc.Qt.WidgetWithChildrenShortcut
        disarm(w)
        shortcut.activated.emit()
        assert getattr(w, "_toolArm", None) is not None and w._toolArm["id"] == id, id
        disarm(w)


def test_menu_entries_have_no_ellipses(app):
    def walk(menu):
        for action in menu.actions():
            assert "..." not in action.text() and "…" not in action.text(), action.text()
            if action.menu() is not None:
                walk(action.menu())
    for action in app.menuBar().actions():
        walk(action.menu())
