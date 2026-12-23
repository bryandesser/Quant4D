"""Window show/hide/toggle callbacks."""
import os
import sys
import traceback
import numpy as np
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *
from .signals import signals_blocked  # noqa: E402
from contextlib import contextmanager  # noqa: E402


def placeBesideMain(self, window) -> None:
    """Put *window* to the right of the main window, tops aligned (on the left if it would leave
    the screen).  New windows otherwise open centred on the screen, under whatever is there."""
    main = self.frameGeometry()
    pad = int(self.C.decorPad or 0) * 2
    geo = window.frameGeometry()
    x = main.right() + 1 + pad
    screen = self.screen().availableGeometry() if self.screen() is not None else None
    if screen is not None and x + geo.width() > screen.right():
        x = max(screen.left(), main.left() - geo.width() - pad)
    window.move(x, main.top())


def placeMainAndSettings(self) -> None:
    """The Default layout's first step (feedback 2026-12-22): the main window at the top-left of
    the monitor it is on, the Settings window beside it with the tops aligned."""
    screen = self.screen() if self.screen() is not None else qtw.QApplication.primaryScreen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    self.move(avail.left(), avail.top())               # move() places the frame: title bar on screen
    placeBesideMain(self, self.SettingsWindow)


def keepOnScreen(self, window) -> None:
    """Put *window* on the main window's screen, whole: shorter or narrower if it is larger than the
    screen, and moved so its title bar is never above the top (where it cannot be dragged back).
    A window not yet on that screen opens centred on it (the Import window on the main window's
    display, not the primary one)."""
    screen = self.screen() if self.screen() is not None else qtw.QApplication.primaryScreen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    frame = window.frameGeometry()
    deco_w = max(0, frame.width() - window.width())
    deco_h = max(0, frame.height() - window.height())
    if frame.height() > avail.height() or frame.width() > avail.width():
        window.resize(min(window.width(), avail.width() - deco_w), min(window.height(), avail.height() - deco_h))
        frame = window.frameGeometry()
    if not avail.intersects(frame) or not window.isVisible() and window.screen() is not screen:
        frame.moveCenter(avail.center())
    x = min(max(frame.left(), avail.left()), avail.right() - frame.width() + 1)
    y = min(max(frame.top(), avail.top()), avail.bottom() - frame.height() + 1)
    window.move(x, y)


# stagger order of each space's windows: the primary image at the column's corner, the others
# offset behind it (title bars and edges showing), the CoM/DPC windows that come up together first
# The masks are not in it: each opens just below its image (ImageWindow.placeBelowAnchor).
STAGGER = {"Diffraction": ("Diffraction",),
           "Real": ("Real", "CoMPhMag", "iCoM", "dCoM", "CoMX", "CoMY", "CoMMag", "CoMPh")}


def placeImageWindows(self) -> None:
    """First layout of the image windows, beside the Settings window and at the top of its screen:
    the diffraction-space windows in one column, the real-space windows in the next (on a screen too
    narrow for both, the real-space column overlaps the diffraction one rather than leave the
    screen).  In each column the primary image sits at the corner and the others are staggered
    behind it by a title bar's height, so they can all be seen and picked.  Done once (on the first
    import); after that the windows stay where the user puts them."""
    if getattr(self, "_imageWindowsPlaced", False):
        return
    self._imageWindowsPlaced = True
    sw = self.SettingsWindow
    screen = sw.screen() or self.screen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    pad = int(self.C.decorPad or 0)
    title = int(self.C.titleHeight or 0)
    step = max(title + pad, 24)
    frame_w = self.Fig.Diffraction.width() + 2 * pad
    x0 = sw.frameGeometry().right() + 1
    if x0 + frame_w > avail.right() + 1:          # Settings at the right edge: start from the left
        x0 = avail.left()
    x_real = max(x0, min(x0 + frame_w, avail.right() + 1 - frame_w))
    for space, column in (("Diffraction", x0), ("Real", x_real)):
        ids = [id for id in STAGGER[space] if id in self.Fig and getattr(self.Fig[id], "group", None) is None]
        n = len(ids) - 1
        # stagger right if there is room, else left (back over the screen); down as far as fits
        dx = step if column + frame_w + n * step <= avail.right() + 1 else -step
        for k, id in enumerate(ids):
            fig = self.Fig[id]
            frame_h = fig.height() + title + pad
            x = max(avail.left(), column + k * dx)
            y = max(avail.top(), min(avail.top() + k * step, avail.bottom() + 1 - frame_h))
            # the client area, inside the frame: title bar at the top of the screen
            fig.setGeometry(qtc.QRect(int(x + pad), int(y + title), fig.width(), fig.height()))
    for id in ("DiffractionMask", "RealMask"):            # open masks: below their (now placed) images
        if id in self.Fig and qtw.QMainWindow.isVisible(self.Fig[id]):
            self.Fig[id].placeBelowAnchor()


@contextmanager
def busyIndicator(self):
    """Show the progress bar at the bottom of the main window as "busy" for the duration, then hide it."""
    self.progressBar.setTextVisible(False)
    self.progressBar.setMaximum(0)
    self.progressBarPanel.setVisible(True)
    self.progressBarPanel.setEnabled(True)
    try:
        yield
    finally:
        hideProgressBar(self)


def hideProgressBar(self) -> None:
    """The work is done: no progress bar left on the main window."""
    self.progressBar.setMaximum(1)
    self.progressBar.setValue(1)
    self.progressBarPanel.setVisible(False)


def modeWindowIds(self) -> list:
    """The image windows that belong to the current detector mode: the Preview window in Import Preview;
    otherwise the diffraction and real-space images and masks, and in CoM/DPC the CoM/DPC images and the
    colour wheel too."""
    dmod = self.DetrMode.currentData()
    if dmod == "PrvwMod":
        return ["Preview"] if self.Fig.Preview.Image is not None else []
    com = dmod in ("CoMMod", "DPCMod")
    return [id for id, typ in zip(self.G.ImgID, self.G.ImgType)
            if typ in ("Primary", "Mask") or (com and typ == "CoM")]


def showAllWindows(self):
    """Window > Show All Windows: every window of the current mode (shown and drawn)."""
    for ii in modeWindowIds(self):
        setWindowShown(self, ii, True, by_user=False)       # all at once: not a choice per window
    self.actionShow_All_Windows.setChecked(True)
    self.actionHide_All_Windows.setChecked(False)
    self.activateWindow()


def hideAllWindows(self):
    from .profile_tools import showToolWindows  # noqa: E402
    for ii in self.Fig:
        self.Fig[ii].hide()
    showToolWindows(self, False)        # line profiles, FFTs and measurements too
    self.actionShow_All_Windows.setChecked(False)
    self.actionHide_All_Windows.setChecked(True)
    self.activateWindow()


def unHideOpenWindows(self):
    # figure out which windows should be re-shown after a hideAll event
    from .profile_tools import showToolWindows  # noqa: E402
    showToolWindows(self, True)
    for action in self.menuDiffraction.actions() + self.menuReal_Space.actions() + self.menuCenter_of_Mass.actions():
        if not action.isSeparator() and action.isChecked():
            action.trigger()
            action.trigger()


def on_ShowImportWdw_triggered(self):
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    self.ShowImportWdw.setChecked(not self.ImportWindow.isVisible())
    if self.ShowImportWdw.isChecked():
        keepOnScreen(self, self.ImportWindow)          # on the main window's display
    self.ImportWindow.show(self.ShowImportWdw.isChecked())

    if self.ShowImportWdw.isChecked():
        hideAllWindows(self)
        self.ImportWindow.activateWindow()
    else:
        unHideOpenWindows(self)


def showImageContent(self, id) -> None:
    """A window that was hidden is not redrawn (only visible images are): draw it now that it is
    shown.  CoM/DPC images not computed yet are computed first."""
    from .plotting import plotImage  # noqa: E402
    fig = self.Fig[id]
    if fig.Image is None and fig.type == "CoM" and id != "ColorWheel" \
            and self.DetrMode.currentData() in ("CoMMod", "DPCMod") and self.Data is not None:
        self.Prev.CoM_P = None              # whatever was computed before, it is not there now
        self.UpdateImages.trigger()         # computes every CoM/DPC image and draws the visible ones
        return
    if fig.Image is not None or id == "ColorWheel":
        plotImage(self, id)


def setPreviewTabs(self, preview: bool) -> None:
    """Import Preview shows only the tabs that apply to a preview: no Info or Math settings
    and no dataset export.  (Math is shown again only in Custom Detectors mode.)"""
    sw, tabs = self.SettingsWindow, self.SettingsWindow.SettingsTabGroup
    tabs.setTabVisible(tabs.indexOf(sw.InfoTab), not preview)
    if preview:
        tabs.setTabVisible(tabs.indexOf(sw.MathTab), False)
        tabs.setTabVisible(tabs.indexOf(sw.VariablesTab), False)
    else:
        tabs.setTabVisible(tabs.indexOf(sw.VariablesTab), sw.ShowVariables.isChecked())
    self.SaveWindow.SaveTabGroup.setTabVisible(self.SaveWindow.SaveTabGroup.indexOf(self.SaveWindow.ExportTab),
                                               not preview)
    self.RealSpacePanel.setVisible(not preview)          # real-space controls do not apply to a preview


def setWindowShown(self, id, shown: bool, by_user: bool = True) -> None:
    """Show (and draw) or hide one image window, e.g. from the Window menu (the user's choice:
    mode changes keep it, see ``detector.showModeWindow``)."""
    fig = self.Fig[id]
    if by_user:
        fig.userShown = bool(shown)
    if shown:
        fig.show()
        fig.activateWindow()
        showImageContent(self, id)
    else:
        fig.hide()


def showWindowCallbacks(self):
    id = self.SettingsWindow.DispImage.currentData()
    match self.sender():
        case self.SettingsWindow.ShowImageWdw:  # Show selected image
            self.Fig[id].userShown = True
            self.Fig[id].show()
            self.Fig[id].activateWindow()
            showImageContent(self, id)
        case other:  # All other `self.Show***Wdw` buttons: a toggle (checked while the window is open)
            button = self.sender()
            id = button.accessibleName()
            if button.isCheckable() and id in self.G.ImgID and self.Fig[id].isVisible():
                self.Fig[id].userShown = False
                self.Fig[id].hide()                         # a second click closes the window
                button.setChecked(False)
                return
            if button.isCheckable():
                button.setChecked(id in self.G.ImgID)      # unavailable in this mode: stays unticked
            if id in self.G.ImgID:
                self.Fig[id].userShown = True
                self.Fig[id].show()
                self.Fig[id].activateWindow()
                showImageContent(self, id)
                # If `id` is one of the available images, select it
                if (not self.SettingsWindow.DispLock.isChecked()) and (self.SettingsWindow.DispImage.currentData()
                                                                       != id) and (self.SettingsWindow.DispImage.findData(id) != -1):
                    self.SettingsWindow.DispImage.setCurrentIndex(self.SettingsWindow.DispImage.findData(id))

# Function to import mask for given (diffraction/real) space


def resizeWindowCallbacks(self):
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    # set the space: `Diffraction` or `Real`; the fields are the display area (the canvas): each window adds
    # its own toolbar, status bar and margins (a fixed estimate left black bars beside the image)
    if self.sender() in [
            self.SettingsWindow.WdwWDiffraction,
            self.SettingsWindow.WdwHDiffraction,
            self.SettingsWindow.WdwSetDiffraction,
            self.SettingsWindow.WdwSetAllDiffraction]:
        space = "Diffraction"
        width, height = self.SettingsWindow.WdwWDiffraction.value(), self.SettingsWindow.WdwHDiffraction.value()
    else:
        space = "Real"
        width, height = self.SettingsWindow.WdwWReal.value(), self.SettingsWindow.WdwHReal.value()

    match self.sender():
        case self.SettingsWindow.WdwSetDiffraction | self.SettingsWindow.WdwSetReal:  # Set size for just one image window
            id = self.SettingsWindow.DispImage.currentData()  # Default image window to resize

            # If the selected image is not of that space, then resize that space's primary image window instead
            if self.Fig[id].space != space:
                id = space

            # temporarily block slots/signals to avoid recursion
            with signals_blocked(self.Fig[id]):
                self.Fig[id].setImageSize(width, height)

        case self.SettingsWindow.WdwSetAllDiffraction | self.SettingsWindow.WdwSetAllReal:  # Set all image windows of the given space to the same size
            for fig in self.G.ImgFig:
                if fig.space == space:
                    with signals_blocked(fig):
                        fig.setImageSize(width, height)


def enableWindows(self, sw=True):
    """ Function to enable/disable windows/UI; disable is only for notification/progress bar/busy background etc """
    assert isinstance(sw, bool)

    prvw = self.DetrMode.currentData() == "PrvwMod"  # Preview mode or not
    # Detector Mode UI, keep disabled in Import Preview Mode unless a dataset is loaded
    self.DetrMode.setEnabled(sw and not prvw)  # (sw and (not prvw or self.D is not None))

    # Real-space ROI controls, keep disabled in Import Preview Mode
    self.RealSpacePanel.setEnabled(sw and not prvw)

    # Other UIs can be enabled in Import Preview Mode
    self.toolBar.setEnabled(sw)
    self.DiffractionDetrTabGroup.setEnabled(sw)
    self.SettingsWindow.setEnabled(sw)
    self.SaveWindow.setEnabled(sw)
    self.ImportWindow.setEnabled(sw)

    # Also reset all windows' mouse pointer when enabling UIs
    if sw:
        [ii.setCursor(qtc.Qt.CursorShape.ArrowCursor) for ii in self.G.AllFig]
