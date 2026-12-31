"""Fit beam position (Alignment mode): the detectors follow the transmitted beam over the scan.

The transmitted beam moves on the detector while the probe scans (descan).  Ticking **Fit beam
position** measures it in blocks of neighbouring probe positions and fits a smooth surface through
the positions (:func:`callbacks.compute.fit_beam`, on the compute thread); if the surface is known well
enough, every detector is moved with it.  Otherwise the box is unticked, the line beside it says
why, and every image stays as it was.  **Details** shows the measured positions and what the fit
leaves (:mod:`callbacks.beam_fit_window`).

What is in use is ``P.BeamFit`` (:class:`Following`), ``None`` when off.  The callbacks that apply a
detector ask :func:`beamPath`: ``None`` means one beam centre for the whole scan, and they then make
exactly the calls they make without this feature.  The offsets have a mean of zero, so ``B0`` stays the
mean beam centre and the user can still move it.

* The fit belongs to one dataset and one version of it: :func:`dataChanged` fits again.
* While the fit is in use the iCoM background is "mean": the plane that is otherwise taken off would
  remove the gradient a vacuum reference keeps.  The choice made before is put back when it ends.
* A session keeps the settings and the fitted surface (:func:`capture`), written only while a fit is in
  use; ``annular.icom_background`` then holds the choice made *before* the fit, so a version that does
  not know the fit integrates as it did.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from . import compute
from .layout import diffraction_shape, real_shape
from .signals import signals_blocked, slot

__all__ = ["Following", "Settings", "addBeamFitControls", "apply_saved", "beamKey", "beamPath", "capture",
           "dataChanged", "dataVersion", "drop", "fitBeamPosition", "ringsNeeded", "roiRegion", "swapAxes"]

NOTE_OFF = "Off: one beam centre for the whole scan"
NOTE_CHANGED = "Off: the dataset has changed since, fit again"
TOOLTIP = ("Measure how the transmitted beam moves on the detector while the probe scans (descan), fit a smooth surface "
           "through it,\nand let every detector follow it.  Neighbouring patterns are summed first, so it also works at "
           "low signal; a fit that is not\nknown well enough is not used.  The beam centre above stays the mean "
           "position.\n\nA long-range electric or magnetic field moves the beam exactly as descan does, and the same "
           "patterns cannot tell them apart:\nfitted to the whole scan, such a field is removed too.  To keep it, draw a "
           "real-space ROI in vacuum and choose\nDetails > Area > Real-space ROI.")


@dataclass(frozen=True)
class Settings:
    """What the user chose for the fit."""

    model: str = "plane"
    block: int = 0                                  # probe positions along a block's side; 0: automatic
    region: Optional[np.ndarray] = field(default=None, compare=False)       # (NFrY, NFrX) bool; None: the whole scan


@dataclass
class Following:
    """A fit in use."""

    fit: compute.BeamFit
    settings: Settings
    dataset: tuple                                  # the dataset it belongs to, see _dataset
    background: Optional[str]                       # the iCoM background to put back; None: the user chose since
    path: compute.BeamPath = field(init=False)

    def __post_init__(self):
        self.path = self.fit.path()


@dataclass(eq=False)
class _Request:
    """A fit being computed."""

    settings: Settings
    background: str = "mean"                        # the iCoM background while the fit is in use
    stop: threading.Event = field(default_factory=threading.Event)
    done: float = 0.0


class _Stopped(Exception):
    pass


def dataVersion(self) -> int:
    """A number that changes with the values of the dataset, and is the earlier one again once a change has
    been taken back (:func:`dataRestored`)."""
    now, was = self._beamFitRestored
    return was if now == compute.data_generation() else compute.data_generation()


def _dataset(self) -> tuple:
    data = self.Data
    return (None if data is None else id(data), dataVersion(self),
            None if self.D is None else (real_shape(self.D), diffraction_shape(self.D), self.D.SwappedXY))


# ---------------------------------------------------------------------------
# For the callbacks that apply a detector
# ---------------------------------------------------------------------------
def following(self) -> Optional[Following]:
    """The fit in use for the dataset as it is now, or None."""
    held = self.P.BeamFit
    return held if held is not None and held.dataset == _dataset(self) else None


def beamPath(self) -> Optional[compute.BeamPath]:
    """The offsets the detectors follow, or None: one beam centre for the whole scan."""
    held = following(self)
    return None if held is None else held.path


def beamKey(self) -> Optional[tuple]:
    """For cache keys: a small hashable that changes with the fit; None without one."""
    path = beamPath(self)
    return None if path is None else path.key


def ringsNeeded(self) -> int:
    """Rings about the beam centre that reach every pixel of the pattern, wherever the fit puts it."""
    return compute.follow_ring_count(diffraction_shape(self.D), self.B0, float(self.D.annWidth), beamPath(self))


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------
def roiRegion(self) -> Optional[np.ndarray]:
    """The probe positions in the current real-space ROI, ``(NFrY, NFrX)`` bool; None for the full scan.

    From the ROI itself: Alignment mode shows the pattern of the whole scan and sets the mask image to ones."""
    shape, typ = real_shape(self.D), self.RealROIShape.currentData()
    if typ == "full":
        return None
    if typ == "point":
        mask = np.zeros(shape, bool)
        mask[min(max(int(self.FrameY.value()), 0), shape[0] - 1), min(max(int(self.FrameX.value()), 0), shape[1] - 1)] = True
    elif typ == "file":
        if self.Mask.RealROIFile is None or np.shape(self.Mask.RealROIFile) != shape:
            return None
        mask = np.asarray(self.Mask.RealROIFile) > 0
    else:
        from .realSpaceROICallbacks import _roi_to_mask
        rois = getattr(self.A, "RealROI", {}) or {}
        roi = rois.get("Real") or next((r for r in rois.values() if r is not None), None)
        if roi is None:
            return None
        mask = np.asarray(_roi_to_mask(roi, shape, typ), bool)
    return ~mask if self.RealROIInvert.isChecked() else mask


def fitBeamPosition(self, settings: Optional[Settings] = None, background: str = "mean") -> None:
    """Fit with *settings* (default: those of the last good fit) on the compute thread, and use the result if
    it is good.  A fit in use stays so until the new one is there."""
    if self.Data is None or self.D is None:
        return
    settings = self.P.BeamFitSettings = settings or self.P.BeamFitGood or Settings()
    self.computeThread.cancel("beam_fit")
    scan, detector = real_shape(self.D), diffraction_shape(self.D)
    if settings.region is not None and settings.region.shape != scan:
        accept(self, settings, background, compute.BeamFit(
            "poor", "Not fitted: the area was chosen on a scan of another size", scan, settings.model))
        return
    data, radius, device = self.Data, float(self.TBR.value()), self.D.GPU
    request = self._beamFitRequest = _Request(settings, background)

    def progress(fraction):
        if request.stop.is_set():
            raise _Stopped
        request.done = fraction

    def run():
        try:
            return compute.fit_beam(data, scan, detector, radius, settings.model, settings.block or None,
                                    settings.region, device, progress)
        except _Stopped:
            raise
        except Exception as exc:                    # e.g. out of memory: said like any other fit that failed
            import traceback
            traceback.print_exc()
            return compute.BeamFit("poor", f"Not fitted: {exc or type(exc).__name__}", scan, settings.model)

    def show(fit):
        if self._beamFitRequest is request:
            self._beamFitRequest = None
            accept(self, settings, background, fit)

    def forget():                                   # stopped, or the dataset changed meanwhile
        if self._beamFitRequest is request:
            self._beamFitRequest = None
            self.P.BeamFitNote = "Stopped: the data changed, fit again"
            refresh(self)

    # kept through a change of the detector mode, unlike an image; the dataset must be the same
    if not self.computeThread.submit("beam_fit", run, show, forget, context=lambda: _dataset(self),
                                     stop=request.stop.set):
        self._beamFitTimer.start()
        refresh(self)


def accept(self, settings: Settings, background: str, fit: compute.BeamFit) -> None:
    """Use *fit* if it is good; otherwise turn the feature off and say why."""
    was = self.P.BeamFit
    self.P.BeamFitLast = fit
    if fit.good:
        self.P.BeamFitGood = settings
        _keep(self, fit)
        _use(self, Following(fit, settings, _dataset(self), None), background)
    else:
        drop(self, note=None)
    refresh(self)
    if was is not None or self.P.BeamFit is not None:
        updateImages(self)


def _keep(self, fit: compute.BeamFit) -> None:
    """Remember *fit* with its maps: undo brings back the surface alone."""
    self.P.BeamFitRecent = [f for f in self.P.BeamFitRecent if f is not fit][-7:] + [fit]


def _use(self, held: Following, background: str) -> None:
    combo = self.SettingsWindow.ICoMBackground
    was = self.P.BeamFit
    held.background = combo.currentData() if was is None else was.background
    self.P.BeamFit = held
    if was is None or was.background is not None:   # (not over a choice the user made since)
        _setBackground(self, background)


def _setBackground(self, background: Optional[str]) -> None:
    combo = self.SettingsWindow.ICoMBackground
    index = combo.findData(background)
    if index >= 0 and index != combo.currentIndex():
        with signals_blocked(combo):
            combo.setCurrentIndex(index)


def backgroundChosen(self) -> None:
    """The user chose another iCoM background: it stays when the fit is turned off."""
    if self.P.BeamFit is not None:
        self.P.BeamFit.background = None


def setBackgroundBefore(self, background: str) -> bool:
    """While a fit is in use, a state's ``icom_background`` is the choice to go back to; whether one is."""
    if self.P.BeamFit is None:
        return False
    self.P.BeamFit.background = background
    return True


def drop(self, note: "str | None" = NOTE_OFF) -> None:
    """Stop using the fit (and stop one being computed), without updating the images; the iCoM background
    is what it was before.  *note* (if not None) is shown instead of the last fit's result."""
    held, self.P.BeamFit = self.P.BeamFit, None
    self._beamFitRequest = None
    self.computeThread.cancel("beam_fit")
    if held is not None and held.background is not None:
        _setBackground(self, held.background)
    self.P.BeamFitNote = note
    refresh(self)


def reset(self) -> None:
    """Another dataset, or the scan's axes swapped: nothing is left of the fit."""
    drop(self)
    self.P.BeamFitLast = self.P.BeamFitSettings = self.P.BeamFitGood = None
    self.P.BeamFitRecent = []
    refresh(self)


def swapAxes(self, real: bool = False, diffraction: bool = False) -> None:
    """The X and Y axes of the scan or of the patterns are being swapped: a fitted surface has the old ones.
    (:func:`io.file_reader.prepareData` would keep the fit of a dataset that came in with Swap Dataset.)"""
    self.D.SwappedXY = (self.D.SwappedXY[0] != real, self.D.SwappedXY[1] != diffraction)
    reset(self)


def dataChanged(self) -> None:
    """The values of the dataset changed, or another dataset of the same size replaced it: fit again if
    a fit was in use.  The caller updates the images afterwards."""
    held = self.P.BeamFit
    if held is None or held.dataset == _dataset(self):
        return
    background = self.SettingsWindow.ICoMBackground.currentData()
    drop(self)
    self._beamFitQuiet = True
    try:
        fitBeamPosition(self, held.settings, background)
    finally:
        self._beamFitQuiet = False


def dataRestored(self, version: int) -> None:
    """The dataset is again as it was at *version* (:func:`dataVersion`): a byte-order swap taken back.  The fit
    in use and those in the undo history still hold."""
    self._beamFitRestored = (compute.data_generation(), version)
    if self.P.BeamFit is not None:
        self.P.BeamFit.dataset = _dataset(self)
        refresh(self)


def updateImages(self) -> None:
    """Compute the images of the current mode again.  (Alignment mode has none that follow the beam;
    while a state is applied they are updated once, at the end.)"""
    from .state import _sender
    from .plotting import updateImagesCallbacks
    from .annularDetectorCallbacks import syncRings
    if self.Data is None or self._beamFitQuiet:
        return
    syncRings(self)                                 # as many rings as the beam's positions need
    if getattr(self, "_applyingState", False) or self.DetrMode.currentData() in ("AlignMod", "PrvwMod", None):
        return
    with _sender(self, self.UpdateImages):
        updateImagesCallbacks(self)


# ---------------------------------------------------------------------------
# Sessions, undo and batch (callbacks.state)
# ---------------------------------------------------------------------------
def capture(self) -> Optional[dict]:
    """``calibration.beam_fit`` of a state: the settings and the fitted surface, or the settings alone of a fit
    still being made (it is then made again when the state is applied); None without either."""
    held, request = following(self), self._beamFitRequest
    if held is None and request is None:
        return None
    settings = held.settings if held is not None else request.settings
    out = dict(model=settings.model, block=int(settings.block), region=_regionState(settings.region),
               icom_background=self.SettingsWindow.ICoMBackground.currentData() if held is not None else request.background)
    if held is not None:
        out["fit"] = held.fit.to_dict()
        out["axes_swapped"] = [bool(s) for s in self.D.SwappedXY]       # (sizes do not tell for square ones)
    return out


def _regionState(region: Optional[np.ndarray]) -> Optional[dict]:
    """A rectangle as its first and last row and column, any other area as packed bits."""
    if region is None:
        return None
    out: dict[str, Any] = dict(scan=[int(n) for n in region.shape])
    rows, columns = np.flatnonzero(region.any(axis=1)), np.flatnonzero(region.any(axis=0))
    if rows.size and region[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1].all():
        out.update(rows=[int(rows[0]), int(rows[-1])], columns=[int(columns[0]), int(columns[-1])])
    else:
        out["bits"] = np.packbits(region)
    return out


def _regionFrom(d: Optional[dict]) -> Optional[np.ndarray]:
    if not d:
        return None
    ny, nx = (int(n) for n in d["scan"])
    if d.get("rows") is not None:
        region = np.zeros((ny, nx), bool)
        region[int(d["rows"][0]):int(d["rows"][1]) + 1, int(d["columns"][0]):int(d["columns"][1]) + 1] = True
        return region
    bits = np.asarray(d["bits"]).astype(np.uint8).ravel()
    return np.unpackbits(bits, count=ny * nx).astype(bool).reshape(ny, nx)


def _sameData(self, state: dict) -> bool:
    """Whether the surface saved in *state* is that of the dataset loaded now.  (An undo step has no path:
    it says which version of the dataset it belongs to.)"""
    from .recent_files import sameDataset
    from .session import _sameImport
    from .state import capture_dataset
    recorded = state.get("dataset") or {}
    if not recorded.get("path"):
        return recorded.get("data_version", dataVersion(self)) == dataVersion(self)
    now = capture_dataset(self) or {}
    was, have = (d.get("import_") or d.get("import") or {} for d in (recorded, now))
    return (sameDataset(recorded, self.D.filePath) and _sameImport(now, recorded)
            and was.get("byte_order") == have.get("byte_order"))


def apply_saved(self, saved: Optional[dict], state: dict) -> None:
    """Set the fit from ``calibration.beam_fit`` of *state*: off without one; the saved surface on the
    dataset it was fitted to, a new fit with its settings on any other."""
    if not saved:
        if self.P.BeamFit is not None or self._beamFitRequest is not None:
            drop(self)
        return
    settings = Settings(str(saved.get("model") or "plane"), int(saved.get("block") or 0), _regionFrom(saved.get("region")))
    background = saved.get("icom_background") or "mean"
    same = _sameData(self, state) and tuple(saved.get("axes_swapped") or (False, False)) == self.D.SwappedXY
    if saved.get("fit") and same:
        fit = compute.BeamFit.from_dict(saved["fit"])
        if fit.good and fit.coef is not None and fit.scan == real_shape(self.D):
            self._beamFitRequest = None
            self.computeThread.cancel("beam_fit")
            coef = fit.coef
            for known in self.P.BeamFitRecent:              # made in this session: with its maps
                if known.radius == fit.radius and np.array_equal(known.coef, coef):
                    fit = known
            self.P.BeamFitLast = fit
            _use(self, Following(fit, settings, _dataset(self), None), background)
            _setBackground(self, background)
            self.P.BeamFitSettings = self.P.BeamFitGood = settings
            refresh(self)
            return
    if getattr(self, "_restoring", False):      # undo is no moment for a new fit
        drop(self, note=NOTE_CHANGED)
        return
    drop(self)
    fitBeamPosition(self, settings, background)


def outcome(self) -> str:
    """What became of the fit a state asked for, for the batch log."""
    fit = self.P.BeamFitLast
    if fit is None:
        return "beam position fit not used"
    return f"beam position fit: {fit.message}" if self.P.BeamFit is not None else \
        f"beam position fit not used: {fit.message}"


# ---------------------------------------------------------------------------
# The row in Alignment mode
# ---------------------------------------------------------------------------
def addBeamFitControls(self) -> None:
    """**Fit beam position** beside Auto and Cross align, its result and **Details** below the beam centre
    (not in the .ui file); called once, before the pages are sized.  One more row is all the page has
    room for without making the main window taller than the Settings window."""
    self._beamFitRequest = None
    self._beamFitRestored = (-1, -1)                # dataRestored: (data generation, the version it equals)
    self._beamFitQuiet = False                      # dataChanged: its caller updates the images
    self.beamFitWindow = None
    grid = self.TransBeamAlignPanel.layout()
    box = qtw.QCheckBox("Fit beam position")
    box.setObjectName("BeamFit")
    box.setToolTip(TOOLTIP)
    button = qtw.QPushButton("Details")
    button.setObjectName("BeamFitDetails")
    button.setToolTip("Maps of the measured positions and of what the fit leaves, and the settings of the fit")
    note = qtw.QLabel(NOTE_OFF)
    note.setObjectName("BeamFitNote")
    note.setSizePolicy(qtw.QSizePolicy.Policy.Ignored, qtw.QSizePolicy.Policy.Preferred)   # never widens the window
    self.TBAutoAlignHGrid.insertSpacing(2, 6)
    self.TBAutoAlignHGrid.insertWidget(3, box)          # after Auto align and Cross align
    row = qtw.QHBoxLayout()
    row.setObjectName("BeamFitRow")
    row.addWidget(note, 1)
    row.addWidget(button)
    grid.addLayout(row, grid.rowCount(), 0, 1, grid.columnCount())
    page = self.AlignmentTab.layout()               # now the tallest page: its height is for the controls, not for
    for k in range(page.count()):                   # the space below them (main_layout counts a spacer as zero)
        if page.itemAt(k).spacerItem() is not None:
            page.itemAt(k).spacerItem().changeSize(0, 0, qtw.QSizePolicy.Policy.Minimum,
                                                   qtw.QSizePolicy.Policy.Expanding)
    self.BeamFit, self.BeamFitDetails, self.BeamFitNote = box, button, note
    self._beamFitTimer = qtc.QTimer(self)
    self._beamFitTimer.setInterval(100)
    self._beamFitTimer.timeout.connect(slot(refresh, self))
    box.clicked.connect(lambda on: toggled(self, on))
    from .beam_fit_window import showBeamFitWindow
    button.clicked.connect(slot(showBeamFitWindow, self))
    self.AlignmentHelpIcon.setToolTip(self.AlignmentHelpIcon.toolTip() + "\nOptional: \"Fit beam position\" if the beam "
                                      "moves on the detector during the scan (descan)")


def toggled(self, on: bool) -> None:
    """The box was clicked."""
    if self.Data is None:
        refresh(self)
    elif on:
        fitBeamPosition(self)
    else:
        was = self.P.BeamFit
        drop(self)
        if was is not None:
            updateImages(self)


def note(self) -> tuple[str, Optional[str], str]:
    """``(text, state, tooltip)`` of the line below the box."""
    request, held, last = self._beamFitRequest, following(self), self.P.BeamFitLast
    settings = self.P.BeamFitSettings
    area = "" if settings is None or settings.region is None else f"Area: {_percent(settings.region)} of the scan"
    if request is not None:
        return ("Measuring…" if request.done >= 1 else f"Measuring… {100 * request.done:.0f} %"), None, area
    if held is not None:
        fit = held.fit
        text, state = fit.message, "ok"
        extra = ["The detectors follow the beam.  The diffraction pattern, the drawn detectors and the mask image are "
                 "shown at its mean position."]
        away = np.hypot(*(np.asarray(self.B0, float) - fit.center))
        r = float(self.TBR.value())
        if abs(r - fit.radius) > 0.1 * fit.radius:
            text, state = f"Measured with radius {fit.radius:.1f} px: fit again", "warn"
        elif away > r / 2:
            text, state = f"Beam centre is {away:.1f} px from the measured beam", "warn"
        elif fit.curved:
            extra.append("A parabola fits significantly better: see Details.")
        if area and state == "ok":
            text += f" ({area.lower()})"
        return text, state, "\n".join([fit.message, *([area] if area else []), *extra])
    if self.P.BeamFit is not None:                  # (for the moment: the data are being changed)
        return NOTE_CHANGED, None, TOOLTIP
    if self.P.BeamFitNote is None and last is not None:
        if not area:
            return _declined(last), "warn", last.message
        return (f"{_declined(last)} ({area.lower()})", "warn", f"{last.message}\n{area}, see Details.  Ticking the box "
                "fits with the settings of the last good fit, or the whole scan.")
    return self.P.BeamFitNote or NOTE_OFF, None, TOOLTIP


def _percent(region: np.ndarray) -> str:
    share = 100 * float(np.mean(region))
    return "under 1 %" if share < 1 else f"{share:.0f} %"


def _declined(fit: compute.BeamFit) -> str:
    """Why *fit* is not used, short enough for the main window."""
    if fit.status == "still":
        return f"Not needed: the beam moves only {fit.movement:.2f} px"
    if fit.message.startswith("Not fitted"):
        return fit.message
    if "most blocks" in fit.message:
        return "Not used: no smooth movement found (see Details)"
    if np.isfinite(fit.uncertainty) and fit.message.startswith("Movement"):
        return f"Not used: {fit.movement:.2f} px, but only to ±{fit.uncertainty:.2f} px"
    return "Not used: " + fit.message[0].lower() + fit.message[1:]


def refresh(self) -> None:
    """The box, the note, the status bar and the Details window show the state as it is."""
    from ..gui.theme import set_state
    from .main_layout import updateStatusSummary
    if self._beamFitRequest is None:
        self._beamFitTimer.stop()
    on = self._beamFitRequest is not None or following(self) is not None
    if self.BeamFit.isChecked() != on:
        self.BeamFit.setChecked(on)                 # (only a click starts or ends a fit)
    text, state, tip = note(self)
    self.BeamFitNote.setText(text)
    self.BeamFitNote.setToolTip(tip)
    set_state(self.BeamFitNote, state)
    if self.D is not None and self.Data is not None:
        updateStatusSummary(self)
    if self.beamFitWindow is not None:
        self.beamFitWindow.refresh()
