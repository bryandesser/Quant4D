"""Results of a Quant4D session, for Python and notebooks (py4DSTEM conventions).

``quant4d.show(datacube)`` returns the main window; these functions are its
methods ``calibration``, ``apply_calibration``, ``image``, ``images`` and ``mask``:

>>> win = quant4d.show(dc)            # align, choose detectors... in the UI
>>> win.apply_calibration(dc)           # beam centre, detector scale, semi-angle, scan step
>>> adf = win.image("Real")             # the real-space image as shown, (Rx, Ry)
>>> det = win.mask()                    # the current detector, (Qx, Qy)

Arrays come back in py4DSTEM's index order: Quant4D's real-space images are
(ry, rx) = py4DSTEM's (Rx, Ry), its patterns (py, px) = (Qx, Qy), so no
transposes are needed.  Coordinates are swapped where they appear: py4DSTEM's
``qx0`` is Quant4D's beam **y**.  After Swap Diffraction X/Y on a square detector,
which transposes the patterns inside Quant4D only, everything here is still given
in the axes of the DataCube (or file) as it was loaded.
"""
from __future__ import annotations

import weakref
from typing import Optional

import numpy as np

__all__ = ["calibration", "apply_calibration", "image", "images", "mask"]

_R_UNITS = {"A": "A", "nm": "nm", "pm": "pm", "um": "um", "mm": "mm", "pixels": "pixels"}


def _need_data(self) -> None:
    if getattr(self, "Data", None) is None or getattr(self, "D", None) is None:
        raise RuntimeError("no dataset is loaded in Quant4D")


def calibration(self) -> dict:
    """The calibration of the loaded dataset, in py4DSTEM's names and (row, column) order.

    Keys: ``qx0_mean``, ``qy0_mean`` (beam centre, detector pixels),
    ``probe_semiangle`` (transmitted disk radius, pixels, as py4DSTEM's
    ``get_probe_size`` stores it), ``convergence_semiangle_mrad``,
    ``Q_pixel_size`` / ``Q_pixel_units`` (mrad per detector pixel),
    ``R_pixel_size`` / ``R_pixel_units`` (scan step; 1 pixel if not set),
    ``accelerating_voltage_kV``, ``aligned`` (False until the beam has been set
    in Alignment mode or by the file), and ``shape`` (the dataset's
    (Rx, Ry, Qx, Qy), which pixel coordinates refer to).  With a beam-position
    fit in use (Alignment mode) also ``qx0`` and ``qy0``: the beam's position
    at every probe position, (Rx, Ry), whose means are the two above.
    """
    _need_data(self)
    d = self.D
    bx, by = (float(v) for v in np.asarray(self.B0, float))
    units = str(d.ScanUnits or "pixels")
    calibrated_r = units != "pixels"
    from .beam_fit import beamPath
    path = beamPath(self)
    origin = {}
    if path is not None:
        dx, dy = path.offsets.reshape(int(d.NFrY), int(d.NFrX), 2).transpose(2, 0, 1)
        origin = {"qx0": by + dy, "qy0": bx + dx}
    if d.Transposed:                                      # in the DataCube's own axes
        bx, by = by, bx
        if origin:
            origin = {"qx0": origin["qy0"], "qy0": origin["qx0"]}
    return {
        "qx0_mean": by,                                   # py4DSTEM Qx = rows = Quant4D y
        "qy0_mean": bx,
        "probe_semiangle": float(self.TBR.value()),
        "convergence_semiangle_mrad": float(self.Alpha.value()),
        "Q_pixel_size": float(self.mradPx.value()),
        "Q_pixel_units": "mrad",
        "R_pixel_size": float(d.ScanStep) if calibrated_r else 1.0,
        "R_pixel_units": _R_UNITS.get(units, units) if calibrated_r else "pixels",
        "accelerating_voltage_kV": float(d.kV) if d.kV else None,
        "aligned": bool(self.P.TransBeamInit),
        "shape": (int(d.NFrY), int(d.NFrX), int(d.NPxY), int(d.NPxX)),
        **origin,
    }


def apply_calibration(self, datacube, *, scan_step: bool = True) -> dict:
    """Write :func:`calibration` into ``datacube.calibration`` (a py4DSTEM DataCube) and return it.

    Sets the detector scale (mrad), the convergence semi-angle, the disk radius
    (``probe_semiangle``, pixels) and the origin.  With a beam-position fit in
    use its maps are written.  Otherwise, origin maps the DataCube
    already has (e.g. a fitted descan) keep their shape and are shifted so
    their mean is the new centre; without maps, constant ones are written.
    The maps of an earlier fit, now turned off, are replaced by those the
    DataCube had before.
    The scan step is written too if it is set in Quant4D (``scan_step=False``
    leaves the DataCube's).  The DataCube must have the loaded dataset's shape
    (pixel coordinates refer to it).
    """
    cal = calibration(self)
    shape = tuple(np.shape(getattr(datacube, "data", datacube)))
    if shape != cal["shape"]:
        raise ValueError(f"the DataCube's shape {shape} is not the dataset's in Quant4D {cal['shape']} "
                         "(cropped or binned on import?): its pixel coordinates would not match")
    if not cal["aligned"]:
        import warnings
        warnings.warn("the transmitted beam has not been aligned in Quant4D yet", stacklevel=2)
    c = datacube.calibration
    c.set_Q_pixel_size(cal["Q_pixel_size"])
    c.set_Q_pixel_units("mrad")
    c.set_probe_semiangle(cal["probe_semiangle"])
    c.set_convergence_semiangle_mrad(cal["convergence_semiangle_mrad"])
    rshape = shape[:2]
    # the maps written from a fit, and those before it: {key: (written, before)} of the DataCubes given
    given = self.__dict__.setdefault("_originMaps", {})
    ref, maps = given.get(id(datacube), (None, {}))
    if ref is None or ref() is not datacube:            # (not another object at the same address)
        maps = {}
    for key, centre in (("qx0", cal["qx0_mean"]), ("qy0", cal["qy0_mean"])):
        try:
            old = getattr(c, f"get_{key}")()
        except Exception:                   # py4DSTEM raises for parameters never set
            old = None
        old = None if old is None else np.asarray(old, float)
        if key in maps and old is not None and np.array_equal(old, maps[key][0]):
            old = maps[key][1]                          # from a fit: what was there before it
        maps.pop(key, None)
        if key in cal:
            new = cal[key]                              # the fit in use
            maps[key] = np.array(new, float), old
        elif old is not None and old.shape == rshape and np.isfinite(old).all():
            new = old - old.mean() + centre             # keep the measured descan, move its mean
        else:
            new = np.full(rshape, centre)
        getattr(c, f"set_{key}")(new)                   # also sets {key}_mean and {key}_shift
    if maps:
        given[id(datacube)] = weakref.ref(datacube), maps
    else:
        given.pop(id(datacube), None)
    if scan_step and cal["R_pixel_units"] != "pixels":
        c.set_R_pixel_size(cal["R_pixel_size"])
        c.set_R_pixel_units(cal["R_pixel_units"])
    return cal


def images(self) -> dict:
    """The images computed so far: ``{id: name}`` (ids for :func:`image`)."""
    return {id: name for id, name in zip(self.G.ImgID, self.G.ImgName)
            if self.Fig[id] is not None and getattr(self.Fig[id], "Image", None) is not None}


def _id(self, key: str) -> str:
    if key in self.G.ImgID:
        return key
    by_name = {str(n).lower(): i for i, n in zip(self.G.ImgID, self.G.ImgName)}
    if str(key).lower() in by_name:
        return by_name[str(key).lower()]
    raise KeyError(f"no image {key!r}; images: {', '.join(self.G.ImgID)}")


def _asLoaded(self, pattern) -> np.ndarray:
    """A copy of a diffraction-space array in the axes of the dataset as it was loaded."""
    return np.array(np.swapaxes(pattern, 0, 1) if self.D.Transposed else pattern, copy=True, order="C")


def image(self, key: str = "Real") -> np.ndarray:
    """A copy of an image as computed (before display brightness/contrast), by id or window name,
    e.g. ``"Real"``, ``"Diffraction"``, ``"iCoM"``, ``"CoMX"``.  Real-space images are (Rx, Ry),
    diffraction images (Qx, Qy)."""
    _need_data(self)
    id = _id(self, key)
    img = getattr(self.Fig[id], "Image", None)
    if img is None:
        raise ValueError(f"{id} has not been computed (show it, or switch to a mode that makes it)")
    return _asLoaded(self, img) if id in self.G.DiffractionID else np.array(img, copy=True)


def mask(self, key: Optional[str] = None) -> np.ndarray:
    """A copy of a detector or ROI mask.

    ``None`` (or ``"detector"``): the detector of the current mode, as on the
    diffraction-mask window, (Qx, Qy) (at the beam's mean position, with a
    beam-position fit); ``"roi"``: the real-space ROI, (Rx, Ry);
    otherwise a custom detector's ID (e.g. ``"A"``), inverted if set so but not
    weighted.
    """
    _need_data(self)
    if key is None or str(key).lower() == "detector":
        out = self.Fig.DiffractionMask.Image
    elif str(key).lower() == "roi":
        out = self.Fig.RealMask.Image
    else:
        custom = getattr(self.A, "Custom", {}) or {}
        if key not in custom:
            raise KeyError(f"no custom detector {key!r}; custom detectors: {', '.join(custom) or 'none'}")
        out = custom[key].mask
    if out is None:
        raise ValueError(f"mask {key or 'detector'!r} has not been computed yet")
    return np.array(out, copy=True) if key is not None and str(key).lower() == "roi" else _asLoaded(self, out)
