import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backend_bases import key_press_handler
from matplotlib.backends.backend_qt import NavigationToolbar2QT
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
import sys
import os as _os
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtGui as qtg
from PyQt5 import QtCore as qtc
from PyQt5 import uic

from ..gui import window_icons


# (no matplotlib.use here: the canvases are Qt ones whatever the backend is, and changing it would stop a
# notebook's own figures from being shown inline after quant4d.show)


# Linux, X11: Qt names a window's program after the command line, which PyQt5 5.15.13 leaves invalid, and the first
# window then crashed.  Qt uses this name instead if it is set; here, so that it also covers IPython's QApplication.
if sys.platform.startswith("linux"):
    _os.environ.setdefault("RESOURCE_NAME", "quant4d")


# Locate the gui/ directory relative to this file so the package works both
# when run from the repo root and when installed via pip.
_GUI_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "gui")

# Convert .ui Files from QT Designer to python
# Main window
MW_Ui, MW_Base = uic.loadUiType(_os.path.join(_GUI_DIR, "Quant4D_FigForm.ui"))
# Import window
IW_Ui, IW_Base = uic.loadUiType(_os.path.join(_GUI_DIR, "ImportDataForm.ui"))
# Settings window
SW_Ui, SW_Base = uic.loadUiType(_os.path.join(_GUI_DIR, "SettingsPanelForm.ui"))
# Save/Export window
EW_Ui, EW_Base = uic.loadUiType(_os.path.join(_GUI_DIR, "SavePanelForm.ui"))


def closeOnEscape(window: qtw.QWidget) -> None:
    """Esc closes *window* (hides it, through its closeEvent) while it is the active window."""
    shortcut = qtw.QShortcut(qtg.QKeySequence(qtc.Qt.Key.Key_Escape), window)
    shortcut.setContext(qtc.Qt.ShortcutContext.WindowShortcut)

    def close() -> None:
        window.close()

    shortcut.activated.connect(close)
    window.escShortcut = shortcut       # type: ignore[attr-defined]


def _startComputeThread(self) -> None:
    """``self.computeThread``: runs the image calculations; results are kept only for the dataset
    (and version) and the detector mode they were asked for."""
    from . import compute
    from .compute_thread import ComputeThread

    def context():
        data = getattr(self, "Data", None)
        return (id(data) if data is not None else None, compute.data_generation(), self.DetrMode.currentData())

    self.computeThread = ComputeThread(context, self)

    def busy(on: bool) -> None:
        # the busy bar for calculations that take a while (not while an import shows its own progress)
        if getattr(self, "workerThread", None) is not None:
            return
        from .window_manager import hideProgressBar
        if on:
            self.progressBar.setTextVisible(False)
            self.progressBar.setMaximum(0)
            self.progressBarPanel.setVisible(True)
        else:
            hideProgressBar(self)

    self.computeThread.busyChanged.connect(busy)


class MainWindow(MW_Base, MW_Ui):
    pointPickerRadius = qtc.pyqtSignal(float)

    def __init__(self, debug: bool = False):
        from ..gui import theme
        theme.apply()                   # Fusion, palette and stylesheet; idempotent
        super().__init__()
        self.debug = debug              # ``quant4d --debug``: the Debug menu and its shortcuts are only there then
        self.setupUi(self)
        self.setWindowIcon(window_icons.icon("app"))
        from .main_layout import buildChrome, finishLayout  # noqa: E402
        buildChrome(self)               # mode selector in the toolbar, summary and busy bar in the status bar
        _startComputeThread(self)       # dataset calculations off the GUI thread (callbacks.compute_thread)

        # startup function
        from .startup import startupFcn  # noqa: E402  (startup imports this module)
        startupFcn(self)
        finishLayout(self)              # Settings submenus and page height from the common modes
        if not debug:
            # Without --debug the Debug menu is not in the menu bar and its shortcut (Ctrl+E) does
            # nothing; the actions themselves stay, so Show all variables is still scriptable
            self.menubar.removeAction(self.menuDebug.menuAction())
            self.enableAllUIs.setShortcut(qtg.QKeySequence())
        theme.polish_roles(self, self.ImportWindow, self.SettingsWindow, self.SaveWindow)

        # place gui and show
        self.move(self.C.hOffset, self.C.vOffset)
        self.show()
        from .gpu_hint import maybeShow  # noqa: E402
        qtc.QTimer.singleShot(0, lambda: setattr(self, "gpuHint", maybeShow(self)))     # NVIDIA GPU, no CUDA PyTorch

        # connect screenChange slot/signal
        # self.windowHandle().screenChanged.connect(lambda: self.C.__setattr__("dpi",self.screen().physicalDotsPerInch()))
        # self.windowHandle().screenChanged.connect(lambda: self.pointPickerRadius.emit(self.screen().physicalDotsPerInch()))

    embedded = False      # opened by quant4d.show() or batch(): closing must not end the Python session

    # Results for Python / notebooks, in py4DSTEM's conventions (callbacks.results)
    def calibration(self) -> dict:
        """The loaded dataset's calibration in py4DSTEM's names: see :func:`callbacks.results.calibration`."""
        from .results import calibration
        return calibration(self)

    def apply_calibration(self, datacube, *, scan_step: bool = True) -> dict:
        """Write the calibration into a py4DSTEM DataCube: see :func:`callbacks.results.apply_calibration`."""
        from .results import apply_calibration
        return apply_calibration(self, datacube, scan_step=scan_step)

    def image(self, key: str = "Real"):
        """A copy of an image, (Rx, Ry) or (Qx, Qy): see :func:`callbacks.results.image`."""
        from .results import image
        return image(self, key)

    def images(self) -> dict:
        """The images computed so far, ``{id: name}``."""
        from .results import images
        return images(self)

    def state(self, sections=None) -> dict:
        """The analysis state (calibration, detectors, masks, ROI, display, windows): see
        :func:`callbacks.state.capture`."""
        from .state import capture
        return capture(self, sections)

    def apply_state(self, state: dict, sections=None) -> None:
        """Set the analysis from *state* (a dict from :meth:`state` or :func:`callbacks.session.readSession`)."""
        from .session import orientDataset
        from .state import GEOMETRY_SECTIONS, apply
        from .undo import paused
        with paused(self):
            if set(GEOMETRY_SECTIONS) - {"roi"} & set(state if sections is None else sections):
                orientDataset(self, state, keep=True)
            apply(self, state, sections)

    def save_session(self, path) -> str | None:
        """Save the analysis to a ``.q4d.json`` session file: see :mod:`callbacks.session`."""
        from .session import saveSession
        return saveSession(self, path)

    def open_session(self, path, dataset=None) -> bool:
        """Open a session file, importing its dataset (or *dataset*) if it is not loaded."""
        from .session import openSession
        return openSession(self, path, dataset=dataset, ask=False)

    def mask(self, key=None):
        """A copy of the current detector, the ROI or a custom detector: see :func:`callbacks.results.mask`."""
        from .results import mask
        return mask(self, key)

    def _releaseFileDrop(self) -> None:
        """Take this window's file-drop filter off the application: it sees every event of every
        widget, so one left behind by a closed window (several main windows in a notebook or a
        test run) slows everything, a restyle most of all."""
        drop = getattr(self, "fileDrop", None)
        app = qtw.QApplication.instance()
        if drop is not None and app is not None:
            app.removeEventFilter(drop)
        self.fileDrop = None

    def closeEvent(self, event):
        self.computeThread.shutdown()      # no result arrives for a closed window; the thread ends
        if self.embedded:
            self._releaseFileDrop()
            for w in [self.ImportWindow, self.SettingsWindow, self.SaveWindow, *self.Fig.values()]:
                if isinstance(w, qtw.QWidget):
                    w.close()
            event.accept()
            return
        # In headless / CI mode (QT_QPA_PLATFORM=offscreen) do not show a
        # QMessageBox: on Windows it triggers a fatal access violation at the
        # C++ level before Python can handle it.  Also avoid sys.exit() which
        # would kill the whole test-runner process.
        if _os.environ.get('QT_QPA_PLATFORM', '') == 'offscreen':
            self._releaseFileDrop()
            event.accept()
            qtw.QApplication.quit()
            return

        reply = qtw.QMessageBox.question(self, 'Window Close', 'Are you sure you want to quit?',
                                         qtw.QMessageBox.No | qtw.QMessageBox.Yes, qtw.QMessageBox.No)

        if reply == qtw.QMessageBox.Yes:
            event.accept()
            # close all windows and quit application
            sys.exit()
        else:
            event.ignore()

    def receiveThreadData(self, data):
        self.computeThread.waitIdle()
        self.Data = data

    def receiveWorkerData(self, adfImages):
        self.adfImages = adfImages


class ImportWindow(IW_Base, IW_Ui):
    xEvent = qtc.pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.setWindowIcon(window_icons.icon("import"))
        closeOnEscape(self)

    def closeEvent(self, a0: qtg.QCloseEvent) -> None:
        self.hide()
        self.xEvent.emit()
        a0.ignore()
        return super().closeEvent(a0)


class SettingsWindow(SW_Base, SW_Ui):

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.setWindowIcon(window_icons.icon("settings"))

    def closeEvent(self, a0: qtg.QCloseEvent) -> None:
        self.hide()
        a0.ignore()
        return super().closeEvent(a0)


class SaveWindow(EW_Base, EW_Ui):

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.setWindowIcon(window_icons.icon("export"))
        closeOnEscape(self)

    def closeEvent(self, a0: qtg.QCloseEvent) -> None:
        self.hide()
        a0.ignore()
        return super().closeEvent(a0)


class ImageWindow(qtw.QMainWindow):
    imageResize = qtc.pyqtSignal((qtc.QSize, str))
    activateFigure = qtc.pyqtSignal(str)

    # callbacks.window_groups.GroupWindow holding this image when its space is grouped into tabs.
    # show/hide/isVisible/activateWindow then ask the group (Python callers only: Qt's own calls,
    # e.g. a tab widget hiding the pages not shown, go to QMainWindow directly).
    group = None
    anchor: "ImageWindow | None" = None      # the image window this one opens below (a mask window's image), if any

    def show(self):
        if self.group is not None:
            self.group.showMember(self)
        else:
            if not self._shown():
                self.placeBelowAnchor()
            super().show()

    def placeBelowAnchor(self) -> None:
        """Move this window just below its :attr:`anchor` (left edges aligned), so it does not cover the
        image; clamped to the anchor's screen.  Nothing happens without a separate, shown anchor."""
        a = self.anchor
        if a is None or self.group is not None or getattr(a, "group", None) is not None \
                or not qtw.QMainWindow.isVisible(a):
            return
        frame = a.frameGeometry()
        title = a.geometry().top() - frame.top()                  # the title bar above the client area
        border = frame.bottom() - a.geometry().bottom()
        x, y = a.geometry().left(), frame.bottom() + 1 + title
        screen = a.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            y = max(avail.top() + title, min(y, avail.bottom() - border - self.height()))
            x = max(avail.left(), min(x, avail.right() - self.width()))
        self.setGeometry(qtc.QRect(int(x), int(y), self.width(), self.height()))      # the client area

    def hide(self):
        if self.group is not None:
            self.group.hideMember(self)
        else:
            super().hide()

    def isVisible(self) -> bool:
        return self.group.isShown(self) if self.group is not None else super().isVisible()

    def activateWindow(self):
        if self.group is not None:
            self.group.selectMember(self)
        else:
            super().activateWindow()

    def __init__(self, id, name, space, typ, cmap, pos):
        super().__init__
        qtw.QMainWindow.__init__(self)

        self.setObjectName(id)

        self.imageWidget = qtw.QWidget(self)
        self.setCentralWidget(self.imageWidget)
        layout = qtw.QVBoxLayout(self.imageWidget)
        layout.setContentsMargins(0, 0, 0, 0)       # the image runs to the window's edges
        layout.setSpacing(0)

        px = 1 / plt.rcParams['figure.dpi']
        self.fig = Figure(figsize=(pos[2] * px, pos[3] * px))
        self.ax = self.fig.add_subplot(111)
        self.fig.subplots_adjust(bottom=0, right=1, top=1, left=0)
        self.fig.set_facecolor('black')             # around the image when its aspect leaves room (as exported)
        self.canvas = FigureCanvas(self.fig)
        self.canvas.setFocusPolicy(qtc.Qt.FocusPolicy.StrongFocus)
        self.ax.axis('off')
        self.ax.set_facecolor('black')
        from .axis_direction import install_view_transform  # noqa: E402
        install_view_transform(self.ax)     # flips/rotation of the view (Settings → axis directions)
        self.axisArrows = []                # kx/ky (rx/ry) direction arrows
        self.menuAction = None              # the Window menu's show/hide action for this image
        self.zoomKeys = None                # view_zoom.handleKey for this window (set by connectZoom)
        self.lineTool = None                # callbacks.profile_tools.LineProfileTool drawn on this image, if any
        self.fftTool = None                 # callbacks.fft_tools.FFTTool of a region of this image, if any
        self.measureTool = None             # callbacks.measure_tools.MeasureTool (Measure), if any
        self.statsTool = None               # callbacks.measure_tools.RegionStatsTool (Region Statistics), if any

        layout.addWidget(self.canvas)

        # Set defaults for the given window
        self.setWindowTitle(name)
        self.setWindowIcon(window_icons.imageIcon(id))

        self.id = id             # window id
        self.space = space       # real or diffraction space?
        self.type = typ          # type of image: Primary (Diffraction and Real), Mask, CoM
        self.cmap = cmap         # colormap
        self.invert = 0          # invert colormap?
        self.maskOpa = 0         # mask opacity
        self.Tag = space + " " + typ  # tag used for finding windows
        self.name = name         # image name
        self.brightness = 50     # brightness value
        self.contrast = 50       # contrast value
        self.gamma = 1           # gamma value
        self.vecField = 0        # vector field display logical
        self.isShown = False     # help with hiding/showing groups of windows
        self.userShown = None    # shown (True) or closed (False) by the user; None: the mode decides
        self.Image = None        # actual image data will be stored here; displayed data is modified by brightness/contrast/gamma

        # set defaul vector color for overlays
        if cmap == "gray":
            self.vecColor = qtg.QColor('red')  # red
        else:
            self.vecColor = qtg.QColor('white')  # white

        self.toolbar = NavigationToolbar(self.canvas, self)
        layout.addWidget(self.toolbar)
        # one row of chrome: window controls (the diffraction "Pattern" dropdown), navigation, then the
        # cursor readout, which takes only the width left over; a narrow window hides navigation
        # buttons behind ">>" before the controls

        # only use self.move() for dummy window test, it triggers a moveEvent
        # which draws the decoration so they can be measured
        pos = np.rint(pos).astype(int)  # make sure position is type int
        if id == "":
            self.move(pos[0], pos[1])
            self.show()
        else:
            self.setGeometry(qtc.QRect(pos[0], pos[1], pos[2], pos[3]))

        self.fig.canvas.mpl_connect('button_press_event', lambda id: self.activateFigure.emit(self.id))  # pyright: ignore[reportAttributeAccessIssue] (class-level pyqtSignal)

        # add custom keyboard shortcuts
        self.shortcut = qtw.QShortcut(qtg.QKeySequence("Ctrl+W"), self)
        self.shortcut.activated.connect(self._closeByUser)

        # activate native keyboard shortcuts
        self.canvas.mpl_connect('key_press_event', self.on_key_press)

    def _syncMenuAction(self, shown: bool) -> None:
        """Keep the Window menu's tick and the Settings window's toggle for this image in step with the window."""
        for control in (getattr(self, "menuAction", None), getattr(self, "settingsButton", None),
                        getattr(self, "mainButton", None)):
            if control is not None and control.isChecked() != shown:
                control.blockSignals(True)
                control.setChecked(shown)
                control.blockSignals(False)

    def showEvent(self, a0) -> None:
        if self.group is None:              # grouped: the group keeps the menu ticks (tab switches hide pages)
            self._syncMenuAction(True)
        result = super().showEvent(a0)
        if self._wantImage is not None and self.isWindow():     # sized while hidden: make it exact now
            self.setImageSize(*self._wantImage)
        return result

    def hideEvent(self, a0) -> None:
        if self.group is None:
            self._syncMenuAction(False)
        return super().hideEvent(a0)

    def _closeByUser(self) -> None:
        self.userShown = False
        self.hide()

    # change closeEvent behavior to hide rather than close window
    def closeEvent(self, a0: qtg.QCloseEvent) -> None:
        if a0 is not None and a0.spontaneous():         # the window's close button: the user's choice
            self.userShown = False
        self.hide()
        self.isShown = False
        a0.ignore()
        return super().closeEvent(a0)

    _decor = None          # (class default) the last decoration measured on any shown image window
    _wantImage = None      # display size asked for while hidden: applied exactly when shown

    def _layoutNow(self) -> None:
        """Lay the window out at its current size now, so the canvas has its size."""
        central = self.centralWidget()
        for lay in (self.layout(), central.layout() if central is not None else None):
            if lay is not None:
                lay.activate()

    def _shown(self) -> bool:
        return qtw.QMainWindow.isVisible(self)          # the widget itself (not its tab group)

    def decorSize(self) -> qtc.QSize:
        """Everything in the window around the image canvas (margins, toolbar, status bar): measured
        while the window is shown, otherwise the last measurement (a hidden window is not laid out)."""
        if self._shown():
            self._layoutNow()
            d = self.size() - self.canvas.size()
            self._decor = ImageWindow._decor = d
            return d
        return self._decor or ImageWindow._decor or qtc.QSize(0, 0)

    def imageSize(self) -> qtc.QSize:
        """The display area: the canvas the image is drawn on (for a hidden window, what it will be)."""
        if self._shown():
            self._layoutNow()
            return self.canvas.size()
        return self.size() - self.decorSize()

    def setImageSize(self, width: int, height: int) -> None:
        """Resize the window so its display area (the canvas) is *width* x *height*, the toolbar,
        status bar and margins coming on top.  Checked again after the layout (the toolbar can
        wrap at a new width); a hidden window is checked when it is next shown."""
        self._wantImage = (int(width), int(height))
        if not self._shown():
            d = self.decorSize()
            self.resize(int(width) + d.width(), int(height) + d.height())
            return
        for _ in range(3):
            have = self.imageSize()
            if have.width() == width and have.height() == height:
                break
            self.resize(self.width() + width - have.width(), self.height() + height - have.height())
        self._wantImage = None

    def resizeEvent(self, a0: qtg.QResizeEvent) -> None:
        if not self.isWindow():             # a tab of a grouped space: not a window size
            return super().resizeEvent(a0)
        self.imageResize.emit(a0.size(), self.space)     # the new size (Settings > Windows > window size)  # pyright: ignore[reportAttributeAccessIssue] (class-level pyqtSignal)
        return super().resizeEvent(a0)

    def on_key_press(self, event):
        if self._nudgeAnnotation(event):
            return
        if event.key == "delete":
            if self.lineTool is not None and self.lineTool.line.selected and self.lineTool.line.line.get_visible():
                self.lineTool.close()
                return
            delete_roi = getattr(self, "deleteSelectedROI", None)
            if delete_roi is not None and delete_roi():
                return
        # zoom keys (Ctrl++, Ctrl+-, Home) and keys that make no sense on an image are handled first
        zoom_keys = getattr(self, "zoomKeys", None)
        if zoom_keys is not None and zoom_keys(event):
            return
        key_press_handler(event, self.canvas, self.toolbar)

    def _nudgeAnnotation(self, event) -> bool:
        """Arrow keys (Shift: ten pixels) move the annotation last pressed on this window: an ROI,
        a mask, a line profile, an FFT region, a measurement line (feedback 2026-12-22)."""
        from ..annotationsClasses._keys import arrow_step, key_target
        step = arrow_step(self.ax, event.key)
        target = key_target(self.canvas)
        if step is None or target is None:
            return False
        try:
            artist_axes = getattr(target, "axis", None) or getattr(getattr(target, "point", None), "axes", None)
            if artist_axes is not self.ax:
                return False
            return bool(target.nudge(float(step[0]), float(step[1])))
        except (RuntimeError, AttributeError, ValueError):     # removed with its axes
            return False

    def mousePressEvent(self, a0: qtg.QMouseEvent) -> None:
        self.activateFigure.emit(self.id)  # pyright: ignore[reportAttributeAccessIssue] (class-level pyqtSignal)
        return super().mousePressEvent(a0)

    # TODO: clicking title bar activates window, but does not trigger a mousePressEvent;
    #      using qtc.QEvent.ActivationChange falls into a recursive spiral as when one window activates
    #      another deactivates, sending two competing signals
    #
    # def changeEvent(self, a0: qtc.QEvent) -> None:
    #     if hasattr(self,'id'):
    #         print(self.id,dict([(getattr(a0,ii),ii) for ii in dir(a0) if ((not ii.startswith("_")) and not (callable(getattr(a0,ii))))])[a0.type()],self.hasFocus())
    #     else:
    #         print(dict([(getattr(a0,ii),ii) for ii in dir(a0) if ((not ii.startswith("_")) and not (callable(getattr(a0,ii))))])[a0.type()],self.hasFocus())

    #     if (a0.type() == qtc.QEvent.ActivationChange) and (not self.isActiveWindow()):
    #         print(self.id,self.isActiveWindow())
    #         self.activateFigure.emit(self.id)
    #     return super().changeEvent(a0)

    # def focusInEvent(self, a0: qtg.QFocusEvent) -> None:
    #     print(999)
    #     return super().focusInEvent(a0)


# subclass NavigationToolbar2QT such that the image intensity displayed
# is NOT effected by brightness/contrast/gamma scaling. Only the
# event-based data picking has been modified:
# data = a.get_cursor_data(event)
class NavigationToolbar(NavigationToolbar2QT):
    """Matplotlib's toolbar for an image window: window controls first (:meth:`addControl`), then
    Home, Back, Forward, Pan and Zoom (subplot layout, axis editing and saving are not Quant4D's: the
    Save window saves images) as small icons in the theme's muted ink, then the cursor readout."""

    UNUSED = ("Subplots", "Customize", "Save")
    ICON = 18

    def __init__(self, canvas, frame, name=None):
        NavigationToolbar2QT.__init__(self, canvas, frame, coordinates=False)
        self._frame = frame
        for action in list(self.actions()):
            if action.text() in self.UNUSED:
                self.removeAction(action)
        self._tidySeparators()
        self.setIconSize(qtc.QSize(self.ICON, self.ICON))
        self._tintIcons()
        self.readout = qtw.QLabel()
        self.readout.setObjectName("readout")
        self.readout.setProperty("role", "readout")
        # takes the width left over and nothing more: expanding into spare width, but with no minimum
        # beyond a pixel, so a long readout is clipped and never pushes the controls behind ">>"
        self.readout.setSizePolicy(qtw.QSizePolicy.Expanding, qtw.QSizePolicy.Preferred)
        self.readout.setMinimumWidth(1)
        # right-aligned by the stylesheet (QLabel[role="readout"])
        self.readout.setContentsMargins(6, 0, 6, 0)
        self.readoutAction = self.addWidget(self.readout)

    def _tidySeparators(self) -> None:
        """No separator at either end or next to another, once actions are removed."""
        previous_was_separator = True
        actions = self.actions()
        for action in actions:
            if action.isSeparator() and previous_was_separator:
                self.removeAction(action)
                continue
            previous_was_separator = action.isSeparator()
        rest = self.actions()
        if rest and rest[-1].isSeparator():
            self.removeAction(rest[-1])

    def _tintIcons(self) -> None:
        from ..gui.theme import tokens
        colour = qtg.QColor(tokens()["ink_muted"])
        for action in self.actions():
            icon = action.icon()
            if icon.isNull():
                continue
            # work in device pixels: a pixmap that carries a device-pixel ratio (any display scale but 100 %)
            # would be drawn at its logical size into a larger canvas and end up small and off to one side
            pm = icon.pixmap(qtc.QSize(2 * self.ICON, 2 * self.ICON))     # twice the size, scaled down when drawn
            actual = pm.width() / self.ICON                    # the icon may have no pixmap as large as asked
            pm.setDevicePixelRatio(1.0)
            tinted = qtg.QPixmap(pm.size())
            tinted.fill(qtc.Qt.GlobalColor.transparent)
            p = qtg.QPainter(tinted)
            p.drawPixmap(0, 0, pm)
            p.setCompositionMode(qtg.QPainter.CompositionMode.CompositionMode_SourceIn)
            p.fillRect(tinted.rect(), colour)
            p.end()
            tinted.setDevicePixelRatio(actual)
            action.setIcon(qtg.QIcon(tinted))

    def addControl(self, widget: qtw.QWidget):
        """Put *widget* first, before the navigation buttons: on a narrow window the toolbar overflows
        from its end, so the navigation buttons (which have keys and the mouse wheel too) go behind
        ">>" before a window control does."""
        first = self.actions()[0]
        action = self.insertWidget(first, widget)
        self.insertSeparator(first)
        self._controls = getattr(self, "_controls", []) + [action]
        return action

    def controlsOnly(self) -> None:
        """Hide the navigation buttons, keeping the window controls (:meth:`addControl`) and the
        cursor readout (position, intensity): the diffraction window, whose navigation the mouse
        wheel and keys already do (feedback 2026-12-23: the readout stays)."""
        keep = getattr(self, "_controls", []) + [self.readoutAction]
        for action in self.actions():
            action.setVisible(action in keep)

    def set_message(self, s):
        label = getattr(self, "readout", None)         # matplotlib reports before __init__ has made it
        if label is not None:
            text = "  ".join(part.strip() for part in str(s).splitlines() if part.strip())
            label.setText(text)
            label.setToolTip(text)              # in full where a narrow window clips it

    @staticmethod
    def _mouse_event_to_message(event):
        if event.inaxes and event.inaxes.get_navigate():
            try:
                s = event.inaxes.format_coord(event.xdata, event.ydata)
            except (ValueError, OverflowError):
                pass
            else:
                s = s.rstrip()
                artists = [a for a in event.inaxes._mouseover_set
                           if a.contains(event)[0] and a.get_visible()]
                if artists:
                    a = max(artists, key=lambda art: art.zorder)   # topmost (cbook._topmost_artist is private)
                    if a is not event.inaxes.patch:
                        # data = a.get_cursor_data(event) # deleted
                        # get data from the self.Fig[id].Image array rather than
                        # the plotted image, which is scaled. Ensure x,y indices
                        # do not go beyond the length/width of the image array
                        im = event.canvas.parent().parent().Image
                        ymax, xmax = im.shape          # images are (y, x); was swapped for non-square images
                        x = np.clip(round(event.xdata), 0, xmax - 1)
                        y = np.clip(round(event.ydata), 0, ymax - 1)
                        data = im[y, x]

                        # keep data format the matplotlib default
                        if data is not None:
                            data_str = a.format_cursor_data(data).rstrip()
                            if data_str:
                                # pixel indices and the raw value: short enough to share the status bar
                                # with the diffraction "Pattern" dropdown
                                s = f"x={x}, y={y}\n{data_str.strip('[]')}"
                # the position in physical units (callbacks.readout), when the image is calibrated
                window = event.canvas.parent().parent()
                calibrated = getattr(window, "readoutCalibration", None)
                if calibrated is not None:
                    try:
                        extra = calibrated(event.xdata, event.ydata)
                    except Exception:           # a readout must never break mouse moves
                        extra = ""
                    if extra:
                        s = f"{s}\n{extra}"
                return s
        return ""
