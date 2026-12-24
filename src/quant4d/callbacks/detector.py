"""Detector mode and coordinate callbacks."""
import os
import sys
import traceback
import numpy as np
import re
from .menus import hasImportFile, showPreviewDisplayControls
from .window_manager import setPreviewTabs
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *
from .layout import diffraction_grids, diffraction_shape, real_shape
from .._debug import debug_timed
from ..annotationsClasses.interactiveCircle import InteractiveCircle
from ..annotationsClasses.interactiveAnnulus import InteractiveAnnulus
from ..annotationsClasses.interactivePoint import InteractivePoint
from .signals import signals_blocked  # noqa: E402


def clearDetectors(self):

    detectorList = [
        "adf",
        "tb",
        "VrAp",         # virtual aperture, its mirror handle and mirror line
        "VrApMirP",
        "VrApMirL"]

    # Try removing annotations and then setting to None so that they can be replotted later
    for ii in detectorList:
        if getattr(self.A, ii) is not None:
            try:
                getattr(self.A, ii).remove()
            except BaseException:
                pass
            finally:
                setattr(self.A, ii, None)

    # DPC segments and the scan-direction arrows: redrawn by the modes that use them
    from .annularDetectorCallbacks import removeScanDir, removeSegDetr  # noqa: E402
    removeSegDetr(self)
    removeScanDir(self)

    # Virtual aperture's symmetry/mirror copies (plain lines, tagged when drawn)
    for ln in list(self.Fig.Diffraction.ax.lines):
        if getattr(ln, '_vrAp_clone', False):
            ln.remove()

    # Cross alignment lines (Alignment mode only)
    from .alignment import crossAlign  # noqa: E402
    crossAlign(self, False)

    # Custom detectors: remove their annotations; they are redrawn on returning to CustMod
    from .customDetectorCallbacks import _removeArtists  # noqa: E402
    for cmask in self.A.Custom.values():
        _removeArtists(cmask)
    # Scan direction alignment
    # delete(findobj(self.ImageAx.Diffraction,'Tag','ScanDirAnnot')) #TODO


@debug_timed
def detectorModeCallbacks(self):
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    from .alignment import moveTransBeam, transBeamCallbacks  # noqa: E402
    from .annularDetectorCallbacks import annularDetectorCallbacks  # noqa: E402
    from .plotting import plotImage  # noqa: E402
    from .previewCallbacks import previewCallbacks  # noqa: E402
    from .window_manager import enableWindows  # noqa: E402
    from .virtualApertureCallbacks import virtualApertureCallbacks  # noqa: E402
    if self.blockAllSignals:
        return

    dmod = self.DetrMode.currentData()

    enableWindows(self, False)  # Disable all on change windows
    clearDetectors(self)  # Clear ROIs on Diffraction

    # Clear Real-space images if not switching to alignment or preview
    if dmod not in ["AlignMod", "PrvwMod"]:
        for ii in self.G.RealID:
            if "Mask" not in ii:
                # self.Fig[ii].ax.cla()
                self.Fig[ii].canvas.draw_idle()

    syncModeControls(self)          # CoM/DPC buttons, Window menu items, bandpass, vector field

    # a locked display selection survives the mode change (if the image is still listed)
    locked_id = self.SettingsWindow.DispImage.currentData() if self.SettingsWindow.DispLock.isChecked() else None

    # block singals whilst updating DispImage QComboBox
    with signals_blocked(self.SettingsWindow.DispImage):
        if dmod in ["CoMMod", "DPCMod"]:
            # add all images to dropdown list in the Settings Window and
            # Subsitute "CoM"/"DPC" in image names and window titles
            imageNames = [re.sub('DPC|CoM', dmod[:3], ii) for ii in self.G.ImgName]

            self.SettingsWindow.DispImage.clear()
            for itemText, itemID in zip(imageNames, self.G.ImgID):
                self.SettingsWindow.DispImage.addItem(itemText, itemID)  # drop down items
                self.Fig[itemID].setWindowTitle(itemText)  # window title

            # Subsitute "CoM"/"DPC" in button text
            for btn in self.G.CoM_btns:
                btn.setText(re.sub('DPC|CoM', dmod[:3], btn.text()))

        else:
            self.SettingsWindow.DispImage.clear()
            for itemText, itemID, itemType in zip(self.G.ImgName, self.G.ImgID, self.G.ImgType):
                self.Fig[itemID].setWindowTitle(re.sub('DPC', 'CoM', itemText))      # CoM outside DPC mode
                if "CoM" not in itemType:
                    self.SettingsWindow.DispImage.addItem(itemText, itemID)  # drop down items
                else:
                    self.Fig[itemID].hide()  # Image windows
            for btn in self.G.CoM_btns:
                btn.setText(re.sub('DPC', 'CoM', btn.text()))

        # Show primary diffraction/real-space image when mode changes unless in Preview mode
        if dmod and dmod != "PrvwMod":      # (no mode at all, index -1: nothing to show)
            showModeWindow(self, "Diffraction", True, draw=False)      # unless the user closed them
            showModeWindow(self, "Real", True, draw=False)
        else:
            # the masks too (feedback 2026-12-23: they stayed up for the import of a new dataset)
            for id in ("Diffraction", "Real", "DiffractionMask", "RealMask"):
                if id in self.Fig:
                    self.Fig[id].hide()

        # Special case for Import Preview Mode
        if dmod == "PrvwMod":
            # Keep only "Preview" image
            self.SettingsWindow.DispImage.clear()
            self.SettingsWindow.DispImage.addItem("Preview", "Preview")

            # Hide other UIs
            setPreviewTabs(self, True)

            if hasImportFile(self):             # nothing to preview until a file is chosen
                self.Fig.Preview.show()
            showPreviewDisplayControls(self)    # brightness/contrast/gamma pop up with the importer
        else:
            self.P.DetrMode = self.DetrMode.currentData()  # Note current mode
            # Remove "Preview" image from drop down
            self.SettingsWindow.DispImage.removeItem(self.SettingsWindow.DispImage.findData("Preview"))
            self.Fig.Preview.hide()

            # Show all UIs
            setPreviewTabs(self, False)

    # the Display tab's colormap (and invert, vector field) show the image now selected: the list was
    # rebuilt with signals blocked, so the colormap list kept its first item (gray) whatever the image's
    syncDisplayChoices(self)

    # Define images in the saving list
    with signals_blocked(self.SaveWindow.SaveImgList):
        from PyQt5.QtWidgets import QListWidgetItem  # noqa: E402
        from PyQt5.QtCore import Qt  # noqa: E402
        lst = self.SaveWindow.SaveImgList
        # an order the user dragged the images into is kept (it is a figure panel's order)
        before = [lst.item(r).data(Qt.ItemDataRole.UserRole) for r in range(lst.count())]
        ids = [self.SettingsWindow.DispImage.itemData(ii) for ii in range(self.SettingsWindow.DispImage.count())]
        default = list(ids)
        ids.sort(key=lambda i: (before.index(i), 0) if i in before else (len(before), default.index(i)))
        lst.clear()
        for id in ids:
            item = QListWidgetItem(id)
            item.setData(Qt.ItemDataRole.UserRole, id)
            self.SaveWindow.SaveImgList.addItem(item)
    self.SaveWindow.SaveImgPrefix.textChanged.emit(self.SaveWindow.SaveImgPrefix.text())  # Update Image saving prefix
    from .axis_direction import axisDirectionCallbacks  # noqa: E402
    axisDirectionCallbacks(self)  # orientation and direction arrows (scan arrows depend on the mode)

    # Set detector size when transmitted beam is aligned the first time
    if not (self.P.TransBeamInit) and (dmod != "AlignMod"):
        with signals_blocked(self.AnnRi):
            # radii in rings of D.annWidth pixels: the beam's edge to a third of the way out
            from .annularDetectorCallbacks import ringPair  # noqa: E402
            w = float(self.D.annWidth) if self.D is not None else 1.0
            self.AnnRi.setValue(ringPair(int(round(self.TBR.value() / w)),
                                         int(round((self.TBR.value() + self.P.RMax) / 3 / w)), self.AnnRi.maximum()))
        self.VrApR.setValue(self.TBR.value())
        self.P.VrApXY = self.B0
        self.P.TransBeamInit = 1

    if locked_id is not None and self.SettingsWindow.DispImage.findData(locked_id) != -1:
        with signals_blocked(self.SettingsWindow.DispImage):
            self.SettingsWindow.DispImage.setCurrentIndex(self.SettingsWindow.DispImage.findData(locked_id))

    syncModeControls(self)          # again: the display selection changed above (vector field)

    # hide custom mask maths tab
    self.SettingsWindow.SettingsTabGroup.setTabVisible(
        self.SettingsWindow.SettingsTabGroup.indexOf(
            self.SettingsWindow.MathTab), False)

    match dmod:
        case "PrvwMod":
            self.DiffractionDetrTabGroup.setCurrentIndex(0)
            previewCallbacks(self)
        case "AlignMod":
            # The full dataset: pattern (combined as the Pattern dropdown says, default mean), the real-space
            # image of an all-ones detector, and all-ones masks (MATLAB's alignment view).  Drawn through
            # plotImage — a bare imshow here skipped the histogram/statistics and the display settings,
            # and stacked a new image on the axes every time Align mode was entered.
            from .realSpaceROICallbacks import diffractionPattern  # noqa: E402
            from .plotting import plotImage  # noqa: E402
            self.Fig.Diffraction.Image = diffractionPattern(self, np.ones(self.Data.shape[0]))
            from .dataset_cache import totalIntensity  # noqa: E402
            self.Fig.Real.Image = totalIntensity(self)
            self.Fig.DiffractionMask.Image = np.ones(diffraction_shape(self.D))
            self.Fig.RealMask.Image = np.ones(real_shape(self.D))
            for id, limits in (("DiffractionMask", self.P.DiffractionAxLim), ("RealMask", self.P.RealAxLim),
                               ("Diffraction", self.P.DiffractionAxLim), ("Real", self.P.RealAxLim)):
                plotImage(self, id)
                self.Fig[id].fig.set_facecolor('black')
                self.Fig[id].ax.axis(limits)
            self.Fig.Diffraction.show()
            self.Fig.Real.show()

            # Create transmitted beam annotation, allow for disk as large as the entire diffraction pattern
            if self.A.tb is None:
                self.A.tb = InteractiveCircle(
                    center=self.B0,
                    radius=self.TBR.value(),
                    axis=self.Fig.Diffraction.ax,
                    color="r",
                    interactions="all")
                self.A.tb.connect()
                self.A.tb.updateCircle.connect(lambda: moveTransBeam(self))
                self.Fig.Diffraction.canvas.flush_events()

            self.DiffractionDetrTabGroup.setCurrentIndex(1)
            transBeamCallbacks(self, self.DetrMode)

        case "AnnMod":
            self.DiffractionDetrTabGroup.setCurrentIndex(2)
            self.dpcControls.setVisible(False)
            self.comControls.setVisible(False)
            annularDetectorCallbacks(self)  # TODO
        case "CoMMod" | "DPCMod":
            self.DiffractionDetrTabGroup.setCurrentIndex(2)
            self.dpcControls.setVisible("DPC" in dmod)
            self.comControls.setVisible(True)
            annularDetectorCallbacks(self)  # first visit per dataset: also AutoCurl
            plotImage(self, 'ColorWheel')  # Plot ColorWheel #TODO
            # iCoM and dCoM come up with the real-space image, and any CoM/DPC window keeps the state
            # the user gave it by hand; the others are a click away on Settings > Windows, which is
            # brought forward
            com_ids = [id for id, typ in zip(self.G.ImgID, self.G.ImgType) if typ == "CoM"]
            for id in reversed(com_ids):            # staggered behind Real: the nearer ones on top
                showModeWindow(self, id, id in COM_WINDOWS)
            # the real-space image comes up last, on top of the other real-space windows
            if self.Fig.Real.isVisible():
                self.Fig.Real.raise_()
                self.Fig.Real.activateWindow()
            self.SettingsWindow.SettingsTabGroup.setCurrentWidget(self.SettingsWindow.WindowsTab)
        case "VrApMod":  # 'Virtual Aperture'
            self.DiffractionDetrTabGroup.setCurrentIndex(3)
            virtualApertureCallbacks(self)
        case "CustMod":
            self.DiffractionDetrTabGroup.setCurrentIndex(4)
            customDetectorCallbacks(self, source=self.DetrMode)
            from .customDetectorCallbacks import syncMathTab  # noqa: E402
            syncMathTab(self)                   # the Math tab, if there is a Math mask
            # the diffraction and real-space images (above); the masks only if the user opened them
            showModeWindow(self, "DiffractionMask", False)
            showModeWindow(self, "RealMask", False)

    enableWindows(self, True)


_SENDER = object()

COM_WINDOWS = ("iCoM", "dCoM")       # shown on entering CoM/DPC mode (with the real-space image)


def showModeWindow(self, id, default: bool, draw: bool = True) -> None:
    """Show or hide image window *id* on entering a detector mode: as the user last left it by hand
    (``userShown``, see ``ImageWindow``), otherwise *default*."""
    from .window_manager import showImageContent  # noqa: E402
    fig = self.Fig[id]
    choice = getattr(fig, "userShown", None)
    shown = default if choice is None else choice
    if shown:
        if not fig.isVisible():
            fig.show()
        if draw:
            showImageContent(self, id)
    else:
        fig.hide()


def syncCoMActions(self) -> None:
    """Window > Center of Mass (submenu and its items, shortcuts included) only in CoM/DPC mode."""
    in_com = self.DetrMode.currentData() in ("CoMMod", "DPCMod")
    self.menuCenter_of_Mass.menuAction().setEnabled(in_com)
    for action in self.menuCenter_of_Mass.actions():
        action.setEnabled(in_com)


@debug_timed
def detrCoordCallbacks(self, source=_SENDER):
    """Detector coordinate options changed, or the diffraction scale/beam moved (*source* None:
    called from :func:`callbacks.alignment.moveTransBeam`, possibly outside a slot)."""
    src = self.sender() if source is _SENDER else source
    # "Polar" and "Absolute" are mutually exclusive
    match src:
        case self.SettingsWindow.DCSys:
            if self.SettingsWindow.DCSys.currentText() == "Polar":
                self.SettingsWindow.DCPos.setCurrentIndex(self.SettingsWindow.DCPos.findText("Relative"))
        case self.SettingsWindow.DCPos:
            if self.SettingsWindow.DCPos.currentText() == "Absolute":
                self.SettingsWindow.DCSys.setCurrentIndex(self.SettingsWindow.DCSys.findText("Cartesian"))
        case self.SettingsWindow.DCUnit:
            pass

    # Update coordinate conversion related convenient global properties
    self.DfPxR = 1
    self.RB0 = [0, 0]

    if self.SettingsWindow.DCUnit.currentText() == "mrad":
        self.DfPxR = self.mradPx.value()
    if self.SettingsWindow.DCPos.currentText() == "Relative":
        self.RB0 = self.B0

    if self.D is not None:
        from .annularDetectorCallbacks import syncRings  # noqa: E402
        syncRings(self)         # the radii count rings, whose width follows the scale and the beam radius

    # Update the current mode's coordinate displays.  Called directly: re-emitting
    # DCSys.currentIndexChanged (as before) re-entered this slot without end.
    match self.DetrMode.currentData():
        case "AnnMod" | "DPCMod" | "CoMMod":
            from .annularDetectorCallbacks import annularDetectorCallbacks  # noqa: E402
            annularDetectorCallbacks(self, source="units")      # radii shown in the (new) unit and scale
        case "VrApMod":
            from .virtualApertureCallbacks import syncVrApControls  # noqa: E402
            syncVrApControls(self)
        case "CustMod":
            customDetectorCallbacks(self, source=self.SettingsWindow.DCSys)


def customDetectorCallbacks(self, source=None):
    """Custom detector mode; implemented in :mod:`callbacks.customDetectorCallbacks`."""
    from .customDetectorCallbacks import customDetectorCallbacks as _custom  # noqa: E402
    _custom(self, source=source if source is not None else self.sender())


def syncModeControls(self) -> None:
    """Controls that apply only in CoM/DPC modes (the CoM/DPC image buttons and Window menu items, the
    iCoM/dCoM bandpass filter, the vector-field overlay) enabled for the current mode.  Run on every
    mode change and once at startup (the app opens in Import Preview without a mode change)."""
    dmod = self.DetrMode.currentData()
    com = dmod in ("CoMMod", "DPCMod")
    for btn in self.G.CoM_btns:
        btn.setEnabled(com)
    # the Settings window names the images as the mode does (like its buttons): DPC in DPC mode,
    # CoM / Center of Mass in every other mode
    sw = self.SettingsWindow
    dpc = dmod == "DPCMod"
    sw.ShowWdwCoMLabel.setText("DPC" if dpc else "Center of Mass")
    sw.BandpassFilterBox.setTitle("iDPC / dDPC bandpass filter" if dpc else "iCoM / dCoM bandpass filter")
    # Save Images: the annular detector angles go into file names only in Annular/CoM/DPC modes
    annular = dmod in ("AnnMod", "CoMMod", "DPCMod")
    for box in (self.SaveWindow.SavePrfxRi, self.SaveWindow.SavePrfxRo):
        box.setEnabled(annular)
    syncCoMActions(self)
    self.SettingsWindow.BandpassFilterBox.setEnabled(com)
    from .plotting import updateVecFieldUI  # noqa: E402
    updateVecFieldUI(self)          # vector fields only on real-space images in CoM/DPC modes


def syncDisplayChoices(self) -> None:
    """Colormap, invert and vector field of the Display tab from the selected image (no window raised)."""
    from .signals import signals_blocked as _blocked  # noqa: E402
    sw = self.SettingsWindow
    id = sw.DispImage.currentData()
    fig = self.Fig[id] if id is not None else None
    if fig is None:
        return
    with _blocked(sw.DispCMap, sw.DispCMapInvert, sw.DispVecField):
        k = sw.DispCMap.findText(fig.cmap)
        if k >= 0:
            sw.DispCMap.setCurrentIndex(k)
        sw.DispCMapInvert.setChecked(bool(fig.invert))
        k = sw.DispVecField.findData(getattr(fig, 'vecField', None))
        if k >= 0:
            sw.DispVecField.setCurrentIndex(k)
