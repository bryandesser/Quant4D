"""Main-window chrome and sizing that the .ui file cannot express.

* :func:`buildChrome` (after ``setupUi``, before ``startupFcn``) creates the detector-mode selector in
  the toolbar, the dataset summary and the busy indicator in the status bar, and a stretch under the
  controls so spare window height collects at the bottom.
* :func:`finishLayout` (after ``startupFcn``) moves the Settings window's calculation-policy selector
  into the toolbar beside *Update Images* and fixes the mode-page height to the tallest common mode;
  Custom Detectors scrolls inside that height.
* :func:`updateStatusSummary` writes the loaded dataset's summary into the status bar.

Object names stay as before (``DetrMode``, ``progressBarPanel``, ``progressBar``,
``SettingsWindow.CalcPolicy``), so the callbacks that use them are unchanged.  A widget in a toolbar is
shown and hidden through its action: ``DetrModeAction`` and ``CalcPolicyAction``.
"""
from __future__ import annotations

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
    tb.addSeparator()
    self.DetrModeAction = tb.addWidget(self.DetrMode)

    # status bar: dataset summary on the left, busy indicator on the right
    # the .ui names its status bar "statusBar", which shadows QMainWindow.statusBar()
    status = self.statusBar if isinstance(self.statusBar, qtw.QStatusBar) else self.statusBar()
    self.StatusSummary = qtw.QLabel()
    self.StatusSummary.setObjectName("StatusSummary")
    self.StatusSummary.setText("No dataset loaded")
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

    # spare height goes below the controls, not between them
    central = self.centralWidget().layout()
    if isinstance(central, qtw.QBoxLayout):
        central.addStretch(1)


def finishLayout(self) -> None:
    _placeCalcPolicy(self)
    _previewPickerIcons(self)
    _settingsLayout(self)
    _fixPageHeight(self)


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

    # dataset options: File > Dataset (the Misc tab's buttons stay as the controls the callbacks know)
    menu = qtw.QMenu("Dataset", self)
    menu.setObjectName("menuDataset")
    for name, text in (("SwapByteOrder", "Swap Byte Order"), ("SwapDfrnXY", "Swap Diffraction X/Y"),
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
    sw.WindowResizeDfrnButton.clicked.connect(lambda *_: stack.setCurrentWidget(sw.DfrnWindowTab))
    sw.WindowResizeRealButton.clicked.connect(lambda *_: stack.setCurrentWidget(sw.RealWindowTab))
    stack.currentChanged.connect(lambda *_: (stack.currentWidget() is sw.DfrnWindowTab
                                             and sw.WindowResizeDfrnButton.setChecked(True))
                                 or (stack.currentWidget() is sw.RealWindowTab
                                     and sw.WindowResizeRealButton.setChecked(True)))

    # image-window toggles: checked while their window is shown
    for btn in sw.ShowImageWindowsBox.findChildren(qtw.QPushButton):
        fig = self.Fig.get(btn.accessibleName()) if hasattr(self.Fig, "get") else None
        if fig is not None and btn.isCheckable():
            fig.settingsButton = btn
            btn.setChecked(fig.isVisible())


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
    for name, (row, col) in PREVIEW_PICKER.items():
        getattr(self, name).setIcon(pickerIcon(row, col))


def _placeCalcPolicy(self) -> None:
    from .menus import POLICY_HELP
    sw = self.SettingsWindow
    combo = sw.CalcPolicy
    actions = self.toolBar.actions()
    i = actions.index(self.UpdateImages)
    before = actions[i + 1] if i + 1 < len(actions) else None
    combo.setParent(None)
    combo.setToolTip(POLICY_HELP)
    self.CalcPolicyAction = self.toolBar.insertWidget(before, combo) if before is not None \
        else self.toolBar.addWidget(combo)
    for leftover in (sw.CalcPolicyLabel, sw.LiveUpdateImageIcon):     # the Misc tab goes in Phase 3
        leftover.hide()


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
    stack = self.DfrnDetrTabGroup
    for k in range(stack.count()):                  # sections carry their own title margins
        lay = stack.widget(k).layout()
        if lay is not None:
            m = lay.contentsMargins()
            lay.setContentsMargins(m.left(), 0, m.right(), 0)
    pages = [getattr(self, name) for name in COMMON_PAGES]
    stack.setFixedHeight(max(_naturalHeight(p) for p in pages))


def fitWindowHeight(self) -> None:
    """Shrink or grow the main window to its contents' height, keeping its width."""
    self.centralWidget().layout().activate()
    self.resize(self.width(), self.sizeHint().height())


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
        self.StatusSummary.setText("No dataset loaded")
        self.StatusSummary.setToolTip("")
        return
    parts = [f"{int(d.NFrX)} × {int(d.NFrY)} scan", f"{int(d.NPxX)} × {int(d.NPxY)} px"]
    est = float(getattr(d, "EstMem", 0) or 0)
    if est > 0:
        parts.append(f"{est / 2**30:.2f} GiB")
    text = (f"{d.fileName}: " if getattr(d, "fileName", "") else "") + ", ".join(parts) + f", {_device(self)}"
    self.StatusSummary.setText(text)
    self.StatusSummary.setToolTip(f"{getattr(d, 'mem', '')}\n{getattr(d, 'filePath', '') or ''}".strip())
