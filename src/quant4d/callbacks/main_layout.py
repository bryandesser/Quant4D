"""Main-window chrome and sizing that the .ui file cannot express.

* :func:`buildChrome` (after ``setupUi``, before ``startupFcn``) creates the detector-mode selector in
  the toolbar, the dataset summary and the busy indicator in the status bar, and a stretch under the
  controls so spare window height collects at the bottom.
* :func:`finishLayout` (after ``startupFcn``) adds the Settings submenus and fixes the mode-page
  height to the tallest common mode. Custom Detectors scrolls inside that height.
* :func:`updateStatusSummary` writes the loaded dataset's summary into the status bar.

The toolbar's detector selector is shown and hidden through ``DetrModeAction``.
"""
from __future__ import annotations

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["buildChrome", "finishLayout", "fitWindowHeight", "updateStatusSummary", "COMMON_PAGES"]

# mode pages whose height sets the page area; Custom Detectors scrolls instead
COMMON_PAGES = ("PreviewTab", "AlignmentTab", "AnnularDetectorTab", "VirtualApertureTab")


def buildChrome(self) -> None:
    tb = self.toolBar
    tb.setMovable(False)

    # detector mode: the main selector, after the existing actions
    self.DetrMode = qtw.QComboBox()
    self.DetrMode.setObjectName("DetrMode")
    self.DetrMode.setProperty("role", "mode")
    self.DetrMode.setToolTip("Detector mode")
    self.DetrMode.setSizeAdjustPolicy(qtw.QComboBox.AdjustToContents)
    self.DetrMode.setMinimumContentsLength(14)
    # the selector sits at the toolbar's right end, a gap away from the last button
    from ..gui.sizing import gap
    spacer = qtw.QWidget()
    spacer.setObjectName("DetrModeSpacer")
    spacer.setSizePolicy(qtw.QSizePolicy.Policy.Expanding, qtw.QSizePolicy.Policy.Preferred)
    spacer.setMinimumWidth(2 * gap(tb))
    self.DetrModeSpacerAction = tb.addWidget(spacer)
    self.DetrModeAction = tb.addWidget(self.DetrMode)

    # status bar: dataset summary on the left, busy indicator on the right
    # the .ui names its status bar "statusBar", which shadows QMainWindow.statusBar()
    status = self.statusBar if isinstance(self.statusBar, qtw.QStatusBar) else self.statusBar()
    self.StatusSummary = qtw.QLabel()
    self.StatusSummary.setObjectName("StatusSummary")
    self.StatusSummary.setText("")                 # the empty state says it until a dataset loads
    # a long file name must not set the window's minimum width: the label is clipped instead
    self.StatusSummary.setSizePolicy(qtw.QSizePolicy.Ignored, qtw.QSizePolicy.Preferred)
    status.addWidget(self.StatusSummary, 1)
    self.progressBarPanel = qtw.QWidget()
    self.progressBarPanel.setObjectName("progressBarPanel")
    lay = qtw.QHBoxLayout(self.progressBarPanel)
    lay.setContentsMargins(0, 0, 0, 0)
    self.progressBar = qtw.QProgressBar()
    self.progressBar.setObjectName("progressBar")
    self.progressBar.setMaximum(100)
    self.progressBar.setTextVisible(False)
    self.progressBar.setFixedWidth(140)
    lay.addWidget(self.progressBar)
    status.addPermanentWidget(self.progressBarPanel)

    # before a dataset: one clear next step instead of an empty window
    central = self.centralWidget().layout()
    self.EmptyState = _emptyState(self)
    if isinstance(central, qtw.QBoxLayout):
        central.insertWidget(0, self.EmptyState, 1)
        # spare height: the empty state's before a dataset, the mode pages' after (see _shareHeight)


def _emptyState(self) -> qtw.QWidget:
    """"No dataset loaded" with an Import Data button; hidden as soon as the mode pages show
    (a file chosen in the Import window, or a dataset loaded)."""
    box = qtw.QWidget()
    box.setObjectName("EmptyState")
    lay = qtw.QVBoxLayout(box)
    lay.addStretch(2)
    title = qtw.QLabel("No dataset loaded")
    title.setObjectName("EmptyStateTitle")
    title.setProperty("role", "heading")
    hint = qtw.QLabel("Import a 4D-STEM dataset to start, or drop its file on this window.")
    hint.setObjectName("EmptyStateHint")
    hint.setProperty("role", "subheading")
    hint.setWordWrap(True)
    button = qtw.QPushButton("Import Data…")
    button.setObjectName("EmptyStateImport")
    button.setProperty("role", "primary")
    button.setToolTip("Open the Import window (Ctrl+O)")
    button.clicked.connect(lambda *_: self.ShowImportWdw.trigger())
    for w in (title, hint):
        w.setAlignment(qtc.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(w)
    row = qtw.QHBoxLayout()
    row.addStretch(1)
    row.addWidget(button)
    row.addStretch(1)
    lay.addSpacing(8)
    lay.addLayout(row)
    lay.addStretch(3)
    self.EmptyStateImport = button
    return box


class _PageWatcher(qtc.QObject):
    """Hides the empty state while the mode pages are shown, and keeps Tab in visual order on each page."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, a0, a1):
        if a1 is not None and a1.type() in (qtc.QEvent.Type.Show, qtc.QEvent.Type.Hide):
            try:
                self.win.EmptyState.setVisible(not self.win.DiffractionDetrTabGroup.isVisibleTo(self.win))
                _shareHeight(self.win)
            except RuntimeError:            # the window is being destroyed (its pages hide as it goes)
                pass
        return False


def finishLayout(self) -> None:
    _previewPickerIcons(self)
    _settingsLayout(self)
    _pinHistogramLog(self)
    _realSpaceRow(self)
    from .realspace_roi_edit import setup as _roiNumbers  # noqa: E402
    _roiNumbers(self)                               # the ROI's size fields, Edit button and flap
    _customSplitter(self)
    from .annularDetectorCallbacks import addScanDirControls  # noqa: E402
    addScanDirControls(self)
    from .beam_fit import addBeamFitControls  # noqa: E402
    addBeamFitControls(self)
    from ..gui import icons  # noqa: E402
    icons.sizeSquareButtons(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)    # before page heights
    _fixPageHeight(self)
    _toolbarTips(self)
    icons.apply(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)
    self.toolBar.setIconSize(qtc.QSize(icons.TOOLBAR_ICON, icons.TOOLBAR_ICON))
    from .menus import connectCalculationPolicy
    connectCalculationPolicy(self)      # Settings: Calculation Policy, then Theme, a separator before each
    _themeMenu(self)
    accessibleNames(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)    # after every tooltip and icon
    # empty state and Tab order follow the mode pages
    self._pageWatcher = _PageWatcher(self)
    self.DiffractionDetrTabGroup.installEventFilter(self._pageWatcher)
    self.EmptyState.setVisible(not self.DiffractionDetrTabGroup.isVisibleTo(self))
    _shareHeight(self)
    self.DiffractionDetrTabGroup.currentChanged.connect(lambda *_: qtc.QTimer.singleShot(0, lambda: visualTabOrder(self)))
    self.DetrMode.currentIndexChanged.connect(lambda *_: qtc.QTimer.singleShot(0, lambda: visualTabOrder(self)))
    from .detector import syncModeControls  # noqa: E402
    syncModeControls(self)          # the app opens in Import Preview: no mode change set these
    matchSettingsHeight(self)       # from the start, as tall as the Settings window it sits beside
    compactWindows(self)            # and as narrow as their contents allow


THEME_ACTIONS = {"system": ("actionThemeSystem", "Match System"),
                 "light": ("actionThemeLight", "Light"),
                 "dark": ("actionThemeDark", "Dark")}


def _themeMenu(self) -> None:
    """Settings → Theme: Match System, Light or Dark, one ticked; the choice is saved for next time."""
    from ..gui import theme  # noqa: E402
    menu = qtw.QMenu("Theme", self.menuSettings)
    menu.setObjectName("menuTheme")
    group = qtw.QActionGroup(menu)
    group.setExclusive(True)
    current = theme.current_mode()
    for mode, (name, text) in THEME_ACTIONS.items():
        action = qtw.QAction(text, menu)
        action.setObjectName(name)
        action.setCheckable(True)
        action.setChecked(mode == current)
        action.triggered.connect(lambda _=False, m=mode: theme.set_mode(m))
        group.addAction(action)
        menu.addAction(action)
        setattr(self, name, action)
    self.menuTheme = menu
    self.menuSettings.addSeparator()
    self.menuSettings.addMenu(menu)
    self._themeWatcher = _ThemeWatcher(self)
    theme.notifier.changed.connect(self._themeWatcher.onChanged)


class _ThemeWatcher(qtc.QObject):
    """Redraws the main window's code-drawn colours when the theme changes; a child of the window, so the
    connection ends with it."""

    def __init__(self, win):
        super().__init__(win)
        self._win = win

    @qtc.pyqtSlot()
    def onChanged(self) -> None:
        try:
            applyThemeColours(self._win)
        except RuntimeError:            # the window's widgets are already deleted
            pass


def applyThemeColours(self) -> None:
    """Re-draw everything coloured in code rather than by the stylesheet: icons, the preview picker, the
    lock icons, the image windows' toolbars and the histogram."""
    from ..gui import icons, theme  # noqa: E402
    from .plotting import styleHistogram  # noqa: E402
    mode = theme.current_mode()
    for m, (name, _) in THEME_ACTIONS.items():
        action = getattr(self, name, None)
        if action is not None:
            action.setChecked(m == mode)
    icons.apply(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)
    _previewPickerIcons(self)
    self.unlock = icons.icon(icons.UNLOCK)
    self.lock = icons.icon(icons.LOCK)
    self.ScanDirUnlock.setIcon(self.unlock if self.ScanDirUnlock.isChecked() else self.lock)
    for fig in _imageWindows(self):
        toolbar = getattr(fig, "toolbar", None)
        if toolbar is not None and hasattr(toolbar, "_tintIcons"):
            toolbar._tintIcons()
    styleHistogram(self)
    theme.polish_roles(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)


def _imageWindows(self) -> list:
    figs = getattr(self, "Fig", None)
    if figs is None:
        return []
    values = figs.values() if hasattr(figs, "values") else vars(figs).values()
    return [f for f in values if isinstance(f, qtw.QWidget)]


def _toolbarTips(self) -> None:
    """Toolbar buttons name their action and its shortcut, e.g. "Import Data (Ctrl+O)"."""
    for action in self.toolBar.actions():
        if action.isSeparator() or not action.text():
            continue
        keys = action.shortcut().toString(qtg.QKeySequence.SequenceFormat.NativeText)
        text = action.text().replace("&", "").rstrip(".… ")
        action.setToolTip(f"{text} ({keys})" if keys else text)


def accessibleNames(*tops: qtw.QWidget) -> None:
    """Icon-only buttons get an accessible name (what a screen reader says) from their tooltip's first
    line.  Names already set are kept: the image-window buttons use theirs as the window's id."""
    for top in tops:
        for b in top.findChildren(qtw.QAbstractButton):
            icon_only = not b.icon().isNull() and (
                not b.text().strip()
                or (isinstance(b, qtw.QToolButton) and b.toolButtonStyle() == qtc.Qt.ToolButtonStyle.ToolButtonIconOnly))
            if b.accessibleName() or not icon_only:
                continue
            tip = b.toolTip().strip()
            if not tip and isinstance(b, qtw.QToolButton) and b.defaultAction() is not None:
                tip = b.defaultAction().toolTip().strip()
            if tip:
                b.setAccessibleName(tip.splitlines()[0][:80])


def _tabStops(scope: qtw.QWidget, win: qtw.QWidget) -> list:
    return [w for w in scope.findChildren(qtw.QWidget)
            if (w.focusPolicy() & qtc.Qt.FocusPolicy.TabFocus) and w.isVisibleTo(win) and w.focusProxy() is None
            and not isinstance(w.parent(), (qtw.QAbstractSpinBox, qtw.QComboBox))]


def visualOrder(widgets: list, row_tolerance: int = 10) -> list:
    """Top-to-bottom rows (centres within *row_tolerance* px share a row), left to right within a row."""
    def centre(w):
        p = w.mapTo(w.window(), qtc.QPoint(w.width() // 2, w.height() // 2))
        return p.y(), p.x()
    rows: list = []
    for w in sorted(widgets, key=centre):
        y, _ = centre(w)
        if rows and abs(rows[-1][0] - y) <= row_tolerance:
            rows[-1][1].append(w)
        else:
            rows.append([y, [w]])
    return [w for _, row in rows for w in sorted(row, key=lambda v: centre(v)[1])]


def visualTabOrder(self) -> None:
    """Tab moves through the current mode page, then the real-space controls, in reading order."""
    page = self.DiffractionDetrTabGroup.currentWidget()
    if page is None or not self.DiffractionDetrTabGroup.isVisibleTo(self):
        return
    stops = visualOrder(_tabStops(page, self) + _tabStops(self.RealSpacePanel, self))
    for a, b in zip(stops, stops[1:]):
        qtw.QWidget.setTabOrder(a, b)


def _settingsLayout(self) -> None:
    """Settings window: the Misc tab's contents go where they are used and the tab goes; the
    window-size switch drives its pages; the image-window buttons follow their windows."""
    sw = self.SettingsWindow
    tabs = sw.SettingsTabGroup

    # detector coordinate options belong to the Custom Detectors page (the only mode that uses them)
    row = qtw.QHBoxLayout()
    row.setObjectName("CDCoordHGrid")
    label = qtw.QLabel("Coordinates")
    label.setObjectName("CDCoordLabel")
    row.addWidget(label)
    for combo in (sw.DCSys, sw.DCPos):
        combo.setParent(None)
        row.addWidget(combo)
    row.addStretch(1)
    sw.DCSys.setToolTip("Show the selected mask's coordinates as polar (ρ, θ) or Cartesian (x, y)")
    sw.DCPos.setToolTip("Measure coordinates from the transmitted beam (Relative) or the pattern's corner (Absolute)")
    body = self.gridLayout_5
    body.insertLayout(body.indexOf(self.CDDTable), row)

    # dataset options: File > Dataset Operations (the Misc tab's buttons stay as the controls the callbacks know)
    menu = qtw.QMenu("Dataset Operations", self)
    menu.setObjectName("menuDataset")
    for name, text in (("SwapByteOrder", "Swap Byte Order"), ("SwapDiffractionXY", "Swap Diffraction X/Y"),
                       ("SwapRealXY", "Swap Real-space X/Y")):
        act = qtw.QAction(text, self)
        menu.addAction(act)
        act.setObjectName(f"action{name}")
        act.setEnabled(False)                       # on with the other actions once a dataset is loaded
        act.triggered.connect(lambda *_, button=getattr(sw, name): button.click())
        setattr(self, f"action{name}", act)
    actions = self.menuFile.actions()
    after = actions.index(self.actionOpen_with_py4DSTEM) + 1
    self.menuFile.insertMenu(actions[after] if after < len(actions) else None, menu)
    self.menuDataset = menu

    tabs.removeTab(tabs.indexOf(sw.MiscTab))
    self.actionMiscellaneous.setText("Dataset Info")        # Settings menu: opens the Info tab now

    # Debug > Show All Variables (the internal state viewer; the Info tab's button stays hidden)
    act = qtw.QAction("debug: Show all variables", self)
    self.menuDebug.addAction(act)
    act.setObjectName("actionShowVariables")
    act.setCheckable(True)
    act.toggled.connect(lambda on: sw.ShowVariables.click() if on != sw.ShowVariables.isChecked() else None)
    sw.ShowVariables.toggled.connect(lambda on: act.setChecked(on) if act.isChecked() != on else None)
    sw.ShowVariables.hide()
    self.actionShowVariables = act

    # window size: Diffraction / Real-space switch over the two pages
    stack = sw.WindowResizeTabGroup
    sw.WindowResizeDiffractionButton.clicked.connect(lambda *_: stack.setCurrentWidget(sw.DiffractionWindowTab))
    sw.WindowResizeRealButton.clicked.connect(lambda *_: stack.setCurrentWidget(sw.RealWindowTab))
    stack.currentChanged.connect(lambda *_: (stack.currentWidget() is sw.DiffractionWindowTab
                                             and sw.WindowResizeDiffractionButton.setChecked(True))
                                 or (stack.currentWidget() is sw.RealWindowTab
                                     and sw.WindowResizeRealButton.setChecked(True)))

    # image-window toggles: checked while their window is shown
    for btn in sw.ShowImageWindowsBox.findChildren(qtw.QPushButton):
        fig = self.Fig.get(btn.accessibleName()) if hasattr(self.Fig, "get") else None
        if fig is not None and btn.isCheckable():
            fig.settingsButton = btn
            btn.setChecked(fig.isVisible())


class _GripHandle(qtw.QSplitterHandle):
    """A splitter handle drawn as a short grip line in the middle (in the theme's rule colour)."""

    def paintEvent(self, a0) -> None:
        from ..gui.theme import tokens
        p = qtg.QPainter(self)
        p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
        colour = qtg.QColor(tokens()["ink_muted" if self.underMouse() else "rule"])
        p.setPen(qtg.QPen(colour, 2, qtc.Qt.PenStyle.SolidLine, qtc.Qt.PenCapStyle.RoundCap))
        c, half = self.rect().center(), 18
        if self.orientation() == qtc.Qt.Orientation.Vertical:
            p.drawLine(c.x() - half, c.y(), c.x() + half, c.y())
        else:
            p.drawLine(c.x(), c.y() - half, c.x(), c.y() + half)
        p.end()

    def enterEvent(self, a0) -> None:
        self.update()
        super().enterEvent(a0)

    def leaveEvent(self, a0) -> None:
        self.update()
        super().leaveEvent(a0)


class GripSplitter(qtw.QSplitter):
    def createHandle(self):
        return _GripHandle(self.orientation(), self)


def _customSplitter(self) -> None:
    """Custom Detectors: a handle between the mask list and the selected mask's details, to give either
    more room (the list was a fixed 133 px)."""
    body = self.gridLayout_5
    at = body.indexOf(self.CDT)
    details = qtw.QWidget()
    details.setObjectName("CDDetails")
    self.CDDetails = details
    lay = qtw.QVBoxLayout(details)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(body.spacing())
    while body.count() > at + 1:                    # every row below the list
        item = body.takeAt(at + 1)
        if item is None:
            break
        if item.layout() is not None:
            lay.addLayout(item.layout())
        elif item.widget() is not None:
            lay.addWidget(item.widget(), 1 if item.widget() is self.CDDTable else 0)
    body.removeWidget(self.CDT)
    split = GripSplitter(qtc.Qt.Orientation.Vertical)
    split.setObjectName("CDSplitter")
    split.setChildrenCollapsible(False)
    split.setHandleWidth(9)
    self.CDT.setMaximumHeight(16777215)
    row = self.CDT.verticalHeader().defaultSectionSize()
    self.CDT.setMinimumHeight(self.CDT.horizontalHeader().sizeHint().height() + 2 * row + 4)
    # the details scroll on their own, so the list can take height from them at any window height
    pane = qtw.QScrollArea()
    pane.setObjectName("CDDetailsScroll")
    pane.setWidgetResizable(True)
    pane.setFrameShape(qtw.QFrame.Shape.NoFrame)
    pane.setHorizontalScrollBarPolicy(qtc.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    pane.setWidget(details)
    pane.setMinimumHeight(2 * row + 8)
    split.addWidget(self.CDT)
    split.addWidget(pane)
    split.setStretchFactor(0, 1)                    # a taller window gives the list more rows
    split.setStretchFactor(1, 0)
    # on the handle only: a splitter's tooltip is shown over every child without one of its own
    handle = split.handle(1)
    assert handle is not None
    handle.setToolTip("Drag to share the height between the mask list and the mask details")
    body.insertWidget(at, split, 1)
    self.CDSplitter = split
    split.installEventFilter(_SplitInit(self))


class _SplitInit(qtc.QObject):
    """Sets the Custom Detectors split once, when the splitter is first shown at its real height."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, a0, a1):
        if a1 is not None and a1.type() == qtc.QEvent.Type.Show and isinstance(a0, qtw.QSplitter):
            total = sum(a0.sizes())
            if total > 0:
                # the details just tall enough for their controls and two rows of the details table; the
                # list takes the rest (but keeps its two-row minimum)
                listing = a0.widget(0)
                floor = listing.minimumHeight() if listing is not None else 0
                details = min(detailsHeight(self.win), max(total - floor, 0))
                a0.setSizes([total - details, details])
                a0.removeEventFilter(self)
        return False


def detailsHeight(self) -> int:
    """Height of the Custom Detectors details pane with its table showing the header and two rows."""
    table = self.CDDTable
    rows = table.horizontalHeader().sizeHint().height() + 2 * table.verticalHeader().defaultSectionSize() \
        + 2 * table.frameWidth()
    lay = self.CDDetails.layout()
    m = lay.contentsMargins()
    heights = []
    for k in range(lay.count()):
        item = lay.itemAt(k)
        if item is None:
            continue
        w = item.widget()
        heights.append(rows if w is table else item.sizeHint().height())
    return m.top() + m.bottom() + sum(heights) + lay.spacing() * max(len(heights) - 1, 0)


class _CornerPin(qtc.QObject):
    """Keeps *button* a fixed distance from the top-right corner of *parent* as it is resized."""

    def __init__(self, parent: qtw.QWidget, button: qtw.QWidget, margin: int = 6, top: int = 10):
        super().__init__(parent)
        self.parent_, self.button, self.margin, self.top = parent, button, margin, top
        parent.installEventFilter(self)
        self.place()

    def place(self) -> None:
        b = self.button
        b.move(max(0, self.parent_.width() - b.width() - self.margin), self.top)
        b.raise_()

    def eventFilter(self, a0, a1):
        if a1 is not None and a1.type() in (qtc.QEvent.Type.Resize, qtc.QEvent.Type.Show):
            self.place()
        return False


def _pinHistogramLog(self) -> None:
    """The histogram's "log" button sits at the top-right of the histogram whatever the window's width
    (the .ui form placed it at a fixed x for one width)."""
    sw = self.SettingsWindow
    sw.histLogPin = _CornerPin(sw.HistAxes, sw.HistLog)


def compactWindows(self) -> None:
    """Default widths: each window as narrow as its contents allow at the running font and display scale
    (the .ui forms' widths were drawn at one font and scale).  Heights are not touched."""
    from ..gui import sizing
    if getattr(self, "debug", False):
        import sys
        print(sizing.describeDisplay(qtw.QApplication.instance()), file=sys.stderr, flush=True)
    _compactSettings(self)
    _compactImport(self)
    sizing.releaseWidth(self.SaveWindow)
    sizing.sizeTo(self.SaveWindow, sizing.layoutWidth(self.SaveWindow))
    sizing.sizeTo(self, mainWidth(self))


def mainWidth(self) -> int:
    """The main window's narrowest width: its widest row of controls (the real-space ROI row, or a mode page,
    whichever needs more), or the toolbar, plus the margins around them."""
    from ..gui import sizing
    central = self.centralWidget()
    central.ensurePolished()
    grid = self.Quant4D_FigGrid
    m_grid, m_central = grid.contentsMargins(), central.layout().contentsMargins()
    extra = m_grid.left() + m_grid.right() + m_central.left() + m_central.right()
    rows = [self.DiffractionDetrTabGroup.minimumSizeHint().width(),
            self.RealSpacePanelGrid.parentWidget().minimumSizeHint().width()]
    shown = self.DetrModeAction.isVisible()             # the selector is hidden until a dataset is loaded:
    self.DetrModeAction.setVisible(True)                # the toolbar must still have room for it
    toolbar = self.toolBar.sizeHint().width()
    self.DetrModeAction.setVisible(shown)
    return max(max(rows) + extra, toolbar, sizing.layoutWidth(self))


def _compactSettings(self) -> None:
    """Settings: the four-column grid of image-window buttons sets the width, with every button as wide as
    the widest ("Wheel", icon and text); the other controls on the Windows tab are made narrow enough to fit
    in the same width."""
    from ..gui import sizing
    sw = self.SettingsWindow
    sizing.equalMinimumWidth(sw.ShowImageWindowsBox.findChildren(qtw.QPushButton))
    segments = (sw.WindowResizeDiffractionButton, sw.WindowResizeRealButton)
    sizing.equalMinimumWidth(segments)
    # bandpass limits: the number and its arrows, not the widest possible text
    for spin in (sw.BandpassFilterLow, sw.BandpassFilterHigh):
        fm = spin.fontMetrics()
        spin.setMinimumWidth(fm.horizontalAdvance("100.00") + 28)
        policy = spin.sizePolicy()
        policy.setHorizontalPolicy(qtw.QSizePolicy.Policy.Ignored)
        spin.setSizePolicy(policy)
    sizing.releaseWidth(sw)
    tabs = sw.SettingsTabGroup
    margins = sw.layout().contentsMargins() if sw.layout() is not None else qtc.QMargins()
    width = tabs.minimumSizeHint().width() + margins.left() + margins.right()
    sw.setMinimumWidth(width)                       # narrower would clip the buttons
    sizing.sizeTo(sw, width)


def _compactImport(self) -> None:
    """Import: the GPU list is as wide as a short label ("No GPU found."); a long GPU name is cut off in the
    box and shown in full in the drop-down list."""
    from ..gui import sizing
    iw = self.ImportWindow
    sizing.compactCombo(iw.ImpGPU, 12)
    iw.ImpGPU.setToolTip(iw.ImpGPU.toolTip() or "GPU used for the calculations")
    sizing.releaseWidth(iw)
    sizing.sizeTo(iw, sizing.layoutWidth(iw))


def _realSpaceRow(self) -> None:
    """Real-space controls on one row: ROI shape, the point ROI's frame X / Y, invert and mask window."""
    grid = self.RealSpacePanelGrid
    widgets = [self.RealROIShapeLabel, self.RealROIShape, self.FrameXLabel, self.FrameX,
               self.FrameYLabel, self.FrameY, self.RealROIInvert, self.ShowRealMaskWdw]
    old_row = self.FrameHGrid
    for w in widgets + [self.FrameLabel]:
        grid.removeWidget(w)
        old_row.removeWidget(w)
    grid.removeItem(old_row)
    self.FrameLabel.hide()                          # "Frame X" says it on one label
    row = qtw.QHBoxLayout()
    row.setObjectName("RealSpaceRow")
    for w in widgets:
        row.addWidget(w, 1 if w is self.RealROIShape else 0)
        if w is self.RealROIShape:
            row.addSpacing(8)
    grid.addLayout(row, 0, 0, 1, 4)
    self.FrameXLabel.setText("Frame X")
    for label in (self.FrameXLabel, self.FrameYLabel):          # the form fixed them at 24 px (for "X")
        label.setMinimumWidth(0)
        label.setMaximumWidth(16777215)
    # narrow enough that the row fits the window's usual width: the list as wide as its longest item
    # ("Draw Polygon"; more when the window is wider), the frame fields four digits
    combo = self.RealROIShape
    combo.setMinimumWidth(combo.fontMetrics().horizontalAdvance("Draw Polygon") + 36)
    policy = combo.sizePolicy()
    policy.setHorizontalPolicy(qtw.QSizePolicy.Policy.Ignored)
    combo.setSizePolicy(policy)
    self.RealROIShapeLabel.setText("ROI")          # the list names the shapes
    for spin in (self.FrameX, self.FrameY):
        spin.setMinimumWidth(spin.fontMetrics().horizontalAdvance("8888") + 26)
        spin.setMaximumWidth(spin.minimumWidth() + 10)


# Import Preview picker: button name -> (row, column) of the frame it previews in the scan
PREVIEW_PICKER = {"PvTL": (0, 0), "PvTC": (0, 1), "PvTR": (0, 2),
                  "PvCL": (1, 0), "PvCC": (1, 1), "PvCR": (1, 2),
                  "PvBL": (2, 0), "PvBC": (2, 1), "PvBR": (2, 2)}


def pickerIcon(row: int, col: int, size: int = 22):
    """A scan outline with a dot where the previewed frame sits (top-left, centre, ...)."""
    from PyQt5 import QtCore as qtc
    from PyQt5 import QtGui as qtg
    from ..gui.theme import tokens
    t = tokens()
    ratio = 2.0                                     # drawn at 2x so it stays sharp with high-DPI scaling
    pm = qtg.QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(qtc.Qt.GlobalColor.transparent)
    p = qtg.QPainter(pm)
    p.setRenderHint(qtg.QPainter.RenderHint.Antialiasing)
    p.setPen(qtg.QPen(qtg.QColor(t["ink_muted"]), 1.2))
    p.setBrush(qtc.Qt.BrushStyle.NoBrush)
    inset = 2.5
    p.drawRoundedRect(qtc.QRectF(inset, inset, size - 2 * inset, size - 2 * inset), 2.5, 2.5)
    step = (size - 2 * inset - 9) / 2               # three evenly spaced positions inside the outline
    cx = inset + 4.5 + col * step
    cy = inset + 4.5 + row * step
    p.setPen(qtc.Qt.PenStyle.NoPen)
    p.setBrush(qtg.QColor(t["ink"]))
    p.drawEllipse(qtc.QPointF(cx, cy), 2.6, 2.6)
    p.end()
    return qtg.QIcon(pm)


def _previewPickerIcons(self) -> None:
    # the icon fills the button and the button draws no outline of its own, as in MATLAB;
    # hover and press still show a faint background
    from PyQt5 import QtCore as qtc
    for name, (row, col) in PREVIEW_PICKER.items():
        button = getattr(self, name)
        size = button.maximumWidth()
        button.setIcon(pickerIcon(row, col, size))
        button.setIconSize(qtc.QSize(size, size))
        button.setFlat(True)
        button.setStyleSheet("QPushButton{border:none;background:transparent;padding:0}"
                             "QPushButton:hover{background:rgba(127,127,127,0.12)}"
                             "QPushButton:pressed{background:rgba(127,127,127,0.25)}")


def _naturalHeight(page: qtw.QWidget) -> int:
    """Height *page* needs with every section shown (CoM and DPC sections are hidden in some modes),
    from its layout's margins, spacing and its items' size hints; spacers count as zero."""
    lay = page.layout()
    if lay is None:
        return page.sizeHint().height()
    if not isinstance(lay, qtw.QBoxLayout):          # a grid: its cells are not stacked rows
        return lay.minimumSize().height()
    m = lay.contentsMargins()
    heights = []
    for k in range(lay.count()):
        it = lay.itemAt(k)
        if it is None or it.spacerItem() is not None:
            continue
        w, sub = it.widget(), it.layout()
        if w is not None:
            w.ensurePolished()
            heights.append(w.sizeHint().height())
        elif sub is not None:
            heights.append(sub.sizeHint().height())
    spacing = max(lay.spacing(), 0)
    return m.top() + m.bottom() + sum(heights) + spacing * max(len(heights) - 1, 0)


def _fixPageHeight(self) -> None:
    stack = self.DiffractionDetrTabGroup
    for k in range(stack.count()):                  # sections carry their own title margins
        lay = stack.widget(k).layout()
        if lay is not None:
            m = lay.contentsMargins()
            lay.setContentsMargins(m.left(), 0, m.right(), 0)
    pages = [getattr(self, name) for name in COMMON_PAGES]
    # at least the tallest common page, so the window has one height in every mode; when the user makes
    # the window taller the pages take the extra height (the Custom Detectors list grows, the other
    # pages keep their controls at the top) and the real-space controls stay at the bottom
    stack.setMinimumHeight(max(_naturalHeight(p) for p in pages))
    stack.setSizePolicy(stack.sizePolicy().horizontalPolicy(), qtw.QSizePolicy.Policy.Expanding)
    grid = self.Quant4D_FigGrid
    grid.setRowStretch(grid.getItemPosition(grid.indexOf(stack))[0], 1)


def _shareHeight(self) -> None:
    """Spare height goes to the empty state before a dataset is loaded and to the mode pages after."""
    central = self.centralWidget().layout()
    if isinstance(central, qtw.QBoxLayout):
        central.setStretchFactor(self.Quant4D_FigGrid, 1 if self.DiffractionDetrTabGroup.isVisibleTo(self) else 0)


def matchSettingsHeight(self) -> None:
    """The main window as tall as the Settings window (both are top-level windows with the same frame, so
    equal client heights give equal frames), or its own contents' height if taller.  Never shrinks it."""
    target = max(self.SettingsWindow.height(), self.minimumSizeHint().height(), self.height())
    self.resize(self.width(), target)


def fitWindowHeight(self) -> None:
    """After the first import, the main window as tall as the Settings window beside it (or its contents'
    compact height, if taller); later imports only grow it if needed, so a height the user chose is
    kept.  The width is kept."""
    stack = self.DiffractionDetrTabGroup
    stack.setMaximumHeight(stack.minimumHeight())     # the compact height: pages at their minimum
    self.centralWidget().layout().activate()
    hint = self.sizeHint().height()
    stack.setMaximumHeight(16777215)                  # QWIDGETSIZE_MAX: free to grow again
    hint = max(hint, self.height())                   # never shrinks: a height the user chose is kept
    if not getattr(self, "_heightFitted", False):     # first import: at least the Settings window's height
        sw = self.SettingsWindow
        own_frame = self.frameGeometry().height() - self.height()
        hint = max(hint, sw.frameGeometry().height() - own_frame)
    self._heightFitted = True
    self.resize(self.width(), hint)


def _device(self) -> str:
    gpu = getattr(self.D, "GPU", None)
    if gpu is None:
        return "CPU"
    names = getattr(self.C, "GPUname", None) or []
    if isinstance(gpu, int) and 0 <= gpu < len(names):
        return f"GPU: {names[gpu]}"
    return f"GPU {gpu}"


def updateStatusSummary(self) -> None:
    d = self.D
    if self.Data is None:
        self.StatusSummary.setText("")
        self.StatusSummary.setToolTip("")
        return
    parts = [f"{int(d.NFrX)} × {int(d.NFrY)} scan", f"{int(d.NPxX)} × {int(d.NPxY)} px"]
    est = float(getattr(d, "EstMem", 0) or 0)
    if est > 0:
        parts.append(f"{est / 2**30:.2f} GiB")
    text = (f"{d.fileName}: " if getattr(d, "fileName", "") else "") + ", ".join(parts) + f", {_device(self)}"
    tip = f"{getattr(d, 'mem', '')}\n{getattr(d, 'filePath', '') or ''}".strip()
    from .beam_fit import following  # noqa: E402
    if following(self) is not None:             # first: a long text is cut off at its end
        text = "Beam position fitted.  " + text
        tip = "The detectors follow the transmitted beam over the scan (Alignment mode: Fit beam position)\n" + tip
    self.StatusSummary.setText(text)
    self.StatusSummary.setToolTip(tip)
