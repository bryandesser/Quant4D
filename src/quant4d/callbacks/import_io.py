"""Import UI callbacks and file I/O helpers."""
import os
import sys
import traceback
import numpy as np
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *
import re
import gc
import psutil
import importlib
import h5py
import time
import matplotlib
from PIL import Image
# Deferred cross-module imports (safe: import_io is itself only loaded lazily)
from .utils import notifDLG, checkNaN  # noqa: E402
from .signals import all_signals_blocked, signals_blocked  # noqa: E402
from . import compute  # noqa: E402
from .axis_direction import install_view_transform  # noqa: E402
# NOTE: enableWindows is imported inside the functions that need it (unloadData,
# importData) to avoid a circular import with callbacks.startup, which imports
# from this module at its own module level.
try:
    import torch
except (ImportError, OSError):      # missing, or installed but its DLLs will not load (Windows)
    class _TorchStub:                                        # noqa: E302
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
            def mem_get_info(i=0):
                raise RuntimeError("torch not installed; install quant4d[gpu]")

        @staticmethod
        def device(x): return x
    torch = _TorchStub()  # type: ignore[assignment]


def _fmt_size(nbytes):
    """File size in bytes and binary GiB, as the MATLAB version (a 512x512 EMPAD float32 file is 16.00 GiB)."""
    return "{} bytes ({:.2f} GiB)".format(nbytes, nbytes / 1024**3)


def gatherImportOptions(self, preview):
    """Gather import options from the Import window UI fields.

    Parameters
    ----------
    self : app instance
    preview : bool
        True when called for preview (skips GPU device selection).

    Returns
    -------
    D
        Data-container populated from the Import window UI.
    """
    from .appClass import D  # noqa: E402

    d = D()  # initialize

    d.filePath = os.path.abspath(self.ImportWindow.ImpFilePath.text())
    [d.fileDir, d.fileName] = os.path.split(d.filePath)
    d.fileDir = d.fileDir + os.sep
    d.subImg = self.ImportWindow.ImpSubImg.currentText()

    # BYTES offset of: 1) the dataset from the beginning of file,
    #                  2) before and 3) after each frame
    d.Offset = self.ImportWindow.DataOffset.value()
    d.FrHead = self.ImportWindow.FrHead.value()
    d.FrFoot = self.ImportWindow.FrFoot.value()

    # order of the axes in the file; a frame header/footer exists only when frames follow each other
    d.AxisOrder = self.ImportWindow.ImpAxisOrder.currentData() or "kr"
    if d.AxisOrder.startswith("rk"):
        d.FrHead = d.FrFoot = 0

    # Endianness ('b' big / 'l' little), Data type, Byte size
    d.ByteOrder = self.ImportWindow.ImpByteOrder.currentData()
    d.DataType = self.ImportWindow.ImpDataType.currentData()
    d.ByteSize = self.ByteSize[d.DataType]

    # Physical or virtual memory loading
    d.mem = self.ImportWindow.ImpMemType.currentText()

    # Select GPU if acceleration enabled AND not in Import Preview Mode
    d.GPU = self.ImportWindow.ImpGPU.currentData()
    if not preview and d.GPU is not None:
        torch.device(0 if torch.cuda.is_available() else "cpu")

    # Pixel/frame dimensions and binning/sampling distance
    d.DNPxX = self.ImportWindow.DNPxX.value()
    d.DNPxY = self.ImportWindow.DNPxY.value()
    d.PxD = self.ImportWindow.IPxD.value()
    d.DNFrX = self.ImportWindow.DNFrX.value()
    d.DNFrY = self.ImportWindow.DNFrY.value()
    d.FrD = self.ImportWindow.IFrD.value()

    # Starting points (0-based) and number of pixels/frames after binning/sampling;
    # the whole dataset when partial import is off
    iw = self.ImportWindow
    if iw.ImpPxPart.isChecked():
        d.PxX1, d.PxY1, d.NPxX, d.NPxY = iw.IPxX1.value(), iw.IPxY1.value(), iw.INPxX.value(), iw.INPxY.value()
    else:
        d.PxX1, d.PxY1, d.NPxX, d.NPxY, d.PxD = 0, 0, d.DNPxX, d.DNPxY, 1
    if iw.ImpFrPart.isChecked():
        d.FrX1, d.FrY1, d.NFrX, d.NFrY = iw.IFrX1.value(), iw.IFrY1.value(), iw.INFrX.value(), iw.INFrY.value()
    else:
        d.FrX1, d.FrY1, d.NFrX, d.NFrY, d.FrD = 0, 0, d.DNFrX, d.DNFrY, 1

    # Frequently used dimension parameters
    d.NPx = np.array([d.NPxX, d.NPxY])
    d.NPxS = d.NPxX * d.NPxY
    d.NFr = np.array([d.NFrY, d.NFrX])
    d.NFrS = d.NFrX * d.NFrY

    # Estimated memory usage for current dataset
    d.EstMem = self.T.EstMem

    # Keep-previous option
    d.KeepP = self.ImportWindow.ImpKeepP.isChecked()

    # Notes at import
    d.NoteFileMeta = self.ImportWindow.ImpFileMetaNotes.toPlainText()
    d.NoteImp = self.ImportWindow.ImpNotes.toPlainText()

    # HDF5 dataset path within the file
    d.h5ds = []
    if self.T.fileKind == "hdf5" and ("Physical Memory" in d.mem):
        d.h5ds = d.subImg

    # Accelerating voltage (converts between mrad and 1/Å)
    d.kV = float(self.ImportWindow.ImpAccVolt.value())

    # Scan step: the file's (Import window) times the import sampling; cropping leaves it unchanged
    from .scan_step import importStep  # noqa: E402
    d.ScanStepFile, d.ScanUnits = importStep(self)
    d.ScanStep = d.ScanStepFile * d.FrD

    # py4DSTEM calibration, when the dataset imported is the file's DataCube; a DM file's detector scale
    # (not its origin: the beam centre comes from auto-alignment)
    d.Calib = None
    if self.T.fileKind == "dm" and getattr(self.T.dm, "images", None):
        from .io.dm import dmCalibration  # noqa: E402
        images = self.T.dm.images
        image = images[min(max(0, self.ImportWindow.ImpSubImg.currentIndex()), len(images) - 1)]
        d.Calib = dmCalibration(self, image, d.kV)
    if self.T.fileKind == "hdf5":
        info = _emdInfo(d.filePath)
        if info is not None and info.dataset == d.subImg:
            from .io.emd import usable_calibration  # noqa: E402
            d.Calib = usable_calibration(info.calibration, d.kV)

    return d


def importSelectFile(self, path=None, source=None):
    """Read the file in the Import window's path field and set the file type from it.

    *path* (a file dropped on a window) or the file dialog (*source* is the
    Select button) puts a new file in the field first.  *source* is the widget
    that called; never ``self.sender()``, which is not valid outside a slot
    (a drop arrives from an event filter; cf. the Linux segfault fixed in 664d923).
    """
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    new_file = False
    # if the user pushes the "Select" button in the Import window, open file dialog, filter for known filetypes
    if path is not None or source is self.ImportWindow.ImpFileSelect:
        new_file = True
        if path is not None:
            fileName = os.path.abspath(path)
        else:
            fileName = _chooseFile(self)
            if fileName is None:  # user selected cancel
                return

        # reflect user selection in path field box
        self.fname = fileName
        self.ImportWindow.ImpFilePath.setText(self.fname)
        # enable rest of wigets in window
        for widget in self.ImportWindow.children():
            widget.setEnabled(True)

        # ensure ImportWindow remains on top
        self.ImportWindow.activateWindow()

        # set default button to "Import Data"
        self.ImportWindow.ImportDataButton.setDefault(True)
        self.ImportWindow.ImportDataButton.setAutoDefault(True)
        self.ImportWindow.ImportDataButton.setFocus(True)
        self.ImportWindow.ImpFileSelect.setAutoDefault(False)
        self.ImportWindow.ImpFileSelect.setDefault(False)

    elif source is self.ImportWindow.ImpFilePath:
        # a typed or pasted path: a different file starts the HDF5 dataset list again
        typed = self.ImportWindow.ImpFilePath.text()
        if os.path.isfile(typed) and not os.path.isabs(typed):      # the working folder changes below
            typed = os.path.abspath(typed)
            self.ImportWindow.ImpFilePath.setText(typed)
        new_file = typed != getattr(self, "fname", None)
        self.fname = typed
        if os.path.isfile(typed):         # a real file: the rest of the window comes on, as after Browse
            for widget in self.ImportWindow.children():
                widget.setEnabled(True)

    # get file directory, name, extension, and size. display in filesize field
    if os.path.isfile(self.ImportWindow.ImpFilePath.text()):
        self.fileDir = os.path.dirname(os.path.abspath(self.ImportWindow.ImpFilePath.text()))
        self.fileName = os.path.basename(self.ImportWindow.ImpFilePath.text())
        _, self.fileExt = os.path.splitext(self.ImportWindow.ImpFilePath.text())
        self.T.FileSize = os.path.getsize(self.ImportWindow.ImpFilePath.text())
        if new_file:              # a new file starts uncalibrated; a calibrated file fills the step in
            from .scan_step import setImportStep  # noqa: E402
            setImportStep(self)
        self.ImportWindow.ImpActualFilesize.setText(
            _fmt_size(self.T.FileSize))

        # activate Import Preview (also after an invalid path, which disabled it)
        self.DiffractionDetrTabGroup.setVisible(True)
        self.DiffractionDetrTabGroup.setCurrentIndex(0)
        self.PreviewTab.setVisible(True)
        self.PreviewTab.setEnabled(True)

        # the file type, from the extension (and, for .raw, the size): anything else is a custom import
        self.T.fileKind = inferFileKind(self.ImportWindow.ImpFilePath.text(), self.T.FileSize)

    # if filename is incorrect/does not exist...
    else:
        self.T.fileKind = ""
        self.ImportWindow.ImpActualFilesize.clear()
        self.DiffractionDetrTabGroup.setVisible(False)
        self.PreviewTab.setVisible(False)
        self.PreviewTab.setEnabled(False)

    importFileType(self, source, new_file=new_file)
    if new_file and os.path.isfile(self.ImportWindow.ImpFilePath.text()):
        from .recent_files import afterFileSelected  # noqa: E402
        afterFileSelected(self)           # the settings this file was imported with last time


def inferFileKind(path: str, size: int) -> str:
    """The kind of dataset file: ``empad`` (a .raw that fits an EMPAD layout), ``medipix`` (.mib), ``mrc``,
    ``dm`` (.dm3/.dm4), ``hdf5`` (.h5/.hdf5/.emd), otherwise ``custom`` (geometry entered by hand)."""
    match os.path.splitext(path)[1].casefold():
        case ".raw":
            return "empad" if _looksLikeEmpad(path, size) else "custom"
        case ".mib":
            return "medipix"
        case ".mrc":
            return "mrc"
        case ".dm3" | ".dm4":
            return "dm"
        case ".h5" | ".hdf5" | ".emd":
            return "hdf5"
        case _:
            return "custom"


def axisOrderChanged(self):
    """The axis ordering changed: a 4-D HDF5 dataset's sizes follow from its shape and the ordering."""
    if self.blockAllSignals:
        return
    iw = self.ImportWindow
    if self.T.fileKind == "hdf5" and iw.ImpSubImg.count() and os.path.isfile(iw.ImpFilePath.text()):
        from .io.axis_order import canonical_dims  # noqa: E402
        try:
            with h5py.File(iw.ImpFilePath.text(), "r") as f:
                shape = _h5dataset(f, iw.ImpSubImg.currentText()).shape
        except (OSError, KeyError, TypeError):
            shape = ()
        if len(shape) == 4:
            ny, nx, py, px = canonical_dims(shape, iw.ImpAxisOrder.currentData() or "kr")
            with all_signals_blocked(self):
                iw.DNPxX.setValue(px)
                iw.DNPxY.setValue(py)
                iw.DNFrX.setValue(nx)
                iw.DNFrY.setValue(ny)
            rangeImportExport(self, iw.DNPxX)
            rangeImportExport(self, iw.DNFrX)
    importBoxInput(self, None)


def _looksLikeEmpad(path, size) -> bool:
    """A .raw file is taken for EMPAD only when its size fits an EMPAD layout (128 x 128 float32 frames,
    with or without the v1 footer) and its name does not give another detector size
    (``..._AxBxCxD...``: A x B pixels).  A file such as ``sto_801x801x80x80.raw`` is a custom import with
    its dimensions read from the name (it was taken for EMPAD and left at 128 x 128 x 1 x 1)."""
    from .io.empad import EMPAD_PIXELS, detect_empad  # noqa: E402
    m = re.search(r'(\d+)x(\d+)x(\d+)x(\d+)', os.path.basename(path))
    if m and (int(m.group(1)), int(m.group(2))) != (EMPAD_PIXELS, EMPAD_PIXELS):
        return False
    try:
        return detect_empad(path, size) is not None
    except OSError:
        return False


def _chooseFile(self):
    """The file picked in the "Select 4DSTEM Dataset" dialog, or None if cancelled."""
    fDialog = qtw.QFileDialog(self)
    fDialog.setWindowTitle("Select 4DSTEM Dataset")
    fDialog.setNameFilter("(*.raw *.mib *.mrc *.dm3 *.dm4 *.npy *.h5 *.hdf5 *.emd);;(*.*)")
    # the folder of the file picked last
    fDialog.setDirectory(getattr(self, "fileDir", None) or qtc.QDir.currentPath())
    if fDialog.exec_() == qtw.QDialog.Accepted:
        fileName, = fDialog.selectedFiles()
        return fileName
    self.ImportWindow.activateWindow()
    self.ImportWindow.ImportDataButton.setDefault(False)
    self.ImportWindow.ImportDataButton.setAutoDefault(False)
    self.ImportWindow.ImpFileSelect.setFocus(True)
    self.ImportWindow.ImpFileSelect.setAutoDefault(True)
    self.ImportWindow.ImpFileSelect.setDefault(True)
    return None


_EMD_MARK = "\n\npy4DSTEM DataCube"


def _emdInfo(path):
    """``read_emd_info(path)``, or None if the file is not a readable EMD file."""
    from .io.emd import read_emd_info  # noqa: E402
    try:
        return read_emd_info(path)
    except (OSError, KeyError, ValueError, TypeError):
        return None


def _emdNotes(self, dataset: str, adopt_kV: bool = False) -> str:
    """File notes about a py4DSTEM DataCube when *dataset* is it, else ''.

    *adopt_kV* (a new file): a voltage recorded in the file fills the
    Accelerating Voltage field first.
    """
    from .io.emd import describe_emd  # noqa: E402
    info = _emdInfo(self.ImportWindow.ImpFilePath.text())
    if info is None or info.dataset != dataset:
        return ""
    kv = self.ImportWindow.ImpAccVolt
    if adopt_kV and info.accelerating_voltage_kV:
        with signals_blocked(kv):
            kv.setValue(info.accelerating_voltage_kV)
    if adopt_kV and info.calibration.r_units.strip().lower() not in ("", "pixels"):
        from .scan_step import setImportStep  # noqa: E402
        setImportStep(self, info.calibration.r_pixel_size, info.calibration.r_units)
    return _EMD_MARK[:2] + describe_emd(info, kv.value())


def importVoltageChanged(self):
    """The accelerating voltage changed: redo the py4DSTEM part of the file notes (Å⁻¹ conversion)."""
    if self.blockAllSignals or not self.T.fileKind == "hdf5":
        return
    notes = self.ImportWindow.ImpFileMetaNotes.toPlainText()
    if _EMD_MARK not in notes:
        return
    self.ImportWindow.ImpFileMetaNotes.setText(
        notes.split(_EMD_MARK)[0] + _emdNotes(self, self.ImportWindow.ImpSubImg.currentText()))


def _h5dataset(h5file, key: str) -> "h5py.Dataset":
    """The dataset at *key* (``returnKeys`` lists datasets only; committed datatypes are refused)."""
    obj = h5file[key]
    if not isinstance(obj, h5py.Dataset):
        raise TypeError(f"{key} is not a dataset")
    return obj


def _h5problem(dataset: "h5py.Dataset") -> str:
    """Why *dataset* cannot be imported, or ''."""
    if dataset.shape is None or not 2 <= dataset.ndim <= 4:
        size = "empty" if dataset.shape is None else f"{dataset.ndim}-dimensional"
        return f"The dataset {dataset.name} is {size}: Quant4D reads datasets of 2, 3 or 4 dimensions."
    if not dataset.size:
        return f"The dataset {dataset.name} is empty."
    if _h5code(dataset) not in ("i1", "u1", "i2", "u2", "f4", "i4", "u4", "f8", "i8", "u8"):
        return f"The data type of {dataset.name} ({dataset.dtype}) is not supported."
    return ""


def _h5code(dataset: "h5py.Dataset") -> str:
    """The data type as the Import window lists it, without the byte order (``"u2"``)."""
    return dataset.dtype.kind + str(dataset.dtype.itemsize)


def importFileType(self, source=None, new_file=False):
    """Read the file's header/geometry for the file type chosen in the Import window.

    *source* is the widget that called.  *new_file* takes the file's own
    calibration, lists the HDF5 datasets again and selects the largest;
    otherwise, or when *source* is the dataset list, the dataset picked is kept.
    ``self.importScanGuessed`` says whether the file gives only the number of frames.
    """
    from .io.dm import prepDM  # noqa: E402

    def guessFramesFromSize():
        """ Make an initial guess at the file dimensions (assume ~square field of view: NFrX≈NFrY) """
        if self.ImportWindow.DNPxX.value() > 1 and self.ImportWindow.DNPxY.value() > 1:
            bitSize = self.ByteSize[self.ImportWindow.ImpDataType.currentData()]

            # factoring in dataoffset/tail/header/footer lengths, get total number of frames (xy)
            z = (self.T.FileSize - self.ImportWindow.DataOffset.value() - self.T.fileTail) / (self.ImportWindow.DNPxX.value()
                                                                                              * self.ImportWindow.DNPxY.value() * bitSize + self.ImportWindow.FrHead.value() + self.ImportWindow.FrFoot.value())

            # assume dataset is as close to square as possible, factorize xy to (x,y)
            guessFramesFromDimZ(int(z))

    def guessFramesFromDimZ(z):
        """ Guess number of frames (x,y) from 3D dataset by finding the two largest integer factors that go into z without remainder """
        if z < 1:   # file holds less than one frame with the current settings; nothing to guess
            return
        x = round(np.sqrt(z))
        while z % x > 0:
            x -= 1

        self.importScanGuessed = True
        self.ImportWindow.DNFrX.setValue(x)
        self.ImportWindow.DNFrY.setValue(z // x)

    def getDimFromName(filename):
        """
        Guess dataset size from fileName in the following style (only the first match):
            fileName = 'fooAxBxCxDbar', where A,B,C,D are integers:
                            A = NPxX
                            B = NPxY
                            C = NFrX
                            D = NFrY
        """

        name = os.path.basename(filename)
        s = re.search(r'_x(\d+)_y(\d+)\.raw$', name)             # standard EMPAD naming scheme
        t = re.search(r'(\d+)x(\d+)x(\d+)x(\d+)', name)          # above described naming scheme
        if s:
            DNFrX, DNFrY = [int(ii) for ii in s.groups()]
            DNPxX = DNPxY = 128
        elif t:
            DNPxX, DNPxY, DNFrX, DNFrY = [int(ii) for ii in t.groups()]
        else:
            return  # no match; leave the UI values as they are
        if not all(1 <= n <= 1_000_000 for n in (DNPxX, DNPxY, DNFrX, DNFrY)):
            return  # numbers, but not a dataset's size

        self.importScanGuessed = False
        self.ImportWindow.DNPxX.setValue(DNPxX)
        self.ImportWindow.DNPxY.setValue(DNPxY)
        self.ImportWindow.DNFrX.setValue(DNFrX)
        self.ImportWindow.DNFrY.setValue(DNFrY)

    def returnKeys(obj):
        datasetKeys = []

        def allkeys(obj):
            keys = (obj.name,)
            if isinstance(obj, h5py.Group):
                for key, value in obj.items():
                    if isinstance(value, h5py.Group):
                        keys = keys + allkeys(value)
                    elif isinstance(value, h5py.Dataset):
                        keys = keys + (value.name,)
                        datasetKeys.append(value.name)
            return keys
        allkeys(obj)
        return datasetKeys

    # block slots/signals whilst updating UI values
    with all_signals_blocked(self):
        # Default values/properties
        notes = None
        err = 0  # TODO
        problem = ""          # what to tell instead of "data type not supported"
        self.T.dm = []
        self.T.h5 = []
        self.T.fileTail = 0
        self.importScanGuessed = False
        self.ImportWindow.DataOffset.setValue(0)
        self.ImportWindow.FrHead.setValue(0)
        self.ImportWindow.FrFoot.setValue(0)
        self.ImportWindow.DNPxX.setValue(1)
        self.ImportWindow.DNPxY.setValue(1)
        self.ImportWindow.DNFrX.setValue(1)
        self.ImportWindow.DNFrY.setValue(1)

        # Medipix data are saved as a .mib file of varying bit-depth as unsigned integers of the next highest class
        #   (i.e. 12-bit is saved as a 16-bit unsigned integer) with big-endian ordering.
        # EMPAD data are saved as a .raw file with 32-bit depth with little endian ordering.
        # Fiji/ImageJ tend to save their files with big-endian ordering, though this is also system- and user-dependent.
        # H5 and other binary/raw data types are allowed, but user-dependent.

        # available data types and their plain text names
        dataType = ['unknown', 'i1', 'u1', 'i2', 'u2', 'f4', 'i4', 'u4', 'f8', 'i8', 'u8']
        dataTypeText = [
            'Select Data Type...',
            '8-bit Signed',
            '8-bit Unsigned',
            '16-bit Signed',
            '16-bit Unsigned',
            '32-bit Real',
            '32-bit Signed',
            '32-bit Unsigned',
            '64-bit Real',
            '64-bit Signed',
            '64-bit Unsigned']

        # add to combobox
        self.ImportWindow.ImpDataType.clear()
        for dtt, dt in zip(dataTypeText, dataType):
            self.ImportWindow.ImpDataType.addItem(dtt, dt)

        # default to "Select Data Type..." prompt
        self.ImportWindow.ImpDataType.setCurrentIndex(0)

        # start with h5 directory combobox cleared and disabled
        if new_file and source is not self.ImportWindow.ImpSubImg:
            self.ImportWindow.ImpSubImg.clear()
            self.ImportWindow.ImpSubImg.setEnabled(False)

        # default to "little endian"
        self.ImportWindow.ImpByteOrder.setCurrentIndex(0)

    if os.path.isfile(self.ImportWindow.ImpFilePath.text()):
        if self.T.fileKind == "empad":
            from .io.empad import EMPAD_PIXELS, detect_empad, scan_from_name  # noqa: E402
            iw = self.ImportWindow
            layout = detect_empad(iw.ImpFilePath.text(), self.T.FileSize)
            iw.DNPxX.setValue(EMPAD_PIXELS)
            iw.DNPxY.setValue(EMPAD_PIXELS)
            iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData('f4'))
            iw.ImpByteOrder.setCurrentIndex(iw.ImpByteOrder.findData('l'))
            if layout is None:
                iw.FrFoot.setValue(0)
                notes = ('The file size does not match EMPAD v1 (128x128 float32 frames + 1024-byte footer) '
                         'or v2 (no footer). Check the file type.')
            else:
                iw.FrFoot.setValue(layout.footer)
                iw.DNFrX.setValue(layout.scan[0])
                iw.DNFrY.setValue(layout.scan[1])
                self.importScanGuessed = layout.scan != scan_from_name(iw.ImpFilePath.text())
                notes = ('EMPAD v{}: 128x128 pixels, 32-bit real, little endian\n{}\nScan {} x {} ({} frames)'.format(
                    layout.version,
                    '1024-byte footer after each frame' if layout.footer else 'no frame footer',
                    layout.scan[0], layout.scan[1], layout.n_frames))

        elif self.T.fileKind == "medipix":
            # available data types and their plain text names - Medipix edition
            dataType = ['unknown', 'u1', 'u2', 'u4']
            dataTypeText = [
                'Select Data Type...',
                '1 or 6-bit Padded Unsigned',
                '12-bit Padded Unsigned',
                '24-bit Padded Unsigned']

            # add to combobox
            with signals_blocked(self.ImportWindow.ImpDataType):
                self.ImportWindow.ImpDataType.clear()
                for dtt, dt in zip(dataTypeText, dataType):
                    self.ImportWindow.ImpDataType.addItem(dtt, dt)

            # check .mib file header
            fmeta = np.fromfile(self.ImportWindow.ImpFilePath.text(), dtype=np.uint8, count=128)
            fmeta = re.split(",", ''.join(chr(i) for i in fmeta))

            if (len(fmeta) >= 7) and (fmeta[6][0].casefold() in ("u", "r")):
                # Re-read with known header size
                fmeta = np.fromfile(self.ImportWindow.ImpFilePath.text(), dtype=np.uint8, count=int(fmeta[2]))
                fmeta = re.split(",", ''.join(chr(i) for i in fmeta))
                datatype = fmeta[6].casefold()
                bitsize = int(fmeta[-2])
                if datatype.startswith('u'):
                    match bitsize:
                        case 1 | 6:
                            self.ImportWindow.ImpDataType.setCurrentIndex(1)
                        case 12:
                            self.ImportWindow.ImpDataType.setCurrentIndex(2)
                        case 24:
                            self.ImportWindow.ImpDataType.setCurrentIndex(3)

                self.ImportWindow.FrHead.setValue(int(fmeta[2]))
                self.ImportWindow.ImpByteOrder.setCurrentIndex(1)  # 'b'
                self.ImportWindow.DNPxX.setValue(int(fmeta[4]))
                self.ImportWindow.DNPxY.setValue(int(fmeta[5]))
                notes = 'Dim: X = ' + str(int(fmeta[4])) + ', Y = ' + str(int(fmeta[5])) + '\nData type: ' + fmeta[6] + \
                    '\nPixel depth: ' + str(bitsize) + ' bit\n' 'Frame header: ' + str(int(fmeta[2])) + ' bytes\nBig endian'
                guessFramesFromSize()
                getDimFromName(self.ImportWindow.ImpFilePath.text())
            else:
                notes = 'Unrecognizable as a Medipix/.mib file.'
                err = -1

        elif self.T.fileKind == "mrc":
            # Read in MRC header - first 1024 bytes
            map = np.fromfile(self.ImportWindow.ImpFilePath.text(), count=212, dtype=np.uint8)
            map = ''.join(chr(let) for let in map[-4:])

            if map == "MAP ":
                # Bytes for Endianness
                e = np.fromfile(self.ImportWindow.ImpFilePath.text(), count=2, dtype=np.uint8, offset=212)
                if e[0] == 68 and e[1] in [65, 68]:
                    self.ImportWindow.ImpByteOrder.setCurrentIndex(0)  # 'l'
                    bo = 'Little Endian'
                elif e[0] == 17 and e[1] == 17:
                    self.ImportWindow.ImpByteOrder.setCurrentIndex(1)  # 'b'
                    bo = 'Big Endian'
                else:
                    bo = 'Unknown Endianness'

                # X, Y and Z: data is structured as 3D
                dim = np.fromfile(self.ImportWindow.ImpFilePath.text(), count=3, dtype=np.uint32)
                self.ImportWindow.DNPxX.setValue(dim[0])
                self.ImportWindow.DNPxY.setValue(dim[1])
                self.ImportWindow.DNFrX.setValue(dim[2])

                guessFramesFromDimZ(dim[2])
                getDimFromName(self.ImportWindow.ImpFilePath.text())

                dataType = np.fromfile(self.ImportWindow.ImpFilePath.text(), count=1, dtype=np.uint32, offset=12)
                match dataType:
                    case 0:
                        self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData('i1'))
                        tnote = '8-bit Signed Integer'
                    case 1:
                        self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData('i2'))
                        tnote = '16-bit Signed Integer'
                    case 2:
                        self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData('f4'))
                        tnote = '32-bit Real Float'
                    case 3:
                        tnote = '16-bit Complex Signed Integer, unsupported'
                    case 4:
                        tnote = '32-bit Complex Float, unsupported'
                    case 6:
                        self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData('u2'))
                        tnote = '16-bit Unsigned Integer'
                    case 12:
                        tnote = '16-bit Float, unsupported'
                    case other:
                        tnote = 'Uknown data type'

                # data start after the 1024-byte header and any extended header (NSYMBT, word 24)
                n_ext = int(np.fromfile(self.ImportWindow.ImpFilePath.text(), count=1, dtype=np.int32, offset=92)[0])
                self.ImportWindow.DataOffset.setValue(1024 + max(0, n_ext))
                notes = 'Dim: X = ' + str(dim[0]) + ', Y = ' + str(dim[1]) + ', Z = ' + str(dim[2]) + \
                    '\n' + tnote + ', ' + bo + '\n** MRC data start after a {}-byte header'.format(
                        self.ImportWindow.DataOffset.value())
            else:
                notes = 'Unrecognizable as MRC.\n\n"MAP " word missed.'
                err = -1
                return
        elif self.T.fileKind == "dm":
            notes = prepDM(self, source, adopt=new_file)
            images = getattr(self.T.dm, "images", None)
            if images:
                self.importScanGuessed = len(images[max(0, self.ImportWindow.ImpSubImg.currentIndex())].dims) < 4
        elif self.T.fileKind == "hdf5":
            try:
                self.T.h5 = h5py.File(self.ImportWindow.ImpFilePath.text())
                keys = returnKeys(self.T.h5)
            except BaseException:
                notes = 'Read HDF5 file error'
                err = -1
            else:
                keys = [key for key in keys if 2 <= len(_h5dataset(self.T.h5, key).shape or ()) <= 4]
                if not keys:
                    problem = notes = 'No 2-, 3- or 4-D dataset in this file'
                    with signals_blocked(self.ImportWindow.ImpSubImg, self.ImportWindow.ImpDataType):
                        self.ImportWindow.ImpSubImg.clear()
                        self.ImportWindow.ImpDataType.setCurrentIndex(0)        # unknown: not importable
                    err = -1

            if err != -1:
                # enable subimage dropdown
                self.ImportWindow.ImpSubImg.setEnabled(True)

                # List the datasets and select the largest, for a new file (or a list that does not match
                # it); otherwise keep the dataset picked (in the dropdown, or before a file-type change)
                listed = [self.ImportWindow.ImpSubImg.itemText(i) for i in range(self.ImportWindow.ImpSubImg.count())]
                if (new_file and source is not self.ImportWindow.ImpSubImg) or listed != keys:
                    # List all images' names in `self.ImportWindow.ImpSubImg`
                    with signals_blocked(self.ImportWindow.ImpSubImg):
                        datasets = [_h5dataset(self.T.h5, key) for key in keys]
                        pdim = [0 if _h5problem(ds) else ds.size for ds in datasets]
                        self.ImportWindow.ImpSubImg.clear()
                        self.ImportWindow.ImpSubImg.addItems(keys)
                    self.ImportWindow.ImpSubImg.setCurrentIndex(np.argmax(pdim))

                # Info of selected sub-image
                h5i = _h5dataset(self.T.h5, keys[self.ImportWindow.ImpSubImg.currentIndex()])

                problem = _h5problem(h5i)
                if problem:
                    notes = problem
                else:
                    # Read dimensions (ry, rx, py, px); a 3-D stack (n, py, px) has n frames, a 2-D dataset one
                    # (the old padding discarded its result, so anything below 4-D raised IndexError)
                    from .io.axis_order import canonical_dims
                    dims = canonical_dims(h5i.shape, self.ImportWindow.ImpAxisOrder.currentData() or "kr")
                    self.ImportWindow.DNPxX.setValue(dims[3])
                    self.ImportWindow.DNPxY.setValue(dims[2])
                    self.ImportWindow.DNFrX.setValue(dims[1])
                    self.ImportWindow.DNFrY.setValue(dims[0])

                    # Find offset, file tail, data type, byte-order of dataset
                    offset = h5i.id.get_offset()      # None for chunked/compressed datasets (read via h5py)
                    offset = -1 if offset is None else int(offset)
                    if offset == -1:
                        self.ImportWindow.DataOffset.setValue(0)
                        noteoffs = 'This dataset is not "contiguous", thus data offset is unknown.'
                    else:
                        self.ImportWindow.DataOffset.setValue(offset)
                        noteoffs = "Selected dataset's offset is {} bytes.".format(offset)

                    self.T.fileTail = self.T.FileSize - self.ImportWindow.DataOffset.value() - h5i.nbytes  # bytes, not elements

                    # set datatype
                    self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData(_h5code(h5i)))

                    if ">" in h5i.dtype.str:
                        self.ImportWindow.ImpByteOrder.setCurrentIndex(1)
                        bo = 'Big Endian'
                    else:
                        self.ImportWindow.ImpByteOrder.setCurrentIndex(0)
                        bo = 'Little Endian'

                    notes = "Dim: X = {:d}, Y = {:d}, Z = {:d}, W = {:d}\n{:s}, {:s}\n{:s}".format(
                        *dims, bo, str(h5i.dtype), noteoffs)

                    # a py4DSTEM file: describe the DataCube's calibration when it is the dataset selected
                    notes += _emdNotes(self, str(h5i.name), adopt_kV=new_file)
                    if len(h5i.shape) == 3:       # a stack of frames: guess the scan from the frame count
                        guessFramesFromDimZ(dims[1])
        else:
            getDimFromName(self.ImportWindow.ImpFilePath.text())
            self.ImportWindow.ImpDataType.setCurrentIndex(self.ImportWindow.ImpDataType.findData("f4"))  # 32-bit float
            notes = "Custom import"
    else:
        notes = "File path is invalid"
        err = -1

    self.ImportWindow.ImpFileMetaNotes.setText(notes)
    if problem or (self.ImportWindow.ImpDataType.currentIndex() == 0 and err != -1):
        _ = notifDLG(
            self,
            self.ImportWindow,
            "warn",
            problem or "The data type indicated in the file's metadata is not supported/recognized.",
            "Dataset Not Supported" if problem else "Invalid Data Type!")

    # Reset import range selections
    rangeImportExport(self, self.ImportWindow.DNPxX)
    rangeImportExport(self, self.ImportWindow.DNFrX)

    # generate placeholder images #TODO #DELETE?
    # self.Fig.Preview.Image = np.zeros(self.D.NPx)
    # self.Fig.Diffraction.Image = np.zeros(self.D.NPx)
    # self.Fig.Diffraction.Real = np.zeros(self.D.NFr)

    importBoxInput(self, None)


_SENDER = object()


def importBoxInput(self, source=_SENDER):
    """Check the import ranges and memory against the file.

    *source* is the range widget that changed; by default ``self.sender()``
    (valid only when this runs as a slot: callers outside a slot pass it).
    """

    def checkMem(nPx, nFr, byte_size):
        # Display estimated size in green if matches actual size, brown if smaller, red if larger
        from ..gui.theme import set_state
        if self.T.EstSize == self.T.FileSize:
            set_state(self.ImportWindow.ImpEstFilesize, "ok")
        elif self.T.EstSize < self.T.FileSize:
            set_state(self.ImportWindow.ImpEstFilesize, "warn")
        else:
            set_state(self.ImportWindow.ImpEstFilesize, "error")

        # keep the same font after changing color
        self.ImportWindow.ImpEstFilesize.setFont(self.ImportWindow.ImpActualFilesize.font())

        # Estimate the amount of memory needed to hold the largest arrays in memory
        # Estimate of the distance to the far corner of the diffraciton pattern
        # est_mem = np.prod([nPx,nFr]) \                                        # self.Data
        #         + nFr.prod()*(2*np.floor(np.linalg.norm(nPx/2))+1) \          # self.adfImages
        #         + 10*nFr.prod() + 2*nPx.prod()  \                             # self.Fig[id].Image
        #         + 10*nPx.prod()                                               # self.Mask
        nPx, nFr = np.asarray(nPx, np.int64), np.asarray(nFr, np.int64)    # 32-bit integers overflow on Windows
        est_mem = np.prod([nPx, nFr]) \
            + nFr.prod() * (2 * np.floor(np.linalg.norm(nPx / 2)) + 1) \
            + 10 * nFr.prod() + 2 * nPx.prod() \
            + 10 * nPx.prod()
        self.T.EstMem = est_mem * byte_size

        notes = "Estimated memory usage: {:.3f} GiB.".format(self.T.EstMem / (1024**3))

        # note it if the dataset will not fit in memory (asked once, on Import — a dialog here
        # popped up on every keystroke while the dimensions were being typed)
        if self.T.EstMem > self.C.MemTot:
            notes += "\nWARNING: Size of dataset is larger than the system memory!"

        notes += "\nSystem byte order: " + self.C.EndianTxt[self.C.SysEndian] + "."

        return notes

    def checkGPUMEM(nPx, nFr):
        """Note whether the dataset fits on the selected GPU.

        Only the dataset goes to the GPU (as float32, or 8/16-bit integers as they are when float32
        does not fit: ``compute.backend.RESIDENT_NATIVE_INTEGERS``), and the compute code falls back to the CPU
        by itself when it does not fit (``compute.backend``), so this informs and never switches
        the GPU off.  (The old check compared the system-RAM estimate for everything with the
        card's total memory, and switched the GPU off.)
        """
        from .compute.backend import _Resident
        from .io.raw import memory_type_for
        igpu = self.ImportWindow.ImpGPU.currentData()
        if igpu is None:
            return "GPU off: computing on the CPU."
        name = self.C.GPUname[igpu] if igpu < len(self.C.GPUname) else f"GPU {igpu}"
        try:
            binned = self.ImportWindow.ImpPxPart.isChecked() and self.ImportWindow.IPxD.value() > 1
            dtype = memory_type_for(self.ImportWindow.ImpDataType.currentData() or "f4", binned)
        except (TypeError, AttributeError):
            dtype = np.dtype(np.float32)
        n_values = int(np.prod(nPx)) * int(np.prod(nFr))
        need = n_values * 4
        try:
            free, total = torch.cuda.mem_get_info(igpu)
        except Exception as exc:                     # driver problem etc.: say so, keep the choice
            return f"GPU {igpu} ({name}): could not read its memory ({exc}); the CPU is used if it fails."
        gib = 1024**3
        choice = _Resident.choose_storage(dtype, n_values, free)
        if choice is not None:
            need = n_values * choice[0].itemsize
        head = f"GPU {igpu} ({name}): {free / gib:.2f} of {total / gib:.2f} GiB free; dataset needs {need / gib:.2f} GiB."
        if choice is None:
            return head + " It will not fit, so computations run on the CPU."
        if choice[0] != np.float32:
            return head + (f" Kept on the GPU as {choice[0].itemsize * 8}-bit integers (float32 would not fit): "
                           "slower than float32, faster than the CPU.")
        return head + " The dataset is kept on the GPU."

    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    self.ImportWindow.ImpEstFilesize.clear()       # clear estimated file size
    notes = None                                   # initialize notes in case file is not on path
    if source is _SENDER:
        source = self.sender()                     # capture UI component that triggered this callback
    diffraction_src = real_src = source

    if os.path.isfile(self.ImportWindow.ImpFilePath.text()):

        # Update Diffraction and Real-space import ranges; use default source if
        # self.sender() is not a range UI component
        describe = getattr(source, "accessibleDescription", None)
        if describe is None or "Diffraction" not in describe():
            diffraction_src = self.ImportWindow.IPxD
        if describe is None or "Real" not in describe():
            real_src = self.ImportWindow.IFrD

        dnote, _, _, nPx, _ = rangeImportExport(self, diffraction_src)
        rnote, _, _, nFr, _ = rangeImportExport(self, real_src)

        notes = dnote + rnote

        # Enable/Disable Range UIs
        self.ImportWindow.ImpPxPart.setEnabled(True)
        self.ImportWindow.ImpFrPart.setEnabled(True)

        # Current dataset dimensions
        irng = [nPx, nFr]

        # Allow virtual memory mapping of the whole dataset stored by offset (raw/EMPAD with or without
        # frame headers/footers, any data type and byte order, MRC, DM, contiguous HDF5): every
        # calculation converts the mapped data a block at a time.  Not for a partial (cropped, binned,
        # sampled) import, nor for chunked/compressed HDF5, which have no single data offset.
        if (not self.T.fileKind == "hdf5" or self.ImportWindow.DataOffset.value() > 0) and (
                self.ImportWindow.ImpAxisOrder.currentData() == "kr") and (
                str(self.ImportWindow.ImpDataType.currentData() or "unknown") != "unknown") and (
                not self.ImportWindow.ImpPxPart.isChecked() and not self.ImportWindow.ImpFrPart.isChecked()):
            self.ImportWindow.ImpMemType.setEnabled(True)
        else:
            self.ImportWindow.ImpMemType.setEnabled(False)
            self.ImportWindow.ImpMemType.setCurrentIndex(0)  # Physical Memory

        # A header or footer belongs to a frame stored in one piece: not with the pixels of all frames interleaved
        interleaved = (self.ImportWindow.ImpAxisOrder.currentData() or "kr").startswith("rk")
        for box in (self.ImportWindow.FrHead, self.ImportWindow.FrFoot):
            box.setEnabled(not interleaved)
            if interleaved and box.value():
                with signals_blocked(box):
                    box.setValue(0)

        # Calculate dataset size and memory usage
        if self.ImportWindow.ImpDataType.currentData() != "unknown":
            byte_size = self.ByteSize[self.ImportWindow.ImpDataType.currentData()]
            self.T.EstSize = self.ImportWindow.DataOffset.value() + self.T.fileTail \
                + (self.ImportWindow.FrHead.value()
                    + self.ImportWindow.DNPxX.value() * self.ImportWindow.DNPxY.value() * byte_size + self.ImportWindow.FrFoot.value()) \
                * self.ImportWindow.DNFrX.value() * self.ImportWindow.DNFrY.value()
            self.ImportWindow.ImpEstFilesize.setText(
                _fmt_size(self.T.EstSize))

            if np.issubdtype(self.ImportWindow.ImpDataType.currentData(), np.integer):
                # integers are kept as integers (callbacks.io.raw.memory_type_for); binned ones widened
                from .io.raw import memory_type_for
                binned = self.ImportWindow.ImpPxPart.isChecked() and self.ImportWindow.IPxD.value() > 1
                held = memory_type_for(self.ImportWindow.ImpDataType.currentData(), binned)
                if held.itemsize != byte_size:
                    notes += f"\nBinned integers are held as {held.itemsize * 8}-bit integers, so the sums cannot overflow."
                byte_size = held.itemsize

            notes += "\nImport by " + self.ImportWindow.ImpMemType.currentText() + "\n" + checkMem(nPx, nFr, byte_size) + "\n\n"
            notes += checkGPUMEM(nPx, nFr)

        # Allow to swap dataset/keep parameters if the dimensions are identical and self.D is not None
        # self.ImportWindow.ImpKeepP.Enable = ~isempty(self.D) and isequal(irng,
        # [self.D.NPxX self.D.NPxY self.D.NFrX self.D.NFrY])
        # (irng is two (x, y) arrays: compared with the four sizes it was never equal, so the box
        # stayed disabled, ticked by File > Swap Dataset and impossible to untick)
        dims = [int(nPx[0]), int(nPx[1]), int(nFr[0]), int(nFr[1])]
        d = self.D
        loaded = d is not None and self.Data is not None
        same = d is not None and loaded and dims == [d.NPxX, d.NPxY, d.NFrX, d.NFrY]
        self.ImportWindow.ImpKeepP.setEnabled(same)
        if not same:
            self.ImportWindow.ImpKeepP.setChecked(False)
        if self.ImportWindow.ImpKeepP.isChecked():
            notes += "\n\nSwapping dataset - keeping current setups/alignments etc."
        elif d is not None and loaded and not same:
            notes += "\n\nSwap Dataset needs the size of the loaded dataset ({} x {} px, {} x {} positions).".format(
                d.NPxX, d.NPxY, d.NFrX, d.NFrY)

    # update notes in the text field
    self.ImportWindow.ImpNotes.setText(notes)


def getImportInfo(self):
    """ Function to update current data info """
    from .scan_step import describeScanStep  # noqa: E402
    d = self.D
    d0 = self.T.prev_D
    notes = "File: " + d.filePath
    if d.subImg != '':
        notes += "\nSub-dataset: " + d.subImg

    notes += "\n\n# Current Data Info #" +\
        "\nByte Order: " + self.C.EndianTxt[d.ByteOrder] +\
        "\nData Type: " + np.dtype(d.DataType).name +\
        "\nByte Size: " + str(d.ByteSize) + " bytes" +\
        "\n{:s} (X\u2A2FY): {:d}\u2A2F{:d}".format("Diffraction", *d.NPx) +\
        (", X and Y swapped" if d.Transposed else "") +\
        "\n{:s} (X\u2A2FY): {:d}\u2A2F{:d}".format("Real-space", d.NFrX, d.NFrY) +\
        "\nScan Step: " + describeScanStep(d) +\
        "\n\n# Data Structure in File #" +\
        "\nData Offset: " + str(d0.Offset) + " bytes" +\
        "\nFrame Header: " + str(d0.FrHead) + " bytes" +\
        "\nFrame Footer: " + str(d0.FrFoot) + " bytes" +\
        "\nByte Order: " + self.C.EndianTxt[d0.ByteOrder] +\
        "\nData Type: " + np.dtype(d0.DataType).name +\
        "\nByte Size: " + str(d0.ByteSize) + " bytes" +\
        "\n\n# File Meta Info Notes #\n" + d0.NoteFileMeta + '\n' +\
        "\n\n# Import Option Notes #\n" + d0.NoteImp + '\n'

    return notes


def rangeImportExport(self, src):
    """Keep the partial-import fields of one space consistent and describe the selection.

    *src* is the widget that changed; its accessible description says which
    space it belongs to ("Import Diffraction" or "Import Real").  Diffraction pixels
    are binned (each output pixel sums a ``bin x bin`` block); probe positions
    are sampled (every n-th one is kept).  Start points are 0-based.

    When the on-disk dimensions change, or partial import is switched on or
    off, the selection is reset to everything.

    Returns
    -------
    notes : str
    step : int
        Binning distance (diffraction) or sampling interval (scan).
    start, count, end : np.ndarray of int, each (x, y)
        First index, number of output points and last index read (inclusive).
    """
    iw = self.ImportWindow
    diffraction = "Diffraction" in src.accessibleDescription()
    U = "Px" if diffraction else "Fr"
    n = np.array([getattr(iw, "DN" + U + "X").value(), getattr(iw, "DN" + U + "Y").value()], dtype=int)
    x1, y1, cx, cy, step_w = (getattr(iw, name) for name in
                              ("I" + U + "X1", "I" + U + "Y1", "IN" + U + "X", "IN" + U + "Y", "I" + U + "D"))
    part = getattr(iw, "Imp" + U + "Part")
    reset = src in (getattr(iw, "DN" + U + "X"), getattr(iw, "DN" + U + "Y"), part) or not part.isChecked()

    with signals_blocked(x1, y1, cx, cy, step_w):
        step_w.setRange(1, max(1, int(n.min())))
        if reset:
            step_w.setValue(1)
        step = step_w.value()
        for start_w, count_w, size in ((x1, cx, n[0]), (y1, cy, n[1])):
            # last start that still leaves room for one output point
            start_w.setRange(0, max(0, size - (step if diffraction else 1)))
            if reset:
                start_w.setValue(0)
            room = size - start_w.value()
            most = room // step if diffraction else (room - 1) // step + 1
            count_w.setRange(1, max(1, most))
            count_w.setValue(max(1, most) if reset else min(count_w.value(), max(1, most)))

    if not diffraction and src in (iw.DNFrX, iw.DNFrY):   # preview any probe position of the file
        with all_signals_blocked(self):
            self.PvFrX.setRange(0, n[0] - 1)
            self.PvFrY.setRange(0, n[1] - 1)

    start = np.array([x1.value(), y1.value()], dtype=int)
    count = np.array([cx.value(), cy.value()], dtype=int)
    end = start + count * step - 1 if diffraction else start + (count - 1) * step

    what = "Diffraction pixels" if diffraction else "Scan positions"
    unit = "px" if diffraction else "fr"
    how = (f", binned {step} x {step}" if diffraction else f", every {step}") if step > 1 else ""
    notes = "{}: {} x {} {} from x = {}-{}, y = {}-{}{}\n".format(
        what, count[0], count[1], unit, start[0], end[0], start[1], end[1], how)
    return notes, step, start, count, end


# Function to unload data and clean all images


def unloadData(self, keep_p=False):
    """ Function to unload data and clean all images """
    from .appClass import A, P, Mask, Prev
    from .window_manager import enableWindows  # deferred to break circular import
    enableWindows(self, False)  # Disable windows for the data unload process
    self.computeThread.waitIdle()   # no calculation on the dataset being unloaded is shown
    self.setWindowTitle('Quant4D')
    self._sharedData = False    # the next dataset says whether it shares a caller's array
    # Whether to swap dataset only, without changing any existing parameters
    if not keep_p:
        # clear all axes
        from .profile_tools import closeTools  # noqa: E402
        closeTools(self)            # line profile / FFT tools: their annotations go with the axes
        for id in self.Fig:
            fig = self.Fig[id]
            fig.Image = None
            fig.ax.cla()
            install_view_transform(fig.ax)     # cla() drops the orientation transform
            fig.axisArrows = []
            fig.canvas.draw_idle()
            self.ImageAx[id] = None
        self.SettingsWindow.HistAxes.axes.cla()
        self.SettingsWindow.HistAxes.figure.canvas.draw_idle()

        # the axes were cleared above, so the annotation artists are already gone;
        # fresh namespaces drop every remaining reference to them
        from .beam_fit import reset as resetBeamFit  # noqa: E402
        resetBeamFit(self)          # puts the iCoM background back, which is not part of P
        setattr(self, 'P', P())
        setattr(self, 'A', A())
        setattr(self, 'Mask', Mask())
        # self.ImgD = [] #TODO
        self.CDT.setRowCount(0)       # custom detector tables
        self.CDDTable.setRowCount(0)

    # Remove all data from GPU if in use #TODO
    # try:
    #    if self.D.GPU > 0:
    #        reset(parallel.gpu.GPUDevice.getDevice(self.D.GPU))
    #        gpuDevice([])
    # except:
    #    pass

    # Clear data, parameters and Axes; free the copy of the dataset held on the GPU
    compute.release_device_data()
    self.Data = None
    self.Memfile = None
    # setattr(self,'D',D()) #TODO #DELTE
    setattr(self, "D", None)
    setattr(self, 'Prev', Prev())


def importData(self):
    from .io.file_reader import readFile  # noqa: E402
    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    if os.path.isfile(self.ImportWindow.ImpFilePath.text()):
        # a new dataset: the line profiles, FFTs and measurements of the old one end
        from .profile_tools import closeTools  # noqa: E402
        closeTools(self)
        # Set save/export filenames etc.
        self.setWindowTitle(self.fileName)
        # the status bar names the file being read now, not the dataset it replaces once the read is done
        status = getattr(self, "StatusSummary", None)
        if status is not None:
            status.setText(f"{self.fileName}: importing…")
            status.setToolTip(self.ImportWindow.ImpFilePath.text())
        self.SaveWindow.SaveDir.setText(self.fileDir)
        self.SaveWindow.SaveImgPrefix.setText(self.fileName.replace(self.fileExt, "") + "_")
        from .save_export import prefillExportName  # noqa: E402
        prefillExportName(self, self.fileName.replace(self.fileExt, ""))

        # TODO
        # if self.T.fileKind == "medipix":
        #     readMRC(self)
        # elif self.T.fileKind == "empad":
        try:
            readFile(self)
        except BaseException:
            unloadData(self)
            notifDLG(self, self, 'error', 'Error during Import!', 'Error!')
            from .window_manager import enableWindows  # deferred to break circular import
            enableWindows(self, True)

        # Start file reading here
        # if ~isempty(self.D.h5ds) % HDF5 import
        #    data = zeros(npx, npy, nfx, nfy, dtype1); % Pre-allocate array
        #    fid = H5F.open(self.D.filePath);   dset_id = H5D.open(fid, self.D.h5ds);
        #    file_space_id = H5S.create_simple(4, [dnfy dnfx dnpy dnpx], []);
        #    mem_space_id = H5S.create_simple(2, [npy*pd npx*pd], []);
        #    % data = H5D.read(dset_id,'H5ML_DEFAULT','H5S_ALL','H5S_ALL','H5P_DEFAULT'); % Read whole
        #    for ify = 1:nfy
        #      for ifx = 1:nfx
        #        if ~isvalid(self.T.progDLG), err = -1; break; end % Cancel if progress window closed
        #        self.T.frameJ(1) = (ify-1)*nfx + ifx; % Update processed Frame Number for progress update
        #        H5S.select_hyperslab(file_space_id, 'H5S_SELECT_SET', [fy1+(ify-1)*fd, fx1+(ifx-1)*fd, py1, px1]-1, ...
        #          [],[], [1 1 npy*pd npx*pd]); % Read 1 frame at a time; C-like array indices for H5 low-level APIs
        #        frame = H5D.read(dset_id, 'H5ML_DEFAULT', mem_space_id, file_space_id, 'H5P_DEFAULT');
        #        if pd > 1, frame = squeeze(sum(reshape(frame, [pd npx pd npy]), [1 3])); end % Pixel binning
        #        data(:, :, ifx, ify) = frame; % Store frame
        #      end
        #      if err == -1, break; end
        #    end
        #    % Close opened handles
        #    H5S.close(mem_space_id);  H5S.close(file_space_id);  H5D.close(dset_id);  H5F.close(fid);
        #    data = reshape(data, self.D.NPxS, self.D.NFrS); % Make dataset a 2D array
        #    self.Data = data;
        #  elseif self.D.mem == "Physical Memory" % General reading method; read data into physical memory
        # if self.D.mem == "Physical Memory": #General reading method; read data into physical memory
        #  data = zeros(npx, npy, nfx, nfy, dtype1) # Pre-allocate array
        #  dfrSize = hdr+dnpx*dnpy*bsize+ftr # frame size including header/footer
        #  fid = fopen(self.D.filePath,'r')
        #  for ify = 1:nfy:
        #      for ifx = 1:nfx:
        #          if ~isvalid(self.T.progDLG):
        #              err = -1
        #              break # Cancel if progress window closed
        #          self.T.frameJ(1) = (ify-1)*nfx + ifx # Update processed Frame Number for progress update
        #          # Read 1 frame at a time; move cursor to "frame offset" + "pixel Y offset" in file dataset
        #          dfx = fx1+(ifx-1)*fd;  dfy = fy1+(ify-1)*fd; % Frame indices in dataset file
        #          fseek(fid, offs + (dfx-1 + (dfy-1)*dnfx) * dfrSize + hdr + ((px1-1) + (py1-1)*dnpx) * bsize, 'bof')
        #          frame = fread(fid, [dnpx, npy*pd], dtype, 0, order) # Read including "pixel X offset"
        #          if npx*pd ~= dnpx:
        #              frame = frame(px1:px1+npx*pd-1, :) # Crop "pixel X offset" off from array memory
        #          if pd > 1:
        #              frame = squeeze(sum(reshape(frame, [pd npx pd npy]), [1 3])) # Pixel binning
        #          data[:, :, ifx, ify] = frame # Store frame
        #  if err == -1:
        #      break
        #
        #  data = reshape(data,self.D.NPxS,self.D.NFrS) # Make dataset a 2D array
        #  self.Data = data;
        # elseif self.D.mem == "Virtual Mapping" % Virtual memory mapping
        #  % Create a memory mapped file, rather than reading the file directly into memory
        #  if ~strcmp(self.C.SysEndian, order)
        #    error("Dataset's endianness is different to that of the system's!")
        #  end
        #
        #  if hdr == 0 and ftr == 0:
        #      self.Memfile = memmapfile(self.D.filePath,'Offset',offs, 'Format',{dtype1,[self.D.NPxS self.D.NFrS],'data'}, 'Repeat',1)
        #      self.Data = self.Memfile.Data.data
        #  else:
        #      error("Virtual memory with header/footer > 0 not supported yet.")

    else:
        msg = "File: " + self.ImportWindow.ImpFilePath.text() + " is not found!"
        ttl = "File not found!"
        notifDLG(self, self.ImportWindow, 'error', msg, ttl)


def importMask(self, space, path=None):
    """Ask for (or take) a mask image for ``space`` ("Real" or "Diffraction") and load it.

    Returns the mask as a float array of the image shape of that space, or
    ``None`` if the user cancelled or the file could not be used (the user is
    told why).
    """
    from .io.mask_file import MASK_EXTENSIONS, load_mask_image
    from .layout import diffraction_shape, real_shape

    space_name = "Real-space" if space == "Real" else "Diffraction"
    shape = real_shape(self.D) if space == "Real" else diffraction_shape(self.D)
    if path is None:
        patterns = " ".join("*" + e for e in MASK_EXTENSIONS)
        path, _ = qtw.QFileDialog.getOpenFileName(
            self, f"Select a {space_name} mask image of {shape[1]} x {shape[0]} pixels",
            self.D.fileDir or qtc.QDir.currentPath(), f"Images ({patterns});;All files (*.*)")
    if not path:
        return None
    try:
        im, notes = load_mask_image(path, shape)
    except (OSError, ValueError) as exc:
        notifDLG(self, self, 'warn', f"Could not use {os.path.basename(path)} as a mask:\n{exc}", 'Mask Not Imported')
        return None
    if notes:
        notifDLG(self, self, 'help', "Please note:\n" + "\n".join(notes), 'Mask Imported')
    return im
