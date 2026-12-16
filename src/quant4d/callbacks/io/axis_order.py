"""Datasets stored with another axis order than the usual one.

The usual 4D-STEM file holds, frame after frame, one diffraction pattern (kx fastest, then ky),
the frames following each other along the scan (rx fastest, then ry).  Other writers store the
axes differently: the Import window's *Axis ordering* lists the order on disk, **fastest to
slowest**:

========  ===============  =========================================
key       shown as         on disk, slowest to fastest
========  ===============  =========================================
``kr``    kx ky rx ry      ry, rx, ky, kx  (the usual layout)
``kr_inv``  ky kx ry rx    rx, ry, kx, ky
``rk``    rx ry kx ky      ky, kx, ry, rx
``rk_inv``  ry rx ky kx    kx, ky, rx, ry
========  ===============  =========================================

:class:`OrderedFrames` presents any of them as the ``(n_frames, n_pixels)`` array the readers use
(frame = ry * nx + rx, pixel = ky * px + kx), reading only the frames asked for.
"""
from __future__ import annotations

from typing import Any

import numpy as np

AXIS_ORDERS = ("kr", "kr_inv", "rk", "rk_inv")
AXIS_ORDER_LABELS = {
    "kr": "(kₓ kᵧ rₓ rᵧ)",
    "kr_inv": "(kᵧ kₓ rᵧ rₓ)",
    "rk": "(rₓ rᵧ kₓ kᵧ)",
    "rk_inv": "(rᵧ rₓ kᵧ kₓ)",
}

#: Axes of the array on disk, slowest first.
DISK_AXES = {
    "kr": ("ry", "rx", "ky", "kx"),
    "kr_inv": ("rx", "ry", "kx", "ky"),
    "rk": ("ky", "kx", "ry", "rx"),
    "rk_inv": ("kx", "ky", "rx", "ry"),
}
_CANONICAL = ("ry", "rx", "ky", "kx")


def check_order(order: str) -> str:
    if order not in DISK_AXES:
        raise ValueError(f"unknown axis order {order!r}; expected one of {', '.join(AXIS_ORDERS)}")
    return order


def disk_shape(order: str, scan: tuple[int, int], detector: tuple[int, int]) -> tuple[int, int, int, int]:
    """Shape of the 4-D array on disk, for *scan* = (nx, ny) and *detector* = (px, py)."""
    size = {"rx": scan[0], "ry": scan[1], "kx": detector[0], "ky": detector[1]}
    return tuple(size[a] for a in DISK_AXES[check_order(order)])  # type: ignore[return-value]


def to_canonical(arr: Any, order: str):
    """The 4-D disk array *arr* as a view with axes (ry, rx, ky, kx)."""
    axes = DISK_AXES[check_order(order)]
    return arr.transpose([axes.index(a) for a in _CANONICAL])


def canonical_dims(shape: tuple[int, ...], order: str = "kr") -> tuple[int, int, int, int]:
    """``(ny, nx, py, px)`` of a dataset of *shape* stored in *order* (2- and 3-D datasets are
    always in the usual order: only a 4-D dataset has axes to reorder)."""
    if len(shape) != 4:
        from .hdf5 import dims4
        return dims4(shape)
    size = dict(zip(DISK_AXES[check_order(order)], (int(s) for s in shape)))
    return size["ry"], size["rx"], size["ky"], size["kx"]


class OrderedFrames:
    """A 4-D array stored in any axis order, seen as a read-only ``(n_frames, n_pixels)`` array."""

    ndim = 2

    def __init__(self, canonical):
        """*canonical*: array-like with axes (ry, rx, ky, kx), e.g. from :func:`to_canonical`."""
        self.arr = canonical
        ny, nx, py, px = (int(s) for s in canonical.shape)
        self._nx = nx
        self.shape = (ny * nx, py * px)
        self.dtype = np.dtype(canonical.dtype)

    def __len__(self) -> int:
        return self.shape[0]

    def __getitem__(self, idx) -> np.ndarray:
        if isinstance(idx, (int, np.integer)):
            flat = np.array([int(idx)])
            return self._read(flat)[0]
        if isinstance(idx, slice):
            flat = np.arange(*idx.indices(self.shape[0]))
        else:
            flat = np.asarray(idx, dtype=np.int64).ravel()
        return self._read(flat)

    def _read(self, flat: np.ndarray) -> np.ndarray:
        if flat.size and (flat.min() < 0 or flat.max() >= self.shape[0]):
            raise IndexError(f"frame index out of range 0..{self.shape[0] - 1}")
        ry, rx = np.divmod(flat, self._nx)
        return np.asarray(self.arr[ry, rx]).reshape(flat.size, -1)
