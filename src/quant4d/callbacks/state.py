"""The analysis state: everything needed to set up the same analysis again, as plain data.

:func:`capture` reads the app into a dictionary and :func:`apply` sets the app from one.  Sessions
(File > Save Session), undo/redo, layout presets and batch processing are all built on these two
functions.  :func:`dumps` / :func:`loads` turn a state into JSON and back: the same JSON that
MATLAB Quant4D writes and reads (``quant4d.internal.analysisState``), so a session made in one
opens in the other.

The state has one section per part of the analysis (see :data:`SECTIONS`); :func:`apply` sets only
the sections it is given, so undo can restore the detector geometry without touching the display.
Geometry is in diffraction pixels (``px``) and scan frames, with the scale (``mrad_per_px``) beside
it, so a detector can be carried to a dataset of another camera length (:func:`rescale`).

Schema (``schema_version`` 1)::

    {"schema_version": 1, "app": "Quant4D", "app_version": "...",
     "dataset":     {"path", "size_bytes", "mtime", "import": {...}},
     "calibration": {"beam_centre_px": [x, y], "beam_radius_px", "convergence_mrad", "mrad_per_px",
                     "kV", "scan_step", "scan_units", "ring_step_mrad", "bandpass",
                     "beam_fit": {...}  (only while a beam-position fit is in use: callbacks.beam_fit)},
     "mode": "AlignMod" | "AnnMod" | "VrApMod" | "CoMMod" | "DPCMod" | "CustMod" | "PrvwMod",
     "annular":     {"inner_px", "outer_px", "segments", "rungs", "rotation_deg", "scan_dir_deg",
                     "scan_y_flip", "scan_dir_unlocked", "icom_background"},
     "virtual":     {"centre_px": [x, y], "radius_px", "symmetry", "invert", "mirror",
                     "mirror_angle_deg", "rotation_step"},
     "custom":      {"combine": "...", "masks": [{"id", "type", "label", ...}]},
     "roi":         {"shape", "invert", "geometry": {...} | None, "pattern": "mean", "file_mask"},
     "display":     {"<image id>": {"cmap", "invert", "brightness", "contrast", "gamma", ...}},
     "windows":     {"<window id>": {"shown", "geometry": [x, y, w, h]}}}
"""
from __future__ import annotations

import base64
import io
import json
import os
from typing import Any, Iterable

import numpy as np

from .signals import all_signals_blocked, signals_blocked

__all__ = ["SCHEMA_VERSION", "SECTIONS", "GEOMETRY_SECTIONS", "capture", "apply", "dumps", "loads",
           "rescale", "migrate", "StateError"]

SCHEMA_VERSION = 1
#: Every section, in the order :func:`apply` sets them (the calibration before the geometry drawn
#: about the beam centre, the mode before what is drawn in it).
SECTIONS = ("calibration", "mode", "annular", "virtual", "custom", "roi", "display", "windows")
#: The sections undo/redo keeps: the analysis geometry, not how it is displayed.
GEOMETRY_SECTIONS = ("calibration", "mode", "annular", "virtual", "custom", "roi")

_MASK_FIELDS = ("enabled", "shown", "weight", "mirrored", "inverted", "intra", "formula",
                "p1", "p2", "r1", "r2", "vertices", "file_mask", "axis", "axisFree")
_DISPLAY_FIELDS = ("cmap", "invert", "maskOpa", "brightness", "contrast", "gamma", "vecField")


class StateError(ValueError):
    """A state that cannot be read or applied (newer schema, wrong dataset shape, ...)."""


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------
def _f(x) -> float:
    return float(np.asarray(x, float).ravel()[0]) if np.ndim(x) else float(x)


def _xy(x) -> list | None:
    if x is None:
        return None
    return [float(v) for v in np.asarray(x, float).ravel()[:2]]


def capture_dataset(self) -> dict | None:
    """Where the dataset came from and how it was imported (None: nothing imported)."""
    d = getattr(self, "D", None)
    if d is None or getattr(self, "Data", None) is None:
        return None
    path = d.filePath
    try:
        st = os.stat(path)
        size, mtime = int(st.st_size), float(st.st_mtime)
    except OSError:
        size, mtime = None, None
    # as in the file: patterns transposed since the import (Swap Diffraction X/Y) are transposed again after it
    detector, start = [int(d.DNPxX), int(d.DNPxY)], [int(d.PxX1), int(d.PxY1)]
    if d.Transposed:
        detector.reverse()
        start.reverse()
    partial_px = (d.PxX1, d.PxY1, d.NPxX, d.NPxY) != (0, 0, d.DNPxX, d.DNPxY) or d.PxD != 1
    partial_fr = (d.FrX1, d.FrY1, d.NFrX, d.NFrY) != (0, 0, d.DNFrX, d.DNFrY) or d.FrD != 1
    imp = dict(axis_order=d.AxisOrder, byte_order=d.ByteOrder, data_type=d.DataType, offset=int(d.Offset),
               frame_header=int(d.FrHead), frame_footer=int(d.FrFoot),
               detector=detector, scan=[int(d.DNFrX), int(d.DNFrY)],
               sub_image=str(d.subImg or ""), memory=d.mem, kV=float(d.kV),
               scan_step=float(d.ScanStepFile), scan_units=d.ScanUnits,
               detector_part=dict(start=start, size=[int(d.NPxX), int(d.NPxY)],
                                  binning=int(d.PxD)) if partial_px else None,
               scan_part=dict(start=[int(d.FrX1), int(d.FrY1)], size=[int(d.NFrX), int(d.NFrY)],
                              sampling=int(d.FrD)) if partial_fr else None)
    if d.Transposed:
        imp["transposed"] = True
    return dict(path=path, size_bytes=size, mtime=mtime, import_=imp)


def capture_calibration(self) -> dict:
    sw = self.SettingsWindow
    d = self.D
    from .beam_fit import capture as capture_beam_fit
    fit = capture_beam_fit(self)                # (left out while off: the state is then what it always was)
    return dict(beam_centre_px=_xy([self.TBX.value(), self.TBY.value()]),
                beam_radius_px=float(self.TBR.value()),
                convergence_mrad=float(self.Alpha.value()),
                mrad_per_px=float(self.mradPx.value()),
                ring_step_mrad=float(self.AnnStep.value()),
                kV=float(d.kV) if d is not None else None,
                scan_step=float(d.ScanStep) if d is not None else None,
                scan_units=d.ScanUnits if d is not None else None,
                bandpass=None if self.P.Bandpass is None else [float(v) for v in self.P.Bandpass],
                bandpass_units=sw.BandpassUnits.currentData(),
                **({} if fit is None else dict(beam_fit=fit)))


def capture_annular(self) -> dict:
    held = self.P.BeamFit                       # with a beam-position fit: the background chosen before it
    background = held.background if held is not None else None
    width = float(self.D.annWidth) if self.D is not None else 1.0
    ri, ro = self.AnnRi.value()
    return dict(inner_px=float(ri) * width, outer_px=float(ro) * width, ring_width_px=width,
                segments=int(self.NSeg.value()), rungs=int(self.NRung.value()),
                rotation_deg=float(self.DetRot.value()), scan_dir_deg=float(self.ScanDir.value()),
                scan_y_flip=bool(self.ScanDirYFlip.isChecked()),
                scan_dir_unlocked=bool(self.ScanDirUnlock.isChecked()),
                icom_background=background or self.SettingsWindow.ICoMBackground.currentData())


def capture_virtual(self) -> dict:
    xy = self.P.VrApXY if len(np.atleast_1d(self.P.VrApXY)) else None
    return dict(centre_px=_xy(xy), radius_px=float(self.VrApR.value()),
                symmetry=int(self.VrApSymm.currentData() or 1),
                invert=bool(self.VrApInvert.isChecked()), mirror=bool(self.VrApMirror.isChecked()),
                mirror_angle_deg=float(self.VrApMirrRot_NF.value()),
                rotation_step=self.VrApRotStep.currentData())


def _plain(v):
    if isinstance(v, np.ndarray):
        return v.copy()
    if isinstance(v, (np.floating, np.integer, np.bool_)):
        return v.item()
    return v


def capture_custom(self) -> dict:
    masks = []
    for m in getattr(self.A, "Custom", {}).values():
        entry = dict(id=m.id, type=m.type, label=m.label, color=[float(c) for c in m.color])
        for name in _MASK_FIELDS:
            entry[name] = _plain(getattr(m, name))
        masks.append(entry)
    return dict(combine=self.CDInterMask.currentText(), masks=masks)


def capture_roi(self) -> dict:
    from .realspace_roi_edit import geometry
    shape = self.RealROIShape.currentData()
    g = geometry(self)
    if shape == "point" and g is None:
        g = dict(center=np.array([self.FrameX.value(), self.FrameY.value()], float))
    combo = getattr(self, "DiffractionCombine", None)
    return dict(shape=shape, invert=bool(self.RealROIInvert.isChecked()),
                geometry=None if g is None else {k: _plain(v) for k, v in g.items()},
                pattern=combo.currentData() if combo is not None else None,
                file_mask=_plain(self.Mask.RealROIFile) if shape == "file" else None)


def capture_display(self) -> dict:
    out = {}
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is None:
            continue
        entry = {name: _plain(getattr(fig, name, None)) for name in _DISPLAY_FIELDS}
        entry["invert"] = bool(entry["invert"])
        color = getattr(fig, "vecColor", None)
        if color is not None:
            entry["vecColor"] = color.name()
        out[id] = entry
    return out


def _windows(self) -> dict:
    out = {}
    for id in self.G.ImgID:
        fig = self.Fig[id]
        if fig is not None:
            out[id] = fig
    out["Main"] = self
    for name in ("SettingsWindow", "ImportWindow", "SaveWindow"):
        w = getattr(self, name, None)
        if w is not None:
            out[name] = w
    return out


def capture_windows(self) -> dict:
    out = {}
    for id, w in _windows(self).items():
        g = w.geometry()
        out[id] = dict(shown=bool(w.isVisible()), geometry=[g.x(), g.y(), g.width(), g.height()])
    return out


_CAPTURE = dict(calibration=capture_calibration, annular=capture_annular, virtual=capture_virtual,
                custom=capture_custom, roi=capture_roi, display=capture_display, windows=capture_windows)


def capture(self, sections: Iterable[str] | None = None) -> dict:
    """The app's analysis state (the *sections* asked for; all by default) as a dictionary.

    Arrays stay NumPy arrays; :func:`dumps` writes them as JSON."""
    from .. import __version__
    sections = tuple(SECTIONS if sections is None else sections)
    state: dict[str, Any] = dict(schema_version=SCHEMA_VERSION, app="Quant4D", app_version=__version__)
    if self.D is None:
        return state
    state["dataset"] = capture_dataset(self)
    for name in sections:
        if name == "mode":
            state["mode"] = self.DetrMode.currentData()
        else:
            state[name] = _CAPTURE[name](self)
    return state


def transpose_diffraction(state: dict) -> dict:
    """*state* for the diffraction axes swapped (x, y → y, x; a square detector): every
    diffraction-space position and angle transposed with them.

    Positions swap their coordinates.  An angle φ from the x axis becomes 90° − φ (the virtual
    aperture's mirror line, the DPC segments).  The CoM field is ``R(sd)·F^f·c`` (F flips y); with
    the components of c swapped, ``c' = S·c`` and ``S = R(90°)·F``, the same scan-frame field comes
    from sd + 90° with the y flip set (sd − 90° with it cleared, if it was set).  Real space, the
    display and the windows are unchanged."""
    import copy
    out = copy.deepcopy(state)

    def swap(p):
        if p is None:
            return None
        a = np.asarray(p, float)
        return a[..., ::-1].copy() if a.size else a

    def turn(angle):
        return None if angle is None else float((90.0 - float(angle)) % 360.0)

    cal = out.get("calibration")
    if cal and cal.get("beam_centre_px") is not None:
        cal["beam_centre_px"] = _xy(swap(cal["beam_centre_px"]))
    if cal and cal.get("beam_fit"):
        cal["beam_fit"].pop("fit", None)        # fitted again: the data say where the beam is
    ann = out.get("annular")
    if ann:
        if ann.get("rotation_deg") is not None:
            ann["rotation_deg"] = turn(ann["rotation_deg"])
        if ann.get("scan_dir_deg") is not None:
            flipped = bool(ann.get("scan_y_flip"))
            ann["scan_dir_deg"] = float((float(ann["scan_dir_deg"]) + (-90.0 if flipped else 90.0)) % 360.0)
            ann["scan_y_flip"] = not flipped
    va = out.get("virtual")
    if va:
        if va.get("centre_px") is not None:
            va["centre_px"] = _xy(swap(va["centre_px"]))
        if va.get("mirror_angle_deg") is not None:
            va["mirror_angle_deg"] = turn(va["mirror_angle_deg"])
    for m in (out.get("custom") or {}).get("masks", []):
        for key in ("p1", "p2", "vertices", "axis"):
            if m.get(key) is not None:
                m[key] = swap(m[key])
        if m.get("file_mask") is not None:
            m["file_mask"] = np.ascontiguousarray(np.asarray(m["file_mask"]).T)
    return out


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------
def _set_combo_data(combo, value) -> None:
    if value is None:
        return
    i = combo.findData(value)
    if i < 0 and isinstance(value, (int, float)):
        i = combo.findData(str(value))
    if i < 0:
        i = combo.findText(str(value))
    if i >= 0:
        combo.setCurrentIndex(i)


def _check_shape(self, state) -> None:
    ds = state.get("dataset") or {}
    imp = ds.get("import_") or ds.get("import") or {}
    if not imp or self.D is None:
        return
    det = imp.get("detector_part") or {}
    size = det.get("size") or imp.get("detector")
    binning = int(det.get("binning", 1) or 1)
    if size is not None:
        want = (int(np.ceil(size[0] / binning)), int(np.ceil(size[1] / binning)))
        have = (int(self.D.NPxX), int(self.D.NPxY))
        if want != have and binning == 1:
            raise StateError(f"The state was made for a {want[0]} x {want[1]} detector; this dataset's "
                             f"patterns are {have[0]} x {have[1]}.")


def _bandpass_here(self, band, imp: dict) -> tuple:
    """The bandpass limits *band* of a state for the dataset that is open.  They are cycles per scan
    width: on a scan of another size than the state's (*imp*) the same spatial frequencies are other
    numbers, and a filter that kept everything there keeps everything here."""
    from .annularDetectorCallbacks import _ANGSTROM, _bandpassMax
    lo, hi = sorted(float(v) for v in band)
    d = self.D
    part = imp.get("scan_part") or {}
    nx, ny = (int(n) for n in part.get("size") or imp.get("scan") or (d.NFrX, d.NFrY))
    ratio = d.NFrX / nx
    unit = _ANGSTROM.get(imp.get("scan_units") or "", 0)
    step = float(imp.get("scan_step") or 0) * int(part.get("sampling") or 1) * unit
    if ratio != 1 and step > 0 and d.ScanUnits in _ANGSTROM:
        ratio *= float(d.ScanStep) * _ANGSTROM[d.ScanUnits] / step
    # (the limit that keeps everything, as versions up to 1.4.0 rounded it)
    everything = hi >= np.ceil(np.hypot(nx // 2, (ny // 2) * nx / ny))
    top = _bandpassMax(self)
    return min(lo * ratio, top), top if everything else min(hi * ratio, top)


def apply_calibration(self, c: dict, imp: "dict | None" = None) -> None:
    """*imp*: the import settings of the state's dataset."""
    from .alignment import moveTransBeam
    from .scan_step import showScanStep
    if not c:
        return
    with all_signals_blocked(self):
        if c.get("convergence_mrad") is not None:
            self.Alpha.setValue(float(c["convergence_mrad"]))
        if c.get("beam_radius_px") is not None:
            self.TBR.setRange(0, max(self.TBR.maximum(), float(c["beam_radius_px"])))
            self.TBR.setValue(float(c["beam_radius_px"]))
        if c.get("beam_centre_px") is not None:
            self.TBX.setValue(float(c["beam_centre_px"][0]))
            self.TBY.setValue(float(c["beam_centre_px"][1]))
        if c.get("ring_step_mrad") is not None:
            self.AnnStep.setValue(float(c["ring_step_mrad"]))
        if c.get("kV") is not None:
            self.D.kV = float(c["kV"])
        if c.get("scan_step") is not None and c.get("scan_units"):
            self.D.ScanStep, self.D.ScanUnits = float(c["scan_step"]), c["scan_units"]
            self.D.ScanStepFile = self.D.ScanStep / max(1, self.D.FrD)
        if "bandpass" in c:
            self.P.Bandpass = None if c["bandpass"] is None else _bandpass_here(self, c["bandpass"], imp or {})
            _set_combo_data(self.SettingsWindow.BandpassUnits, c.get("bandpass_units"))
    self.P.TransBeamInit = 1                    # the first-visit defaults must not replace the state's radii
    moveTransBeam(self, sender=None)            # beam centre, radius limits and the displayed values
    if self.mradPx.value() > 0:
        self.D.annWidth = float(self.AnnStep.value()) / float(self.mradPx.value())
    showScanStep(self)
    try:
        from .annularDetectorCallbacks import showBandpass
        showBandpass(self)
    except ImportError:
        pass


def apply_annular(self, a: dict) -> None:
    if not a:
        return
    if a.get("ring_width_px"):                  # the width the radii were counted in (not re-derived from
        self.D.annWidth = float(a["ring_width_px"])     # the rounded scale, which moves them by a fraction)
    from .annularDetectorCallbacks import NOTE_AUTO, ringPair, syncRings
    syncRings(self)                             # the slider counts (and reaches) every ring of this width
    width = float(self.D.annWidth) or 1.0
    ri = int(round(float(a.get("inner_px", 0)) / width))
    ro = int(round(float(a.get("outer_px", 0)) / width))
    with all_signals_blocked(self):
        self.AnnRi.setValue(ringPair(ri, ro, self.P.NRings))
        self.NSeg.setValue(int(a.get("segments", self.NSeg.value())))
        self.NRung.setValue(int(a.get("rungs", self.NRung.value())))
        self.DetRot.setValue(float(a.get("rotation_deg", self.DetRot.value())))
        self.DetRot_NF.setValue(float(a.get("rotation_deg", self.DetRot.value())))
        sd = float(a.get("scan_dir_deg", self.ScanDir.value())) % 360.0     # stored 0-360
        self.ScanDir.setValue(sd)
        self.ScanDir_NF.setValue(sd)
        self.ScanDirYFlip.setChecked(bool(a.get("scan_y_flip", False)))
        self.ScanDirUnlock.setChecked(bool(a.get("scan_dir_unlocked", self.ScanDirUnlock.isChecked())))
    combo = self.SettingsWindow.ICoMBackground
    from .beam_fit import setBackgroundBefore
    background = a.get("icom_background") or "plane"    # (states saved before there was a choice: the default)
    if not setBackgroundBefore(self, background):       # (a beam-position fit in use has its own)
        with signals_blocked(combo):
            combo.setCurrentIndex(max(0, combo.findData(background)))
    self.ScanDirUnlock.setIcon(self.unlock if self.ScanDirUnlock.isChecked() else self.lock)
    self.P.CoMRadiusInit = True                 # radii come from the state: CoM must not reset the inner one
    self.P.ScanDirInit = 1                      # nor auto-align the scan direction over the state's
    self.ScanDirNote.setText(NOTE_AUTO)


def apply_virtual(self, v: dict) -> None:
    if not v:
        return
    with all_signals_blocked(self):
        if v.get("centre_px") is not None:
            self.P.VrApXY = np.asarray(v["centre_px"], float)
        if v.get("radius_px") is not None:
            self.VrApR.setValue(float(v["radius_px"]))
        _set_combo_data(self.VrApSymm, v.get("symmetry"))
        self.VrApInvert.setChecked(bool(v.get("invert", False)))
        self.VrApMirror.setChecked(bool(v.get("mirror", False)))
        angle = float(v.get("mirror_angle_deg", 0.0))
        self.VrApMirrRot.setValue(angle)
        self.VrApMirrRot_NF.setValue(angle)
        _set_combo_data(self.VrApRotStep, v.get("rotation_step"))


def apply_mode(self, mode) -> None:
    from .detector import detectorModeCallbacks
    if mode is None:
        return
    i = self.DetrMode.findData(mode)
    if i < 0:
        raise StateError(f"Unknown detector mode {mode!r}")
    with signals_blocked(self.DetrMode):
        self.DetrMode.setCurrentIndex(i)
    with _sender(self, self.DetrMode):          # the mode's callbacks read which widget changed
        detectorModeCallbacks(self)             # draws the mode from the controls set above


def apply_custom(self, c: dict) -> None:
    from . import customDetectorCallbacks as cd
    if c is None:
        return
    cd.resetCustomDetectors(self)
    with signals_blocked(self.CDInterMask):
        i = self.CDInterMask.findText(c.get("combine") or "")
        if i >= 0:
            self.CDInterMask.setCurrentIndex(i)
    in_mode = self.DetrMode.currentData() == "CustMod"
    for entry in c.get("masks") or []:
        m = cd.CustomMask(entry["id"], entry["type"], tuple(entry.get("color") or (1.0, 0.0, 0.0)))
        m.label = entry.get("label", m.id)
        for name in _MASK_FIELDS:
            if name in entry:
                value = entry[name]
                if name in ("p1", "p2", "vertices", "file_mask", "axis") and value is not None:
                    value = np.asarray(value, float)
                setattr(m, name, value)
        self.A.Custom[m.id] = m
    if in_mode:
        cd._computeAll(self)                    # all masks are there: formulas can use any of them
        for m in self.A.Custom.values():
            cd._draw(self, m)
        cd._fillMainTable(self, select=next(iter(self.A.Custom), None))
        cd._updateDetailsUI(self)
        cd.syncMathTab(self)
        cd._plotCustom(self)


def apply_roi(self, r: dict) -> None:
    from .realspace_roi_edit import set_geometry
    from .realSpaceROICallbacks import realSpaceROICallbacks
    if not r:
        return
    combo = getattr(self, "DiffractionCombine", None)
    if combo is not None and r.get("pattern"):
        with signals_blocked(combo):
            _set_combo_data(combo, r["pattern"])
    shape = r.get("shape") or "full"
    if shape == "file":
        if r.get("file_mask") is None:
            shape = "full"
        else:
            self.Mask.RealROIFile = np.asarray(r["file_mask"], float)
    with signals_blocked(self.RealROIInvert):
        self.RealROIInvert.setChecked(bool(r.get("invert", False)) and shape != "full")
    i = self.RealROIShape.findData(shape)
    if i < 0:
        raise StateError(f"Unknown real-space ROI shape {shape!r}")
    if shape == "file":
        # the dispatcher would ask for a file: draw from the mask kept above instead
        with signals_blocked(self.RealROIShape):
            self.RealROIShape.setCurrentIndex(i)
        # as choosing From File does: Invert allowed, the point's frame fields not (feedback
        # 2026-12-23: Invert stayed greyed after opening such a session)
        self.RealROIInvert.setEnabled(True)
        for w in (self.FrameX, self.FrameY, self.FrameXLabel, self.FrameYLabel, self.FrameLabel):
            w.setEnabled(False)
        with _sender(self, self.UpdateImages):
            realSpaceROICallbacks(self)
        return
    if self.RealROIShape.currentIndex() != i:
        self.RealROIShape.setCurrentIndex(i)            # draws a fresh ROI of that shape
    else:
        with _sender(self, self.RealROIShape):
            realSpaceROICallbacks(self)
    g = r.get("geometry")
    if g:
        set_geometry(self, {k: (np.asarray(v, float) if isinstance(v, (list, np.ndarray)) else v)
                            for k, v in g.items()})


def apply_display(self, disp: dict) -> None:
    from PyQt5 import QtGui as qtg
    from .plotting import plotImage
    if not disp:
        return
    for id, entry in disp.items():
        fig = self.Fig.get(id) if hasattr(self.Fig, "get") else None
        if fig is None:
            continue
        for name in _DISPLAY_FIELDS:
            if name in entry and entry[name] is not None:
                setattr(fig, name, entry[name])
        if entry.get("vecColor"):
            fig.vecColor = qtg.QColor(entry["vecColor"])
        if fig.Image is not None:
            plotImage(self, id)
    # the Settings window shows the selected image's values
    from .plotting import displayCallbacks
    displayCallbacks(self, source="refresh")


def apply_windows(self, wins: dict, *, geometry: bool = True, shown: bool = True) -> None:
    from .window_manager import setWindowShown
    if not wins:
        return
    targets = _windows(self)
    for id, entry in wins.items():
        w = targets.get(id)
        if w is None:
            continue
        if geometry and entry.get("geometry"):
            x, y, width, height = (int(v) for v in entry["geometry"])
            w.setGeometry(x, y, width, height)
        if shown and id in self.G.ImgID and "shown" in entry:
            setWindowShown(self, id, bool(entry["shown"]))


class _sender:
    """Run a dispatcher as if *widget* had sent the signal (the dispatchers read ``self.sender()``)."""

    def __init__(self, app, widget):
        self.app, self.widget = app, widget

    def __enter__(self):
        app, widget = self.app, self.widget
        self._saved = app.__dict__.get("sender")
        app.sender = lambda: widget
        return self

    def __exit__(self, *exc):
        if self._saved is None:
            del self.app.sender
        else:
            self.app.sender = self._saved


def apply(self, state: dict, sections: Iterable[str] | None = None, *, check_shape: bool = True) -> None:
    """Set the app from *state* (the *sections* it has, or those asked for), then show the result.

    The dataset itself is not loaded here (see :mod:`callbacks.session`); the state is applied to
    the dataset that is open, which must have the detector size it was made for."""
    from .plotting import updateImagesCallbacks
    if self.D is None or self.Data is None:
        raise StateError("Import a dataset first")
    state = migrate(state)
    if check_shape:
        _check_shape(self, state)
    wanted = [s for s in (SECTIONS if sections is None else sections) if s in state]
    self._applyingState = True
    try:
        if "calibration" in wanted:
            ds = state.get("dataset") or {}
            apply_calibration(self, state["calibration"], ds.get("import_") or ds.get("import"))
            from .beam_fit import apply_saved
            apply_saved(self, (state["calibration"] or {}).get("beam_fit"), state)      # (its rings: before the radii)
        if "annular" in wanted:
            apply_annular(self, state["annular"])
        if "virtual" in wanted:
            apply_virtual(self, state["virtual"])
        if "mode" in wanted:
            apply_mode(self, state["mode"])
        elif any(s in wanted for s in ("calibration", "annular", "virtual")):
            from .detector import detectorModeCallbacks
            with _sender(self, self.DetrMode):
                detectorModeCallbacks(self)     # redraw the current mode from the new values
        if "custom" in wanted:
            apply_custom(self, state["custom"])
        if "roi" in wanted:
            apply_roi(self, state["roi"])
        if "display" in wanted:
            apply_display(self, state["display"])
        if "windows" in wanted:
            # which windows are shown, not where: positions belong to Window > Layouts (a session
            # may come from another screen, or from the MATLAB version)
            apply_windows(self, state["windows"], geometry=False)
    finally:
        self._applyingState = False
    if any(s in wanted for s in GEOMETRY_SECTIONS):
        with _sender(self, self.UpdateImages):
            updateImagesCallbacks(self)


# ---------------------------------------------------------------------------
# Rescaling to another calibration, and schema versions
# ---------------------------------------------------------------------------
def rescale(state: dict, mrad_per_px: float, beam_centre_px=None) -> dict:
    """*state* with its detector geometry moved to a dataset of another diffraction scale.

    Radii are kept in mrad (pixels scale by old/new mrad per pixel) and positions are kept relative
    to the beam centre, which becomes *beam_centre_px* when given."""
    import copy
    out = copy.deepcopy(state)
    cal = out.get("calibration") or {}
    old = float(cal.get("mrad_per_px") or 0)
    if old <= 0 or mrad_per_px <= 0:
        return out
    k = old / float(mrad_per_px)
    b_old = np.asarray(cal.get("beam_centre_px") or [0, 0], float)
    b_new = b_old if beam_centre_px is None else np.asarray(beam_centre_px, float)

    def pos(p):
        return None if p is None else (b_new + (np.asarray(p, float) - b_old) * k).tolist()

    cal["beam_centre_px"] = b_new.tolist()
    if cal.get("beam_radius_px") is not None:
        cal["beam_radius_px"] = float(cal["beam_radius_px"]) * k
    cal["mrad_per_px"] = float(mrad_per_px)
    if cal.get("beam_radius_px"):
        cal["convergence_mrad"] = cal["beam_radius_px"] * mrad_per_px
    if cal.get("beam_fit"):
        cal["beam_fit"].pop("fit", None)        # another dataset: fitted again
    a = out.get("annular")
    if a:
        for key in ("inner_px", "outer_px"):
            a[key] = float(a[key]) * k
    v = out.get("virtual")
    if v:
        v["centre_px"] = pos(v.get("centre_px"))
        v["radius_px"] = float(v.get("radius_px") or 0) * k
    c = out.get("custom")
    if c:
        for m in c.get("masks") or []:
            for key in ("p1", "p2", "axis"):
                if m.get(key) is not None:
                    m[key] = pos(m[key])
            if m.get("vertices") is not None:
                m["vertices"] = [pos(p) for p in np.asarray(m["vertices"], float)]
            for key in ("r1", "r2"):
                if m.get(key) is not None:
                    m[key] = float(m[key]) * k
    return out


def migrate(state: dict) -> dict:
    """*state* in the current schema.  Older versions are converted here, one step per version."""
    if not isinstance(state, dict):
        raise StateError("Not a Quant4D session")
    version = int(state.get("schema_version", 0) or 0)
    if version > SCHEMA_VERSION:
        raise StateError(f"This session was saved by a newer Quant4D (schema {version}); "
                         f"this version reads schema {SCHEMA_VERSION} and older.")
    if version < 1:
        raise StateError("Not a Quant4D session (no schema_version)")
    return state


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------
_INLINE = 4096          # arrays up to this many elements are written as plain lists


def _encode(obj):
    if isinstance(obj, np.ndarray):
        if obj.size <= _INLINE and obj.dtype.kind in "biuf":
            return obj.tolist()
        buf = io.BytesIO()
        np.save(buf, obj, allow_pickle=False)
        return {"__npy__": base64.b64encode(buf.getvalue()).decode("ascii")}
    if isinstance(obj, (np.floating, np.integer, np.bool_)):
        return obj.item()
    if isinstance(obj, dict):
        return {str(("import" if k == "import_" else k)): _encode(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_encode(v) for v in obj]
    return obj


def _decode(obj):
    if isinstance(obj, dict):
        if set(obj) == {"__npy__"}:
            return np.load(io.BytesIO(base64.b64decode(obj["__npy__"])), allow_pickle=False)
        return {("import_" if k == "import" else k): _decode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode(v) for v in obj]
    return obj


def dumps(state: dict) -> str:
    """*state* as JSON text (large arrays as base64 ``.npy``, readable by MATLAB's readNpy too)."""
    return json.dumps(_encode(state), indent=1, allow_nan=True)


def loads(text: str) -> dict:
    return migrate(_decode(json.loads(text)))
