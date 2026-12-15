"""
Integration tests — Section 4.1 (Startup) and packaging smoke tests.

All tests use the function-scoped `app` fixture so each test gets a clean
window, even though it costs a bit more time.
"""

import sys

import pytest

from quant4d import __version__
from quant4d.app import main


@pytest.mark.parametrize(("flag", "expected"), [
    ("-h", "--debug"),
    ("--help", "--version"),
    ("--version", f"quant4d {__version__}\n"),
])
def test_cli_information_exits_before_gui_imports(flag, expected, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "PyQt5.QtWidgets", None)
    monkeypatch.setitem(sys.modules, "torch", None)

    with pytest.raises(SystemExit) as exc:
        main([flag])

    assert exc.value.code == 0
    assert expected in capsys.readouterr().out


class TestStartup:
    def test_app_launches_no_errors(self, app):
        """MainWindow constructs without raising."""
        assert app is not None

    def test_four_windows_created(self, app):
        """MainWindow, ImportWindow, SettingsWindow, SaveWindow all exist."""
        assert hasattr(app, "ImportWindow")
        assert hasattr(app, "SettingsWindow")
        assert hasattr(app, "SaveWindow")

    def test_figure_windows_created(self, app):
        """Fig.Dfrn, Fig.Real etc. exist on app.Fig."""
        for attr in ("Dfrn", "Real"):
            assert hasattr(app.Fig, attr), f"Fig.{attr} missing"

    def test_detector_mode_default(self, app):
        """Detector mode dropdown should default to Import Preview (PrvwMod)."""
        # Widget is DetrMode (QComboBox); data value is "PrvwMod", display text is "Import Preview"
        assert app.DetrMode.currentText() == "Import Preview"

    def test_memory_detection(self, app):
        """getMem() should have stored a positive integer in app.C.MemTot."""
        # Total system memory is stored on app.C (the C constants struct), not app.D
        assert app.C.MemTot > 0

    def test_gpu_ui_populated(self, app):
        """
        If a GPU is present ImpGPU has >1 item; on CPU-only systems it has
        exactly 1 item (the 'None' / 'CPU' placeholder).
        """
        count = app.ImportWindow.ImpGPU.count()
        assert count >= 1


class TestImports:
    """Smoke-test that all public modules import without error."""

    @pytest.mark.parametrize("module", [
        "quant4d.callbacks.appClass",
        "quant4d.callbacks.allFunctions",
        "quant4d.callbacks.histBoxWidget",
        "quant4d.callbacks.annularDetectorCallbacks",
        "quant4d.callbacks.virtualApertureCallbacks",
        "quant4d.callbacks.realSpaceROICallbacks",
        "quant4d.callbacks.displayCallbacks",
        "quant4d.annotationsClasses.interactiveCircle",
        "quant4d.annotationsClasses.interactivePoint",
        "quant4d.annotationsClasses.interactiveAnnulus",
        "quant4d.annotationsClasses.interactiveRectangle",
        "quant4d.annotationsClasses.interactivePolygon",
    ])
    def test_import(self, module):
        import importlib
        importlib.import_module(module)


def _menu_titles(win):
    return [a.text() for a in win.menubar.actions()]


def test_debug_menu_is_hidden_without_debug_flag(app):
    assert "Debug" not in _menu_titles(app)
    # the shortcuts must not stay live (Ctrl+. would open a breakpoint)
    for action in (app.enableAllUIs, app.breakpoint):
        assert action.shortcut().isEmpty()


def test_debug_menu_is_shown_with_debug_flag(qtbot):
    from quant4d.callbacks.guiClass import MainWindow
    win = MainWindow(debug=True)
    qtbot.addWidget(win)
    assert _menu_titles(win)[-1] == "Debug"
    assert not win.breakpoint.shortcut().isEmpty()
