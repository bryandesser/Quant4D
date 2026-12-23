"""
Integration tests for the UI modernisation (see the "pyQuant4D UI review" plan).

Phase 0 added these as the acceptance tests for later phases (marked ``xfail(strict=True)``
until the phase that delivered each removed its marker); later phases added their own.

* Tooltips          -- every icon-only button says what it does        (Phase 5)
* Page height       -- the tallest *common* mode sets the page height and
                       fills it without empty bands; Custom Detectors
                       scrolls                                          (Phase 2)
* Window height     -- the same in every mode                          (guard, passes now)
* Tab order         -- Tab follows the visual order in every mode       (Phase 5)
"""
import pytest
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from conftest import set_mode

ALL_MODES = ["PrvwMod", "AlignMod", "AnnMod", "CoMMod", "DPCMod", "VrApMod", "CustMod"]
COMMON_MODES = [m for m in ALL_MODES if m != "CustMod"]

# widgets whose geometry is content (not a container that a layout may stretch)
_CONTENT = (qtw.QAbstractButton, qtw.QAbstractSpinBox, qtw.QComboBox, qtw.QAbstractSlider,
            qtw.QLabel, qtw.QLineEdit, qtw.QAbstractItemView, qtw.QProgressBar)

MAX_GAP_PX = 32   # largest empty band allowed on the tallest common mode's page


def _top_windows(win):
    return [win, win.ImportWindow, win.SettingsWindow, win.SaveWindow]


def _describe(w):
    return f"{w.window().objectName() or type(w.window()).__name__}/{w.objectName() or type(w).__name__}"


# ---------------------------------------------------------------------------
# Tooltips
# ---------------------------------------------------------------------------
def _is_icon_only(button):
    if button.icon().isNull():
        return False
    if not button.text().strip():
        return True
    return isinstance(button, qtw.QToolButton) and button.toolButtonStyle() == qtc.Qt.ToolButtonIconOnly


def _has_tooltip(button):
    if button.toolTip().strip():
        return True
    action = button.defaultAction() if isinstance(button, qtw.QToolButton) else None
    return bool(action is not None and action.toolTip().strip())


def _qt_internal(button):
    """Buttons Qt creates inside composite widgets (tab-bar scrollers, toolbar extension)."""
    return isinstance(button.parent(), (qtw.QTabBar, qtw.QAbstractSpinBox, qtw.QLineEdit)) \
        or button.objectName().startswith("qt_")


def test_icon_only_buttons_have_tooltips(app):
    missing = sorted(_describe(b) for top in _top_windows(app)
                     for b in top.findChildren(qtw.QAbstractButton)
                     if not _qt_internal(b) and _is_icon_only(b) and not _has_tooltip(b))
    assert not missing, f"{len(missing)} icon-only buttons without a tooltip:\n  " + "\n  ".join(missing)


# ---------------------------------------------------------------------------
# Page and window height
# ---------------------------------------------------------------------------
def _span(w, win):
    """Vertical extent of a control in main-window coordinates. A label a layout has stretched
    counts at its natural height around its centre, so it cannot hide a gap."""
    top = w.mapTo(win, qtc.QPoint(0, 0)).y()
    if isinstance(w, qtw.QLabel):
        mid, half = top + w.height() // 2, w.sizeHint().height() // 2
        return mid - half, mid + half
    return top, top + w.height()


def _largest_gap(win):
    """Largest empty vertical band (px) on the current mode page: between rows of controls,
    or between the last row and the top of the Real-space controls. Spacers inside the page
    and below it both count."""
    page = win.DiffractionDetrTabGroup.currentWidget()
    # a titled section counts as content from its title down (its title band is not empty space)
    spans = sorted(_span(w, win) for w in page.findChildren(qtw.QWidget)
                   if isinstance(w, (*_CONTENT, qtw.QGroupBox)) and w.isVisibleTo(page))
    edge = page.mapTo(win, qtc.QPoint(0, 0)).y()
    gap = 0
    for top, bottom in spans:
        gap, edge = max(gap, top - edge), max(edge, bottom)
    return max(gap, win.RealSpacePanel.mapTo(win, qtc.QPoint(0, 0)).y() - edge)


def test_window_height_same_in_every_mode(loaded_app, qapp):
    heights = {}
    for mode in ALL_MODES:
        set_mode(loaded_app, qapp, mode)
        heights[mode] = loaded_app.height()
    assert len(set(heights.values())) == 1, f"main-window height changes with the mode: {heights}"


def test_tallest_common_mode_fills_the_page(loaded_app, qapp):
    """At the compact height (the window's minimum; it starts as tall as the Settings window)."""
    height = loaded_app.height()
    loaded_app.resize(loaded_app.width(), loaded_app.minimumSizeHint().height())
    qapp.processEvents()
    gaps = {}
    for mode in COMMON_MODES:
        set_mode(loaded_app, qapp, mode)
        gaps[mode] = _largest_gap(loaded_app)
    loaded_app.resize(loaded_app.width(), height)
    qapp.processEvents()
    assert min(gaps.values()) <= MAX_GAP_PX, \
        f"every common mode leaves an empty band on its page (largest gap, px): {gaps}"


def test_custom_detectors_page_scrolls(loaded_app, qapp):
    set_mode(loaded_app, qapp, "CustMod")
    page = loaded_app.DiffractionDetrTabGroup.currentWidget()
    assert isinstance(page, qtw.QScrollArea) or page.findChild(qtw.QScrollArea, options=qtc.Qt.FindDirectChildrenOnly), \
        "the Custom Detectors page is not inside a scroll area"


def _bottom_gap(win):
    """Distance from the bottom of the Real-space controls to the bottom of the central area."""
    panel, central = win.RealSpacePanel, win.centralWidget()
    return central.mapTo(win, qtc.QPoint(0, central.height())).y() \
        - panel.mapTo(win, qtc.QPoint(0, panel.height())).y()


def test_taller_window_grows_the_pages_and_keeps_real_space_at_the_bottom(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "CustMod")
    height, gap = win.height(), _bottom_gap(win)
    scroll = win.CDScrollArea.height()
    try:
        win.resize(win.width(), height + 150)
        qapp.processEvents()
        assert win.CDScrollArea.height() == scroll + 150, "the Custom Detectors page takes the extra height"
        assert _bottom_gap(win) == gap, "the Real-space controls stay at the bottom"
        set_mode(win, qapp, "AnnMod")
        assert win.height() == height + 150 and _bottom_gap(win) == gap, "every mode keeps the user's height"
    finally:
        win.resize(win.width(), height)
        qapp.processEvents()
    assert win.height() == height, "the compact height is still the minimum"


# ---------------------------------------------------------------------------
# Tab order
# ---------------------------------------------------------------------------
def _tab_stops(win):
    """Focusable, visible, enabled controls of the current mode page and the Real-space controls."""
    scopes = [win.DiffractionDetrTabGroup.currentWidget(), win.RealSpacePanel]
    stops = []
    for scope in scopes:
        for w in scope.findChildren(qtw.QWidget):
            if (w.focusPolicy() & qtc.Qt.TabFocus) and w.isVisibleTo(win) and w.isEnabled() \
                    and w.focusProxy() is None and not isinstance(w.parent(), (qtw.QAbstractSpinBox, qtw.QComboBox)):
                stops.append(w)
    return stops


def _visual_order(widgets, row_tolerance=10):
    """Top-to-bottom rows (centres within ``row_tolerance`` px share a row), left to right in a row."""
    def centre(w):
        p = w.mapTo(w.window(), qtc.QPoint(w.width() // 2, w.height() // 2))
        return p.y(), p.x()
    rows = []
    for w in sorted(widgets, key=centre):
        y, _ = centre(w)
        if rows and abs(rows[-1][0] - y) <= row_tolerance:
            rows[-1][1].append(w)
        else:
            rows.append([y, [w]])
    return [w for _, row in rows for w in sorted(row, key=lambda v: centre(v)[1])]


def _chain_order(widgets):
    """The widgets in focus-chain order, starting from the visually first one."""
    wanted = set(widgets)
    start = _visual_order(widgets)[0]
    order, w = [start], start.nextInFocusChain()
    for _ in range(5000):
        if w is start:
            break
        if w in wanted and w not in order:
            order.append(w)
        w = w.nextInFocusChain()
    return order


def test_tab_order_follows_visual_order(loaded_app, qapp):
    wrong = {}
    for mode in ALL_MODES:
        set_mode(loaded_app, qapp, mode)
        stops = _tab_stops(loaded_app)
        if len(stops) < 2:
            continue
        visual, chain = _visual_order(stops), _chain_order(stops)
        if [w.objectName() for w in chain] != [w.objectName() for w in visual]:
            wrong[mode] = [w.objectName() or type(w).__name__ for w in chain]
    assert not wrong, "Tab order differs from the visual order in: " + ", ".join(wrong)


# ---------------------------------------------------------------------------
# Phase 3: moved controls still drive the same callbacks
# ---------------------------------------------------------------------------
def test_dataset_menu_runs_the_swap_callbacks(loaded_app, qapp, monkeypatch):
    seen = []
    sw = loaded_app.SettingsWindow
    for name in ("SwapByteOrder", "SwapDiffractionXY", "SwapRealXY"):
        button = getattr(sw, name)
        monkeypatch.setattr(button, "click", lambda name=name: seen.append(name))
        getattr(loaded_app, f"action{name}").trigger()
    assert seen == ["SwapByteOrder", "SwapDiffractionXY", "SwapRealXY"]


def test_detector_coordinates_on_custom_page(loaded_app, qapp):
    set_mode(loaded_app, qapp, "CustMod")
    sw = loaded_app.SettingsWindow
    assert sw.DCSys.isVisibleTo(loaded_app) and sw.DCPos.isVisibleTo(loaded_app)
    before = sw.DCPos.currentText()
    sw.DCPos.setCurrentIndex(sw.DCPos.findText("Absolute"))
    qapp.processEvents()
    assert sw.DCSys.currentText() == "Cartesian", "Absolute positions still switch the system to Cartesian"
    sw.DCPos.setCurrentIndex(sw.DCPos.findText(before))
    qapp.processEvents()


def test_debug_menu_shows_all_variables(loaded_app, qapp):
    sw = loaded_app.SettingsWindow
    tabs = sw.SettingsTabGroup
    set_mode(loaded_app, qapp, "AnnMod")
    act = loaded_app.actionShowVariables
    act.trigger()
    qapp.processEvents()
    try:
        assert sw.ShowVariables.isChecked() and tabs.isTabVisible(tabs.indexOf(sw.VariablesTab))
    finally:
        act.trigger()
        qapp.processEvents()
    assert not sw.ShowVariables.isChecked() and not tabs.isTabVisible(tabs.indexOf(sw.VariablesTab))


def test_window_buttons_show_and_mirror_their_windows(loaded_app, qapp):
    sw = loaded_app.SettingsWindow
    fig, button = loaded_app.Fig.Diffraction, sw.ShowDiffractionWdw
    fig.show()
    qapp.processEvents()
    assert button.isChecked()
    button.click()                          # a second click closes the window
    qapp.processEvents()
    assert not fig.isVisible() and not button.isChecked()
    button.click()
    qapp.processEvents()
    assert fig.isVisible() and button.isChecked()
    fig.close()                             # closing the window unticks its button
    qapp.processEvents()
    assert not fig.isVisible() and not button.isChecked()
    button.click()                          # and the button opens it again
    qapp.processEvents()
    assert fig.isVisible() and button.isChecked()


def test_window_size_switch_changes_page(loaded_app, qapp):
    sw = loaded_app.SettingsWindow
    sw.WindowResizeRealButton.click()
    assert sw.WindowResizeTabGroup.currentWidget() is sw.RealWindowTab
    sw.WindowResizeDiffractionButton.click()
    assert sw.WindowResizeTabGroup.currentWidget() is sw.DiffractionWindowTab
    sw.WindowResizeTabGroup.setCurrentWidget(sw.RealWindowTab)       # code that moves the page moves the switch
    assert sw.WindowResizeRealButton.isChecked()
    sw.WindowResizeTabGroup.setCurrentWidget(sw.DiffractionWindowTab)


def test_import_dialog_labels(app):
    iw = app.ImportWindow
    assert iw.ImpFileSelect.text() == "Browse…"
    assert isinstance(iw.ImpEstFilesize, qtw.QLabel) and isinstance(iw.ImpActualFilesize, qtw.QLabel)
    assert iw.ImpPxPart.title() == "Diffraction partial import" and iw.ImpFrPart.title() == "Real-space partial import"
    assert any(l.text() == "bytes" for l in iw.DataOffset.findChildren(qtw.QLabel))


# ---------------------------------------------------------------------------
# Phase 4: image windows
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("id", ["Diffraction", "Real"])
def test_image_toolbar_has_navigation_only(loaded_app, id):
    texts = [a.text() for a in loaded_app.Fig[id].toolbar.actions() if a.text()]
    assert texts == ["Home", "Back", "Forward", "Pan", "Zoom"]


def test_image_runs_to_the_window_edges(loaded_app, qapp):
    fig = loaded_app.Fig.Diffraction
    fig.show()
    fig.setImageSize(300, 300)
    qapp.processEvents()
    assert fig.canvas.width() == fig.width(), "no margins beside the image"
    assert fig.height() - fig.canvas.height() == fig.toolbar.height(), "only the toolbar under the image"


# ---------------------------------------------------------------------------
# Phase 6: icons
# ---------------------------------------------------------------------------
def test_forms_load_no_png_icons():
    from pathlib import Path
    import quant4d.gui as gui
    for ui in Path(gui.__file__).parent.glob("*.ui"):
        text = ui.read_text(encoding="utf-8")
        assert 'name="icon"' not in text and "icons/" not in text, f"{ui.name} still references image files"


def test_icon_map_covers_live_controls(app):
    from quant4d.gui import icons
    tops = (app, app.SettingsWindow)
    found = {n for top in tops for n in icons.ICONS if top.findChild(qtc.QObject, n) is not None}
    missing = set(icons.ICONS) - found
    assert not missing, f"icon map names unknown controls: {sorted(missing)}"
    for name in ("ShowImportWdw", "UpdateImages", "CDNewCircle", "CDDelMask"):
        widget = app.findChild(qtc.QObject, name)
        assert not widget.icon().isNull(), name


# ---------------------------------------------------------------------------
# Phase 7: dark theme
# ---------------------------------------------------------------------------
@pytest.fixture()
def restore_light():
    from quant4d.gui import theme
    yield theme
    theme.set_mode("light", save=False)


@pytest.mark.parametrize("name", ["LIGHT", "DARK"])
def test_theme_text_contrast(name):
    """WCAG AA (4.5:1) for text: body and muted text on every surface, status colours, text on the accent."""
    from quant4d.gui import theme
    t = getattr(theme, name)
    pairs = [(fg, bg) for fg in ("ink", "ink_muted", "ok", "warn", "error") for bg in ("window", "field", "button")]
    pairs += [("on_highlight", "highlight"), ("on_highlight", "phosphor"), ("phosphor_ink", "window"),
              ("ink", "attention_bg"), ("ink", "field_alt")]
    low = {f"{fg} on {bg}": round(theme.contrast(t[fg], t[bg]), 2) for fg, bg in pairs
           if theme.contrast(t[fg], t[bg]) < 4.5}
    assert not low, low


def test_theme_menu_lists_the_modes(app):
    names = [a.objectName() for a in app.menuTheme.actions()]
    assert names == ["actionThemeSystem", "actionThemeLight", "actionThemeDark"]
    assert app.actionThemeLight.isChecked(), "the tests run in the light theme"


def test_switching_to_dark_recolours_everything(app, qapp, restore_light):
    theme = restore_light
    from PyQt5 import QtGui as qtg
    before = app.CDNewCircle.icon().pixmap(16, 16).toImage()
    app.actionThemeDark.trigger()
    qapp.processEvents()
    assert theme.current_mode() == "dark" and app.actionThemeDark.isChecked()
    assert qapp.palette().color(qtg.QPalette.Window).name().upper() == theme.DARK["window"].upper()
    assert app.CDNewCircle.icon().pixmap(16, 16).toImage() != before, "icons re-tinted"
    hist = app.SettingsWindow.HistAxes.figure
    assert qtg.QColor.fromRgbF(*hist.get_facecolor()).name().upper() == theme.DARK["field"].upper()
    assert theme.settings().value("appearance/theme") == "dark", "choice saved"
    app.actionThemeLight.trigger()
    qapp.processEvents()
    assert qapp.palette().color(qtg.QPalette.Window).name().upper() == theme.LIGHT["window"].upper()
    assert app.CDNewCircle.icon().pixmap(16, 16).toImage() == before


def test_system_mode_follows_the_os(monkeypatch, restore_light):
    theme = restore_light
    monkeypatch.setattr(theme, "system_prefers_dark", lambda: True)
    theme.set_mode("system", save=False)
    assert theme.is_dark()
    monkeypatch.setattr(theme, "system_prefers_dark", lambda: False)
    theme.set_mode("system", save=False)
    assert not theme.is_dark()


def test_environment_overrides_saved_theme(monkeypatch):
    from quant4d.gui import theme
    theme.settings().setValue("appearance/theme", "dark")
    monkeypatch.setenv("QUANT4D_THEME", "light")
    assert theme.saved_mode() == "light"
    monkeypatch.delenv("QUANT4D_THEME")
    assert theme.saved_mode() == "dark"
    theme.settings().setValue("appearance/theme", "light")
