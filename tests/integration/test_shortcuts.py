"""Help > Keyboard Shortcuts (callbacks.shortcuts) and the docs' table of keys."""
import re
from pathlib import Path

import pytest

from quant4d.callbacks import shortcuts as sc

pytestmark = pytest.mark.ui

DOCS = Path(__file__).resolve().parents[2] / "docs" / "source" / "graphical_user_interface.rst"


def test_list_has_menu_actions_and_other_keys(app):
    rows = sc.shortcutList(app)
    keys = {r[0] for r in rows}
    for k in ("Ctrl+O", "Ctrl+R / F5", "Ctrl+/", "Ctrl+1", "Ctrl+W", "Delete"):
        assert k in keys, k
    assert all(len(r) == 3 and all(r) for r in rows)
    assert not any("debug" in r[1].lower() for r in rows)


def test_window_opens_from_the_menu_and_filters(app, qapp):
    app.actionKeyboard_Shortcuts.trigger()
    qapp.processEvents()
    win = app.shortcutsWindow
    assert win.isVisible() and win.table.rowCount() == len(sc.shortcutList(app))
    win.search.setText("zoom")
    assert 0 < win.visibleRows() < win.table.rowCount()
    win.search.setText("no such action at all")
    assert win.visibleRows() == 0
    win.close()


def test_docs_list_every_menu_shortcut(app):
    """Each menu shortcut the app has is in the docs' table (Ctrl+1 … Ctrl+0 count as one row)."""
    text = DOCS.read_text(encoding="utf-8")
    for keys, _, where in sc.shortcutList(app):
        if not where.endswith("any window"):
            continue
        for key in keys.split(" / "):
            if re.fullmatch(r"Ctrl\+(Shift\+)?\d", key):
                continue
            assert key in text, f"{key} is not in {DOCS.name}"
