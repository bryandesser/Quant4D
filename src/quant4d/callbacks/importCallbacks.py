from .appClass import D
from .import_io import gatherImportOptions, importBoxInput, importData, unloadData
from .io.file_reader import prepareData
from .menus import showPreviewDisplayControls
from .utils import notifDLG
import os


def importCallbacks(self):
    match self.sender():
        case self.ShowImportWdw:
            self.ImportWindow.show()
            # Swap Dataset is possible only with a dataset loaded and a file of its size: check now
            # (it was only checked once a file was picked, so the box could stay ticked and disabled)
            iw = self.ImportWindow
            if self.D is None or self.Data is None:
                iw.ImpKeepP.setChecked(False)
                iw.ImpKeepP.setEnabled(False)
            elif os.path.isfile(iw.ImpFilePath.text()):
                importBoxInput(self, None)
            # Enter Import Preview Mode
            if self.DetrMode.currentData() != "PrvwMod":
                self.DetrMode.setCurrentIndex(self.DetrMode.findData("PrvwMod"))
            else:                       # already in it (e.g. at startup): no mode change to show the controls
                showPreviewDisplayControls(self)

        case self.ImportWindow.ImportCancelButton:  # Hide window when closing
            cancelImport(self)

        case self.ImportWindow.ImportDataButton:  # Import data
            self.T.Preview = D()
            if not os.path.exists(self.ImportWindow.ImpFilePath.text()):
                notifDLG(self, self.ImportWindow, 'warn', 'The entered file path is invalid!', 'Invalid File!')
            elif self.ImportWindow.ImpDataType.currentData() == "unknown":
                notifDLG(self, self.ImportWindow, 'warn', 'Select the correct data type!', 'Select Data Type!')
            else:
                importBoxInput(self, None)    # a last look at the memory (RAM and the GPU's free memory now)
                in_memory = self.ImportWindow.ImpMemType.currentIndex() == 0
                if in_memory and (self.T.EstMem or 0) > self.C.MemTot:
                    sel = notifDLG(self, self.ImportWindow, 'quest',
                                   f"The dataset needs about {self.T.EstMem / 1024**3:.1f} GiB, more than this "
                                   f"computer's {self.C.MemTot / 1024**3:.1f} GiB of memory. Consider a partial "
                                   "(cropped, binned or sampled) import.", 'Size Exceeds System Memory!',
                                   ["Import anyway", "Cancel"])
                    if not str(sel or "").startswith("Import"):
                        return
                self.ImportWindow.hide()
                keep = self.ImportWindow.ImpKeepP.isChecked()
                transposed = keep and self.D is not None and self.D.Transposed
                if transposed and not in_memory:
                    from .datasetOptCallbacks import turnDetectorsBack
                    turnDetectorsBack(self)
                    transposed = False
                unloadData(self, keep)
                self.D = gatherImportOptions(self, False)
                self._transposeImport = transposed      # Swap Dataset: the detectors are for swapped axes
                self.T.prev_D = self.D  # Backup current `self.D`
                importData(self)

        case self.SettingsWindow.SwapDiffractionXY | self.SettingsWindow.SwapRealXY:  # Refresh axes settings etc when dimensions swapped
            prepareData(self, keep_beam=self.sender() is self.SettingsWindow.SwapRealXY, keep_mode=True)


def cancelImport(self):
    """Hide the Import window without importing (Cancel button, the window's X, Esc).

    Returns to the detector mode held before the preview, but only if there was one: with no dataset
    loaded (e.g. at startup) there is no previous mode, and the app must stay in Import Preview with
    the real and diffraction space images hidden."""
    self.ImportWindow.hide()
    self.ImportWindow.ImpKeepP.setChecked(False)      # a cancelled swap is not remembered
    previous = self.P.DetrMode
    if self.DetrMode.currentData() == "PrvwMod" and previous and self.Data is not None:
        index = self.DetrMode.findData(previous)
        if index >= 0:
            self.DetrMode.setCurrentIndex(index)


def previewImportOptions(self, warn: bool = True):
    """The Import window's options for previewing a frame (stored in ``self.T.Preview``), or None when
    the file path is invalid or the data type is unknown (with *warn*, a message says which)."""
    self.T.Preview = D()
    if not os.path.exists(self.ImportWindow.ImpFilePath.text()):
        if warn:
            notifDLG(self, self.ImportWindow, 'warn', 'The entered file path is invalid!', 'Invalid File!')
        return None
    if self.ImportWindow.ImpDataType.currentData() == "unknown":
        if warn:
            notifDLG(self, self.ImportWindow, 'warn', 'Select the correct data type!', 'Select Data Type!')
        return None
    self.T.Preview = gatherImportOptions(self, True)
    return self.T.Preview
