"""Annular (bright-field / dark-field) integration."""
from __future__ import annotations

from typing import Any

import numpy as np

from .backend import project
from ..layout import pixel_grids

__all__ = ["radial_index", "ring_matrix", "ring_integrals", "annular_mask", "masked_sum",
           "ring_moments", "ring_moments_bytes", "com_from_rings"]

_EPS = float(np.finfo(np.float32).eps)

#: Largest weight matrix (pixels x rings) built at once, in bytes.  A 512 x 512 detector has
#: ~360 rings: a full one-hot matrix would be ~380 MB (plus a bool temporary of a quarter of
#: that); larger detectors are done in blocks of rings, one pass over the data per block.
WEIGHT_BYTES = 64 * 1024 ** 2


def _ring_blocks(k: np.ndarray, columns_per_ring: int = 1):
    """``(r0, r1, onehot)`` for consecutive blocks of rings; *onehot* is ``(n_pixels, r1 - r0)`` float32."""
    k = np.asarray(k).ravel()
    n_rings = int(k.max()) + 1
    per_block = max(1, WEIGHT_BYTES // max(1, k.size * 4 * columns_per_ring))
    for r0 in range(0, n_rings, per_block):
        r1 = min(n_rings, r0 + per_block)
        onehot = np.zeros((k.size, r1 - r0), dtype=np.float32)
        inside = (k >= r0) & (k < r1)
        onehot[np.flatnonzero(inside), k[inside] - r0] = 1.0
        yield r0, r1, onehot


def radial_index(shape: tuple[int, int], center, ann_width: float) -> np.ndarray:
    """Ring number of every diffraction pixel.

    Parameters
    ----------
    shape : (NPxY, NPxX)
    center : (x, y)
        Transmitted-beam centre in 0-based pixel coordinates.
    ann_width : float
        Width of one ring in pixels.

    Returns
    -------
    np.ndarray of int32, shape (NPxY, NPxX)
        ``floor(distance from center / ann_width)``.
    """
    xx, yy = pixel_grids(shape, center)
    return (np.sqrt(xx ** 2 + yy ** 2) / ann_width).astype(np.int32)    # truncation = floor (non-negative)


def ring_matrix(k: np.ndarray, dtype=np.float32) -> np.ndarray:
    """One-hot ``(n_pixels, n_rings)`` matrix: column *r* selects the pixels of ring *r*."""
    k = np.asarray(k).ravel()
    return (k[:, None] == np.arange(0, k.max() + 1)[None, :]).astype(dtype)


def ring_integrals(data: np.ndarray, k: np.ndarray, device: Any = None) -> np.ndarray:
    """Integrate every ring for every frame.

    Returns
    -------
    np.ndarray, shape (n_frames, n_rings)
        Summing columns ``ri .. ro - 1`` gives the image for an annular detector
        spanning those rings, so the radii can be changed without touching the
        data again.
    """
    k = np.asarray(k)
    out = None
    for r0, r1, onehot in _ring_blocks(k):
        part = np.asarray(project(data, onehot, device))
        if out is None:
            if r1 == int(k.max()) + 1:          # one block (the usual case): no copy
                return part
            out = np.empty((data.shape[0], int(k.max()) + 1), dtype=part.dtype)
        out[:, r0:r1] = part
    if out is None:                              # (no rings: not reached, every pattern has ring 0)
        return np.empty((data.shape[0], 0), dtype=np.float32)
    return out


def annular_mask(k: np.ndarray, ri: int, ro: int) -> np.ndarray:
    """Boolean mask of the pixels in rings ``ri .. ro - 1``, same shape as *k*.

    Ring *r* covers the distances ``[r, r + 1) * ann_width``, so the detector is ``[ri, ro) *
    ann_width``: its edges are the circles drawn at the two radii, and ``[0, a]`` and ``[a, b]``
    share no pixel.  A detector is at least one ring: ``ro <= ri`` selects ring *ri*.
    """
    return (k >= ri) & (k < max(ro, ri + 1))


def masked_sum(data: np.ndarray, mask: np.ndarray, device: Any = None) -> np.ndarray:
    """Sum the pixels selected by *mask* for every frame (a virtual detector image).

    Parameters
    ----------
    mask : array-like of bool, shape (NPxY, NPxX) or (n_pixels,)

    Returns
    -------
    np.ndarray, shape (n_frames,)
    """
    return project(data, np.asarray(mask, dtype=bool).ravel(), device)


def ring_moments_bytes(n_frames: int, k: np.ndarray) -> int:
    """Memory :func:`ring_moments` returns, in bytes."""
    return int(n_frames) * 2 * (int(np.max(k)) + 1) * 4


def ring_moments(data: np.ndarray, k: np.ndarray, center, device: Any = None) -> tuple[np.ndarray, np.ndarray]:
    """First moments of every ring for every frame: ``sum(I * x)`` and ``sum(I * y)`` over ring *r*.

    With :func:`ring_integrals` (the zeroth moments) this gives the centre of mass of
    any annular detector made of whole rings without touching the data again
    (:func:`com_from_rings`).  *x*, *y* are measured from *center*, as in
    :func:`callbacks.compute.center_of_mass`.

    Returns
    -------
    mx, my : np.ndarray of float32, shape (n_frames, n_rings)
    """
    xx, yy = pixel_grids(np.shape(k), center)
    x = xx.reshape(-1, 1).astype(np.float32)
    y = yy.reshape(-1, 1).astype(np.float32)
    n_rings = int(np.max(k)) + 1
    mx = np.empty((data.shape[0], n_rings), dtype=np.float32)
    my = np.empty_like(mx)
    for r0, r1, onehot in _ring_blocks(k, columns_per_ring=2):
        out = np.asarray(project(data, np.concatenate([onehot * x, onehot * y], axis=1), device))
        mx[:, r0:r1], my[:, r0:r1] = out[:, :r1 - r0], out[:, r1 - r0:]
    return mx, my


def com_from_rings(ring_sums: np.ndarray, mx: np.ndarray, my: np.ndarray, ri: int, ro: int,
                   ) -> tuple[np.ndarray, np.ndarray]:
    """Centre of mass for the detector of rings ``ri .. ro - 1`` (as :func:`annular_mask`).

    *ring_sums* is :func:`ring_integrals` flattened to ``(n_frames, n_rings)``; *mx*, *my* come
    from :func:`ring_moments`.  Same result as ``center_of_mass(data, annular_mask(k, ri, ro),
    center)`` (to float32 rounding), in O(frames x rings) instead of a pass over the dataset.
    """
    sl = slice(int(ri), max(int(ro), int(ri) + 1))
    s = np.asarray(ring_sums[:, sl], dtype=np.float64).sum(axis=1)
    sx = np.asarray(mx[:, sl], dtype=np.float64).sum(axis=1)
    sy = np.asarray(my[:, sl], dtype=np.float64).sum(axis=1)
    norm = np.clip(s, _EPS, None)
    return sx / norm, sy / norm
