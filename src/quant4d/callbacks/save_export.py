"""Save window: saving images and exporting the dataset.

Every widget of the Save window is connected to :func:`saveExportCallbacks`,
which dispatches on the sender.  The file writing itself lives in
:mod:`callbacks.io.export` (raw, HDF5) and :mod:`callbacks.io.emd`
(py4DSTEM-compatible EMD).

Export regions use 0-based ``(x, y)`` start points, like the rest of the UI.
"""
from __future__ import annotations

import os

import numpy as np
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from .._debug import debug_timed
from .io import emd
from .io import export as ex
from .signals import signals_blocked

__all__ = ["saveExportCallbacks", "connectSaveWindow", "resetExportRanges",
           "saveImages", "exportDataset", "imageFilename", "exportRegions", "exportPath",
           "emdCalibration", "emdImages", "refreshExportNotes"]

_ANNULAR_MODES = ("AnnMod", "CoMMod", "DPCMod")
_EXTENSION = {"h5": "h5", "raw": "raw", "emd": "h5"}     # export format -> file extension


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------
def connectSaveWindow(self):
    """Connect every widget of the Save window; called once from ``slotsSignals``."""
    sw = self.SaveWindow
    cb = lambda *_: saveExportCallbacks(self)    # noqa: E731
    sw.SaveExport.clicked.connect(cb)
    sw.SaveDirButton.clicked.connect(cb)
    sw.SaveCloseButton.clicked.connect(cb)
    sw.SaveTabGroup.currentChanged.connect(cb)
    sw.SaveImgPNG.clicked.connect(cb)
    sw.SaveImgPNGAnnot.clicked.connect(cb)
    for w in (sw.SaveImgPrefix, sw.SaveDir, sw.ExpFilename):
        w.textChanged.connect(cb)
    for w in (sw.ExpFormat, sw.ExpByteOrder):
        w.currentIndexChanged.connect(cb)
    sw.ExpDimSuff.clicked.connect(cb)
    sw.ExpPxPart.clicked.connect(cb)
    sw.ExpFrPart.clicked.connect(cb)
    for part in (sw.ExpPxPart, sw.ExpFrPart):          # ticked in code too (e.g. a reset): the boxes follow
        part.toggled.connect(lambda *_: syncExportROIs(self))
    sw.SaveImgList.itemSelectionChanged.connect(cb)     # the images an EMD export embeds
    sw.ExpNormMasks.clicked.connect(cb)
    for name in ("EPxX1", "EPxY1", "ENPxX", "ENPxY", "EPxD", "EFrX1", "EFrY1", "ENFrX", "ENFrY", "EFrD"):
        getattr(sw, name).valueChanged.connect(cb)

    # export formats (the .ui file lists them without data)
    with signals_blocked(sw.ExpFormat):
        sw.ExpFormat.clear()
        sw.ExpFormat.addItem("HDF5 (*.h5)", "h5")
        sw.ExpFormat.addItem("Raw binary (*.raw)", "raw")
        sw.ExpFormat.addItem("py4DSTEM EMD (*.h5)", "emd")
    sw.EPxD.setEnabled(True)     # binning is supported
    _updateSaveButton(self)
    self._saveWatcher = _SaveWindowWatcher(self)
    sw.installEventFilter(self._saveWatcher)


class _SaveWindowWatcher(qtc.QObject):
    """The export boxes come and go with the Save window."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, a0, a1):
        if a1 is not None and a1.type() in (qtc.QEvent.Type.Show, qtc.QEvent.Type.Hide):
            try:
                syncExportROIs(self.win)
            except RuntimeError:                # the windows are being destroyed
                pass
        return False


def saveExportCallbacks(self):
    """Dispatcher for every widget of the Save window."""
    sw = self.SaveWindow
    sender = self.sender()

    if sender is sw.SaveCloseButton:
        sw.hide()
        return
    if sender is sw.SaveDirButton:
        start = sw.SaveDir.text() if os.path.isdir(sw.SaveDir.text()) else os.getcwd()
        chosen = qtw.QFileDialog.getExistingDirectory(sw, "Select Save Directory", start)
        if chosen:
            sw.SaveDir.setText(chosen)
        return
    if sender is sw.SaveExport:
        if sw.SaveTabGroup.currentWidget() is sw.ExportTab:
            exportDataset(self)
        else:
            saveImages(self)
        return

    _updateSaveButton(self)
    if self.D is not None and self.Data is not None:
        _clampExportRanges(self)
        _updateExportNotes(self)
    syncExportROIs(self)


def prefillExportName(self, stem: str) -> None:
    """Export > Filename starts as "<dataset>_export" for each new dataset; a name the user typed
    is kept."""
    sw = self.SaveWindow
    current = sw.ExpFilename.text().strip()
    if current and current != getattr(sw, "_autoExportName", None):
        return
    name = (stem or "dataset") + "_export"
    sw._autoExportName = name
    sw.ExpFilename.setText(name)


def refreshExportNotes(self):
    """Redo the export summary (e.g. after the scan step was edited)."""
    if self.D is not None and self.Data is not None:
        _updateExportNotes(self)


def _updateSaveButton(self):
    sw = self.SaveWindow
    exporting = sw.SaveTabGroup.currentWidget() is sw.ExportTab
    sw.SaveExport.setText("Export Dataset" if exporting else "Save Images")
    sw.SaveImgPNGAnnot.setEnabled(sw.SaveImgPNG.isChecked())
    sw.SaveImgAnnotDPI.setEnabled(sw.SaveImgPNG.isChecked() and sw.SaveImgPNGAnnot.isChecked())


def _tell(self, icon, msg, title):
    from .utils import notifDLG
    notifDLG(self, self.SaveWindow, icon, msg, title)


# ---------------------------------------------------------------------------
# Save images
# ---------------------------------------------------------------------------
def _number(value: float) -> str:
    """Compact number for a filename: 12.5 -> '12.5', 40.0 -> '40'."""
    return f"{float(value):g}"


def _item_id(item) -> str:
    """Image id of a Save Images list item (its text is the display name, e.g. Diffraction for Diffraction)."""
    from PyQt5.QtCore import Qt
    return item.data(Qt.ItemDataRole.UserRole) or item.text()


def imageFilename(self, id: str, ext: str) -> str:
    """``<prefix><id>[_ri<inner><unit>][_ro<outer><unit>].<ext>``.

    The annular detector angles are added when their boxes are ticked and the
    detector mode uses the annular detector; they are given in the units shown
    next to the radius fields (mrad or px).
    """
    sw = self.SaveWindow
    name = sw.SaveImgPrefix.text() + id
    if self.DetrMode.currentData() in _ANNULAR_MODES:
        unit = self.SettingsWindow.DCUnit.currentData() or ""
        if sw.SavePrfxRi.isChecked():
            name += f"_ri{_number(self.AnnRi_NF.value())}{unit}"
        if sw.SavePrfxRo.isChecked():
            name += f"_ro{_number(self.AnnRo_NF.value())}{unit}"
    return f"{name}.{ext}"


@debug_timed
def saveImages(self):
    """Save the images selected in the list, in the formats ticked."""
    from .plotting import plotImage

    sw = self.SaveWindow
    folder = sw.SaveDir.text()
    ids = [_item_id(item) for item in sw.SaveImgList.selectedItems()]
    as_tif, as_png, annotated = sw.SaveImgTIF.isChecked(), sw.SaveImgPNG.isChecked(), sw.SaveImgPNGAnnot.isChecked()

    if not os.path.isdir(folder):
        return _tell(self, "warn", f"The save directory does not exist:\n{folder}", "Invalid Directory")
    if not ids:
        return _tell(self, "warn", "Select at least one image in the list.", "Nothing Selected")
    if not (as_tif or as_png):
        return _tell(self, "warn", "Tick at least one format (TIFF or PNG).", "No Format Selected")

    from .figure_export import annotatedFormat, exportOptions, pngMetadata, saveAnnotated, stateText
    state = stateText(self)              # the analysis, written into each file (PNG text, TIFF tag)
    written, skipped = [], []
    for id in ids:
        fig = self.Fig[id]
        if fig is None or fig.Image is None:
            skipped.append(id)
            continue
        try:
            if as_tif:
                path = os.path.join(folder, imageFilename(self, id, "tif"))
                ex.save_tiff(path, fig.Image, description=state)
                written.append(path)
            if as_png:
                plotImage(self, id)          # make sure the drawn image is current, even if its window is hidden
                if annotated:
                    path = os.path.join(folder, imageFilename(self, id, annotatedFormat(self)))
                    saveAnnotated(self, id, path, dpi=sw.SaveImgAnnotDPI.value(), options=exportOptions(self))
                else:
                    path = os.path.join(folder, imageFilename(self, id, "png"))
                    ex.save_png(path, ex.rgb_as_displayed(self.ImageAx[id]), metadata=pngMetadata(self, id))
                written.append(path)
        except (OSError, ValueError, RuntimeError, MemoryError) as exc:     # a name, folder, label or DPI that will not do
            done = "\n\nSaved before that:\n" + "\n".join(map(os.path.basename, written)) if written else ""
            _tell(self, "warn", f"{self.Fig[id].name} could not be saved:\n{exc}{done}", "Save Images")
            return written

    msg = f"Saved {len(written)} file(s) to {folder}:\n" + "\n".join(os.path.basename(p) for p in written)
    if skipped:
        msg += "\n\nNot computed yet, so not saved: " + ", ".join(skipped)
    _tell(self, "none", msg, "Images Saved")
    return written


# ---------------------------------------------------------------------------
# Export dataset
# ---------------------------------------------------------------------------
_PX = ("EPxX1", "EPxY1", "ENPxX", "ENPxY", "EPxD")
_FR = ("EFrX1", "EFrY1", "ENFrX", "ENFrY", "EFrD")


def resetExportRanges(self):
    """Set the export regions to the whole of a newly loaded dataset."""
    sw = self.SaveWindow
    widgets = [getattr(sw, n) for n in _PX + _FR]
    with signals_blocked(*widgets, sw.ExpPxPart, sw.ExpFrPart):
        sw.ExpPxPart.setChecked(False)
        sw.ExpFrPart.setChecked(False)
        for names, (nx, ny) in ((_PX, (self.D.NPxX, self.D.NPxY)), (_FR, (self.D.NFrX, self.D.NFrY))):
            x1, y1, cx, cy, step = (getattr(sw, n) for n in names)
            x1.setRange(0, nx - 1)
            y1.setRange(0, ny - 1)
            cx.setRange(1, nx)
            cy.setRange(1, ny)
            step.setRange(1, max(1, min(nx, ny)))
            x1.setValue(0)
            y1.setValue(0)
            cx.setValue(nx)
            cy.setValue(ny)
            step.setValue(1)
    _updateExportNotes(self)


def _clampExportRanges(self):
    """Keep each region inside the dataset after any of its fields changes.

    The start and step take priority; the count shrinks to fit.
    """
    sw = self.SaveWindow
    for names, (nx, ny), binned in ((_PX, (self.D.NPxX, self.D.NPxY), True),
                                    (_FR, (self.D.NFrX, self.D.NFrY), False)):
        x1, y1, cx, cy, step = (getattr(sw, n) for n in names)
        with signals_blocked(x1, y1, cx, cy, step):
            b = step.value()
            for start, count, n in ((x1, cx, nx), (y1, cy, ny)):
                most = (n - start.value()) // b if binned else (n - 1 - start.value()) // b + 1
                if most < 1:            # start too far for this step: pull the start back
                    start.setValue(n - b if binned else n - 1)
                    most = 1
                count.setMaximum(max(1, most))
                count.setValue(min(count.value(), most))


# ---------------------------------------------------------------------------
# Export regions on the image windows (MATLAB: yellow "Export ... ROI" rectangles)
# ---------------------------------------------------------------------------
EXPORT_COLOUR = "yellow"


def _exportSpace(self, space):
    """(field names, partial box, binned) of a space's export region."""
    sw = self.SaveWindow
    return (_PX, sw.ExpPxPart, True) if space == "Diffraction" else (_FR, sw.ExpFrPart, False)


def _regionBox(self, space):
    """Centre and size (data coordinates) of the box covering *space*'s export region: the binned pixels
    (diffraction), or the sampled frames from the first to the last (real space)."""
    names, _, binned = _exportSpace(self, space)
    x1, y1, cx, cy, b = (getattr(self.SaveWindow, n).value() for n in names)
    w, h = (cx * b, cy * b) if binned else ((cx - 1) * b + 1, (cy - 1) * b + 1)
    return np.array([x1 - 0.5 + w / 2, y1 - 0.5 + h / 2], float), np.array([w, h], float)


def _exportROIMoved(self, roi, space) -> None:
    """A box was dragged or resized: its space's start and count fields follow (then are clamped)."""
    if getattr(self, "_exportSyncing", False):
        return
    names, _, binned = _exportSpace(self, space)
    sw = self.SaveWindow
    x1, y1, cx, cy, step = (getattr(sw, n) for n in names)
    b = step.value()
    left, top = roi.center - roi.size / 2
    self._exportSyncing = True
    try:
        with signals_blocked(x1, y1, cx, cy):
            x1.setValue(int(round(left + 0.5)))
            y1.setValue(int(round(top + 0.5)))
            w, h = roi.size
            cx.setValue(max(1, int(round(w / b)) if binned else int(round((w - 1) / b)) + 1))
            cy.setValue(max(1, int(round(h / b)) if binned else int(round((h - 1) / b)) + 1))
        _clampExportRanges(self)
        _updateExportNotes(self)
    finally:
        self._exportSyncing = False
    if not roi.dragging:            # released: snap every box of the space to the whole pixels kept
        syncExportROIs(self)
    else:
        syncExportROIs(self, skip=roi)


def syncExportROIs(self, skip=None) -> None:
    """Show each space's export region as a yellow box on its image windows (not masks) while the
    Save window's Export tab is open and that space's partial export is ticked; drag or resize a box to
    set the region.  Removed otherwise (a hidden box must not take mouse presses)."""
    from ..annotationsClasses.interactiveRectangle import InteractiveRectangle
    rois = self.__dict__.setdefault("exportROIs", {})
    sw = self.SaveWindow
    loaded = self.D is not None and self.Data is not None
    exporting = loaded and sw.isVisible() and sw.SaveTabGroup.currentWidget() is sw.ExportTab
    for id in list(self.G.ImgID):
        fig = self.Fig[id]
        if fig is None or fig.space not in ("Diffraction", "Real") or fig.type == "Mask":
            continue
        _, part, _ = _exportSpace(self, fig.space)
        roi = rois.get(id)
        if roi is not None and (not (exporting and part.isChecked()) or roi.patch.axes is not fig.ax):
            try:
                roi.remove()
            except (ValueError, AttributeError, NotImplementedError):
                pass
            rois.pop(id, None)
            roi = None
            fig.canvas.draw_idle()
        if not (exporting and part.isChecked()) or (roi is not None and roi is skip):
            continue
        center, size = _regionBox(self, fig.space)
        if roi is None:
            roi = InteractiveRectangle(fig.ax, center, size, color=EXPORT_COLOUR, interactions="all", rotatable=False)
            roi.patch.set_linewidth(1.5)
            roi.connect()
            roi.updateRect.connect(lambda *_, _r=roi, _s=fig.space: _exportROIMoved(self, _r, _s))
            rois[id] = roi
        elif not roi.dragging:
            roi.center, roi.size, roi.rotation = center, size, 0.0
            roi._update_artists()
        fig.canvas.draw_idle()


def exportRegions(self) -> tuple[ex.Region, ex.Region]:
    """``(frames, pixels)`` to export, from the partial-export fields (or everything)."""
    sw = self.SaveWindow

    def read(names, part, size):
        if not part.isChecked():
            return ex.full_region(size)
        x1, y1, cx, cy, step = (getattr(sw, n).value() for n in names)
        return ex.Region((x1, y1), (cx, cy), step)

    frames = read(_FR, sw.ExpFrPart, (self.D.NFrX, self.D.NFrY))
    pixels = read(_PX, sw.ExpPxPart, (self.D.NPxX, self.D.NPxY))
    return frames, pixels


def exportPath(self, frames: ex.Region, pixels: ex.Region) -> str:
    """Full path of the export file, from the directory, file name, format and suffix options."""
    sw = self.SaveWindow
    fmt = sw.ExpFormat.currentData() or "h5"
    stem = sw.ExpFilename.text().strip()
    if not stem:
        stem = (sw.SaveImgPrefix.text().rstrip("_") or "export") + "_export"
    stem = os.path.splitext(stem)[0] if os.path.splitext(stem)[1].lower() in (".h5", ".hdf5", ".raw") else stem
    if sw.ExpDimSuff.isChecked():
        stem += ex.dims_suffix(frames, pixels)
    return os.path.join(sw.SaveDir.text(), f"{stem}.{_EXTENSION.get(fmt, fmt)}")


def _updateExportNotes(self):
    sw = self.SaveWindow
    try:
        frames, pixels = exportRegions(self)
        frames.check((self.D.NFrX, self.D.NFrY), binned=False)
        pixels.check((self.D.NPxX, self.D.NPxY), binned=True)
    except ValueError as exc:
        sw.ExpNotes.setPlainText(f"Invalid export region: {exc}")
        return
    shape = ex.exported_shape(frames, pixels)
    dtype = ex.exported_dtype(self.Data.dtype, pixels)
    size = int(np.prod(shape, dtype=np.int64)) * dtype.itemsize     # int64: np.prod is 32-bit on Windows

    def describe(r: ex.Region, what: str, unit: str, verb: str) -> str:
        line = f"{what}: {r.count[0]} x {r.count[1]} {unit}, from (x, y) = {r.start}"
        return line + (f", {verb} {r.step}" if r.step > 1 else "")

    lines = [
        f"File: {exportPath(self, frames, pixels)}",
        describe(frames, "Scan", "positions", "every"),
        describe(pixels, "Diffraction", "px", "binned by"),
        f"Shape (NFrY, NFrX, NPxY, NPxX): {shape}",
        f"Data type: {dtype} ({self.C.EndianTxt.get(sw.ExpByteOrder.currentData(), '')})",
        f"Size: {size / 1024 ** 3:.3f} GiB",
    ]
    if dtype != self.Data.dtype:
        lines.append(f"Integer data widened from {self.Data.dtype} so binned sums cannot overflow.")
    if sw.ExpFormat.currentData() == "emd":
        cal = emdCalibration(self, frames, pixels)
        lines.append("py4DSTEM calibration: " + (
            f"beam (x, y) = ({cal.beam_xy[0]:.2f}, {cal.beam_xy[1]:.2f}) px, "
            f"{cal.q_pixel_size:g} {cal.q_units}/px, semi-angle {cal.probe_semiangle_mrad:g} mrad"
            if cal.beam_xy is not None else "none (transmitted beam not set)"))
        images, skipped = emdImages(self)
        lines.append("Images (selected on the Save Images tab): " + (", ".join(images) or "none"))
        binned_masks = [i for i, im in images.items() if im.mask and im.space == "diffraction" and pixels.step > 1]
        if binned_masks:
            lines.append(f"Binned masks ({', '.join(binned_masks)}): " + (
                "normalised, 0 to 1" if sw.ExpNormMasks.isChecked()
                else f"raw sums, 0 to {pixels.step ** 2} (tick Normalise binned masks for 0 to 1)"))
        lines.append(f"Scan step: {cal.r_pixel_size:g} {cal.r_units}")
        if skipped:
            lines.append("Not embedded (not computed yet, or not a scan or detector image): " + ", ".join(skipped))
    sw.ExpNotes.setPlainText("\n".join(lines))


def _metadata(self, frames: ex.Region, pixels: ex.Region) -> dict:
    """What is known about the dataset and the export, stored with HDF5 exports."""
    try:
        from importlib.metadata import version
        pkg_version = version("quant4d")
    except Exception:
        pkg_version = "unknown"
    meta = {
        "software": f"Quant4D {pkg_version}",
        "source_file": self.D.filePath,
        "source_scan_xy": np.array([self.D.NFrX, self.D.NFrY]),
        "source_detector_xy": np.array([self.D.NPxX, self.D.NPxY]),
        "scan_start_xy": np.array(frames.start),
        "scan_count_xy": np.array(frames.count),
        "scan_sampling": frames.step,
        "detector_start_xy": np.array(pixels.start),
        "detector_count_xy": np.array(pixels.count),
        "detector_binning": pixels.step,
        "detector_xy_swapped": self.D.Transposed,       # the patterns are the file's with x and y swapped
        "scan_step": float(self.D.ScanStep) * frames.step,       # one exported scan step
        "scan_step_units": self.D.ScanUnits,
        "accelerating_voltage_kV": float(self.D.kV),
        "import_notes": self.D.NoteImp,
        "file_notes": self.D.NoteFileMeta,
    }
    if getattr(self, "B0", None) is not None and self.P.TransBeamInit:
        b0 = np.asarray(self.B0, dtype=float)
        b = pixels.step
        meta["beam_center_xy_source"] = b0
        # pixel i of the export covers source pixels start + i*b ... start + i*b + b - 1
        meta["beam_center_xy"] = (b0 - np.asarray(pixels.start) + 0.5) / b - 0.5
        meta["beam_radius_px"] = float(self.TBR.value()) / b
        meta["convergence_semiangle_mrad"] = float(self.Alpha.value())
        meta["mrad_per_px"] = float(self.mradPx.value()) * b
        from .beam_fit import following
        held = following(self)
        if held is not None:                                     # of the source scan and its detector pixels
            meta["beam_fit_model"] = held.fit.model
            meta["beam_fit_coefficients_xy"] = np.array(held.fit.coef)       # see compute.beam_surface
            meta["beam_fit_uncertainty_px"] = float(held.fit.uncertainty)
    return meta


def emdCalibration(self, frames: ex.Region, pixels: ex.Region) -> emd.EmdCalibration:
    """py4DSTEM calibration of the exported pixels.

    Detector pixels are in mrad once the transmitted beam is set (binning
    multiplies the pixel size).  The scan step is the dataset's (pixels of
    the source scan unless a calibrated file set it), times the export
    sampling; cropping changes neither.
    """
    meta = _metadata(self, frames, pixels)
    cal = emd.EmdCalibration(r_pixel_size=float(meta["scan_step"]), r_units=str(meta["scan_step_units"]))
    if "beam_center_xy" in meta:
        bx, by = (float(v) for v in meta["beam_center_xy"])
        cal.beam_xy = (bx, by)
        from .beam_fit import beamPath
        path = beamPath(self)
        if path is not None:
            (x0, y0), (cx, cy), s = frames.start, frames.count, frames.step
            offsets = path.offsets.reshape(int(self.D.NFrY), int(self.D.NFrX), 2)
            cal.origin_xy = offsets[y0:y0 + cy * s:s, x0:x0 + cx * s:s][:cy, :cx] / pixels.step + (bx, by)
        cal.q_pixel_size, cal.q_units = float(meta["mrad_per_px"]), "mrad"
        cal.probe_semiangle_mrad = float(meta["convergence_semiangle_mrad"])
        cal.probe_radius_px = float(meta["beam_radius_px"])
    return cal


def emdImages(self) -> tuple[dict, list]:
    """The images selected on the Save Images tab, as children of an EMD DataCube.

    Returns ``({id: EmdImage}, skipped)``: real-space images must have the
    scan's shape and diffraction images the detector's; images not computed
    yet, colour images and the preview are skipped.
    """
    sw = self.SaveWindow
    space = dict(zip(self.G.ImgID, self.G.ImgSpace))
    kind = dict(zip(self.G.ImgID, self.G.ImgType))
    shapes = {"Real": (self.D.NFrY, self.D.NFrX), "Diffraction": (self.D.NPxY, self.D.NPxX)}
    images, skipped = {}, []
    for item in sw.SaveImgList.selectedItems():
        id = _item_id(item)
        fig = self.Fig[id]
        image = None if fig is None else fig.Image
        if space.get(id) not in shapes or image is None or np.shape(image) != shapes[space[id]]:
            skipped.append(id)
            continue
        images[id] = emd.EmdImage(np.asarray(image, dtype=np.float32), "diffraction" if space[id] == "Diffraction" else "real",
                                  mask=kind.get(id) == "Mask")
    return images, skipped


@debug_timed
def exportDataset(self):
    """Write the dataset (or the selected part of it) to HDF5, raw binary or py4DSTEM EMD."""
    sw = self.SaveWindow
    if self.D is None or self.Data is None:
        return _tell(self, "warn", "No dataset is loaded.", "Nothing to Export")
    if not os.path.isdir(sw.SaveDir.text()):
        return _tell(self, "warn", f"The save directory does not exist:\n{sw.SaveDir.text()}", "Invalid Directory")
    frames, pixels = exportRegions(self)
    path = exportPath(self, frames, pixels)
    if os.path.exists(path):
        from .utils import notifDLG
        if notifDLG(self, sw, "quest", f"{path}\nalready exists. Overwrite it?", "File Exists",
                    ["Overwrite", "Cancel"]) != "Overwrite":
            return None

    scan = (self.D.NFrX, self.D.NFrY)
    detector = (self.D.NPxX, self.D.NPxY)
    byte_order = sw.ExpByteOrder.currentData() or "l"
    from .window_manager import busyIndicator  # noqa: E402
    try:
        with busyIndicator(self):
            fmt = sw.ExpFormat.currentData() or "h5"
            if fmt == "raw":
                shape = ex.write_raw(path, self.Data, scan, detector, frames, pixels, byte_order)
            elif fmt == "emd":
                shape = emd.write_emd(path, self.Data, scan, detector, frames, pixels,
                                      emdCalibration(self, frames, pixels), emdImages(self)[0],
                                      _metadata(self, frames, pixels), byte_order,
                                      normalize_masks=sw.ExpNormMasks.isChecked())
            else:
                shape = ex.write_hdf5(path, self.Data, scan, detector, frames, pixels, byte_order,
                                      _metadata(self, frames, pixels))
    except (ValueError, OSError) as exc:
        return _tell(self, "error", f"Export failed:\n{exc}", "Export Failed")
    _tell(self, "none", f"Exported {shape} (NFrY, NFrX, NPxY, NPxX) to\n{path}", "Dataset Exported")
    return path
