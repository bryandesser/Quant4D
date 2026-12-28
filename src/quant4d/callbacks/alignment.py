"""Transmitted-beam alignment callbacks (auto-align, cross-align)."""
import os
import sys
import traceback
import numpy as np
from scipy import ndimage
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *
from .compute import fit_disk
from .layout import diffraction_grids, diffraction_shape, real_shape
from .._debug import debug_timed
from ..annotationsClasses.interactiveCircle import InteractiveCircle
from ..annotationsClasses.interactivePoint import InteractivePoint
from .signals import all_signals_blocked, signals_blocked  # noqa: E402
try:
    from .imfindcircles import imfindcircles
except ImportError:
    imfindcircles = None


def transBeamCallbacks(self, sender=None):
    """Transmitted-beam step: *sender* says why (``DetrMode`` entering Align mode, ``UpdateImages``,
    ``TBAutoAlign``, ``TBCrossAlign``; ``None`` just refreshes).  Passed explicitly, never read from
    ``self.sender()``, because this is also called outside a Qt slot (see :func:`moveTransBeam`)."""
    from .datasetOptCallbacks import checkDataNaN  # noqa: E402
    from .window_manager import enableWindows  # noqa: E402
    match sender:
        case self.DetrMode:  # Entering mode
            # Create transmitted beam annotation, allow for disk as large as the entire diffraction pattern
            if self.A.tb is None:
                self.A.tb = InteractiveCircle(
                    center=self.B0,
                    radius=self.TBR.value(),
                    axis=self.Fig.Diffraction.ax,
                    color="r",
                    interactions="all")
                self.A.tb.connect()
                self.A.tb.updateCircle.connect(lambda: moveTransBeam(self))
                self.Fig.Diffraction.canvas.draw_idle()
                self.Fig.Diffraction.canvas.flush_events()

            # Select `Diffraction` image and bring window to the front
            if not self.SettingsWindow.DispLock.isChecked():
                self.SettingsWindow.DispImage.setCurrentIndex(self.SettingsWindow.DispImage.findData("Diffraction"))
            self.Fig.Diffraction.activateWindow()

            # If this is the initializing alignment, then do swap byte check and auto-align
            # (a py4DSTEM file's calibration then sets the beam; with centre, scale and angle all
            # given there is nothing to fit)
            if not self.P.TransBeamInit:
                checkDataNaN(self)  # checks for nans and asks if user wants to swap byteorder
                cal = fileCalibration(self)
                if cal is None or not _completeCalibration(cal):
                    # (a session about to be applied after the import sets the beam itself)
                    if not autoAlign(self) and not getattr(self, "_afterImport", None):
                        _beamNotFound(self, asked=False)
                if cal is not None:
                    applyCalibration(self, cal)

            enableWindows(self, True)  # Enable windows

        case self.UpdateImages:  # Update images
            # Create a summed image of all diffraction patterns simply for alignment and calibration
            self.Fig.DiffractionMask.Image = np.ones(diffraction_shape(self.D), self.D.DataType)
            from .dataset_cache import totalIntensity  # noqa: E402
            self.Fig.Real.Image = totalIntensity(self)       # computed once per dataset

        case self.TBAutoAlign:  # Auto-align
            if not autoAlign(self):
                _beamNotFound(self)

        case self.TBCrossAlign:  # Align transmitted beam via two crossed lines
            crossAlign(self, self.TBCrossAlign.isChecked())

    # Update dependent variables (not via self.sender(): this also runs outside a slot)
    moveTransBeam(self, sender=None)


_FROM_SIGNAL = object()


def moveTransBeam(self, sender=_FROM_SIGNAL):
    """ Function to sync UIs/ROIs depending on the central beam location

    Connected slots leave *sender* unset and it is read from ``self.sender()``.  Direct calls from
    outside a Qt slot (matplotlib events, auto-alignment) pass ``sender=None``: ``QObject.sender()``
    is only valid while a slot runs, and outside one it can return a dangling pointer (segfault on
    Linux).
    """
    from .detector import detrCoordCallbacks  # noqa: E402

    # bypass execution if signals are actively being blocked (i.e. for programmatically updating UI values)
    if self.blockAllSignals:
        return

    b0 = np.array([self.TBX.value(), self.TBY.value()])
    r = np.maximum(self.TBR.value(), np.finfo(np.single).eps)
    a = self.Alpha.value()
    mrad_per_px = a / r
    nPix = self.D.NPx

    src = self.sender() if sender is _FROM_SIGNAL else sender
    match src:
        case self.TBX | self.TBX_NF:
            b0[0] = max(0, src.value())  # Force X >= 0
        case self.TBY | self.TBY_NF:
            b0[1] = max(0, src.value())  # Force Y >= 0
        case self.TBR | self.TBR_NF:
            r = src.value()  # Radius
        case self.Alpha:
            a = src.value()
            mrad_per_px = a / r  # Calculate the diffraction scale
        case self.mradPx:
            mrad_per_px = src.value()
            a = mrad_per_px * r  # Manually set the diffraction scale
        case self.A.tb if src is not None:   # dragged (the annotation holds its radii and centre); None is no sender
            b0 = np.array(self.A.tb.center, dtype=float)
            r = float(np.ravel(self.A.tb.radius)[-1])

    # Restrict transmitted beam location/size
    b0 = b0.clip([0, 0], nPix - 1)   # 0-based: valid pixel centres are 0 .. N-1
    self.B0 = b0
    self.P.RMax = np.ceil(np.linalg.norm(abs(self.P.DfCtr - b0) + self.P.DfCtr))  # Find the max allowed radius
    r = np.clip(r, np.finfo(np.single).eps, self.P.RMax)  # 0 < r <= RMax

    # avoid triggering a valueChanged loop by blocking signals
    with all_signals_blocked(self):
        # Update UI limits
        self.TBR.setRange(0, self.P.RMax)
        self.TBR_NF.setRange(0, self.P.RMax)
        self.VrApR.setRange(0, self.P.RMax)

        # Update UI values
        self.TBR.setValue(r)
        self.TBX.setValue(b0[0])
        self.TBY.setValue(b0[1])
        self.TBR_NF.setValue(r)
        self.TBX_NF.setValue(b0[0])
        self.TBY_NF.setValue(b0[1])
        self.Alpha.setValue(a)
        self.mradPx.setValue(mrad_per_px)
        showDfScale(self)                    # Settings > Windows > Diffraction, in its unit

        # Annular integration step (MATLAB's AnnularStep): one pixel, but at most 250 rings out to the
        # farthest corner (finer makes the pre-computed annular images slow), shown in mrad
        from .annularDetectorCallbacks import fitRingWidth  # noqa: E402
        self.D.annWidth = fitRingWidth(self, float(max(1.0, self.P.RMax / 250.0)))   # divides the beam's radius
        self.AnnStep.setValue(self.D.annWidth * float(self.mradPx.value()))   # the scale as shown (rounded)

        # Update transmitted beam annotation
        if (src is not self.A.tb) and (self.A.tb is not None):
            self.A.tb.center = b0
            self.A.tb.radius = np.array([r])
            self.A.tb.redraw()

    detrCoordCallbacks(self, source=None)    # mrad values follow the scale (not via self.sender(): see above)
    if self.P.BeamFit is not None:
        from .beam_fit import refresh as refreshBeamFit  # noqa: E402
        refreshBeamFit(self)                 # its note compares the beam set here with the one measured
    from .scale_bar import refreshScaleBars  # noqa: E402
    refreshScaleBars(self, "Diffraction")      # the scale (mrad/px) may have changed


DF_SCALE_UNITS = (("mrad/px", "mrad"), ("1/Å/px", "invA"), ("px", "px"))   # px: uncalibrated (detector values in pixels)


def _invA_per_mrad(self) -> "float | None":
    from .io.emd import mrad_per_inverse_angstrom  # noqa: E402
    kv = getattr(self.D, "kV", None) if self.D is not None else None
    return 1.0 / mrad_per_inverse_angstrom(kv) if kv and kv > 0 else None


def showDfScale(self) -> None:
    """Settings > Windows > Diffraction > Scale: the main window's mrad/px, in the unit chosen
    (``px``: 1, not editable, like an uncalibrated real-space scan step)."""
    sw = self.SettingsWindow
    unit = sw.DfScaleUnits.currentData()
    f = _invA_per_mrad(self) if unit == "invA" else 1.0
    with signals_blocked(sw.DfScale):
        sw.DfScale.setDecimals(4 if f == 1.0 else 6)
        sw.DfScale.setValue(1.0 if unit == "px" else float(self.mradPx.value()) * (f or 1.0))
    sw.DfScale.setEnabled(unit != "px")


def dfScaleUnitChanged(self) -> None:
    """The Scale unit sets the unit of every detector value: pixels for ``px``, mrad otherwise."""
    sw = self.SettingsWindow
    showDfScale(self)
    want = "px" if sw.DfScaleUnits.currentData() == "px" else "mrad"
    if sw.DCUnit.currentData() != want:
        sw.DCUnit.setCurrentIndex(sw.DCUnit.findData(want))     # its slots recalculate the detectors


def dcUnitChanged(self) -> None:
    """Detector units set elsewhere (a reset, a script): the Scale unit follows."""
    sw = self.SettingsWindow
    unit, shown = sw.DCUnit.currentData(), sw.DfScaleUnits.currentData()
    if (unit == "px") != (shown == "px"):
        with signals_blocked(sw.DfScaleUnits):
            sw.DfScaleUnits.setCurrentIndex(sw.DfScaleUnits.findData("px" if unit == "px" else "mrad"))
        showDfScale(self)


def dfScaleEdited(self) -> None:
    """The Scale field was edited: set mrad/px from it (which recalculates through moveTransBeam)."""
    if self.blockAllSignals:
        return
    sw = self.SettingsWindow
    f = _invA_per_mrad(self) if sw.DfScaleUnits.currentData() == "invA" else 1.0
    if f and sw.DfScaleUnits.currentData() != "px":
        self.mradPx.setValue(sw.DfScale.value() / f)


def connectDfScale(self) -> None:
    """Scale field and its unit; called once from ``slotsSignals``."""
    sw = self.SettingsWindow
    with signals_blocked(sw.DfScaleUnits):
        sw.DfScaleUnits.clear()
        for text, unit in DF_SCALE_UNITS:
            sw.DfScaleUnits.addItem(text, unit)
    sw.DfScale.setMaximum(1e6)
    # a typed value counts once confirmed (Enter, focus out): each change integrates the dataset again
    for spin in (sw.DfScale, self.mradPx, self.Alpha):
        if hasattr(spin, "setKeyboardTracking"):
            spin.setKeyboardTracking(False)
    sw.DfScale.valueChanged.connect(lambda *_: dfScaleEdited(self))
    sw.DfScaleUnits.currentIndexChanged.connect(lambda *_: dfScaleUnitChanged(self))
    sw.DCUnit.currentIndexChanged.connect(lambda *_: dcUnitChanged(self))
    dcUnitChanged(self)


def fileCalibration(self):
    """The calibration of the imported py4DSTEM file in pixels of the imported pattern, or None."""
    from .io.emd import calibration_for_region  # noqa: E402
    if self.D is None or self.D.Calib is None:
        return None
    return calibration_for_region(self.D.Calib, (self.D.PxX1, self.D.PxY1), self.D.PxD)


def _completeCalibration(cal) -> bool:
    return cal.beam_xy is not None and cal.q_units == "mrad" and bool(cal.probe_semiangle_mrad)


def applyCalibration(self, cal):
    """Set the transmitted beam from a file's calibration (imported pixels).

    The beam centre is taken as given.  With the detector scale (mrad/px) and
    the convergence semi-angle both known, the disk radius follows
    (semi-angle / scale); with the scale only, the semi-angle follows from the
    current (fitted) radius; with the semi-angle only, it is set and the
    scale follows from the radius.  The scale is then semi-angle / radius,
    both fields rounded to 0.01, so it matches the file to about 0.1 %.
    """
    has_q = cal.q_units == "mrad" and cal.q_pixel_size > 0
    semi = cal.probe_semiangle_mrad
    with all_signals_blocked(self):
        if cal.beam_xy is not None:
            nPx = diffraction_shape(self.D)       # (height, width)
            x = float(np.clip(cal.beam_xy[0], 0, nPx[1] - 1))
            y = float(np.clip(cal.beam_xy[1], 0, nPx[0] - 1))
            for w, v in ((self.TBX, x), (self.TBX_NF, x), (self.TBY, y), (self.TBY_NF, y)):
                w.setValue(v)
        if has_q and semi:
            r = float(semi) / float(cal.q_pixel_size)
            self.TBR.setValue(r)
            self.TBR_NF.setValue(r)
            self.Alpha.setValue(float(semi))
        elif has_q:
            self.Alpha.setValue(float(cal.q_pixel_size) * float(self.TBR.value()))
        elif semi:
            self.Alpha.setValue(float(semi))
        if not (has_q and semi) and cal.probe_radius_px:      # the measured disk radius (pixels)
            r = float(cal.probe_radius_px)
            self.TBR.setValue(r)
            self.TBR_NF.setValue(r)
            if has_q:
                self.Alpha.setValue(float(cal.q_pixel_size) * r)
    moveTransBeam(self, sender=None)


def _alignmentPattern(self):
    """The pattern the beam is found on: the PACBED of the whole scan, or that of the real-space ROI."""
    nPx = diffraction_shape(self.D)   # (height, width) tuple
    roi_shape = self.RealROIShape.currentData()   # 'full', 'point', …
    if roi_shape == 'full' or self.Fig.Diffraction.Image is None:
        # Full PACBED: sum every probe position
        from .dataset_cache import fullPacbed  # noqa: E402
        return fullPacbed(self)         # once per dataset, without nansum's full-size copy
    # ROI-weighted average: already computed and stored in Fig.Diffraction.Image
    return np.asarray(self.Fig.Diffraction.Image, dtype=np.float64).reshape(nPx)


def _circles(pattern, rmin, rmax, sensitivity=0.85) -> list[tuple[float, float, float]]:
    """Bright circles with radii in [*rmin*, *rmax*]: ``[(x, y, r), ...]``, best first."""
    from .imfindcircles import imfindcircles
    rmin = max(1, int(np.floor(rmin)))
    rmax = max(rmin + 1, int(np.ceil(rmax)))
    for method in ('PhaseCode', 'TwoStage'):          # PhaseCode can fail on a narrow range
        try:
            centers, radii, _ = imfindcircles(pattern, [rmin, rmax], ObjectPolarity='bright',
                                              Method=method, Sensitivity=sensitivity)
            return [(float(c[0]), float(c[1]), float(r)) for c, r in zip(centers, radii)]
        except Exception:
            continue
    return []


def _withoutHotPixels(pattern):
    """*pattern* with single bright pixels (nothing similar beside them) replaced by the local median."""
    median = ndimage.median_filter(pattern, 3, mode="mirror")
    height = pattern - median
    second = ndimage.rank_filter(pattern, -2, 3, mode="mirror") - median      # the next brightest of the 3 x 3
    return np.where((height > 0.5 * np.ptp(median)) & (second < 0.5 * height), median, pattern)


def _edgeContrast(pattern, disc, width=0.12) -> tuple[float, float]:
    """How much brighter *pattern* is just inside the circle *disc* (x, y, r) than just outside: ``(mean difference,
    fraction of the circle where it is brighter)``, on the part of the circle inside the pattern.
    The two sides are compared *width* of the radius (at least a pixel) from the edge."""
    x, y, r = disc
    n = max(16, int(np.ceil(2 * np.pi * r)))
    angle = np.arange(n) * 2 * np.pi / n
    step = max(1.0, width * r)
    xo, yo = x + (r + step) * np.cos(angle), y + (r + step) * np.sin(angle)
    seen = (xo >= 0) & (xo <= pattern.shape[1] - 1) & (yo >= 0) & (yo <= pattern.shape[0] - 1)
    if seen.mean() < 0.25:
        return 0.0, 0.0
    ri = max(r - step, 0.0)
    inside = ndimage.map_coordinates(pattern, [y + ri * np.sin(angle), x + ri * np.cos(angle)], order=1,
                                     mode="nearest")[seen]
    outside = ndimage.map_coordinates(pattern, [yo, xo], order=1, mode="nearest")[seen]
    return float((inside - outside).mean()), float((inside > outside).mean())


def _significance(pattern, disc) -> float:
    """How many standard errors *disc* (x, y, r) is brighter than the ring of equal area around it."""
    x, y, r = disc
    yy, xx = np.ogrid[:pattern.shape[0], :pattern.shape[1]]
    d = np.hypot(xx - x, yy - y)
    inside, ring = pattern[d <= r], pattern[(d > r + 0.5) & (d <= np.sqrt(2) * r + 1)]
    if not inside.size or not ring.size:
        return 0.0
    # (a few pixels say little about the noise: at least that of the surroundings)
    noise = pattern[(d > r + 0.5) & (d <= np.sqrt(2) * r + 6)].var()
    error = np.sqrt(max(inside.var(), noise) / inside.size + max(ring.var(), noise) / ring.size)
    return float((inside.mean() - ring.mean()) / max(error, np.finfo(float).tiny))


def _thresholdDiscs(pattern, low) -> list[tuple[float, float, float]]:
    """``(x, y, r)`` of the bright region around the maximum of *pattern*, above 30, 50 and 70 % of it:
    centroid and radius of equal area (cf. py4DSTEM's ``get_probe_size``)."""
    peak = np.unravel_index(int(np.argmax(pattern)), pattern.shape)
    discs = []
    for t in (0.3, 0.5, 0.7):
        above = pattern > low + t * (pattern[peak] - low)
        labels = np.zeros(pattern.shape, np.int32)
        ndimage.label(above, output=labels)
        yy, xx = np.nonzero(labels == labels[peak])
        discs.append((float(xx.mean()), float(yy.mean()), float(np.sqrt(xx.size / np.pi))))
    return discs


def _findDisc(image, clean, ranges):
    """The disc of *image* (*clean*, or smoothed) whose edge is steepest and which stands out from the
    noise of *clean*, or None (see :func:`findBeam`)."""
    smooth = ndimage.gaussian_filter(image, max(1.0, min(image.shape) / 64))
    low = float(np.percentile(smooth, 10))
    span = float(smooth.max()) - low
    if not span > 0:
        return None
    discs = [disc for lo, hi in ranges for disc in _circles(image, lo, hi)[:3]]
    discs += _thresholdDiscs(ndimage.gaussian_filter(image, 1.0), low)
    found = []
    for disc in discs:
        fall, covered = _edgeContrast(image, disc)
        if covered >= 0.85 and fall >= 0.15 * span and _significance(clean, disc) >= (6 if disc[2] > 1.5 else 20):
            found.append((fall, disc))
    if not found:
        return None
    steepest = max(fall for fall, _ in found)
    best = next(disc for fall, disc in found if fall >= 0.9 * steepest)
    x, y, r = best
    if r < 8:
        return best
    # once more in a narrow range about it, where the circle finder is most accurate: on the image, and on
    # a slightly smoothed one if that circle follows the edge better (noisy data)
    refined = []
    for sigma in (0.0, r / 25):
        im = ndimage.gaussian_filter(image, sigma) if sigma else image
        refined += [disc for disc in _circles(im, 0.7 * r, 1.3 * r)[:1]
                    if np.hypot(disc[0] - x, disc[1] - y) < 0.5 * r]
    refined.append(best)
    falls = [_edgeContrast(image, disc, width=0.04)[0] for disc in refined]
    return next(disc for disc, fall in zip(refined, falls) if fall >= 0.97 * max(falls))


def findBeam(pattern, radius=None):
    """The transmitted beam on *pattern*: ``(x, y, r)`` in pixels, or None if no disc stands out.

    Circles are searched up to half the pattern, those within ±50 % of *radius* (the user's) first,
    and the bright region's area and centroid give more candidates.  A candidate counts when the
    pattern falls off across its edge most of the way round; of those the first whose fall is close to
    the steepest is taken, so neither a circle inside a larger disc nor a fainter neighbour is.
    A pattern too noisy for that (single frames with few counts) is smoothed and searched again.
    """
    pattern = np.nan_to_num(np.asarray(pattern, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    f = int(np.ceil(np.sqrt(pattern.size) / SEARCH_PIXELS))
    if f <= 1 or min(pattern.shape) < 16 * f:
        return _searchBeam(pattern, radius)
    clean = _withoutHotPixels(pattern)
    coarse = _searchBeam(_binned(clean, f), None if radius is None else max(1.0, radius / f))
    if coarse is None or coarse[2] < 1.5:               # perhaps a beam not much larger than a binned pixel
        if coarse is None:
            y, x = np.unravel_index(int(np.argmax(ndimage.gaussian_filter(clean, 1.0))), clean.shape)
        else:
            x, y = ((c + 0.5) * f - 0.5 for c in coarse[:2])
        x0, y0 = max(0, int(x) - 32), max(0, int(y) - 32)
        small = _searchBeam(clean[y0:int(y) + 33, x0:int(x) + 33])
        if small is not None:
            return small[0] + x0, small[1] + y0, small[2]
        if coarse is None:
            return _findDisc(clean, clean, []) or _findDisc(pattern, pattern, [])
    x, y, r = coarse
    return _refined(clean, ((x + 0.5) * f - 0.5, (y + 0.5) * f - 0.5, r * f), f)


#: Patterns with more pixels than this squared are binned for the search (it takes many times longer on
#: larger ones, most of all when there is no disc), and the disc found is fitted on the full pattern.
SEARCH_PIXELS = 256


def _binned(pattern, f: int):
    """The mean of each *f* x *f* block (incomplete ones at the right and bottom are left out)."""
    ny, nx = (s // f for s in pattern.shape)
    return pattern[:ny * f, :nx * f].reshape(ny, f, nx, f).mean(axis=(1, 3))


def _refined(pattern, disc, f: int):
    """*disc* (x, y, r), found with pixels *f* times as large, fitted on *pattern* around it."""
    x, y, r = disc
    g = max(1, int(r // 64))                            # (a large disc needs no single pixels)
    if g >= f:
        return disc
    half = 1.6 * r + 4 * f
    x0, y0 = max(0, int(x - half)), max(0, int(y - half))
    part = _binned(pattern[y0:int(y + half) + 1, x0:int(x + half) + 1], g)
    own = ((x - x0 + 0.5) / g - 0.5, (y - y0 + 0.5) / g - 0.5, r / g)
    slack = 0.25 * own[2] + f / g
    found = []
    for sigma in (0.0, max(0.7, own[2] / 25)):
        im = ndimage.gaussian_filter(part, sigma) if sigma else part
        found += _circles(im, own[2] - slack, own[2] + slack)[:1]
    found += _thresholdDiscs(ndimage.gaussian_filter(part, 0.7), float(np.percentile(part, 10)))
    found = [d for d in found if np.hypot(d[0] - own[0], d[1] - own[1]) < slack and abs(d[2] - own[2]) < slack]
    found.append(own)
    falls = [_edgeContrast(part, d, width=0.04)[0] for d in found]
    bx, by, br = next(d for d, fall in zip(found, falls) if fall >= 0.97 * max(falls))
    return (bx + 0.5) * g - 0.5 + x0, (by + 0.5) * g - 0.5 + y0, br * g


def _searchBeam(pattern, radius=None):
    """:func:`findBeam` on the pattern as it is."""
    n = min(pattern.shape)
    ranges = [(1, n / 4), (1, n / 12), (n / 5, n / 2)]
    if radius is not None:
        ranges.insert(0, (0.5 * radius, 1.5 * radius))
    clean = _withoutHotPixels(pattern)
    best, significance = None, 0.0
    for sigma in (0.0, max(1.0, n / 64), max(1.0, n / 32)):
        disc = _findDisc(ndimage.gaussian_filter(clean, sigma) if sigma else clean, clean, ranges)
        if disc is not None and _significance(clean, disc) > 4 * significance:
            best, significance = disc, _significance(clean, disc)
        if significance > 15:                           # not a speck of the noise
            break
    if best is None and not np.array_equal(clean, pattern):
        best = _findDisc(pattern, pattern, ranges)      # a beam of a single pixel
    return best


def _beamCandidates(self):
    """The discs a user can pick by double-clicking: ``(centers (n, 2), radii (n,))``; more of them than
    :func:`findBeam` considers, but large ones only where the pattern falls off at their edge."""
    pattern = _alignmentPattern(self)
    n = min(pattern.shape)
    discs = _circles(pattern, 1, n / 4, 0.9) + [disc for disc in _circles(pattern, n / 5, n / 2, 0.9)
                                                if _edgeContrast(pattern, disc)[1] >= 0.85]
    found = np.array(discs, float).reshape(-1, 3)
    return found[:, :2], found[:, 2]


def _setBeam(self, cx, cy, r=None):
    nPx = diffraction_shape(self.D)
    cx = float(np.clip(cx, 0, nPx[1] - 1))
    cy = float(np.clip(cy, 0, nPx[0] - 1))
    with all_signals_blocked(self):
        self.TBX.setValue(cx)
        self.TBX_NF.setValue(cx)
        self.TBY.setValue(cy)
        self.TBY_NF.setValue(cy)
        if r is not None:
            r = float(np.clip(r, np.finfo(np.single).eps, max(1, self.P.RMax)))
            self.TBR.setValue(r)
            self.TBR_NF.setValue(r)
    moveTransBeam(self, sender=None)


@debug_timed
def autoAlign(self, near=None):
    """
    Auto-detect the transmitted beam centre and radius (:func:`findBeam`).

    Input pattern: the sum of all probe positions (full real-space ROI), otherwise the pattern of
    the real-space ROI (``self.Fig.Diffraction.Image``), so e.g. a point ROI aligns on that frame.

    Without *near* the transmitted beam is found, first near the radius set now (once the beam has
    been aligned); if no disc stands out, the beam is left as it is.  With *near* = (x, y) (the user
    double-clicked the diffraction pattern in Alignment mode, because auto-alignment chose the wrong
    disk) the disk there is fitted (:func:`callbacks.compute.disk_fit.fit_disk`, which also finds weak
    and uneven disks), starting from the current beam radius and, in case that is far off, from the
    detected circle around the point; failing that the detected circle nearest the point is taken;
    if none is found near it either, the beam centre goes to the point and keeps its radius.
    Returns True if a disk was found.
    """
    if near is None:
        tbr = self.TBR.value()
        beam = findBeam(_alignmentPattern(self), tbr if self.P.TransBeamInit and tbr > 1 else None)
        if beam is None:
            return False    # no disc found: leave B0 unchanged
        _setBeam(self, *beam)
        return True

    near = np.asarray(near, float)
    pattern = _alignmentPattern(self)
    fit = fit_disk(pattern, near, self.TBR.value(), adapt=True) if self.TBR.value() > 1 else None
    if fit is not None and not fit.found:
        fit = None
    k = None
    centers, radii = _beamCandidates(self)
    if len(centers):
        d = np.hypot(*(centers - near).T)
        k = int(np.argmin(d))
        if d[k] > max(1.5 * radii[k], 3.0):            # the click is not on (or just beside) that disk
            k = None
        elif d[k] <= radii[k]:
            # with a beam radius far too small the fit settles on a detail inside the disk: a clearly
            # better fit that confirms the detected circle wins
            other = fit_disk(pattern, centers[k], radii[k])
            slack = max(1.0, 0.1 * radii[k])
            if (other.found and other.coverage >= 0.9 and abs(other.radius - radii[k]) <= slack
                    and np.hypot(*(other.center - centers[k])) <= slack
                    and (fit is None or other.score > 1.5 * fit.score)):
                fit = other
    if fit is not None:
        _setBeam(self, fit.center[0], fit.center[1], fit.radius)
        return True
    if k is not None:
        _setBeam(self, centers[k, 0], centers[k, 1], radii[k])
        return True
    _setBeam(self, near[0], near[1])                   # nothing detected there: centre on the click
    return False


def _beamNotFound(self, asked: bool = True) -> None:
    """A message; in the status bar only, when nobody *asked* for auto-alignment (after an import)."""
    from . import utils
    text = ("The transmitted beam was not found: no disc stands out on the diffraction pattern.\n"
            "The beam centre and radius are unchanged: set them by hand (drag the circle, or "
            "type them), or double-click the disc.")
    if asked:
        utils.notifDLG(self, self, "warn", text, "Auto-align")
    else:
        utils.statusBarOf(self).showMessage(text.split("\n")[0] + " Set the beam by hand.", 20000)


def connectBeamPick(self) -> None:
    """Alignment mode: double-click a disk on the diffraction pattern to make it the transmitted beam
    (fitted there, see :func:`autoAlign`); called once from slotsSignals."""
    def on_press(event):
        if (event.dblclick and event.button == 1 and event.inaxes is self.Fig.Diffraction.ax
                and event.xdata is not None and self.DetrMode.currentData() == "AlignMod"
                and self.Data is not None):
            autoAlign(self, near=(event.xdata, event.ydata))
    self.Fig.Diffraction.canvas.mpl_connect("button_press_event", on_press)
    self.TBAutoAlign.setToolTip("Find the transmitted beam automatically.  If it picks the wrong disk, "
                                "double-click the right one on the diffraction pattern.")


def crossAlign(self, on=None):
    """Beam centre at the crossing of two lines (MATLAB's ``cross_align``): the X button shows two
    lines on the diffraction pattern, each with two draggable end points (drag the line to move it),
    for the user to lay along two Kikuchi lines; the beam centre follows their intersection while
    they are dragged.  Click X again (or leave Alignment mode) to finish.

    *on*: True / False to start / finish; None toggles."""
    from ..annotationsClasses.interactiveLine import InteractiveLine, intersection  # noqa: E402
    state = getattr(self, "_crossAlignState", None)
    if on is None:
        on = state is None
    if not on:
        if state is not None:
            for line in state["lines"]:
                line.remove()
            self._crossAlignState = None
        with signals_blocked(self.TBCrossAlign):
            self.TBCrossAlign.setChecked(False)
        return
    if state is not None or self.Data is None:
        return

    # two lines crossing at the current beam centre, at ±45°, half the pattern long
    ax = self.Fig.Diffraction.ax
    b0 = np.asarray(self.B0, float)
    h = np.array([self.D.NPxX, self.D.NPxY], float) / 4
    lines = [InteractiveLine(ax, [b0 - h, b0 + h], color="r"),
             InteractiveLine(ax, [b0 + h * [-1, 1], b0 + h * [1, -1]], color="r")]

    def moved():
        p = intersection(lines[0].ends, lines[1].ends)
        if p is None:                                   # parallel: no crossing
            return
        p = p.clip(0, np.array([self.D.NPxX, self.D.NPxY]) - 1)
        with all_signals_blocked(self):
            for box, v in ((self.TBX, p[0]), (self.TBX_NF, p[0]), (self.TBY, p[1]), (self.TBY_NF, p[1])):
                box.setValue(float(v))
        moveTransBeam(self, sender=None)

    for line in lines:
        line.connect()
        line.updateLine.connect(moved)
    self._crossAlignState = {"lines": lines}
    with signals_blocked(self.TBCrossAlign):
        self.TBCrossAlign.setChecked(True)
    self.Fig.Diffraction.show()
    self.Fig.Diffraction.activateWindow()
