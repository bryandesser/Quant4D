from .import_io import getImportInfo
from .beam_fit import dataChanged, dataRestored, dataVersion, refresh as refreshBeamFit, swapAxes
from .utils import checkNaN, notifDLG
from .importCallbacks import importCallbacks
import numpy as np
from . import compute  # noqa: E402


def datasetOptCallbacks(self):
    match self.sender():
        case self.SettingsWindow.SwapByteOrder:  # Swap byte-order, then ask whether it is right
            # Only the diffraction pattern is updated while the user decides: the other windows
            # would show stale images, so they are hidden until the answer.
            hidden = [id for id in self.G.ImgID if id != "Diffraction" and self.Fig[id].isVisible()]
            for id in hidden:
                self.Fig[id].hide()
            keep, version = False, dataVersion(self)
            try:
                if not swapByteOrder(self, update=False):
                    return
                _showPatternOnly(self)
                sel = notifDLG(self, self, 'quest', "Is the current byte-order correct?",
                               'Byte Order Swap', ["Yes", "No. Revert"])
                keep = not str(sel or "").startswith("No")     # None when the dialog is dismissed
                if not keep:
                    swapByteOrder(self, update=False)          # back to the data the other images show
                    dataRestored(self, version)
                    _showPatternOnly(self)
            finally:
                for id in hidden:
                    self.Fig[id].show()
            if keep:
                dataChanged(self)                              # a beam-position fit is made again
                self.UpdateImages.trigger()                    # every image from the swapped data

        case self.SettingsWindow.SwapDiffractionXY:
            from .undo import paused
            with paused(self):              # (also while the question is open)
                swapDiffractionXY(self)

        case self.SettingsWindow.SwapRealXY:
            # Delete all Real-space ROIs;
            for ii in self.A.ROIs:
                try:
                    self.A.ROIs[ii].remove()
                except BaseException:
                    pass
                finally:
                    self.A.ROIs[ii] = None
            self.P.TransBeamInit = 1

            swapAxes(self, real=True)           # (also turns a beam-position fit off)

            # Swap real X/Y dimensions
            self.D.DNFrX, self.D.DNFrY = self.D.DNFrY, self.D.DNFrX
            self.D.NFrX, self.D.NFrY = self.D.NFrY, self.D.NFrX
            self.D.FrX1, self.D.FrY1 = self.D.FrY1, self.D.FrX1
            self.D.NFr = np.flip(self.D.NFr)

            # Re-prepare the imported data
            importCallbacks(self)

            showDatasetInfo(self)

        case other:
            checkDataNaN(self)


def isMapped(self) -> bool:
    """Whether the dataset is the file itself, mapped read-only (never written to)."""
    return isinstance(self.Data, np.memmap) or (
        isinstance(self.Data, np.ndarray) and not self.Data.flags.writeable
        and not getattr(self, "_sharedData", False))      # (a notebook's array is copied before a change)


def _transposePatterns(self) -> bool:
    """Swap x and y of every pattern in memory (a square detector); False, with a message, if they cannot be."""
    from .py4dstem_bridge import ownData  # noqa: E402
    from .window_manager import busyIndicator  # noqa: E402
    if isMapped(self):
        notifDLG(self, self, "warn",
                 "This dataset is mapped from the file (Virtual Mapping), which Quant4D never changes, so its "
                 "diffraction axes cannot be swapped.\n\nImport it into Physical Memory to swap them.",
                 "Dataset Is Read-Only")
        return False
    try:
        with busyIndicator(self):
            ownData(self)                   # never write into a notebook's DataCube
            self.computeThread.waitIdle()   # nothing may read the data while they change
            compute.transpose_patterns(self.Data)
    except MemoryError:
        notifDLG(self, self, "error", "There is not enough memory to swap the diffraction axes.", "Out of Memory")
        return False
    compute.release_device_data()           # the GPU copy is now stale
    return True


def transposeImported(self) -> None:
    """After Swap Dataset for one whose diffraction axes had been swapped (a square detector): swap those of
    the new dataset too, as the detectors kept are for them.  (For one mapped from its file the detectors
    are turned back instead, :func:`turnDetectorsBack`.)  Without the memory for it, nothing is kept."""
    wanted, self._transposeImport = getattr(self, "_transposeImport", False), False
    if not wanted or not self.D.KeepP:
        return
    if _transposePatterns(self):
        self.D.swapDiff()
        self.D.SwappedXY = (self.D.SwappedXY[0], True)
    else:
        from .customDetectorCallbacks import resetCustomDetectors  # noqa: E402
        self.D.KeepP = False
        resetCustomDetectors(self)


def turnDetectorsBack(self) -> None:
    """Before Swap Dataset to a dataset mapped from its file, whose patterns cannot be transposed as those of
    this one are: once it is there, set the detectors kept for the axes of the file."""
    from . import state as st
    # (not the mode, Import Preview by now: the import goes back to the one before it)
    kept = st.transpose_diffraction(st.capture(self, ["calibration", "annular", "virtual", "custom"]))
    kept.pop("dataset", None)
    for key in ("kV", "scan_step", "scan_units"):       # the new dataset has its own
        kept["calibration"].pop(key, None)
    self._afterImport = [lambda: st.apply(self, kept), *getattr(self, "_afterImport", [])]


def swapDiffractionAxes(self) -> bool:
    """Swap the diffraction axes of the dataset and set it up as after an import, in Alignment mode.

    The patterns of a square detector are transposed in memory.  For other detectors the two sizes are
    exchanged and the data read that way, for sizes entered the wrong way round.  Returns False, with a
    message and nothing changed, if the patterns cannot be transposed."""
    from .io.file_reader import prepareData
    if int(self.D.NPxX) == int(self.D.NPxY) and not _transposePatterns(self):
        return False
    swapAxes(self, diffraction=True)        # (also turns a beam-position fit off)
    self.D.swapDiff()                       # (and the beam centre given by the file)
    self.D.KeepP = False                    # what was kept by Swap Dataset is for the old axes
    prepareData(self, keep_beam=False, keep_mode=False)
    showDatasetInfo(self)
    return True


def _axisFormulas(self) -> list[str]:
    """The Math masks whose formula gives something else once the axes are swapped (``A(1:3, :)``, ``fliplr(A)``)."""
    from .compute.mask_math import MaskMathError, evaluate_mask_formula
    from .layout import diffraction_shape
    shape, found = diffraction_shape(self.D), []
    masks = getattr(self.A, "Custom", {}) or {}
    for m in masks.values():
        if m.type != "Math":
            continue
        others = {k: np.asarray(v.mask, float) for k, v in masks.items() if k != m.id and v.mask is not None}
        try:
            now = np.asarray(evaluate_mask_formula(m.formula, others, shape), float)
            then = np.asarray(evaluate_mask_formula(m.formula, {k: v.T for k, v in others.items()}, shape), float)
        except MaskMathError:
            continue
        if not np.allclose(then.T, now, equal_nan=True):
            found.append(m.id)
    return found


def swapDiffractionXY(self, ask: bool = True) -> bool:
    """Settings > Info > Swap Diffraction X/Y (:func:`swapDiffractionAxes`).

    A square detector keeps the analysis: the alignment and every mask are transposed with the patterns
    (:func:`state.transpose_diffraction`) and Alignment mode asks whether the transmitted beam is
    still right.  Yes goes back to the mode in use, with its masks transposed; No stays in Alignment
    as after a fresh import.  A non-square detector goes straight to Alignment, as after a fresh
    import (its masks would not fit).  Returns True when the analysis was kept."""
    from . import state as st
    square = int(self.D.NPxX) == int(self.D.NPxY)
    before = st.capture(self, ["calibration", "annular", "virtual", "custom", "mode"]) if square else None
    formulas = _axisFormulas(self) if square else []

    if not swapDiffractionAxes(self) or before is None:
        return False

    fresh = st.capture(self, ["calibration", "annular"])     # what a fresh import found
    swapped = st.transpose_diffraction(before)
    st.apply(self, swapped, ["calibration"], check_shape=False)
    from .utils import statusBarOf  # noqa: E402
    statusBarOf(self).clearMessage()        # whether a beam was found after the swap no longer matters
    if ask:
        note = ("" if not formulas else
                f"\n\nThe formula of mask {', '.join(formulas)} uses positions along the axes and was not changed: "
                "check it.")
        sel = notifDLG(self, self, "quest",
                       "The diffraction axes were swapped, and the transmitted beam alignment and the "
                       "detector masks were transposed with them.\n\nIs the transmitted beam alignment "
                       "valid?" + note, "Swap Diffraction X/Y", ["Yes", "No. Align Again"])
        keep = str(sel or "").startswith("Yes")
    else:
        keep = True
    if not keep:
        # as after a fresh import, but the masks are not removed by one: they go with the patterns
        st.apply(self, {**fresh, "custom": swapped["custom"]}, ["calibration", "custom"], check_shape=False)
        return False
    st.apply(self, swapped, ["annular", "virtual", "custom", "mode"], check_shape=False)
    return True


def checkDataNaN(self) -> None:
    """Show the dataset information and check the data for NaN/Inf, offering to swap the byte
    order or set them to 0.  (Separate from :func:`datasetOptCallbacks`, whose ``self.sender()``
    is only defined inside a slot: called from anywhere else it can be a deleted object.)"""
    showDatasetInfo(self)
    # Check data NaN/Inf, ask whether to swap the byte order
    sel = checkNaN(self, image=self.ImageAx.Diffraction.get_array(), preview=False)
    if sel == 'Set NaNs to 0' and isMapped(self):
        # a lazily loaded dataset is the file itself, mapped read-only: it is never written to
        notifDLG(self, self, 'warn',
                 "This dataset is mapped from the file (Virtual Mapping), which Quant4D never "
                 "changes, so its NaNs cannot be set to 0.\n\nImport it into Physical Memory "
                 "(or a cropped/binned part of it) to set NaNs to 0.", "Dataset Is Read-Only")
    elif sel == 'Set NaNs to 0':
        from .py4dstem_bridge import ownData  # noqa: E402
        ownData(self)                   # never write into a notebook's DataCube
        self.computeThread.waitIdle()   # nothing may read the data while they change
        compute.zero_nonfinite(self.Data)   # a block at a time: no dataset-sized mask
        compute.release_device_data()   # the GPU copy is now stale
        dataChanged(self)               # a beam-position fit is made again
        self.UpdateImages.trigger()     # and so is every image


def _showPatternOnly(self) -> None:
    """Recompute and show just the diffraction pattern (of the current real-space region)."""
    from .plotting import plotImage  # noqa: E402
    from .realSpaceROICallbacks import diffractionPattern  # noqa: E402
    weights = self.Fig.RealMask.Image
    if weights is None:
        weights = np.ones(self.Data.shape[0])
    self.Fig.Diffraction.Image = diffractionPattern(self, np.asarray(weights, float).ravel())
    self.Fig.Diffraction.show()
    plotImage(self, "Diffraction")


def swapByteOrder(self, update: bool = True) -> bool:
    """Reinterpret the dataset with the other byte order and (if *update*) update the images.

    In-memory data is byte-swapped in place (it stays in the native byte order the compute and
    GPU paths need); a lazily loaded dataset is a read-only memory map, so it is viewed with the
    swapped dtype instead (no copy, nothing written to the file).  Returns False on failure.
    """
    from .window_manager import busyIndicator  # noqa: E402
    try:
        with busyIndicator(self):
            if isinstance(self.Data, np.memmap) or not self.Data.flags.writeable:
                self.Data = self.Data.view(self.Data.dtype.newbyteorder())
            else:
                from .py4dstem_bridge import ownData  # noqa: E402
                ownData(self)                   # never write into a notebook's DataCube
                self.computeThread.waitIdle()   # nothing may read the data while they change
                self.Data.byteswap(inplace=True)
    except MemoryError:
        notifDLG(self, self, 'error',
                 "It seems the system does not have enough memory for this process! "
                 "Maybe try to increase system's virtual memory.", "Out of Memory")
        return False
    compute.release_device_data()   # the GPU copy is now stale
    self.D.ByteOrder = ['b', 'l'][self.D.ByteOrder == 'b']  # swap `l`<->`b`
    showDatasetInfo(self)
    refreshBeamFit(self)            # a beam-position fit is not followed until it is made again
    if update:
        dataChanged(self)
        self.UpdateImages.trigger()
    return True


def showDatasetInfo(self) -> None:
    """Settings > Info: the dataset summary, its "# Section #" lines shown as headings."""
    import html
    parts = []
    for line in getImportInfo(self).splitlines():
        stripped = line.strip()
        if stripped.startswith("#") and stripped.endswith("#") and len(stripped) > 2:
            parts.append(f"<p style='margin-top:10px; margin-bottom:2px'><b>{html.escape(stripped.strip('#').strip())}</b></p>")
        elif stripped:
            parts.append(f"<div>{html.escape(line)}</div>")
    self.SettingsWindow.DataInfo.setHtml("".join(parts))
