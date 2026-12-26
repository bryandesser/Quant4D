"""Fit the two lattice vectors of a Grid to all the diffraction disks that can be seen: "Fit Lattice".

The two draggable apertures of a Grid only have to be roughly right.  The disks next to the origin are
fitted first (:func:`.disk_fit.fit_disk`); the lattice through them says where the next ones should be,
and so on outwards, so a disk is never counted as its neighbour.  Weak disks are looked for only where one is
expected, those that do not fit in with the others are left out, and disks that are absent do no harm.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np

from .disk_fit import _fit, usable_pixels

__all__ = ["LatticeFit", "fit_lattice"]

MAX_DISKS = 200         # disks looked for, nearest first
MIN_DISKS = 4           # smallest number of disks (without the transmitted beam) for a lattice
MIN_AGREE = 0.7         # smallest share of the disks found that has to lie on the lattice
MAX_RMS = 0.2           # largest accepted scatter of the disks about the lattice, in radii (at least 0.75 px)
REACH = 0.5             # how far a disk may be from its predicted place, in radii (at least 2 px)


class LatticeFit(NamedTuple):
    """Result of :func:`fit_lattice`.  Without a lattice (*found* is False) origin and vectors are those given."""
    origin: np.ndarray      # (x, y), 0-based pixels: where the disks put it
    a: np.ndarray           # (x, y) of the first lattice vector, pixels
    b: np.ndarray           # ... and of the second
    disks: np.ndarray       # (n, 4): the indices i, j and the centre x, y of every disk used
    looked: int             # number of places looked at
    rms: float              # scatter of the disks about the lattice, pixels
    found: bool


def _sites(shape, origin, a, b, order):
    """Lattice indices up to *order* whose place is on the pattern, nearest to the origin first."""
    k = np.arange(-order, order + 1)
    i, j = np.meshgrid(k, k, indexing="ij")
    ij = np.column_stack([i.ravel(), j.ravel()])
    xy = origin + ij @ np.array([a, b])
    on = (xy >= -0.5).all(axis=1) & (xy[:, 0] <= shape[1] - 0.5) & (xy[:, 1] <= shape[0] - 0.5)
    ij, xy = ij[on], xy[on]
    return ij[np.argsort(np.round(np.hypot(*(xy - origin).T), 6), kind="stable")]


def _spans(ij) -> bool:
    """Whether the disks fix the origin and both vectors: at least three, not on one line."""
    return len(ij) > 2 and bool(np.linalg.matrix_rank(ij - ij[0]) == 2)


def _fills(ij) -> bool:
    """Whether the disks need every site of the lattice: not only, say, every second or third one, as
    when the vectors are a fraction of the true ones."""
    d = ij - ij[0]
    return int(np.gcd.reduce(np.abs(np.outer(d[:, 0], d[:, 1]) - np.outer(d[:, 1], d[:, 0])).ravel())) == 1


def _robust(ij, xy, radius):
    """Least squares without the disks that do not fit in with the others: (origin, a, b, used)."""
    used = np.ones(len(ij), bool)
    m = np.column_stack([np.ones(len(ij)), ij])
    fit = np.linalg.lstsq(m, xy, rcond=None)[0]
    for _ in range(20):
        off = np.hypot(*(xy - m @ fit).T)
        keep = off <= max(3 * 1.4826 * float(np.median(off[used])), 0.1 * radius, 0.5)
        if not _spans(ij[keep]) or (keep == used).all():
            break
        used = keep
        fit = np.linalg.lstsq(m[used], xy[used], rcond=None)[0]
    return fit[0], fit[1], fit[2], used


def fit_lattice(image, origin, p1, p2, radius: float) -> LatticeFit:
    """Fit the lattice ``origin + i*a + j*b`` to the disks of a diffraction pattern.

    Parameters
    ----------
    image : (NPxY, NPxX) array
        The stored diffraction pattern (not the displayed one).
    origin, p1, p2 : (x, y)
        The lattice's origin (the transmitted beam) and the disks at a and b, roughly, in 0-based pixels.
    radius : float
        The disks' radius in pixels: the transmitted beam's.
    """
    start = np.asarray(origin, float).ravel()
    a0, b0 = np.asarray(p1, float).ravel() - start, np.asarray(p2, float).ravel() - start
    radius = float(radius)
    failed = LatticeFit(start, a0, b0, np.zeros((0, 4)), 0, 0.0, False)
    img = np.asarray(image)
    if img.ndim != 2 or not np.isfinite([*start, *a0, *b0, radius]).all() or radius <= 0:
        return failed
    # the distance between neighbours; closer than a radius (or on one line) is no lattice of these disks
    shortest = min(np.hypot(*v) for v in (a0, b0, a0 + b0, a0 - b0))
    area = abs(a0[0] * b0[1] - a0[1] * b0[0])
    if shortest < max(radius, 2.0) or area < 0.2 * np.hypot(*a0) * np.hypot(*b0):
        return failed
    img, usable = usable_pixels(img)
    near = min(max(REACH * radius, 2.0), 0.4 * shortest)
    first = min(max(radius, 3.0), 0.4 * shortest)          # around the given points: as Snap to Disk

    o, a, b = start, a0, b0
    seen: dict = {}                     # (i, j): the disk's centre, or None
    order = 1
    while True:
        sites = _sites(img.shape, o, a, b, order)[:MAX_DISKS]
        new = [tuple(s) for s in sites.tolist() if tuple(s) not in seen]
        for i, j in new:
            fit = _fit(img, o + i * a + j * b, radius, first if order == 1 else near, usable)
            seen[i, j] = fit.center if fit.found else None
        hits = [(k, c) for k, c in seen.items() if c is not None]
        ij = np.array([k for k, _ in hits], int).reshape(-1, 2)
        xy = np.array([c for _, c in hits], float).reshape(-1, 2)
        if _spans(ij):
            o, a, b, _ = _robust(ij, xy, radius)
        if len(seen) >= MAX_DISKS or (order > 1 and not new):
            break
        order += 1
    failed = failed._replace(looked=len(seen))
    if not _spans(ij):
        return failed
    o, a, b, used = _robust(ij, xy, radius)
    ij, xy, every = ij[used], xy[used], len(ij)
    rms = float(np.sqrt(np.mean(np.sum((xy - o - ij @ np.array([a, b])) ** 2, axis=1))))
    moved = max(np.hypot(*(o - start)), np.hypot(*(o + a - start - a0)), np.hypot(*(o + b - start - b0)))
    if (int((ij != 0).any(axis=1).sum()) < MIN_DISKS or len(ij) < MIN_AGREE * every or not _fills(ij)
            or rms > max(MAX_RMS * radius, 0.75) or moved > first + near):
        return failed
    return LatticeFit(o, a, b, np.column_stack([ij, xy]), len(seen), rms, True)
