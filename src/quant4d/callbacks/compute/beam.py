"""The transmitted beam's position over the scan, and detectors that follow it.

While the probe scans, the transmitted beam also moves on the detector (descan).
:func:`fit_beam` measures the beam in the summed patterns of blocks of neighbouring
probe positions and fits a smooth surface (a plane or a parabola) through the
positions, as py4DSTEM's origin fit does with single patterns; the blocks are made
as large as the signal needs.  The result, a :class:`BeamFit`, says how well the
surface is known and whether it is good enough to use.

A :class:`BeamPath` holds the offset of the beam from its mean position for every
frame.  The ``follow_*`` functions are the detectors of the other modules with their
centre moved by that offset.  The beam's position is *not* subtracted from the
centre of mass: with diffuse background on the detector that takes off too much.

What the fit cannot tell
------------------------
A long-range electric or magnetic field moves the whole beam exactly as descan does,
and nothing in the same patterns tells the two apart: fitted to the whole scan, such
a field is taken for descan and removed.  Only positions in vacuum (*region*) or a
separate reference scan can keep it.  Diffraction contrast that changes over the scan
(thickness, tilt, grains that darken one side of the disc) moves the centre of mass of
the disc as well.  Where neighbouring blocks share what the surface leaves, that raises
the uncertainty and the fit is usually declined; a change as smooth as the surface
itself is taken for descan, also when the fit is judged good.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Callable, Optional, Union

import numpy as np

from .annular import _EPS, radial_index, ring_integrals, ring_moments
from .backend import _RecentGroups, bin_groups, project, project_groups, sum_frame_groups
from .dpc import segment_weights
from ..layout import pixel_grids

__all__ = ["BEAM_MODELS", "BeamFit", "BeamPath", "beam_surface", "fit_beam", "follow_annulus", "follow_center_of_mass",
           "follow_dpc", "follow_masked_sum", "follow_project", "follow_ring_count", "follow_ring_integrals",
           "follow_ring_moments", "shift_mask", "smooth_edges"]

#: The surfaces :func:`fit_beam` can fit.
BEAM_MODELS = ("plane", "parabola")

#: Blocks along the longest side of the area at the finest automatic size, and the fewest at the coarsest.
FINEST_BLOCKS, COARSEST_BLOCKS = 16, 4
#: The finest block size is taken at which a block's position scatters by less than this part of the
#: beam radius and at least MEASURED_FRACTION of the blocks can be measured.
BLOCK_SCATTER, MEASURED_FRACTION = 0.1, 0.8
#: Blocks further than this many standard deviations from the surface are left out.
REJECT_SIGMA = 3.0
#: A fit is good if its uncertainty is at most this part of the movement, the movement at least
#: MIN_MOVEMENT px, and at least MIN_USED of the blocks were used.
MAX_UNCERTAINTY, MIN_MOVEMENT, MIN_USED = 1 / 3, 0.1, 0.5
#: A parabola bends into a jump of the position when enough blocks beside the jump are left out.
MIN_USED_PARABOLA = 0.8
#: MAX_UNCERTAINTY for a fit to a part of the scan, whose uncertainty comes from fewer blocks and is extrapolated.
MAX_UNCERTAINTY_AREA = 1 / 5
#: The surface may be wrong by this many times the residual that neighbouring parts of the scan share
#: (:func:`_structure`; from simulated grains, whose fits are wrong by 0.8 to 3 times as much).
STRUCTURE_FACTOR = 2.0
#: Blocks further from the surface than this part of the beam radius (rms, noise taken off) do not lie on a
#: smooth surface (:func:`_jumps`).
MAX_JUMPS = 0.2
#: The positions are measured again in a window this much wider; what that changes counts as uncertainty.
WIDER_WINDOW = 1.25
#: The beam radius may be this many times the radius at which the intensity falls to half (a soft beam
#: has no clear edge).
MAX_RADIUS = 2.5
#: The beam "hardly moves" when the movement is below MIN_MOVEMENT and known at least this well (px).
STILL_UNCERTAINTY = 0.1
#: Step in which the detectors follow the beam, in pixels, and the larger one taken when that would need more
#: than MOST_POSITIONS detectors.  A step s leaves a ripple of up to s / 2 in the centre of mass where the
#: detector's edge cuts through an evenly bright disc, and none where the edge is in the dark.
FOLLOW_STEP, COARSE_STEP, MOST_POSITIONS = 0.125, 0.25, 500
#: Sub-pixel positions along each axis from which :func:`smooth_edges` draws a detector.
EDGE_SAMPLES = 4
#: Largest set of block sums held at once, in bytes; blocks are made larger to stay within it.
MAX_SUM_BYTES = 512 * 1024 ** 2
#: Widest gap in the detector that is looked for in the beam, in pixels.
MAX_GAP = 12
#: Detector pixels searched for bad ones at once.
STRIP_PIXELS = 2 ** 21


# ---------------------------------------------------------------------------
# The surface
# ---------------------------------------------------------------------------
def _basis(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The terms ``1, u, v, u², v², uv`` as the last axis."""
    return np.stack([np.ones_like(u), u, v, u * u, v * v, u * v], axis=-1)


def _scan_uv(x: np.ndarray, y: np.ndarray, scan: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Scan positions as -1 .. 1 over the whole scan."""
    ny, nx = scan
    return 2 * np.asarray(x, float) / max(nx - 1, 1) - 1, 2 * np.asarray(y, float) / max(ny - 1, 1) - 1


def beam_surface(coef: np.ndarray, scan: tuple[int, int]) -> np.ndarray:
    """The fitted beam position ``(x, y)`` at every probe position, shape ``(NFrY, NFrX, 2)``.

    *coef* has shape ``(6, 2)``: the factors of ``1, u, v, u², v², uv`` for x and for y, where *u* runs
    from -1 to 1 along the scan's columns and *v* along its rows.
    """
    ry, rx = np.mgrid[0:int(scan[0]), 0:int(scan[1])]
    return _basis(*_scan_uv(rx, ry, scan)) @ np.asarray(coef, float)


@dataclass(frozen=True, eq=False)
class BeamFit:
    """What :func:`fit_beam` found.  Lengths are in detector pixels, points are ``(x, y)``."""

    #: ``"good"``: may be used;  ``"still"``: the beam hardly moves, nothing to correct;
    #: ``"poor"``: the position is not known well enough, or could not be fitted at all.
    status: str
    #: One line for the user: the movement and its uncertainty, or why there is no fit.
    message: str
    scan: tuple[int, int]
    model: str = "plane"
    #: See :func:`beam_surface`; ``None`` when nothing could be fitted.
    coef: Optional[np.ndarray] = None
    #: Movement of the beam: the rms distance from its mean position over the whole scan.
    movement: float = float("nan")
    #: Uncertainty of the fitted movement, likewise an rms distance over the whole scan (so with a
    #: *region* it includes the extrapolation).
    uncertainty: float = float("inf")
    #: Fraction of the blocks the surface was fitted to.
    used_fraction: float = 0.0
    #: Probe positions per block, ``(rows, columns)``.
    block: tuple[int, int] = (0, 0)
    #: The parabola fits significantly better than the plane that was asked for.
    curved: bool = False
    #: Hot and dead detector pixels that were replaced.
    bad_pixels: int = 0
    #: Beam radius the positions were measured with.
    radius: float = float("nan")
    #: First probe row / column of every block and the end of the last one (to draw the maps).
    edges_y: Optional[np.ndarray] = field(default=None, repr=False)
    edges_x: Optional[np.ndarray] = field(default=None, repr=False)
    #: Measured beam position of every block, ``(rows, columns, 2)``; NaN where it was not found.
    measured: Optional[np.ndarray] = field(default=None, repr=False)
    #: Measured minus fitted position, same shape.
    residual: Optional[np.ndarray] = field(default=None, repr=False)
    #: The blocks used for the fit, ``(rows, columns)`` bool.
    used: Optional[np.ndarray] = field(default=None, repr=False)

    @property
    def good(self) -> bool:
        return self.status == "good"

    def surface(self) -> np.ndarray:
        """The beam position at every probe position, ``(NFrY, NFrX, 2)``."""
        if self.coef is None:
            raise ValueError("no surface was fitted")
        return beam_surface(self.coef, self.scan)

    @cached_property
    def center(self) -> np.ndarray:
        """Mean beam position ``(x, y)`` over the scan."""
        return self.surface().mean(axis=(0, 1))

    def offsets(self) -> np.ndarray:
        """The surface minus its mean over the scan, one ``(x, y)`` per frame: ``(n_frames, 2)``."""
        return (self.surface() - self.center).reshape(-1, 2)

    def path(self, step: Optional[float] = None) -> "BeamPath":
        """The offsets, ready for the ``follow_*`` functions; *step*: see :class:`BeamPath`, by default
        :data:`FOLLOW_STEP` unless the beam moves far."""
        path = BeamPath(self.offsets(), step or FOLLOW_STEP)
        return path if step or len(path.shifts) <= MOST_POSITIONS else BeamPath(self.offsets(), COARSE_STEP)

    def to_dict(self) -> dict:
        """The settings and the fitted surface as plain numbers and lists (without the maps)."""
        return {"status": self.status, "message": self.message, "scan": [int(n) for n in self.scan],
                "model": self.model, "coef": None if self.coef is None else np.asarray(self.coef).tolist(),
                "movement": float(self.movement), "uncertainty": float(self.uncertainty),
                "used_fraction": float(self.used_fraction), "block": [int(n) for n in self.block],
                "curved": bool(self.curved), "bad_pixels": int(self.bad_pixels), "radius": float(self.radius)}

    @classmethod
    def from_dict(cls, d: dict) -> "BeamFit":
        """The fit saved by :meth:`to_dict`; it has no maps."""
        d = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        d.update(scan=tuple(d["scan"]), block=tuple(d.get("block", (0, 0))),
                 coef=None if d.get("coef") is None else np.asarray(d["coef"], float).reshape(6, 2))
        return cls(**d)


# ---------------------------------------------------------------------------
# Sums over blocks of probe positions
# ---------------------------------------------------------------------------
def _edges(n: int, block: int) -> np.ndarray:
    """*n* positions in ``round(n / block)`` nearly equal blocks (never a short last one): their edges."""
    return np.round(np.linspace(0, n, max(1, round(n / block)) + 1)).astype(int)


@dataclass
class _Defects:
    """Pixels of the detector that do not count properly."""

    pixels: np.ndarray                          # hot, dead or not finite, as an image
    lines: list = field(default_factory=list)   # (axis, first, width) of bad columns (axis 1) and rows (0)
    gap: bool = False                           # a gap too wide to bridge crosses the beam

    @property
    def count(self) -> int:
        bad = self.pixels.copy()
        for axis, first, width in self.lines:
            np.moveaxis(bad, axis, 0)[first:first + width] = True
        return int(np.count_nonzero(bad))


def _find_bad_pixels(a: np.ndarray, b: np.ndarray, radius: float, floor: Optional[float] = None) -> np.ndarray:
    """Hot and dead pixels in the summed patterns *a* and *b* of two halves of the frames, alone or in
    clusters of up to 3 x 3.

    In both halves the pixel must stand off the median of its neighbours by 5 x the local noise (from
    ``a - b``, so nothing is assumed about the units) and by 3 x as much as its third most extreme
    neighbour of 24, or for a cluster its ninth of 48, which the edge of a disc does not.  A beam of
    fewer than some 20 pixels would itself look like a cluster: then only the first is tried.  *floor* is
    the least variance (default: a tenth of the pattern's mean).
    """
    from scipy.ndimage import median_filter, rank_filter, uniform_filter
    if floor is None:
        floor = 0.05 * float(np.mean([np.square(x - y).mean() for x, y in zip(a, b)]))     # (by rows: no large copies)
    rows = max(64, STRIP_PIXELS // a.shape[1])
    if a.shape[0] > rows + 8:                   # large patterns a strip at a time, with 4 rows more on each side
        found = []
        for j in range(0, a.shape[0], rows):
            first = max(0, j - 4)
            strip = slice(first, j + rows + 4)
            found.append(_find_bad_pixels(a[strip], b[strip], radius, floor)[j - first:j - first + rows])
        return np.concatenate(found)
    noise = np.sqrt(np.maximum(uniform_filter((a - b) ** 2, 7, mode="nearest") / 2, floor))
    found = np.zeros(a.shape, bool)
    for size, k in ((5, 3),) + (((7, 9),) if radius >= 2.5 else ()):
        around = np.ones((size, size), bool)
        around[size // 2, size // 2] = False
        hot = dead = True
        for s in (a, b):
            median = median_filter(s, footprint=around, mode="nearest")
            d = s - median
            hot = hot & (d > 5 * noise) & (d > 3 * (rank_filter(s, -k, footprint=around, mode="nearest") - median))
            dead = dead & (-d > 5 * noise) & (-d > 3 * (median - rank_filter(s, k - 1, footprint=around, mode="nearest")))
        found |= hot | dead
    return found


def _find_bad_lines(a: np.ndarray, b: np.ndarray, radius: float, beam: np.ndarray) -> tuple[list, bool]:
    """Hot and dead columns and rows, one or two pixels wide, and whether a wider gap crosses the *beam*.

    A bad line stands off the pixels on *both* its sides, by 5 x the noise, over at least 80 % of the
    pattern's height or of one half of it (detectors read out in halves).  Where there is no background
    a dead line shows only within the beam: there it counts if it runs through the inner part of the
    beam and takes away most of the intensity over at least a beam radius.
    """
    from scipy.ndimage import uniform_filter
    lines, gap = [], False
    for axis in (1, 0):
        # columns 1 .. size - 2 of v, for the rows as for the columns
        va, vb, (cx, cy) = (a, b, beam) if axis == 1 else (a.T, b.T, beam[::-1])
        n, size = va.shape
        taken = np.zeros(size, bool)

        def add(first, width):
            nonlocal gap
            if taken[first:first + width].any():
                return
            taken[first:first + width] = True
            if width <= 2:
                lines.append((axis, int(first), width))
            elif first <= cx + 1.6 * radius and first + width > cx - 1.6 * radius:
                gap = True

        def compare(rows, columns, widest):
            """``(width, first column, values inside (min, max), beside (min, max), 5 x noise)``"""
            x, y = va[rows, columns].astype(float), vb[rows, columns].astype(float)
            v = x + y
            limit = 5 * np.sqrt(uniform_filter((x - y) ** 2, 7, mode="nearest") + 1e-12 * np.ptp(v) ** 2)
            inside = top = v[:, 1:-1]
            for width in range(1, min(widest, v.shape[1] - 2) + 1):
                m = v.shape[1] - 1 - width
                if width > 1:
                    inside, top = np.minimum(inside[:, :m], v[:, width:-1]), np.maximum(top[:, :m], v[:, width:-1])
                left, right = v[:, :m], v[:, 1 + width:]
                yield (width, np.arange(1, m + 1) + columns.start, inside, top, np.minimum(left, right),
                       np.maximum(left, right), limit[:, 1:1 + m])

        near = slice(max(0, int(cx - 1.6 * radius) - MAX_GAP - 1), min(size, int(cx + 1.6 * radius) + MAX_GAP + 2))
        step = max(1, n // 512)                 # (a sample of the rows is enough)
        halves = [slice(None)] + ([slice(0, n // step // 2), slice(n // step // 2, None)] if n >= 32 else [])
        for columns, widest in ((slice(0, size), 2), (near, MAX_GAP)):
            for width, first, inside, top, low, high, limit in compare(slice(0, n, step), columns, widest):
                bad = np.zeros(first.size, bool)
                for h in halves:
                    bad |= ((low[h] - top[h]) > limit[h]).mean(axis=0) >= 0.8
                    if width <= 2:
                        bad |= ((inside[h] - high[h]) > limit[h]).mean(axis=0) >= 0.8
                for f in first[bad]:
                    add(f, width)
        rows = slice(max(0, int(cy - 1.5 * radius)), int(cy + 1.5 * radius) + 2)
        around = va[rows, near] + vb[rows, near]
        base, height = around.min(), np.ptp(around)
        for width, first, inside, top, low, _, limit in compare(rows, near, MAX_GAP):
            bright = low - base > np.maximum(limit, 0.25 * height)
            cut = bright & (low - top > limit) & (top - base < 0.5 * (low - base))
            n_cut = cut.sum(axis=0)
            for f in first[(n_cut >= max(4, radius)) & (n_cut >= 0.8 * bright.sum(axis=0))
                           & (np.abs(first + (width - 1) / 2 - cx) <= 0.75 * radius)]:
                add(f, width)
    return lines, gap


def _clean_and_bin(images: np.ndarray, defects: Optional[_Defects], q: int) -> np.ndarray:
    """*images* with the bad lines bridged from the pixels on both sides, and the bad pixels replaced by the
    median of the good ones among the 5 x 5 around them, in bins of ``q x q`` pixels (an incomplete last
    bin is dropped).  *images* is changed in place."""
    n, npy, npx = images.shape
    if defects is not None:
        if not np.isfinite(images).all():       # NaN or Inf in the data: marked bad too
            images[~np.isfinite(images)] = 0
        for axis, first, width in defects.lines:
            v = np.moveaxis(images, 1 + axis, 0)
            before, after = v[first - 1].copy(), v[first + width].copy()
            for k in range(width):
                part = (k + 1) / (width + 1)
                v[first + k] = (1 - part) * before + part * after
        y, x = np.nonzero(defects.pixels)
        if y.size:
            dy, dx = (g.ravel() for g in np.mgrid[-2:3, -2:3])
            py, px = np.clip(y[:, None] + dy, 0, npy - 1), np.clip(x[:, None] + dx, 0, npx - 1)
            good = ~defects.pixels[py, px]
            good[~good.any(axis=1)] = True
            for k in range(y.size):
                images[:, y[k], x[k]] = np.median(images[:, py[k, good[k]], px[k, good[k]]], axis=1)
    if q == 1:
        return images.astype(np.float32, copy=False)
    h, w = npy // q, npx // q
    return images[:, :h * q, :w * q].reshape(n, h, q, w, q).sum(axis=(2, 4)).astype(np.float32)


@dataclass
class _Blocks:
    """Sums over blocks.  First axis: the two halves (positions of even and odd ``ry + rx``)."""

    images: np.ndarray          # (2, rows, columns, h, w), detector pixels in bins of q x q
    count: np.ndarray           # (2, rows, columns): frames in the sum
    x: np.ndarray               # sum of their scan columns
    y: np.ndarray               # ... and rows
    edges_y: np.ndarray
    edges_x: np.ndarray
    q: int

    def merged(self, m: int) -> "_Blocks":
        """*m* x *m* blocks in one, but no axis below 3 blocks if it has 3."""
        sums, edges = [self.images, self.count, self.x, self.y], []
        for axis, e in ((1, self.edges_y), (2, self.edges_x)):
            n = len(e) - 1
            first = _edges(n, max(1, min(m, n // min(n, 3))))
            if len(first) <= n:
                sums = [np.add.reduceat(s, first[:-1], axis=axis) for s in sums]
            edges.append(e[first])
        images, count, x, y = sums
        return _Blocks(images, count, x, y, edges[0], edges[1], self.q)


def _sum_blocks(data: np.ndarray, scan, detector, ok: np.ndarray, edges_y, edges_x, defects, q: int, device,
                progress: Callable[[float], None]) -> _Blocks:
    """The block sums, one row of blocks at a time (in the order of the file); of large patterns only so many
    blocks at once that their sums, still unbinned, stay within a part of MAX_SUM_BYTES."""
    nx, (npy, npx), rows, cols = scan[1], detector, len(edges_y) - 1, len(edges_x) - 1
    h, w = npy // q, npx // q
    images = np.empty((2, rows, cols, h, w), np.float32)
    count, sx, sy = (np.zeros((2, rows, cols)) for _ in range(3))
    column = np.searchsorted(edges_x, np.arange(nx), side="right") - 1
    column[(column < 0) | (column >= cols)] = -1
    several = max(1, min(cols, MAX_SUM_BYTES // (4 * 2 * npy * npx * 8)))      # block columns at once
    for j in range(rows):
        ry, rx = np.mgrid[edges_y[j]:edges_y[j + 1], 0:nx]
        take = ok[ry, rx] & (column[rx] >= 0)
        group = ((ry + rx) & 1) * cols + column[rx]
        for total, values in ((count, None), (sx, rx), (sy, ry)):
            total[:, j] = np.bincount(group[take], None if values is None else values[take], 2 * cols).reshape(2, cols)
        for i in range(0, cols, several):
            k = min(several, cols - i)
            x0, x1 = (0, nx) if k == cols else (edges_x[i], edges_x[i + k])
            group = np.where(take, ((ry + rx) & 1) * k + column[rx] - i, -1)[:, x0:x1]
            s: Any = None
            for line, first in zip(group if k < cols else [group.ravel()], ry[:, 0] * nx + x0):
                s = sum_frame_groups(data, line, 2 * k, device, first, first + line.size, out=s)
            images[:, j, i:i + k] = _clean_and_bin(s.reshape(-1, npy, npx), defects, q).reshape(2, k, h, w)
            progress((j + (i + k) / cols) / rows)
    return _Blocks(images, count, sx, sy, np.asarray(edges_y), np.asarray(edges_x), q)


def _block_sums(data, scan, detector, ok, box, radius, block, device, progress) -> tuple[_Blocks, _Defects]:
    """The finest blocks of the area *box*, with bad pixels replaced, and what was bad."""
    y0, y1, x0, x1 = box
    q = max(1, int(radius // 8))
    b = max(2, int(np.ceil(max(y1 - y0, x1 - x0) / FINEST_BLOCKS))) if block is None else max(1, int(block))
    while True:
        ey, ex = y0 + _edges(y1 - y0, min(b, y1 - y0)), x0 + _edges(x1 - x0, min(b, x1 - x0))
        n_images = 2 * (len(ey) - 1) * (len(ex) - 1)
        if n_images <= 2 or n_images * (detector[0] // q) * (detector[1] // q) * 4 <= MAX_SUM_BYTES:
            break
        b += 1

    def defects_in(halves):
        halves = halves.astype(np.float64).reshape(2, *detector)
        broken = ~np.isfinite(halves).all(axis=0)
        halves[:, broken] = halves[:, ~broken].min() if not broken.all() else 0
        pixels = _find_bad_pixels(halves[0], halves[1], radius) | broken
        total = _clean_and_bin(halves.sum(axis=0)[None], _Defects(pixels), q)
        beam = (_disc_peak(total, radius / q)[0] + 0.5) * q - 0.5
        return _Defects(pixels, *_find_bad_lines(halves[0], halves[1], radius, beam))

    if n_images * detector[0] * detector[1] * 4 <= MAX_SUM_BYTES:       # hold them unbinned: one pass
        s = _sum_blocks(data, scan, detector, ok, ey, ex, None, 1, device, progress)
        defects = defects_in(s.images.sum(axis=(1, 2), dtype=np.float64))
        s.images = np.stack([_clean_and_bin(half.reshape(-1, *detector), defects, q)
                             .reshape(*half.shape[:2], detector[0] // q, detector[1] // q) for half in s.images])
        s.q = q
    else:                                       # large patterns: find the bad pixels in a pass of their own
        one = _sum_blocks(data, scan, detector, ok, np.array([y0, y1]), np.array([x0, x1]), None, 1, device,
                          lambda f: progress(f / 2))
        defects = defects_in(one.images)
        s = _sum_blocks(data, scan, detector, ok, ey, ex, defects, q, device, lambda f: progress((1 + f) / 2))
    return s, defects


# ---------------------------------------------------------------------------
# Position of the beam in one image
# ---------------------------------------------------------------------------
def _disc_peak(images: np.ndarray, radius: float, near=None, reach: float = 0.0) -> np.ndarray:
    """Rough beam position ``(x, y)`` in every image: the maximum of the correlation with a disc minus
    the ring around it, within *reach* of the point *near* if given."""
    from scipy.fft import irfft2, rfft2
    n, h, w = images.shape
    size = (2 * h, 2 * w)
    yy, xx = np.meshgrid(np.fft.fftfreq(size[0], 1 / size[0]), np.fft.fftfreq(size[1], 1 / size[1]), indexing="ij")
    r = np.hypot(xx, yy)
    disc = np.clip(radius - r + 0.5, 0, 1)
    ring = np.clip(1.4 * radius + 1 - r + 0.5, 0, 1) - disc
    kernel = np.conj(np.asarray(rfft2((disc / disc.sum() - ring / ring.sum()).astype(np.float32))))
    out = np.empty((n, 2))
    for i, image in enumerate(images):
        spectrum = np.asarray(rfft2(image - np.median(image), s=size))
        c = np.asarray(irfft2(spectrum * kernel, s=size))[:h, :w]
        if near is not None:
            c = np.where(np.hypot(np.arange(w) - near[0], np.arange(h)[:, None] - near[1]) <= reach, c, -np.inf)
        out[i, 1], out[i, 0] = divmod(int(np.argmax(c)), w)
    return out


def _measure(images: np.ndarray, base: np.ndarray, radius: float, start: np.ndarray, beam: Optional[float] = None,
             ) -> tuple[np.ndarray, np.ndarray]:
    """Beam position in every image, by a centre of mass in a window that follows it.

    The window is a soft-edged disc a little larger than the beam; the level of the ring around it is
    subtracted, so an offset of the data does not matter, and the scatter within that ring gives the
    noise.  *base* is the median of each image, taken off first (for precision).

    Returns ``(x, y)`` for every image and whether the beam was found: a net signal above 3 x the noise,
    a converged position, and the disc (of radius *beam* if that is not *radius*) within the pattern.
    """
    h, w = images.shape[1:]
    window = max(1.2 * radius, radius + 1)
    outer = window + max(2.0, 0.35 * radius)
    half = int(np.ceil(outer + 1))
    dy, dx = np.arange(min(2 * half + 1, h)), np.arange(min(2 * half + 1, w))
    c = np.array(start, float)
    ok = np.asarray(np.isfinite(c).all(axis=1))
    c[~ok] = 0
    active = np.flatnonzero(ok)
    margin = 0.99 * (beam or radius) - 0.5
    for _ in range(40):
        if not active.size:
            break
        at = c[active]                          # only the pixels around the window are read
        first = np.clip(np.round(at) - half, 0, (w - dx.size, h - dy.size)).astype(int)
        px, py = first[:, :1] + dx, first[:, 1:] + dy
        values = images[active[:, None, None], py[:, :, None], px[:, None, :]] - base[active, None, None]
        x, y = (px - at[:, :1])[:, None, :], (py - at[:, 1:])[:, :, None]
        r = np.sqrt(x * x + y * y)
        inner = np.clip(window - r + 0.5, 0, 1)
        ring = np.clip(outer - r + 0.5, 0, 1) - inner

        def total(a):
            return a.sum(axis=(1, 2))

        n_in, n_ring = total(inner), np.maximum(total(ring), 1e-9)
        ringed = ring * values
        level = total(ringed) / n_ring
        variance = np.maximum(total(ringed * values) / n_ring - level ** 2, 0)
        net = inner * (values - level[:, None, None])
        signal = total(net)
        found = (signal > 3 * np.sqrt(variance * n_in * (1 + n_in / n_ring))) & (signal > 0)
        step = np.stack([total(net * x), total(net * y)], axis=1) / np.where(found, signal, 1)[:, None]
        length = np.hypot(*step.T)
        step *= np.minimum(1, 0.5 * radius / np.maximum(length, 1e-9))[:, None]
        c[active[found]] += step[found]
        at = c[active]
        ok[active] = found & (at >= margin).all(axis=1) & (at <= np.array([w, h]) - 1 - margin).all(axis=1)
        active = active[ok[active] & (length > 5e-3)]
    ok[active] = False                          # not converged
    return c, ok


def _outline(images: np.ndarray, centers: np.ndarray, radius: float) -> tuple[float, bool]:
    """``(edge, cut)`` of the beam, summed over the *images* about their *centers*: the radius at which the
    intensity falls to half, and whether the outline is cut off in some direction (beam stop, gap in the
    detector).

    The edge is found in each of 16 sectors.  It is cut off where two neighbouring sectors end clearly
    before the others, or are dark throughout.  Where nothing can be said, ``(nan, False)``.
    """
    nothing = float("nan"), False
    if radius < 3:
        return nothing                          # too few pixels to tell
    h, w = images.shape[1:]
    n_sectors, n_radii = 16, int(3.2 * radius) + 1                          # radii in steps of half a pixel
    total, count = (np.zeros(n_sectors * n_radii) for _ in range(2))
    yy, xx = np.mgrid[0:h, 0:w]
    for image, (cx, cy) in zip(images, centers):
        r = np.hypot(xx - cx, yy - cy)
        near = 2 * r < n_radii
        sector = np.floor(np.arctan2(yy - cy, xx - cx)[near] / (2 * np.pi) * n_sectors + 0.5).astype(int) % n_sectors
        k = sector * n_radii + (2 * r[near]).astype(int)
        total += np.bincount(k, image[near].astype(float), total.size)
        count += np.bincount(k, minlength=total.size)

    def smooth(a):                              # over 1.5 pixels
        return np.apply_along_axis(lambda row: np.convolve(row, (1, 1, 1), "same"), -1, a)

    total, count = total.reshape(n_sectors, -1), count.reshape(n_sectors, -1)
    with np.errstate(invalid="ignore", divide="ignore"):
        profile, mean = smooth(total) / smooth(count), smooth(total.sum(axis=0)) / smooth(count.sum(axis=0))
    if not np.isfinite(mean[2:]).all():
        return nothing
    base = mean[int(radius):].min()
    middle = 0.5 * (mean[2:].max() + base)
    if not middle > base:
        return nothing
    whole = np.flatnonzero(mean[2:] > middle)[-1] + 2
    inner = slice(0, max(2, int(0.7 * whole)))
    level = total[:, inner].sum(axis=1) / np.maximum(count[:, inner].sum(axis=1), 1) - base
    edge = np.zeros(n_sectors)
    for k in np.flatnonzero(level > 0.25 * np.median(level)):
        below = np.flatnonzero(~(profile[k, inner.stop:] - base > 0.5 * level[k]))      # (a Bragg disc lies beyond)
        edge[k] = (inner.stop + (below[0] if below.size else n_radii - inner.stop)) / 2 - 0.25
    usual = np.quantile(edge, 0.7)
    short = edge < min(0.85 * usual, usual - 0.75)
    return float(np.median(edge)), bool((short & np.roll(short, 1)).any())


@dataclass
class _Measured:
    """Beam positions of one block size, in detector pixels; one entry per block."""

    blocks: _Blocks
    c: np.ndarray               # (n, 2)
    ok: np.ndarray
    half_diff: np.ndarray       # position in one half of the frames minus that in the other
    halves_ok: np.ndarray
    basis: np.ndarray           # the six terms at the block's mean probe position
    n: np.ndarray               # frames in the block
    scatter: float              # of a block's position, per axis, from the halves

    @property
    def fraction(self) -> float:
        return self.ok.sum() / max(np.count_nonzero(self.n), 1)


class _Measurer:
    """Measures the blocks at one size after another."""

    def __init__(self, finest: _Blocks, scan, radius: float) -> None:
        self.finest, self.scan, self.radius, self.q = finest, scan, radius / finest.q, finest.q
        self.held: dict = {}
        total = finest.images.sum(axis=(0, 1, 2))[None]
        peak = _disc_peak(total, self.radius)
        c, ok = _measure(total, np.median(total, axis=(1, 2)), self.radius, peak)
        self.near = c[0] if ok[0] else peak[0]
        self.reach = max(2 * self.radius, 0.15 * min(total.shape[1:]))

    def _level(self, m: int) -> tuple:
        if m not in self.held:
            b = self.finest.merged(m)
            halves = b.images.reshape(2, -1, *b.images.shape[3:])
            self.held = {m: (b, [(im, np.median(im, axis=(1, 2))) for im in (halves.sum(axis=0), *halves)])}
        return self.held[m]

    def wider(self, level: int, m: _Measured, factor: float) -> tuple[np.ndarray, np.ndarray]:
        """The blocks *m* of size *level* measured in a window *factor* times as wide: ``(position, found)``."""
        images, base = self._level(level)[1][0]
        c, ok = _measure(images, base, factor * self.radius, (m.c + 0.5) / self.q - 0.5, self.radius)
        return (c + 0.5) * self.q - 0.5, ok & m.ok

    def outline(self, coef: np.ndarray) -> tuple[float, bool]:
        """:func:`_outline` about the surface *coef*, in detector pixels; cut off if it is in both halves of the
        frames."""
        b = self.finest.merged(max(1, max(self.finest.count.shape[1:]) // 8))
        n = np.maximum(b.count.sum(axis=0), 1)
        at = _basis(*_scan_uv(b.x.sum(axis=0) / n, b.y.sum(axis=0) / n, self.scan)) @ coef
        at = (at.reshape(-1, 2) + 0.5) / self.q - 0.5
        (edge, cut), (edge2, cut2) = (_outline(half.reshape(-1, *half.shape[2:]), at, self.radius) for half in b.images)
        return self.q * (edge + edge2) / 2, cut and cut2

    def __call__(self, m: int, coef: Optional[np.ndarray] = None) -> _Measured:
        """Blocks of *m* x *m* finest ones, searched from the surface *coef* (or from scratch)."""
        b, (full, *halves) = self._level(m)
        q, count = self.q, b.count.reshape(2, -1)
        n = count.sum(axis=0)
        x, y = (s.sum(axis=0).ravel() / np.maximum(n, 1) for s in (b.x, b.y))
        basis = _basis(*_scan_uv(x, y, self.scan))
        start = (_disc_peak(full[0], self.radius, self.near, self.reach) if coef is None
                 else (basis @ coef + 0.5) / q - 0.5)
        c, ok = _measure(full[0], full[1], self.radius, start)
        (a, a_ok), (b_, b_ok) = (_measure(images, base, self.radius, c) for images, base in halves)
        ok &= (n > 0) & (n >= 0.3 * np.median(n[n > 0]))
        halves_ok = ok & a_ok & b_ok & (count.min(axis=0) > 0)
        diff = (a - b_) * q
        scatter = (np.sqrt(np.median((diff[halves_ok] ** 2).sum(axis=1)) / 1.386) / 2     # Rayleigh median
                   if halves_ok.sum() >= 3 else np.inf)
        return _Measured(b, (c + 0.5) * q - 0.5, ok, diff, halves_ok, basis, n, float(scatter))


# ---------------------------------------------------------------------------
# Fitting the surface
# ---------------------------------------------------------------------------
class _Declined(Exception):
    """No surface can be fitted; the message says why."""


def _solve(basis, z, weights) -> np.ndarray:
    s = np.sqrt(weights)[:, None]
    return np.linalg.lstsq(basis * s, z * s, rcond=None)[0]


def _determined(basis) -> bool:
    return basis.shape[0] > basis.shape[1] and np.linalg.matrix_rank(basis) == basis.shape[1]


def _allowed_terms(m: _Measured, scan, box, model: str) -> list[int]:
    """The columns of the basis the measured blocks support; declines rather than leave out a slope."""
    terms, curved = [0], []
    y0, y1, x0, x1 = box
    for axis, (n, extent) in enumerate(((scan[1], x1 - x0), (scan[0], y1 - y0))):
        places = np.unique(np.round(m.basis[m.ok, 1 + axis], 6)).size
        if n < 3:
            continue                            # as in com.subtract_background
        if places < 2:
            raise _Declined("the area is too narrow for a slope")
        terms.append(1 + axis)
        if places >= 4:
            curved.append(axis)
        elif model == "parabola" and extent < n:
            raise _Declined("the area is too narrow for a parabola")
    if model == "parabola":
        terms += [3 + axis for axis in curved] + ([5] if len(curved) == 2 else [])
    return terms


def _robust_fit(basis, z, n, ok) -> tuple[np.ndarray, np.ndarray]:
    """``(coefficients, blocks used)`` of a fit that leaves out blocks far from the surface."""
    if not _determined(basis[ok]):
        raise _Declined("the beam was found in too few blocks")
    weights = n[ok].astype(float)
    for _ in range(30):                         # least absolute distance, which outliers do not carry away
        coef = _solve(basis[ok], z[ok], weights)
        r = np.linalg.norm(z[ok] - basis[ok] @ coef, axis=1)
        weights = np.sqrt(n[ok]) / np.maximum(r, 1e-3 + 0.1 * np.median(r))
    used, scale = ok, np.sqrt(n / n[ok].mean())
    dof = max(1e-9, 1 - basis.shape[1] / ok.sum())
    for _ in range(20):
        r = np.linalg.norm(z - basis @ coef, axis=1) * scale
        sigma = np.sqrt(np.median(r[ok] ** 2) / 1.386 / dof)
        new = ok & (r <= max(REJECT_SIGMA * sigma, 0.02))
        if not _determined(basis[new]):
            raise _Declined("the beam positions scatter too much")
        coef = _solve(basis[new], z[new], n[new])
        if (new == used).all():
            break
        used = new
    return coef, used


@dataclass
class _Surface:
    coef: np.ndarray            # (6, 2)
    used: np.ndarray
    movement: float
    uncertainty: float
    jumps: bool                 # the positions do not change smoothly


def _tiles(z: np.ndarray, most: int) -> tuple[np.ndarray, int]:
    """Block numbers *z* in up to *most* equal tiles over their range."""
    lo, extent = z.min(), int(np.ptp(z)) + 1
    k = min(most, extent)
    return (z - lo) * k // extent, k


def _fit_surface(m: _Measured, scan, box, radius: float, model: str, scan_moments: np.ndarray, paired: bool = True,
                 ) -> _Surface:
    """Fit *model* to the measured blocks and find how well its movement over the scan is known.

    *scan_moments* is the covariance of the six terms over all probe positions, which turns the
    covariance of the coefficients into the mean square error over the scan.
    """
    terms = _allowed_terms(m, scan, box, model)
    basis, g, n = m.basis[:, terms], scan_moments[np.ix_(terms, terms)], m.n.astype(float)
    coef, used = _robust_fit(basis, m.c, n, m.ok)

    def rms(cov):
        return float(np.sqrt(max(0.0, np.sum(g * cov))))

    # from the scatter of the blocks about the surface
    b, z, w, p = basis[used], m.c[used], n[used], len(terms)
    variance = (w[:, None] * (z - b @ coef) ** 2).sum() / max(len(b) - p, 1)
    estimates = [rms(np.linalg.inv(b.T @ (b * w[:, None])) * variance)]

    # from the fits without one part of the scan each: structure larger than a block counts
    row, col = np.divmod(np.flatnonzero(used), len(m.blocks.edges_x) - 1)
    (tile_y, ky), (tile_x, kx) = _tiles(row, 4), _tiles(col, 4)
    if ky == 1:
        tile_x, kx = _tiles(col, 8)
    elif kx == 1:
        tile_y, ky = _tiles(row, 8)
    tile, fits = tile_y * kx + tile_x, []
    for t in np.unique(tile):
        keep = tile != t
        if not _determined(b[keep]):
            fits = []
            break
        fits.append(_solve(b[keep], z[keep], w[keep]))
    if len(fits) < 3:
        estimates.append(np.inf)
    else:
        d = np.array(fits) - np.mean(fits, axis=0)
        estimates.append(rms((len(d) - 1) / len(d) * np.einsum("tac,tbc->ab", d, d)))

    # from two independent halves of the frames (single-frame blocks have none)
    if paired:
        both = used & m.halves_ok
        if _determined(basis[both]):
            d = _solve(basis[both], m.half_diff[both], n[both]) / 2
            estimates.append(rms(d @ d.T))
        else:
            estimates.append(np.inf)
    residual = m.c - basis @ coef
    structure = STRUCTURE_FACTOR * _structure(m, used, residual) * max(1.0, np.sqrt((p - 1) / 2))   # (more slopes take
    uncertainty = float(np.hypot(max(estimates), structure))                                        # up more of it)
    full = np.zeros((6, 2))
    full[terms] = coef
    return _Surface(full, used, rms(coef @ coef.T), uncertainty, _jumps(m, used, residual, radius))


def _structure(m: _Measured, used: np.ndarray, residual: np.ndarray) -> float:
    """The part of the *residual* of the *used* blocks that is not noise, in pixels.

    Residuals that neighbouring parts of the scan share are no noise: grains, thickness or bending of
    the specimen shift the centre of mass too, and as much of it may have gone into the surface as is left
    over.  The result is the rms of the shared part, from the product of neighbouring tiles, each a sixth
    of the scan so that the deflection by the atoms averages out.
    """
    shape = (len(m.blocks.edges_y) - 1, len(m.blocks.edges_x) - 1)
    row, col = np.divmod(np.flatnonzero(used), shape[1])
    ky, kx = (min(6, n) for n in shape)
    tile = (row * ky // shape[0]) * kx + col * kx // shape[1]
    w = m.n[used]
    n = np.bincount(tile, w, ky * kx)
    mean = np.stack([np.bincount(tile, w * residual[used, i], ky * kx) / np.where(n > 0, n, np.nan) for i in (0, 1)], -1)
    mean = mean.reshape(ky, kx, 2)
    products = np.concatenate([(mean[1:] * mean[:-1]).sum(axis=-1).ravel(), (mean[:, 1:] * mean[:, :-1]).sum(axis=-1).ravel()])
    products = products[np.isfinite(products)]
    return float(np.sqrt(max(0.0, products.mean()))) if products.size else 0.0


def _jumps(m: _Measured, used: np.ndarray, residual: np.ndarray, radius: float) -> bool:
    """Whether the beam was lost in part of the scan, e.g. to a Bragg disc brighter than itself.

    Then the *used* blocks fall into areas between which the position jumps, by half a beam radius or
    more (and by more than the noise); or they lie far from the surface throughout.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    noise = 2 * m.scatter ** 2 if np.isfinite(m.scatter) else 0.0
    if (residual[used] ** 2).sum(axis=1).mean() - noise > (MAX_JUMPS * radius) ** 2:
        return True
    shape = (len(m.blocks.edges_y) - 1, len(m.blocks.edges_x) - 1)
    number = np.arange(m.ok.size).reshape(shape)
    a = np.r_[number[1:].ravel(), number[:, 1:].ravel()]
    b = np.r_[number[:-1].ravel(), number[:, :-1].ravel()]
    apart = np.hypot(*(residual[a] - residual[b]).T)
    joined = m.ok[a] & m.ok[b] & (apart < max(0.5 * radius, 4 * np.sqrt(noise)))
    a, b = a[joined], b[joined]
    _, area = connected_components(coo_matrix((np.ones(a.size), (a, b)), shape=(m.ok.size,) * 2), directed=False)
    return bool(np.bincount(area[used]).max() < 0.9 * used.sum())


def _is_good(movement: float, uncertainty: float, part: bool = False) -> bool:
    """*part*: fitted to a part of the scan only."""
    limit = MAX_UNCERTAINTY_AREA if part else MAX_UNCERTAINTY
    return movement >= MIN_MOVEMENT and uncertainty <= limit * movement


def fit_beam(data: np.ndarray, scan: tuple[int, int], detector: tuple[int, int], radius: float,
             model: str = "plane", block: Optional[int] = None, region: Optional[np.ndarray] = None,
             device: Any = None, progress: Optional[Callable[[float], None]] = None) -> BeamFit:
    """Fit a smooth surface to the transmitted beam's position over the scan.

    Parameters
    ----------
    data : np.ndarray, shape (n_frames, n_pixels)
        In any units, with or without an offset; may be a memory map (it is read once, or twice if
        the patterns are large, in file order).
    scan, detector : (rows, columns)
    radius : float
        Radius of the transmitted disc in pixels.  It should be right to about 20 %: a radius much too
        large takes in intensity beside the disc, which does not move with it, and the movement comes out
        too small (by about 10 % for 1.7 times the radius on diffuse background); one much too small cuts
        the disc.  What a wider window changes is part of the uncertainty, and a beam that looks much
        smaller than its radius is declined.
    model : {"plane", "parabola"}
    block : int, optional
        Probe positions summed along each side of a block; by default as few as the signal allows.
    region : np.ndarray of bool, one entry per frame, optional
        Fit only these positions, e.g. a vacuum area; the surface is extrapolated to the whole scan.
        It should span at least a quarter of the scan in both directions, and more at low signal; the fit
        must then be known better (MAX_UNCERTAINTY_AREA), as few blocks also judge their own scatter badly.
    device :
        As for :func:`callbacks.compute.backend.project`.
    progress :
        Called with the fraction done, from the calling thread.  An exception it raises stops the fit
        and is passed on.

    Returns
    -------
    BeamFit
        Data that cannot be fitted give ``status == "poor"`` with the reason, not an exception.  The
        caller must not use a fit whose ``good`` is false.
    """
    if model not in BEAM_MODELS:
        raise ValueError(f"model must be one of {', '.join(BEAM_MODELS)}, not {model!r}")
    scan, detector = (int(scan[0]), int(scan[1])), (int(detector[0]), int(detector[1]))
    if tuple(data.shape) != (scan[0] * scan[1], detector[0] * detector[1]):
        raise ValueError(f"data of shape {data.shape} is not a {scan} scan of {detector} patterns")
    radius = float(radius)
    result: dict = {"scan": scan, "model": model, "radius": radius}

    def declined(why, **found):
        return BeamFit("poor", f"Not fitted: {why}", **{**result, **found})

    if not radius > 0:
        return declined("the beam radius is not set")
    if 2 * radius + 1 > min(detector):
        return declined("the beam is larger than the pattern")
    ok = np.ones(scan, bool) if region is None else np.asarray(region, dtype=bool).reshape(scan)
    if not ok.any():
        return declined("the area is empty")
    rows, cols = np.flatnonzero(ok.any(axis=1)), np.flatnonzero(ok.any(axis=0))
    box = (int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1)

    finest, defects = _block_sums(data, scan, detector, ok, box, radius, block, device,
                                  progress or (lambda fraction: None))
    result["bad_pixels"] = defects.count
    if defects.gap:
        return declined("a gap in the detector crosses the beam")
    ry, rx = np.mgrid[0:scan[0], 0:scan[1]]
    terms = _basis(*_scan_uv(rx, ry, scan)).reshape(-1, 6)
    terms -= terms.mean(axis=0)
    moments = terms.T @ terms / terms.shape[0]

    levels, most = [1], max(finest.count.shape[1:])
    while most // (2 * levels[-1]) >= COARSEST_BLOCKS:
        levels.append(2 * levels[-1])
    m = None
    try:
        # the coarsest blocks say where to look for the beam in the smaller ones
        measure = _Measurer(finest, scan, radius)
        m = measure(levels[-1])
        if m.fraction < MIN_USED:
            raise _Declined("no beam was found in enough blocks")
        rough = _fit_surface(m, scan, box, radius, "plane", moments).coef
        for level in levels:
            m = measure(level, rough)
            if block is not None or (m.scatter <= BLOCK_SCATTER * radius and m.fraction >= MEASURED_FRACTION):
                break
        paired = not (block is not None and finest.count.sum(axis=0).max() <= 1)
        s = _fit_surface(m, scan, box, radius, model, moments, paired)
        m = measure(level, s.coef)              # once more, from the fitted surface
        s = _fit_surface(m, scan, box, radius, model, moments, paired)
    except _Declined as why:
        return declined(why, **({} if m is None else _maps(m, None)))

    def rms(d):
        return float(np.sqrt(max(0.0, np.sum(moments * (d @ d.T)))))

    s.uncertainty = float(np.hypot(s.uncertainty, rms(_window_error(measure, level, m, s))))
    s.uncertainty = float(np.hypot(s.uncertainty, _defect_error(defects, detector, finest.q, radius, s.coef, scan)))
    part, curved = region is not None, False
    if model == "plane":
        try:
            other = _fit_surface(m, scan, box, radius, "parabola", moments, paired)
        except _Declined:
            pass
        else:
            change = rms(other.coef - s.coef)
            enough = other.used.sum() >= MIN_USED_PARABOLA * np.count_nonzero(m.n)
            curved = (enough and change > max(1.5 * other.uncertainty, MIN_MOVEMENT) and not other.jumps
                      and _is_good(other.movement, other.uncertainty, part))
            if curved:                          # what the plane leaves is known: the bow
                s.uncertainty, s.jumps = float(np.hypot(change, other.uncertainty)), other.jumps
    result.update(coef=s.coef, movement=s.movement, uncertainty=s.uncertainty, curved=curved, **_maps(m, s))
    if s.movement < MIN_MOVEMENT and s.uncertainty <= STILL_UNCERTAINTY:
        return BeamFit("still", f"The beam hardly moves ({s.movement:.2f} px)", **result)
    if result["used_fraction"] < (MIN_USED if model == "plane" else MIN_USED_PARABOLA):
        return BeamFit("poor", "The beam positions of most blocks do not agree with a smooth surface", **result)
    if s.jumps:
        return BeamFit("poor", "The beam position jumps within the scan (to a Bragg disc?)", **result)
    edge, cut = measure.outline(s.coef)
    if radius > MAX_RADIUS * edge:
        return BeamFit("poor", f"The beam looks much smaller than its radius (about {edge:.1f} px): set the radius first",
                       **result)
    if _is_good(s.movement, s.uncertainty, part):
        if cut:
            return BeamFit("poor", "Part of the beam is hidden, by a beam stop or a gap in the detector", **result)
        return BeamFit("good", f"Movement {s.movement:.2f} px, known to ±{s.uncertainty:.2f} px", **result)
    if not np.isfinite(s.uncertainty):
        return BeamFit("poor", "The movement cannot be judged from so few blocks", **result)
    if curved:
        return BeamFit("poor", "The movement is curved: choose the surface Parabola", **result)
    return BeamFit("poor", f"Movement {s.movement:.2f} px, known only to ±{s.uncertainty:.2f} px", **result)


def _window_error(measure: _Measurer, level: int, m: _Measured, s: _Surface) -> np.ndarray:
    """What a wider window changes in the surface, as coefficients: with the wrong radius, or diffuse
    background that does not move with the beam, the centre of mass does not follow the beam fully."""
    c, ok = measure.wider(level, m, WIDER_WINDOW)
    ok = ok & s.used
    terms = np.flatnonzero(s.coef.any(axis=1))
    out = np.zeros((6, 2))
    if _determined(m.basis[ok][:, terms]):
        out[terms] = _solve(m.basis[ok][:, terms], (c - m.c)[ok], m.n[ok].astype(float))
    return out


def _defect_error(defects: _Defects, detector, q: int, radius: float, coef: np.ndarray, scan) -> float:
    """Rms error in pixels that the replaced detector pixels cause in the measured movement, tried on a
    plain disc that is moved like the beam."""
    surface = beam_surface(coef, scan)[::max(1, scan[0] // 4), ::max(1, scan[1] // 4)].reshape(-1, 2)
    reach = 2 * radius + np.ptp(surface, axis=0).max()
    x0, y0 = (np.maximum(np.floor(surface.mean(axis=0) - reach), 0) // q * q).astype(int)
    size = int(2 * reach) // q * q + q
    crop = (slice(y0, min(detector[0], y0 + size)), slice(x0, min(detector[1], x0 + size)))
    pixels = defects.pixels[crop]
    lines = []
    for axis, first, width in defects.lines:
        start = first - (y0, x0)[axis]
        if 1 <= start and start + width < pixels.shape[axis]:
            lines.append((axis, start, width))
    if not lines and not pixels.any():
        return 0.0
    yy, xx = np.mgrid[:pixels.shape[0], :pixels.shape[1]]
    at = surface - (x0, y0)
    discs = np.stack([np.clip(radius - np.hypot(xx - x, yy - y) + 0.5, 0, 1) for x, y in at])
    found = []
    for d in (None, _Defects(pixels, lines)):
        c, _ = _measure(_clean_and_bin(discs.copy(), d, q), np.zeros(len(at)), radius / q, (at + 0.5) / q - 0.5)
        found.append(c * q)
    error = found[1] - found[0]
    return float(np.sqrt(((error - error.mean(axis=0)) ** 2).sum(axis=1).mean()))


def _maps(m: _Measured, s: Optional[_Surface]) -> dict:
    """The fields of :class:`BeamFit` that describe the blocks."""
    ey, ex = m.blocks.edges_y, m.blocks.edges_x
    shape = (len(ey) - 1, len(ex) - 1)
    measured = np.where(m.ok[:, None], m.c, np.nan)
    out = {"edges_y": ey, "edges_x": ex, "measured": measured.reshape(*shape, 2),
           "block": (int(np.diff(ey).max()), int(np.diff(ex).max()))}
    if s is not None:
        out.update(residual=(measured - m.basis @ s.coef).reshape(*shape, 2), used=s.used.reshape(shape),
                   used_fraction=float(s.used.sum() / max(np.count_nonzero(m.n), 1)))
    return out


# ---------------------------------------------------------------------------
# Detectors that follow the beam
# ---------------------------------------------------------------------------
class BeamPath:
    """The offset of the detector for every frame, in groups that share one detector position.

    Parameters
    ----------
    offsets : np.ndarray, shape (n_frames, 2)
        ``(x, y)`` in detector pixels, added to the beam centre the detectors are defined at
        (:meth:`BeamFit.offsets`).
    step : float
        The detector's pixels are chosen for the offset rounded to this step; coordinates (centre of
        mass) are measured from the exact offset.

    A detector of whole pixels does not simply move: pixels on its edge drop out and come in one by one, and
    where the edge crosses the beam, that alone changes the signal over the scan, by more than a small descan
    does.  A detector that follows the beam therefore counts the pixels on its edge in part
    (:func:`follow_annulus`, :func:`smooth_edges`).
    """

    def __init__(self, offsets: np.ndarray, step: float = FOLLOW_STEP) -> None:
        self.offsets = np.array(offsets, dtype=np.float64).reshape(-1, 2)
        if not np.isfinite(self.offsets).all():
            raise ValueError("the offsets must be finite")
        self.step = float(step)
        steps, groups = np.unique(np.round(self.offsets / self.step), axis=0, return_inverse=True)
        #: Offset of every group, ``(n_groups, 2)``.
        self.shifts = steps * self.step + 0.0                       # (+ 0.0: no negative zeros)
        #: Group of every frame.
        self.groups = groups.ravel()
        #: Exact offset minus that of the group.
        self.remainder = self.offsets - self.shifts[self.groups]
        #: A small hashable that changes with the offsets, for cache keys.
        self.key = (hashlib.blake2b(self.offsets.tobytes(), digest_size=16).hexdigest(), self.step)

    @property
    def is_still(self) -> bool:
        """No frame is moved: the ``follow_*`` functions then call the ordinary ones."""
        return not self.offsets.any()

    def center(self, center, group: int) -> np.ndarray:
        """The beam centre ``(x, y)`` of a group, for the mean beam centre *center*."""
        return np.asarray(center, dtype=float).ravel() + self.shifts[group]


#: A detector: an image of weights drawn at the mean beam centre, or a function that returns it for a
#: beam centre ``(x, y)``.
Detector = Union[np.ndarray, Callable[[np.ndarray], np.ndarray]]


def shift_mask(mask: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """*mask* moved by *dx* columns and *dy* rows, a fraction of a pixel by linear interpolation.

    Pixels that come in from outside the pattern take the value at its edge.  A mask that is not moved
    is returned as it is.
    """
    mask = np.asarray(mask)
    for axis, d in ((0, float(dy)), (1, float(dx))):
        if not d:
            continue
        n = mask.shape[axis]
        first = int(np.floor(-d))
        part = -d - first
        at = np.arange(n) + first
        a = np.take(mask, np.clip(at, 0, n - 1), axis=axis).astype(np.float64)
        mask = a if not part else (1 - part) * a + part * np.take(mask, np.clip(at + 1, 0, n - 1), axis=axis)
    return mask


def smooth_edges(detector: Callable[[np.ndarray], np.ndarray]) -> Callable[[np.ndarray], np.ndarray]:
    """*detector* (a function of the beam centre) with each pixel counted by the part of it that lies inside: the
    mean over EDGE_SAMPLES x EDGE_SAMPLES positions within one pixel."""
    drawn = _RecentGroups(lambda at: (np.asarray(detector(np.array(at))),))     # neighbouring centres share most
    sub = (np.arange(EDGE_SAMPLES) + 0.5) / EDGE_SAMPLES - 0.5

    def smooth(center):
        x, y = (np.round(float(c) + sub, 9) for c in center)
        total = sum(np.asarray(drawn((i, j))[0], dtype=np.float32) for j in y for i in x)
        return np.asarray(total / EDGE_SAMPLES ** 2)
    return smooth


def _beyond(radius: np.ndarray, edge: Union[float, np.ndarray], ann_width: float) -> np.ndarray:
    """The part of a pixel at *radius* that lies beyond the circle *edge*, for a pixel one wide (or one ring
    wide, if the rings are narrower)."""
    return np.clip((radius - edge) / min(1.0, ann_width) + 0.5, 0, 1)


def follow_annulus(shape: tuple[int, int], ann_width: float, ri: int, ro: int, n_rings: int) -> Callable:
    """The detector of the rings ``ri .. ro - 1`` of :func:`follow_ring_integrals` (of *n_rings* in all), as a
    function of the beam centre: :func:`callbacks.compute.annular_mask` with smooth edges."""
    ro = max(ro, ri + 1)

    def at(center):
        r = np.hypot(*pixel_grids(shape, center))
        inside = np.ones(r.shape) if ri <= 0 else _beyond(r, ri * ann_width, ann_width)
        return inside if ro >= n_rings else inside - _beyond(r, ro * ann_width, ann_width)
    return at


def _split_rings(shape, center, ann_width: float, n_rings: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(pixels, rings, parts)``: a pixel on the circle between two rings appears in both, in part."""
    r = np.hypot(*pixel_grids(shape, center)).ravel()
    outer = np.round(r / ann_width).astype(int)                 # its nearest circle is the inner edge of this ring
    part = _beyond(r, outer * ann_width, ann_width)
    part[outer == 0] = 1
    part[outer >= n_rings] = 0                                  # (the last ring has no outer edge)
    pixels = np.arange(r.size)
    a, b = part > 0, part < 1
    return np.r_[pixels[a], pixels[b]], np.r_[outer[a], outer[b] - 1], np.r_[part[a], 1 - part[b]]


def _detector_for(detector: Detector, center, path: BeamPath) -> Callable[[int], np.ndarray]:
    """The detector's weights for a group, as an image."""
    if callable(detector):
        return lambda group: np.asarray(detector(path.center(center, group)))
    image = np.asarray(detector)
    return lambda group: shift_mask(image, *path.shifts[group])


def follow_project(data: np.ndarray, detectors, shape: tuple[int, int], center, path: BeamPath,
                   device: Any = None) -> np.ndarray:
    """:func:`callbacks.compute.project` for a list of *detectors* that follow the beam.

    Each detector is a (weighted) mask of *shape* ``(NPxY, NPxX)``, which is moved with
    :func:`shift_mask`, or a function that returns it for a beam centre.  The functions are called on
    the calling thread.  Returns ``(n_frames, len(detectors))``.
    """
    images = [_detector_for(d, center, path) for d in detectors]

    def weights(group):
        return np.stack([np.asarray(image(group), dtype=np.float64).reshape(int(shape[0]) * int(shape[1]))
                         for image in images], axis=1)

    if path.is_still:
        return project(data, weights(0), device)
    return project_groups(data, path.groups, weights, device)


def follow_masked_sum(data: np.ndarray, detector: Detector, center, path: BeamPath, device: Any = None) -> np.ndarray:
    """:func:`callbacks.compute.masked_sum` (or, for a grey mask, ``project``) with the detector
    following the beam."""
    at = _detector_for(detector, center, path)
    if path.is_still:
        return project(data, at(0).ravel(), device)
    return project_groups(data, path.groups, lambda group: at(group).ravel(), device)


def follow_center_of_mass(data: np.ndarray, detector: Detector, center, path: BeamPath, device: Any = None,
                          ) -> tuple[np.ndarray, np.ndarray]:
    """:func:`callbacks.compute.center_of_mass` with the detector following the beam.

    The coordinates are measured from the exact beam position of every frame, not from that of its
    group.  Frames with no intensity inside the detector give 0.
    """
    at = _detector_for(detector, center, path)

    def weights(group):
        image = np.asarray(at(group), dtype=np.float32)
        xx, yy = pixel_grids(image.shape, path.center(center, group))
        return np.stack([image * xx.astype(np.float32), image * yy.astype(np.float32), image], axis=-1).reshape(-1, 3)

    return _mean_position(data, weights, path, device)


def follow_dpc(data: np.ndarray, detector_mask: np.ndarray, center, r_inner: float, r_outer: float, n_segments: int,
               n_rungs: int, rotation_deg: float, path: BeamPath, device: Any = None,
               ) -> tuple[np.ndarray, np.ndarray]:
    """:func:`callbacks.compute.segmented_dpc` with the segments following the beam.

    The arguments up to *rotation_deg* are those of :func:`callbacks.compute.segment_weights`, at the mean
    beam centre.  Those weights are moved as an image (:func:`shift_mask`): segments divided anew at every
    position would give whole rows of pixels to the other side at once, a step in the field as large as a
    descan of half a pixel.
    """
    still = segment_weights(detector_mask, center, r_inner, r_outer, n_segments, n_rungs, rotation_deg)
    images = still.reshape(*np.shape(detector_mask), 3)

    def weights(group):
        return still if not path.shifts[group].any() else np.stack(
            [shift_mask(images[..., i], *path.shifts[group]) for i in range(3)], axis=-1).reshape(-1, 3)

    return _mean_position(data, weights, path, device)


def _mean_position(data, weights, path: BeamPath, device) -> tuple[np.ndarray, np.ndarray]:
    """``sum(I x) / sum(I)`` and the same for y, from weights ``(x, y, 1)`` per group."""
    if path.is_still:
        sums = project(data, weights(0), device)
    else:
        sums = project_groups(data, path.groups, weights, device)
        sums[:, :2] -= path.remainder * sums[:, 2:]
    norm = np.clip(sums[:, 2], _EPS, None)
    return sums[:, 0] / norm, sums[:, 1] / norm


def follow_ring_count(shape: tuple[int, int], center, ann_width: float, path: Optional[BeamPath] = None) -> int:
    """Rings of *ann_width* pixels that reach every pixel of the pattern wherever the beam is."""
    centers = np.asarray(center, float).reshape(1, 2) + (0.0 if path is None else path.shifts)
    far = [np.maximum(np.abs(centers[:, i]), np.abs(n - 1 - centers[:, i])) for i, n in ((0, shape[1]), (1, shape[0]))]
    return int((np.sqrt(far[0] ** 2 + far[1] ** 2) / ann_width).max()) + 1


def follow_ring_integrals(data: np.ndarray, shape: tuple[int, int], center, ann_width: float, path: BeamPath,
                          device: Any = None) -> np.ndarray:
    """:func:`callbacks.compute.ring_integrals` with the rings following the beam.

    Returns ``(n_frames, n_rings)`` with ``n_rings = follow_ring_count(...)`` for all frames; the outer
    rings are 0 where the beam's position leaves them outside the pattern.  A pixel on the circle between two
    rings is shared between them, by its distance to the circle (:func:`follow_annulus`).
    """
    if path.is_still:
        return ring_integrals(data, radial_index(shape, center, ann_width), device)
    n_rings = follow_ring_count(shape, center, ann_width, path)
    return bin_groups(data, path.groups, lambda group: _split_rings(shape, path.center(center, group), ann_width, n_rings),
                      n_rings, device)[0]


def follow_ring_moments(data: np.ndarray, shape: tuple[int, int], center, ann_width: float, path: BeamPath,
                        device: Any = None) -> tuple[np.ndarray, np.ndarray]:
    """:func:`callbacks.compute.ring_moments` with the rings following the beam.

    The moments are about the exact beam position of every frame, so
    :func:`callbacks.compute.com_from_rings` takes them with :func:`follow_ring_integrals` as usual.
    """
    if path.is_still:
        return ring_moments(data, radial_index(shape, center, ann_width), center, device)

    n_rings = follow_ring_count(shape, center, ann_width, path)

    def bins(group):
        c = path.center(center, group)
        pixels, rings, part = _split_rings(shape, c, ann_width, n_rings)
        x, y = (g.ravel()[pixels] for g in pixel_grids(shape, c))
        return pixels, rings, part, part * x, part * y

    sums, mx, my = bin_groups(data, path.groups, bins, n_rings, device)
    mx -= path.remainder[:, :1] * sums
    my -= path.remainder[:, 1:] * sums
    return mx.astype(np.float32, copy=False), my.astype(np.float32, copy=False)
