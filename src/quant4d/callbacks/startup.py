"""App startup, slot/signal wiring, window enable, layout helpers."""
import sys
import traceback
import psutil
import numpy as np
try:
    import torch
except (ImportError, OSError):      # missing, or installed but its DLLs will not load (Windows)
    class _TorchStub:
        class cuda:
            @staticmethod
            def is_available(): return False

            @staticmethod
            def device_count(): return 0

            @staticmethod
            def get_device_properties(i):
                raise RuntimeError("torch not installed; install quant4d[gpu]")

            @staticmethod
            def get_device_name(i):
                raise RuntimeError("torch not installed; install quant4d[gpu]")

        @staticmethod
        def device(x): return x
    torch = _TorchStub()  # type: ignore[assignment]
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *
from ..annotationsClasses.interactiveCircle import InteractiveCircle
from ..annotationsClasses.interactiveAnnulus import InteractiveAnnulus
from ..annotationsClasses.interactivePoint import InteractivePoint
from multiprocessing.pool import ThreadPool
# Deferred cross-module imports (safe: startup is itself only loaded lazily)
from .plotting import displayCallbacks, sliderReleased, updateImagesCallbacks  # noqa: E402
from .detector import detectorModeCallbacks, detrCoordCallbacks  # noqa: E402
from .annularDetectorCallbacks import annularDetectorCallbacks  # noqa: E402
from .importCallbacks import cancelImport, importCallbacks  # noqa: E402
from .import_io import importSelectFile, importBoxInput, importFileType, importVoltageChanged, axisOrderChanged  # noqa: E402
from .window_manager import (  # noqa: E402
    resizeWindowCallbacks, showAllWindows, hideAllWindows, showWindowCallbacks,
)
from .datasetOptCallbacks import datasetOptCallbacks  # noqa: E402
from .alignment import moveTransBeam, transBeamCallbacks  # noqa: E402
from .previewCallbacks import previewCallbacks  # noqa: E402
from .virtualApertureCallbacks import virtualApertureCallbacks  # noqa: E402
from .customDetectorCallbacks import connectCustomDetector  # noqa: E402
from .axis_direction import connectAxisDirection  # noqa: E402
from .menus import connectMenus  # noqa: E402
from .realSpaceROICallbacks import connectPatternCombine, connectROIDelete, realSpaceROICallbacks  # noqa: E402
from .signals import signals_blocked  # noqa: E402
from .window_manager import enableWindows  # noqa: E402,F401  (moved; re-exported)


def unlockScanDir(self):
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    if self.ScanDirUnlock.isChecked():
        self.ScanDirUnlock.setIcon(self.unlock)
    else:
        self.ScanDirUnlock.setIcon(self.lock)


def slotsSignals(self):
    # debug
    self.enableAllUIs.triggered.connect(lambda: enableWindows(self, True))

    # resize window callabcks
    self.SettingsWindow.WdwSetDiffraction.clicked.connect(lambda: resizeWindowCallbacks(self))
    self.SettingsWindow.WdwSetAllDiffraction.clicked.connect(lambda: resizeWindowCallbacks(self))
    self.SettingsWindow.WdwSetReal.clicked.connect(lambda: resizeWindowCallbacks(self))
    self.SettingsWindow.WdwSetAllReal.clicked.connect(lambda: resizeWindowCallbacks(self))

    # change lock/unlock icon when clicked
    self.ScanDirUnlock.clicked.connect(lambda: unlockScanDir(self))

    # Import window slots/signals
    self.ShowImportWdw.triggered.connect(lambda: importCallbacks(self))
    self.ImportWindow.ImportCancelButton.clicked.connect(lambda: importCallbacks(self))
    self.ImportWindow.xEvent.connect(lambda: (self.ShowImportWdw.setChecked(False), cancelImport(self)))  # X / Esc = Cancel
    self.ImportWindow.ImpFileSelect.clicked.connect(
        lambda: importSelectFile(self, source=self.ImportWindow.ImpFileSelect))
    # a path typed or pasted into the field is read when editing finishes (Enter or focus change)
    self.ImportWindow.ImpFilePath.editingFinished.connect(
        lambda: importSelectFile(self, source=self.ImportWindow.ImpFilePath))
    self.ImportWindow.ImportDataButton.clicked.connect(lambda: importCallbacks(self))
    self.ImportWindow.ImpKeepP.clicked.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpGPU.currentIndexChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpFrPart.clicked.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpPxPart.clicked.connect(lambda: importBoxInput(self))
    self.ImportWindow.IFrD.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.IFrY1.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.INFrX.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.IFrX1.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.INFrY.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.IPxD.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.INPxY.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.IPxY1.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.INPxX.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.IPxX1.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.DNFrY.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.DNFrX.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.DNPxY.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.DNPxX.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpByteOrder.currentIndexChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpDataType.currentIndexChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.DataOffset.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.FrFoot.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.FrHead.valueChanged.connect(lambda: importBoxInput(self))
    self.ImportWindow.ImpSubImg.currentIndexChanged.connect(
        lambda: importFileType(self, self.ImportWindow.ImpSubImg))
    self.ImportWindow.ImpAccVolt.valueChanged.connect(lambda *_: importVoltageChanged(self))
    self.ImportWindow.ImpAxisOrder.currentIndexChanged.connect(lambda: axisOrderChanged(self))

    # save window slots/signals
    self.SaveWindow.SaveImgSelectAll.clicked.connect(
        lambda isChecked: self.SaveWindow.SaveImgList.selectAll() if isChecked else self.SaveWindow.SaveImgList.clearSelection())
    from .save_export import connectSaveWindow  # noqa: E402
    connectSaveWindow(self)
    connectCustomDetector(self)   # Custom Detector tab and Math → Evaluate
    from .window_groups import connectWindowGroups  # noqa: E402
    connectWindowGroups(self)     # Settings > Windows: Group into tabs (with tear-off)
    from .scale_bar import connectScaleBars  # noqa: E402
    connectScaleBars(self)        # Settings > Windows: Scale bar (diffraction / real space)
    from .scan_step import connectScanStep  # noqa: E402
    connectScanStep(self)         # Scan Step: Import window (file) and Settings > Windows > Real-space (loaded data)
    from .window_groups import matchWindowTabs  # noqa: E402
    matchWindowTabs(self)         # Settings > Windows: identical Diffraction / Real-space columns (after the dropdowns fill)
    from .py4dstem_bridge import connectPy4DSTEM  # noqa: E402
    connectPy4DSTEM(self)         # File > Open with py4DSTEM Reader... (only with py4DSTEM installed)
    from .line_scan import connectLineScan  # noqa: E402
    connectLineScan(self)         # one-position-wide real-space images as line plots (series, 1-D scans)
    connectROIDelete(self)
    from .customDetectorCallbacks import connectDeleteKey  # noqa: E402
    connectDeleteKey(self)        # Delete removes the selected custom mask
    from .file_drop import installFileDrop  # noqa: E402
    installFileDrop(self)         # drop a dataset file on any window to open it in the Import window
    from .select_on_focus import installSelectOnFocus  # noqa: E402
    installSelectOnFocus(self)    # clicking into a number field selects it: typing replaces the value
    connectAxisDirection(self)    # Settings: reverse X/Y, rotate view, axis-direction arrows
    connectMenus(self)            # menu-bar actions and help icons
    from .recent_files import connectRecentMenu  # noqa: E402
    connectRecentMenu(self)       # File > Open Recent
    from .shortcuts import connectShortcutsMenu  # noqa: E402
    connectShortcutsMenu(self)    # Help > Keyboard Shortcuts
    from .readout import installReadout  # noqa: E402
    installReadout(self)          # calibrated cursor readout (mrad / scan step) in the image windows
    from .session import connectSessionMenu  # noqa: E402
    connectSessionMenu(self)      # File > Open Session / Save Session / Restore Autosaved Session
    from .layouts import connectLayoutsMenu  # noqa: E402
    connectLayoutsMenu(self)      # Window > Layouts
    from .undo import connectUndo  # noqa: E402
    connectUndo(self)             # Edit > Undo / Redo
    from .figure_export import connectFigureExport  # noqa: E402
    connectFigureExport(self)     # Save window: overlays, annotated format, figure panels
    from .batch import connectBatchMenu  # noqa: E402
    connectBatchMenu(self)        # File > Batch Process
    connectPatternCombine(self)   # diffraction window: how a region's patterns are combined
    from .view_zoom import connectZoom  # noqa: E402
    connectZoom(self)             # wheel/keys zoom, Home, one view per space
    from .fft_tools import connectFFTShortcut  # noqa: E402
    connectFFTShortcut(self)      # Ctrl+F: FFT of a region of the focused image
    from .profile_tools import connectProfileShortcut  # noqa: E402
    connectProfileShortcut(self)  # Ctrl+L: a line profile on the focused image
    from .plotting import connectHistogramReset  # noqa: E402
    connectHistogramReset(self)   # double-click the histogram: default brightness/contrast/gamma
    from .alignment import connectBeamPick  # noqa: E402
    connectBeamPick(self)         # Alignment mode: double-click a disk to make it the transmitted beam

    # Tooltips also when the window is not the active one (Qt shows them only in the active window,
    # yet hovering highlights buttons in any window, which made the missing tooltip look like a bug)
    for window in [self, self.SettingsWindow, self.ImportWindow, self.SaveWindow] + \
            [self.Fig[id] for id in self.G.ImgID if self.Fig[id] is not None]:
        window.setAttribute(qtc.Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)

    # menu action slots/signals: show/hide an image window (QWidget.show takes no argument: passing
    # the checked state raised a TypeError).  The action's tick follows the window (guiClass).
    from .window_manager import setWindowShown  # noqa: E402
    for action, id in ((self.actionShow_Diffraction_Pattern, "Diffraction"), (self.actionShow_Diffraction_Mask, "DiffractionMask"),
                       (self.actionShow_Real_Space_Image, "Real"), (self.actionShow_Real_Space_Mask, "RealMask"),
                       (self.actionShow_Center_of_Mass_Magnitude_CoM, "CoMMag"),
                       (self.actionShow_Center_of_Mass_X, "CoMX"), (self.actionShow_Center_of_Mass_Y, "CoMY"),
                       (self.actionShow_Colorwheel, "ColorWheel"),
                       (self.actionShow_Differential_Center_of_Mass_dCoM, "dCoM"),
                       (self.actionShow_Integrated_Center_of_Mass_iCoM, "iCoM"),
                       (self.actionShow_Phase_Magnitude, "CoMPhMag"), (self.actionShow_Phase_Vector_Image, "CoMPh")):
        action.setCheckable(True)
        self.Fig[id].menuAction = action
        action.triggered.connect(lambda checked, _id=id: setWindowShown(self, _id, checked))
    self.actionShow_All_Windows.triggered.connect(lambda: showAllWindows(self))
    self.actionHide_All_Windows.triggered.connect(lambda: hideAllWindows(self))
    # the toolbar's Preferences button shows whether the window is open: ticked while it is, click to close
    self.ShowSettingsWdw.setCheckable(True)
    button = self.toolBar.widgetForAction(self.ShowSettingsWdw)
    if button is not None:
        button.setProperty("role", "state")
    self.ShowSettingsWdw.triggered.connect(lambda checked: toggleSettingsWindow(self, checked))
    self._settingsWatcher = _WindowShownWatcher(self.SettingsWindow, self.ShowSettingsWdw)
    from .window_manager import keepOnScreen  # noqa: E402
    self.ShowSaveWdw.triggered.connect(lambda: keepOnScreen(self, self.SaveWindow))   # title bar on screen
    self.ShowSaveWdw.triggered.connect(lambda: self.SaveWindow.show())
    self.ShowSaveWdw.triggered.connect(lambda: self.SaveWindow.activateWindow())

    self.DetrMode.currentIndexChanged.connect(lambda: detectorModeCallbacks(self))

    # dataset options (i.e. swap Rxy, swap Kxy, and swap endianness)
    self.SettingsWindow.SwapDiffractionXY.clicked.connect(lambda: datasetOptCallbacks(self))
    self.SettingsWindow.SwapRealXY.clicked.connect(lambda: datasetOptCallbacks(self))
    self.SettingsWindow.SwapByteOrder.clicked.connect(lambda: datasetOptCallbacks(self))

    # show window buttons
    self.SettingsWindow.ShowDiffractionWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowRealMaskWdw_2.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowColorWheelWdw_2.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowDiffractionMaskWdw_2.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowCoMMagWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowCoMPhWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowCoMPhMagWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowRealWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowCoMXWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowCoMYWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowdCoMWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowiCoMWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.SettingsWindow.ShowImageWdw.clicked.connect(lambda: showWindowCallbacks(self))
    # the mask button beside the opacity slider resets it, like brightness/contrast/gamma
    # (the mask windows open from the Show buttons)
    self.SettingsWindow.DispMaskOpaReset.clicked.connect(lambda: self.SettingsWindow.DispMaskOpa.setValue(0))
    # the main window's show-window buttons had no accessible name, which names the window to show
    # show/hide state buttons: checked (green) while their mask window is open, as in Settings > Windows
    for button, id, tip in ((self.ShowRealMaskWdw, "RealMask", "Show / hide the real-space mask"),
                            (self.ShowDiffractionMaskWdw, "DiffractionMask", "Show / hide the diffraction mask")):
        button.setAccessibleName(id)
        button.setToolTip(tip)
        button.setCheckable(True)
        button.setChecked(self.Fig[id].isVisible())
        self.Fig[id].mainButton = button
    self.ShowRealMaskWdw.clicked.connect(lambda: showWindowCallbacks(self))
    self.ShowDiffractionMaskWdw.clicked.connect(lambda: showWindowCallbacks(self))

    # transmitted beam controls
    self.TBX.valueChanged.connect(lambda: moveTransBeam(self))
    self.TBY.valueChanged.connect(lambda: moveTransBeam(self))
    self.TBR.valueChanged.connect(lambda: moveTransBeam(self))
    self.Alpha.valueChanged.connect(lambda: moveTransBeam(self))
    self.mradPx.valueChanged.connect(lambda: moveTransBeam(self))
    # Settings > Windows > Diffraction: the same scale (mrad/px or 1/Å/px); edits go through mrad/px
    # (recalculating the angle etc.)
    from .alignment import connectDfScale  # noqa: E402
    connectDfScale(self)
    self.TBX_NF.valueChanged.connect(lambda: moveTransBeam(self))
    self.TBY_NF.valueChanged.connect(lambda: moveTransBeam(self))
    self.TBR_NF.valueChanged.connect(lambda: moveTransBeam(self))
    self.TBAutoAlign.clicked.connect(lambda: transBeamCallbacks(self, self.TBAutoAlign))
    self.TBCrossAlign.setCheckable(True)        # on while the two alignment lines are shown
    self.TBCrossAlign.setToolTip("Beam centre at the crossing of two lines: drag their end points onto two "
                                 "Kikuchi lines (drag a line to move it).  Click again to finish.")
    self.TBCrossAlign.clicked.connect(lambda: transBeamCallbacks(self, self.TBCrossAlign))

    # Math formula (CustMod)

    # preview tab on main UI
    self.PvBL.clicked.connect(lambda: previewCallbacks(self))
    self.PvBC.clicked.connect(lambda: previewCallbacks(self))
    self.PvBR.clicked.connect(lambda: previewCallbacks(self))
    self.PvCL.clicked.connect(lambda: previewCallbacks(self))
    self.PvCC.clicked.connect(lambda: previewCallbacks(self))
    self.PvCR.clicked.connect(lambda: previewCallbacks(self))
    self.PvTL.clicked.connect(lambda: previewCallbacks(self))
    self.PvTC.clicked.connect(lambda: previewCallbacks(self))
    self.PvTR.clicked.connect(lambda: previewCallbacks(self))
    self.PvFrX.valueChanged.connect(lambda: previewCallbacks(self))
    self.PvFrY.valueChanged.connect(lambda: previewCallbacks(self))

    # displayCallbacks
    self.UpdateImages.triggered.connect(lambda: updateImagesCallbacks(self))
    self.SettingsWindow.DispVecColor.clicked.connect(lambda: displayCallbacks(self))   # (triggered needs an action)
    self.SettingsWindow.DispVecField.currentIndexChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispCMap.currentIndexChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispCMapInvert.clicked.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispImage.currentIndexChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispLock.clicked.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispBrightness.valueChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispContrast.valueChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispGamma.setSingleStep(0.1 / 3)  # scroll step = 3 single steps
    self.SettingsWindow.DispGamma.setValue(1)
    self.SettingsWindow.DispGamma.valueChanged.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispGammaReset.triggered.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispContrastReset.triggered.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispBrightnessReset.triggered.connect(lambda: displayCallbacks(self))
    self.SettingsWindow.DispMaskOpa.valueChanged.connect(lambda: displayCallbacks(self))
    for w in (self.SettingsWindow.DispMaskOpa, self.SettingsWindow.DispMaskOpa_NF):
        w.setToolTip("Dims the parts of the selected image outside its mask (the detector or real-space ROI). "
                     "No effect where the mask covers everything: Align mode, or the full real-space ROI.")
    for slider in self.findChildren(qtw.QAbstractSlider):            # Reduced policy: update on release
        slider.sliderReleased.connect(lambda: sliderReleased(self))
    self.SettingsWindow.HistLog.clicked.connect(lambda: displayCallbacks(self))

    # reset values, should not be necessary once connected to displayCallbacks #TODO
    self.SettingsWindow.DispBrightnessReset.clicked.connect(lambda: self.SettingsWindow.DispBrightness.setValue(50))
    self.SettingsWindow.DispContrastReset.clicked.connect(lambda: self.SettingsWindow.DispContrast.setValue(50))
    self.SettingsWindow.DispGammaReset.clicked.connect(lambda: self.SettingsWindow.DispGamma.setValue(1))

    # detector slider/numerical field connections
    self.AnnRi.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.AnnRi_NF.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.AnnRo_NF.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.NSeg.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.NRung.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.DetRot_NF.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.DetRot.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.ScanDirUnlock.clicked.connect(lambda: annularDetectorCallbacks(self))
    self.ScanDirYFlip.clicked.connect(lambda: annularDetectorCallbacks(self))
    self.ScanDir_NF.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.ScanDir.valueChanged.connect(lambda: annularDetectorCallbacks(self))
    self.AutoCurl.clicked.connect(lambda: annularDetectorCallbacks(self))
    from .annularDetectorCallbacks import annStepChanged  # noqa: E402
    from .annularDetectorCallbacks import connectBandpass  # noqa: E402
    connectBandpass(self)                            # Settings > Windows: iCoM/dCoM bandpass filter
    from .variables import connectVariables  # noqa: E402
    connectVariables(self)                           # Settings > Info: Show all variables
    self.AnnStep.setKeyboardTracking(False)          # a typed value counts once confirmed (Enter, focus out)
    self.AnnStep.valueChanged.connect(lambda *_: annStepChanged(self))

    # virtual aperture connections
    self.VrApR.valueChanged.connect(lambda: virtualApertureCallbacks(self))
    self.VrApSymm.currentIndexChanged.connect(lambda: virtualApertureCallbacks(self))
    # these two are toggles, but the .ui file does not mark them checkable
    self.VrApInvert.setCheckable(True)
    self.VrApMirror.setCheckable(True)
    self.VrApInvert.clicked.connect(lambda: virtualApertureCallbacks(self))
    self.VrApMirror.clicked.connect(lambda: virtualApertureCallbacks(self))
    self.VrApMirrRot.valueChanged.connect(lambda: virtualApertureCallbacks(self))
    self.VrApMirrRot_NF.valueChanged.connect(lambda: virtualApertureCallbacks(self))
    self.VrApRotCW.clicked.connect(lambda: virtualApertureCallbacks(self))
    for w in (self.VrApX, self.VrApY, self.VrApX_NF, self.VrApY_NF, self.VrApR_NF):
        w.valueChanged.connect(lambda *_: virtualApertureCallbacks(self))
    self.VrApReset.clicked.connect(lambda: virtualApertureCallbacks(self))
    self.VrApRotCCW.clicked.connect(lambda: virtualApertureCallbacks(self))

    # Settings window, units choices
    self.SettingsWindow.DCSys.currentIndexChanged.connect(lambda: detrCoordCallbacks(self))
    self.SettingsWindow.DCPos.currentIndexChanged.connect(lambda: detrCoordCallbacks(self))
    self.SettingsWindow.DCUnit.currentIndexChanged.connect(lambda: detrCoordCallbacks(self))
    self.RealROIShape.currentIndexChanged.connect(lambda: realSpaceROICallbacks(self))
    self.FrameX.valueChanged.connect(lambda: realSpaceROICallbacks(self))
    self.FrameY.valueChanged.connect(lambda: realSpaceROICallbacks(self))
    self.RealROIInvert.clicked.connect(lambda: realSpaceROICallbacks(self))


class _WindowShownWatcher(qtc.QObject):
    """Keeps *action* ticked exactly while *window* is shown (however it was opened or closed)."""

    def __init__(self, window, action):
        super().__init__(window)
        self._action = action
        window.installEventFilter(self)
        action.setChecked(window.isVisible())

    def eventFilter(self, obj, event):
        if event.type() in (qtc.QEvent.Type.Show, qtc.QEvent.Type.Hide):
            try:
                with signals_blocked(self._action):
                    self._action.setChecked(event.type() == qtc.QEvent.Type.Show)
            except RuntimeError:        # the action is already deleted (the window is closing with the app)
                pass
        return False


def toggleSettingsWindow(self, checked: bool) -> None:
    """Preferences: show the Settings window, or hide it when the (ticked) button is clicked again."""
    if checked:
        self.SettingsWindow.show()
        self.SettingsWindow.activateWindow()
    else:
        self.SettingsWindow.hide()


def _unitInside(line_edit, text: str) -> None:
    """Show *text* (a unit) at the right end of *line_edit*, inside it, as a spin box suffix does."""
    label = qtw.QLabel(text, line_edit)
    label.setAttribute(qtc.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    label.setStyleSheet("background: transparent;")
    layout = qtw.QHBoxLayout(line_edit)
    layout.setContentsMargins(0, 0, 5, 0)
    layout.addStretch(1)
    layout.addWidget(label)
    line_edit.setTextMargins(0, 0, label.sizeHint().width() + 8, 0)


def _windowSizePage(sw, space: str) -> None:
    """Lay out one page of Settings > Windows > Window size and orientation as the MATLAB app does:
    the axis buttons (square, faint accent while ticked) and the rotation, then W and H with Set and
    Set all, then the scale bar and grouping, then the scale (diffraction) or scan step (real space)."""
    grid = sw.DiffractionWindowGrid if space == "Diffraction" else sw.RealWindowGrid
    if getattr(grid, "_matlabLayout", False):
        return
    while grid.count():                                  # empty the grid (the widgets stay on the page)
        item = grid.takeAt(0)
        inner = item.layout() if item is not None else None
        if inner is not None:
            while inner.count():
                inner.takeAt(0)
            inner.setParent(None)

    def line(*items):
        box = qtw.QHBoxLayout()
        box.setSpacing(4)
        for item in items:
            if item is None:
                box.addStretch(1)
            else:
                box.addWidget(item)
        return box

    buttons = [getattr(sw, name) for name in (f"Show{space}Axes", f"RvsX{space}", f"RvsY{space}")]
    for button in buttons:                  # square (icons.sizeSquareButtons), faint accent while ticked
        button.setProperty("role", "state")
        button.style().unpolish(button)
        button.style().polish(button)
    grid.addLayout(line(None, *buttons, None, getattr(sw, f"Rot{space}"), None), 0, 0, 1, 6)

    set_one, set_all = getattr(sw, f"WdwSet{space}"), getattr(sw, f"WdwSetAll{space}")
    set_all.setText("Set all")
    set_all.setToolTip("Set every " + ("diffraction" if space == "Diffraction" else "real-space") + " window to this size")
    for button in (set_one, set_all):         # just wide enough for their text
        button.setMinimumWidth(0)
        button.setFixedWidth(button.fontMetrics().horizontalAdvance(button.text()) + 20)
    for box in (getattr(sw, f"WdwW{space}"), getattr(sw, f"WdwH{space}")):
        box.setMinimumWidth(64)
        box.setSizePolicy(qtw.QSizePolicy.Policy.Preferred, qtw.QSizePolicy.Policy.Fixed)
    for name in (f"WdwW{space}Label", f"WdwH{space}Label"):
        getattr(sw, name).setMaximumWidth(16777215)
    grid.addLayout(line(getattr(sw, f"WdwW{space}Label"), getattr(sw, f"WdwW{space}"),
                        getattr(sw, f"WdwH{space}Label"), getattr(sw, f"WdwH{space}"),
                        None, set_one, set_all), 1, 0, 1, 6)

    grid.addWidget(getattr(sw, f"ScaleBar{space}"), 2, 0, 1, 3)
    grid.addWidget(getattr(sw, f"Group{space}"), 2, 3, 1, 3)
    label, value, units = ((sw.DfScaleLabel, sw.DfScale, sw.DfScaleUnits) if space == "Diffraction"
                           else (sw.RsStepLabel, sw.RsStep, sw.RsUnits))
    grid.addWidget(label, 3, 0, 1, 2)
    grid.addWidget(value, 3, 2, 1, 2)
    grid.addWidget(units, 3, 4, 1, 2)
    grid._matlabLayout = True


def startupFcn(self):
    from .guiClass import ImageWindow, SettingsWindow, SaveWindow, ImportWindow

    def getGPU(self):
        self.ImportWindow.ImpGPU.clear()
        self.C.nGPU = 0
        self.C.GPUmem = []
        self.C.GPUname = []

        # Check if CUDA capable GPU is available for acceleration
        self.C.nGPU = torch.cuda.device_count()

        # Find GPU devices and turn on/off GPU support;
        # self.ImportWindow.ImgGPU.currentData() = None is always "GPU off"
        if self.C.nGPU == 0:  # no GPU devices (or no CUDA-enabled torch)
            self.ImportWindow.ImpGPU.addItem('No GPU found.', None)   # None = CPU (it was device 0)
            self.ImportWindow.ImpGPU.setToolTip("No CUDA GPU found. GPU acceleration needs PyTorch with CUDA "
                                                "(pip install quant4d[gpu]).")
        else:  # 1 or more devices found
            maxmem = 0
            for i in np.arange(0, self.C.nGPU):
                self.C.GPUmem.append(torch.cuda.get_device_properties(i).total_memory)
                self.C.GPUname.append(torch.cuda.get_device_name(i))
                self.ImportWindow.ImpGPU.addItem(f"{self.C.GPUname[i]} {self.C.GPUmem[i] / 1024**3:.1f} GiB",
                                                 int(i))     # name and memory; the data is a plain int for torch.device
                # Select GPU with max memory
                if self.C.GPUmem[i] > maxmem:
                    maxmem = self.C.GPUmem[i]
                    self.ImportWindow.ImpGPU.setCurrentIndex(i)
            self.ImportWindow.ImpGPU.addItem('GPU off', None)

    # Function to Check usable system memory and make sure the file will fit
    def getMem(self):
        mem = psutil.virtual_memory()
        self.C.MemTot = mem.total
        self.C.MemFree = mem.available

    # Function to get pixels in each monitor
    def checkMonitors(self):
        self.C.ScreenSize = qtw.QDesktopWidget().availableGeometry().getRect()
        for i in range(qtw.QDesktopWidget().screenCount()):
            self.C.MonitorPositions.append(qtw.QDesktopWidget().screenGeometry(i).getRect())

        # monitor size
        desktop = qtw.QApplication.desktop()
        assert desktop is not None, "checkMonitors needs a QApplication"
        self.C.monitorWidth = desktop.screenGeometry().width()
        self.C.monitorHeight = desktop.screenGeometry().height()

        # toolbar size + any horizontal or vertical offsets due to toolbar
        self.C.hOffset, self.C.vOffset, self.C.toolbarWidth, self.C.toolbarHeight = abs(np.array(
            desktop.screenGeometry().getRect()) - np.array(desktop.availableGeometry().getRect()))

        # establish window decoration sizes with temporary image window
        tmp = ImageWindow("", "", "", "", "", [0, 0, 400, 400])
        self.C.decorPad, self.C.titleHeight = [tmp.geometry().x() - tmp.pos().x(), tmp.geometry().y() - tmp.pos().y()]
        if [self.C.decorPad, self.C.titleHeight] == [0, 0]:  # TODO
            self.C.decorPad = 5
            self.C.titleHeight = 25
        self.C.mplDecor = tmp.decorSize()      # toolbar, status bar and margins around the canvas, measured
        tmp.close()

        # available monitor space
        self.C.monitorAvailWidth = self.C.monitorWidth - self.C.toolbarWidth
        self.C.monitorAvailHeight = self.C.monitorHeight - self.C.toolbarHeight

        # current monitor dpi
        self.C.dpi = self.screen().physicalDotsPerInch()

        # window positioning
        self.C.sz = int(
            np.floor(
                np.minimum(
                    self.C.monitorAvailWidth -
                    4 *
                    self.C.decorPad -
                    2 *
                    self.C.mplDecor.width(),
                    self.C.monitorAvailHeight -
                    2 *
                    self.C.titleHeight -
                    2 *
                    self.C.decorPad -
                    2 *
                    self.C.mplDecor.height())) /
            2)
        self.C.shc = self.C.monitorAvailWidth / 2
        self.C.left = self.C.monitorAvailWidth - self.C.sz + self.C.hOffset - self.C.mplDecor.width()
        self.C.wb0 = self.C.monitorAvailHeight - self.C.sz + self.C.vOffset

        # Set limits/values for image window resize options
        self.SettingsWindow.WdwWDiffraction.setRange(1, self.C.monitorAvailWidth)
        self.SettingsWindow.WdwHDiffraction.setRange(1, self.C.monitorAvailHeight)
        self.SettingsWindow.WdwWReal.setRange(1, self.C.monitorAvailWidth)
        self.SettingsWindow.WdwHReal.setRange(1, self.C.monitorAvailHeight)
        self.SettingsWindow.WdwWDiffraction.setValue(self.C.sz)
        self.SettingsWindow.WdwHDiffraction.setValue(self.C.sz)
        self.SettingsWindow.WdwWReal.setValue(self.C.sz)
        self.SettingsWindow.WdwHReal.setValue(self.C.sz)

    def createImageWindows(self):
        # create figure windows
        self.Fig.Diffraction = ImageWindow("Diffraction",
                                           "Diffraction",
                                           "Diffraction",
                                           "Primary",
                                           "inferno",
                                           [self.C.shc - self.C.sz / 2,
                                            self.C.decorPad + self.C.titleHeight + self.C.vOffset,
                                            self.C.sz + self.C.mplDecor.width(),
                                            self.C.sz + self.C.mplDecor.height()])  # Top-center
        self.Fig.DiffractionMask = ImageWindow("DiffractionMask",
                                               "Diffraction Mask",
                                               "Diffraction",
                                               "Mask",
                                               "gray",
                                               [self.C.shc - self.C.sz / 2,
                                                self.C.sz + 2 * (self.C.decorPad + self.C.titleHeight) + self.C.mplDecor.height() + self.C.vOffset,
                                                self.C.sz + self.C.mplDecor.width(),
                                                self.C.sz + self.C.mplDecor.height()])  # right of Top-center
        self.Fig.iCoM = ImageWindow("iCoM",
                                    "iCoM",
                                    "Real",
                                    "CoM",
                                    "gray",
                                    [self.C.left,
                                     self.C.decorPad + self.C.titleHeight + self.C.vOffset,
                                     self.C.sz + self.C.mplDecor.width(),
                                     self.C.sz + self.C.mplDecor.height()])
        self.Fig.dCoM = ImageWindow("dCoM",
                                    "dCoM",
                                    "Real",
                                    "CoM",
                                    "gray",
                                    [self.C.left,
                                     2 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                        self.C.sz + self.C.mplDecor.width(),
                                        self.C.sz + self.C.mplDecor.height()])
        self.Fig.CoMY = ImageWindow("CoMY",
                                    "CoM Y",
                                    "Real",
                                    "CoM",
                                    "gray",
                                    [self.C.left,
                                     3 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                        self.C.sz + self.C.mplDecor.width(),
                                        self.C.sz + self.C.mplDecor.height()])
        self.Fig.CoMX = ImageWindow("CoMX",
                                    "CoM X",
                                    "Real",
                                    "CoM",
                                    "gray",
                                    [self.C.left,
                                     4 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                        self.C.sz + self.C.mplDecor.width(),
                                        self.C.sz + self.C.mplDecor.height()])
        self.Fig.CoMMag = ImageWindow("CoMMag",
                                      "CoM Magnitude",
                                      "Real",
                                      "CoM",
                                      "gray",
                                      [self.C.left,
                                       5 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                          self.C.sz + self.C.mplDecor.width(),
                                          self.C.sz + self.C.mplDecor.height()])
        self.Fig.CoMPh = ImageWindow("CoMPh",
                                     "CoM Phase",
                                     "Real",
                                     "CoM",
                                     "hsv",
                                     [self.C.left,
                                      6 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                         self.C.sz + self.C.mplDecor.width(),
                                         self.C.sz + self.C.mplDecor.height()])
        self.Fig.CoMPhMag = ImageWindow("CoMPhMag",
                                        "CoM Phase (Magnitude-shaded)",
                                        "Real",
                                        "CoM",
                                        "hsv",
                                        [self.C.left,
                                         7 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                            self.C.sz + self.C.mplDecor.width(),
                                            self.C.sz + self.C.mplDecor.height()])
        self.Fig.RealMask = ImageWindow("RealMask",
                                        "Real-space Mask",
                                        "Real",
                                        "Mask",
                                        "gray",
                                        [self.C.left,
                                         8 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                            self.C.sz + self.C.mplDecor.width(),
                                            self.C.sz + self.C.mplDecor.height()])
        self.Fig.Real = ImageWindow("Real",
                                    "Real-space",
                                    "Real",
                                    "Primary",
                                    "gray",
                                    [self.C.left,
                                     9 * (self.C.decorPad + self.C.titleHeight) + self.C.vOffset,
                                        self.C.sz + self.C.mplDecor.width(),
                                        self.C.sz + self.C.mplDecor.height()])
        self.Fig.Preview = ImageWindow("Preview",
                                       "Preview",
                                       "Preview",
                                       "Preview",
                                       "inferno",
                                       [self.C.left,
                                        (self.C.ScreenSize[3] - self.C.sz) / 2,
                                           self.C.sz + self.C.mplDecor.width(),
                                           self.C.sz + self.C.mplDecor.height()])
        self.Fig.ColorWheel = ImageWindow(
            id="ColorWheel",
            name="Color Wheel for Phase Direction",
            space="ColorWheel",
            typ="CoM",
            cmap="hsv",
            pos=[
                self.C.shc -
                self.C.sz -
                self.C.mplDecor.width(),
                self.C.sz +
                2 *
                (
                    self.C.decorPad +
                    self.C.titleHeight) +
                self.C.mplDecor.height() +
                self.C.vOffset,
                self.C.sz /
                2 +
                self.C.mplDecor.width(),
                self.C.sz /
                2 +
                self.C.mplDecor.height()])

        # each mask window opens just below its image (not over it)
        self.Fig.DiffractionMask.anchor = self.Fig.Diffraction
        self.Fig.RealMask.anchor = self.Fig.Real

        # AND their Axes/Figure objects, as well as the gray overlay to disable them
        self.G.ImgAx = [self.Fig[ii].ax for ii in self.Fig]
        self.G.ImgFig = [self.Fig[ii] for ii in self.Fig]

        # connect image resizeEvent signal to slot; updates window size numerical fields in SettingsWindow
        for fig in self.G.ImgFig:
            fig.imageResize.connect(lambda size, space, _f=fig: updateImageWindowSize(self, size, space, _f))
            fig.activateFigure.connect(lambda id: updateDispImg(self, id))

        # Axes objects for all diffraction-sized figures/axes/images
        self.G.DiffractionAx = [self.Fig[ii].ax for ii in self.G.DiffractionID]

        # Axes objects for all real-space-sized figures/axes/images
        self.G.RealAx = [self.Fig[ii].ax for ii in self.G.RealID]

        # Group all "Show ... Window" buttons related to CoM/DPC
        self.G.CoM_btns = [
            obj for obj in self.SettingsWindow.findChildren(
                qtw.QPushButton) if "CoM" in obj.objectName()]
        self.G.CoM_btns.extend([self.SettingsWindow.ShowColorWheelWdw_2])

        # Group all window `figure` `uifigure`
        self.G.AllFig = self.G.ImgFig.copy()
        self.G.AllFig.extend([self, self.SettingsWindow, self.ImportWindow, self.SaveWindow])

    def updateImageWindowSize(self, size, space, fig=None):
        """Settings > Windows > window size: the image area of the window just resized, i.e. its size less
        the toolbar/decoration (``mplDecor``, which the Set buttons add back).  This used to add each
        resize's change to the fields, and the first change of a new window is its whole size
        (Qt's old size is -1 x -1), so the fields filled up to about the monitor's size."""
        boxes = {"Diffraction": (self.SettingsWindow.WdwWDiffraction, self.SettingsWindow.WdwHDiffraction),
                 "Real": (self.SettingsWindow.WdwWReal, self.SettingsWindow.WdwHReal)}.get(space)
        if boxes is None or size.width() <= 0 or size.height() <= 0:
            return
        # the display area: the canvas, measured (the window less its own toolbar, status bar, margins)
        area = fig.imageSize() if fig is not None else size - self.C.mplDecor
        with signals_blocked(*boxes):
            boxes[0].setValue(max(1, area.width()))
            boxes[1].setValue(max(1, area.height()))

    def updateDispImg(self, id):
        """Clicking an image window selects it for the display controls, unless the selection is locked."""
        if self.SettingsWindow.DispLock.isChecked():
            return
        idx = self.SettingsWindow.DispImage.findData(id)
        if idx != -1:
            self.SettingsWindow.DispImage.setCurrentIndex(idx)

    def populateDropdowns(self):
        """ populates GUI dropdowns with itemText and itemData where necessary """

        # import window, byte order
        self.ImportWindow.ImpByteOrder.clear()
        self.ImportWindow.ImpByteOrder.addItem("Little Endian", 'l')
        self.ImportWindow.ImpByteOrder.addItem("Big Endian", 'b')

        # import window, "bytes" inside the data offset (a large-integer box has no suffix of its own)
        _unitInside(self.ImportWindow.DataOffset.lineEdit(), "bytes")

        # import window, order of the axes in the file (fastest first)
        from .io.axis_order import AXIS_ORDERS, AXIS_ORDER_LABELS
        self.ImportWindow.ImpAxisOrder.clear()
        for key in AXIS_ORDERS:
            self.ImportWindow.ImpAxisOrder.addItem(AXIS_ORDER_LABELS[key], key)

        # export window, byte order
        self.SaveWindow.ExpByteOrder.clear()
        self.SaveWindow.ExpByteOrder.addItem("Little Endian", 'l')
        self.SaveWindow.ExpByteOrder.addItem("Big Endian", 'b')

        # export window, file format: populated in save_export.connectSaveWindow

        # main UI window, diffraction modes
        diffType = ['PrvwMod', 'AlignMod', 'AnnMod', 'CoMMod', 'DPCMod', 'VrApMod', 'CustMod']   # CoM before DPC, as MATLAB
        diffTypeText = [
            'Import Preview',
            'Alignment',
            'Annular',
            'Center of Mass',
            'Segmented (DPC)',
            'Virtual Aperture',
            'Custom Detectors']
        self.DetrMode.clear()
        for dtt, dt in zip(diffTypeText, diffType):
            self.DetrMode.addItem(dtt, dt)

        # main UI window, real-space ROI shapes
        ROIType = ['full', 'point', 'ellipse', 'rectangle', 'poly', 'file']
        ROITypeText = ['Full Image', 'Point', 'Ellipse', 'Rectangle', 'Draw Polygon', 'From File']
        self.RealROIShape.clear()
        for rtt, rt in zip(ROITypeText, ROIType):
            self.RealROIShape.addItem(rtt, rt)

        # main UI window, vecotr overlay sampling options
        vectType = [0, 1, 2, 4, 8, 16]
        vectTypeText = ['None', '1:1', '1:2', '1:4', '1:8', '1:16']
        self.SettingsWindow.DispVecField.clear()
        for vtt, vt in zip(vectTypeText, vectType):
            self.SettingsWindow.DispVecField.addItem(vtt, vt)

        # import window, GPU selection: filled by getGPU (clearing it here dropped every detected GPU)

        # import window, memory loading selection
        self.ImportWindow.ImpMemType.clear()
        self.ImportWindow.ImpMemType.addItems(['Physical Memory', 'Virtual Mapping'])

        # no file chosen yet, so no file type either: choosing a file sets it from the extension and size
        self.T.fileKind = ""

        # settings window, colormap options
        self.SettingsWindow.DispCMap.clear()
        self.SettingsWindow.DispCMap.addItems(['gray',
                                               'inferno',
                                               'hsv',
                                               'jet',
                                               'viridis',
                                               'hot',
                                               'cool',
                                               'spring',
                                               'summer',
                                               'autumn',
                                               'winter',
                                               'bone',
                                               'copper',
                                               'pink'])

        # settings window, diffraction space coordinates system
        self.SettingsWindow.DCSys.clear()
        self.SettingsWindow.DCSys.addItems(['Polar', 'Cartesian'])

        # settings window, diffraction space position reference
        self.SettingsWindow.DCPos.clear()
        self.SettingsWindow.DCPos.addItems(['Relative', 'Absolute'])

        # diffraction-space units of the detector coordinates: set from Settings > Windows > Diffraction
        # > Scale (mrad/px or 1/Å/px → mrad, px → pixels), so no longer shown; kept as a hidden combo
        # because everything that shows a detector value reads its unit from it
        if not hasattr(self.SettingsWindow, "DCUnit"):
            self.SettingsWindow.DCUnit = qtw.QComboBox(self.SettingsWindow)
            self.SettingsWindow.DCUnit.setObjectName("DCUnit")
            self.SettingsWindow.DCUnit.hide()
        self.SettingsWindow.DCUnit.clear()
        self.SettingsWindow.DCUnit.addItem('mrad', 'mrad')
        self.SettingsWindow.DCUnit.addItem('Pixel', 'px')

        # settings window, view rotation options: callbacks.axis_direction.connectAxisDirection

        # main UI window, virtual aperture rotation options
        rotType = [90, 60, 45, 30, 22.5, 10, 5, 2, 1, 0.5, 0.25]
        rotTypeText = ['90°', '60°', '45°', '30°', '22.5°', '10°', '5°', '2°', '1°', '0.5°', '0.25°']
        self.VrApRotStep.clear()
        for rtt, rt in zip(rotTypeText, rotType):
            self.VrApRotStep.addItem(rtt, rt)

        # custom detector rotation steps and inter-mask modes: customDetectorCallbacks.connectCustomDetector

        # main UI window, virtual aperture symmetry options
        symmType = [1, 2, 3, 4, 6]
        symmTypeText = ['1', '2', '3', '4', '6']
        self.VrApSymm.clear()
        for stt, st in zip(symmTypeText, symmType):
            self.VrApSymm.addItem(stt, st)

        # main UI window, custom intramask interactions
        self.CDIntraMask.clear()
        self.CDIntraMask.addItems(['Union', 'Intersection', 'Additive'])

    # add class attributes to match those from original Matlab version app.*
    appStruct(self)

    # Generate additional UI windows
    self.ImportWindow = ImportWindow()
    self.SettingsWindow = SettingsWindow()
    self.SaveWindow = SaveWindow()
    from .shortcuts import closeOnCtrlW  # noqa: E402
    for window in (self.ImportWindow, self.SettingsWindow, self.SaveWindow):
        closeOnCtrlW(window)

    # lock and unlock icons for the scanning-direction button (vector icons from gui.icons)
    from ..gui import icons  # noqa: E402
    self.unlock = icons.icon(icons.UNLOCK)
    self.lock = icons.icon(icons.LOCK)

    # get current screen size information
    checkMonitors(self)

    # check system endianess
    if sys.byteorder == 'little':
        self.C.SysEndian = 'l'
    else:
        self.C.SysEndian = 'b'

    # get CPU memory information
    getMem(self)

    # get GPU memory information (if available)
    getGPU(self)

    # populate all of the dropdowns
    populateDropdowns(self)

    # Settings > Windows > Window size and orientation: laid out as in MATLAB
    for space in ("Diffraction", "Real"):
        _windowSizePage(self.SettingsWindow, space)

    # create other UI windows and Image figures
    createImageWindows(self)

    # enable custom slot/signal interfaces
    slotsSignals(self)

    # start with a mostly blank UI
    self.RealSpacePanel.setVisible(False)
    self.progressBarPanel.setVisible(False)
    self.DiffractionDetrTabGroup.setVisible(False)
    self.DetrModeAction.setVisible(False)

    # always keep "Import Preview" hidden from QComboBox
    self.DetrMode.view().setRowHidden(0, True)
    from .virtualApertureCallbacks import syncVrApControls  # noqa: E402
    syncVrApControls(self)        # mirror-angle controls off until the mirror is

    # The app starts in Import Preview mode without a mode change, so apply its tab set here
    # (the Math, Misc and Info tabs and the Export tab were all shown until a mode change)
    from .window_manager import setPreviewTabs  # noqa: E402
    setPreviewTabs(self, True)

    # The app starts in Import Preview mode without a mode change, so the display selector would stay
    # empty (no histogram/statistics for the preview): give it the Preview image, as the mode change does.
    with signals_blocked(self.SettingsWindow.DispImage):
        self.SettingsWindow.DispImage.clear()
        self.SettingsWindow.DispImage.addItem("Preview", "Preview")
    from .detector import syncDisplayChoices  # noqa: E402
    syncDisplayChoices(self)          # the colormap list shows the preview's (inferno)

    # Import Data is the only option to start
    # turn off ALL actions
    for action in self.findChildren(qtw.QAction):
        if "debug" not in action.iconText():
            action.setEnabled(False)

    # make sure top level menu (File, Settings, Window, Help) is enabled
    for menu in self.menubar.actions():
        menu.setEnabled(True)

    # only allow user to import data
    self.ShowImportWdw.setEnabled(True)
    for action in (self.actionQuit, self.actionQuant4D_Manual, self.actionAbout_Quant4D, self.actionOpen_with_py4DSTEM):
        action.setEnabled(True)      # always available
    # opening a session or a recent file, batch runs, layouts and the shortcut list need no dataset
    for name in ("actionOpen_Session", "BatchProcess", "actionKeyboard_Shortcuts"):
        action = getattr(self, name, None)
        if action is not None:
            action.setEnabled(True)
    for name in ("menuOpenRecent", "menuLayouts"):
        menu = getattr(self, name, None)
        if menu is not None:
            menu.menuAction().setEnabled(True)
            for action in menu.actions():
                action.setEnabled(True)
    from .session import _enableSessionActions  # noqa: E402
    if hasattr(self, "actionSave_Session"):
        _enableSessionActions(self)     # Save greyed (no dataset), Restore if there is an autosave
    from .recent_files import _refreshMenu  # noqa: E402
    _refreshMenu(self)                  # recent files that are gone stay greyed


def reinitializeUI(self):
    # the import is done: no progress bar left at the bottom of the main window
    from .window_manager import hideProgressBar  # noqa: E402
    hideProgressBar(self)

    # make control panels visible again
    self.RealSpacePanel.setVisible(True)
    self.DiffractionDetrTabGroup.setVisible(True)
    self.DetrModeAction.setVisible(True)
    from .main_layout import fitWindowHeight, updateStatusSummary, visualTabOrder  # noqa: E402
    updateStatusSummary(self)
    fitWindowHeight(self)
    qtc.QTimer.singleShot(0, lambda: visualTabOrder(self))      # once the pages are laid out

    # turn ALL actions back on (but the Center of Mass windows only in CoM/DPC mode)
    for action in self.findChildren(qtw.QAction):
        action.setEnabled(True)
    from .detector import syncCoMActions  # noqa: E402
    syncCoMActions(self)

    # update annular QRangeSlider to match (a swapped dataset keeps its detector)
    if not (self.D is not None and getattr(self.D, "KeepP", False)):
        with signals_blocked(self.AnnRi):
            self.AnnRi.setValue((self.AnnRi.minimum(), self.AnnRi.maximum()))

    # re-enable windows
    enableWindows(self, True)

    # start alignment mode (a swapped dataset: the mode it replaced, as prepareData chose)
    mode = getattr(self, "_swapMode", None) or "AlignMod"
    self._swapMode = None
    self.DetrMode.setCurrentIndex(self.DetrMode.findData(mode))


def resetQuant4DCallbacks(self):
    from .import_io import unloadData  # noqa: E402
    unloadData(self, False)
    self.DetrMode.setCurrentIndex(self.DetrMode.findData("PrvwMod"))
    from .detector import syncDisplayChoices  # noqa: E402
    syncDisplayChoices(self)          # the colormap list shows the image's (inferno), not its first item


def getDecorSize(self):
    decorSize = [self.geometry().x() - self.pos().x(), self.geometry().y() - self.pos().y()]
    return decorSize
