from .axis_direction import axisDirectionCallbacks, install_view_transform
from .plotting import plotImage
from .utils import notifDLG
from .window_manager import enableWindows
from .utils import checkNaN
from .importCallbacks import previewImportOptions
import numpy as np
import h5py
from .signals import all_signals_blocked  # noqa: E402
from .io.raw import open_frames_ordered  # noqa: E402
from .._debug import debug_timed


@debug_timed
def previewCallbacks(self):
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    self.Fig.Preview.show()

    match self.sender():
        case self.DetrMode:  # Entering mode
            self.Fig.Preview.ax.cla()
            install_view_transform(self.Fig.Preview.ax)    # cla() drops the orientation transform
            axisDirectionCallbacks(self, ("Diffraction",))
            self.Fig.Preview.Image = None  # Clear previous preview
            self.ImageAx.Preview = None  # clear AxesImage
            enableWindows(self, True)  # Enable windows

        case self.PvBC | self.PvBL | self.PvBR | self.PvCC | self.PvCL | self.PvCR | self.PvTC | self.PvTL | self.PvTR:  # Location buttons
            # set fractional probe position; naming convetion is horrible #TODO
            match self.sender():
                # PvB* = Bottom; PvC* = Vertical Center; PvT* = Top
                case self.PvBC | self.PvBL | self.PvBR:
                    frY = self.PvFrY.maximum()
                case self.PvCC | self.PvCL | self.PvCR:
                    frY = self.PvFrY.maximum() // 2
                case self.PvTC | self.PvTL | self.PvTR:
                    frY = 0

            match self.sender():
                # Pv*L = Left; Pv*C = Horizontal Center; Pv*R = Right
                case self.PvBR | self.PvCR | self.PvTR:
                    frX = self.PvFrX.maximum()
                case self.PvBC | self.PvCC | self.PvTC:
                    frX = self.PvFrX.maximum() // 2
                case self.PvBL | self.PvCL | self.PvTL:
                    frX = 0

            with all_signals_blocked(self):
                self.PvFrX.setValue(int(frX))
                self.PvFrY.setValue(int(frY))
            showPreviewFrame(self, warn=True)

        case self.UpdateImages | self.PvFrX | self.PvFrY:
            showPreviewFrame(self)


def showPreviewFrame(self, warn: bool = False):
    """Read the frame at (PvFrX, PvFrY) with the Import window's current options and show it.  With
    *warn*, say why when the path or the data type is not usable (otherwise nothing is shown)."""
    previewImportOptions(self, warn)       # import options as currently set in the Import window
    d = self.T.Preview
    if d is None or not d.filePath:
        return
    ifx = min(self.PvFrX.value(), d.DNFrX - 1)  # frame indices in the GUI are 0-based
    ify = min(self.PvFrY.value(), d.DNFrY - 1)

    try:
        if d.h5ds:                          # HDF5: through h5py (any layout, chunked or compressed)
            from .io.hdf5 import H5Frames
            with h5py.File(d.filePath, "r") as f:
                frame = np.asarray(H5Frames(f[d.h5ds], d.AxisOrder)[ify * d.DNFrX + ifx], dtype=float).reshape(d.DNPxY, d.DNPxX)
        else:                              # any file read by offset
            frames = open_frames_ordered(d.filePath, d.Offset, (d.DNFrX, d.DNFrY), (d.DNPxX, d.DNPxY),
                                         d.DataType, d.FrHead, d.FrFoot, d.ByteOrder, d.AxisOrder)
            frame = np.asarray(frames[ify * d.DNFrX + ifx], dtype=float).reshape(d.DNPxY, d.DNPxX)
            del frames
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
        notifDLG(self, self, 'error',
                 f"Errors occurred during preview! Maybe reached end-of-file.\n\n{exc}",
                 'Error during Preview!')
        return

    # the diffraction partial import (region and binning) as set in the Import window, as MATLAB does
    x0, y0, cx, cy, b = d.PxX1, d.PxY1, d.NPxX, d.NPxY, max(1, d.PxD)
    if (x0, y0, cx, cy, b) != (0, 0, d.DNPxX, d.DNPxY, 1) and y0 + cy * b <= frame.shape[0] and x0 + cx * b <= frame.shape[1]:
        frame = frame[y0:y0 + cy * b, x0:x0 + cx * b]
        if b > 1:
            frame = frame.reshape(cy, b, cx, b).sum(axis=(1, 3))
    self.P.PreviewAxLim = np.array([0, frame.shape[1], frame.shape[0], 0]) - 0.5
    self.Fig.Preview.ax.set_xlim(self.P.PreviewAxLim[0:2])
    self.Fig.Preview.ax.set_ylim(self.P.PreviewAxLim[2:])

    self.Fig.Preview.Image = frame
    plotImage(self, "Preview")  # Plot image
    if self.DetrMode.currentData() == "PrvwMod" and not self.SettingsWindow.isVisible():
        from .menus import showPreviewDisplayControls  # noqa: E402
        showPreviewDisplayControls(self)        # the preview's brightness/contrast/gamma, now it shows a frame
    # warn about NaN/Inf, which suggest wrong import settings; "Set NaNs to 0" applies to
    # the previewed frame (the loaded dataset, if any, is a different file)
    if checkNaN(self, image=frame, preview=True) == 'Set NaNs to 0':
        self.Fig.Preview.Image = np.where(np.isfinite(frame), frame, 0.0)
        plotImage(self, "Preview")
