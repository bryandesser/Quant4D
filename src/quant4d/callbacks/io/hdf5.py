"""Reading 4D-STEM data from an HDF5 dataset through h5py.

The offset-based reader (:mod:`callbacks.io.raw`) only works for datasets
stored contiguously and uncompressed.  Chunked or compressed datasets (the
usual case for files written by py4DSTEM, HyperSpy, LiberTEM and Quant4D's
own exporter with compression) have no single data offset, so they are read
through h5py instead, with the same cropping/binning/sampling as any other
format: :class:`H5Frames` presents the dataset as the ``(n_frames, n_pixels)``
array :func:`callbacks.io.raw.read_frames` expects.

Dataset layouts (C order, as h5py reports them):

* 4-D ``(ry, rx, py, px)`` — scan and pattern;
* 3-D ``(n, py, px)`` — a stack of frames, the scan given separately;
* 2-D ``(py, px)`` — a single pattern.
"""
from __future__ import annotations

from typing import Any

import numpy as np

__all__ = ["H5Frames", "dims4", "open_frames_h5", "chunk_cache_bytes"]

#: Largest HDF5 chunk cache opened for a dataset, in bytes.
MAX_CHUNK_CACHE = 1024 ** 3


def chunk_cache_bytes(shape, chunks, itemsize: int) -> int:
    """Chunk cache that holds one scan row's worth of chunks (``0``: h5py's default will do).

    A compressed chunk is decompressed whole whenever any of its frames is read.  Chunks that span
    several scan rows (e.g. 8 x 8 probe positions) are read again for every row, so unless the
    cache holds a full row of them each chunk is decompressed once per row it spans; with h5py's
    default 1 MB cache, once per frame.
    """
    if not chunks or len(shape) < 3:
        return 0
    chunk_bytes = int(np.prod(chunks)) * int(itemsize)
    if len(shape) == 4 and int(chunks[0]) > 1:              # chunks span several scan rows
        per_row = -(-int(shape[1]) // int(chunks[1]))       # chunks across one scan row
        need = int(1.25 * chunk_bytes * per_row) + chunk_bytes
    else:                                                   # each chunk is read in one go anyway
        need = 2 * chunk_bytes                              # (frames read one at a time: keep the chunk)
    return min(need, MAX_CHUNK_CACHE) if need > 1024 ** 2 else 0


def open_frames_h5(path: str, name: str, order: str = "kr") -> "H5Frames":
    """Open dataset *name* of the HDF5 file *path* for reading frames, with a chunk cache large enough
    for one scan row of chunks (:func:`chunk_cache_bytes`).  *order* is the dataset's axis order
    (see :mod:`.axis_order`).  Close it with :meth:`H5Frames.close`."""
    import h5py
    with h5py.File(path, "r") as f:
        ds = f[name]
        if not isinstance(ds, h5py.Dataset):
            raise ValueError(f"{name} in {path} is not a dataset")
        cache = chunk_cache_bytes(ds.shape, ds.chunks, ds.dtype.itemsize)
    if cache:
        f = h5py.File(path, "r", rdcc_nbytes=cache, rdcc_nslots=100_003, rdcc_w0=1.0)
    else:
        f = h5py.File(path, "r")
    return H5Frames(f[name], order)


def dims4(shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """``(ny, nx, py, px)`` of a 2-, 3- or 4-D dataset; missing leading scan axes are 1.

    A 3-D stack ``(n, py, px)`` gives ``(1, n, py, px)``: n frames along x.
    """
    if not 2 <= len(shape) <= 4:
        raise ValueError(f"expected a 2-, 3- or 4-D dataset, got shape {tuple(shape)}")
    full = (1,) * (4 - len(shape)) + tuple(int(s) for s in shape)
    return full[0], full[1], full[2], full[3]


class H5Frames:
    """An h5py dataset seen as a read-only ``(n_frames, n_pixels)`` array.

    Indexing with an integer, a slice or an increasing integer array reads
    only those frames.  Frames of one scan row (the blocks the readers ask
    for) come from a single hyperslab read.
    """

    def __init__(self, dataset: Any, order: str = "kr"):
        from .axis_order import DISK_AXES, canonical_dims
        self.ds = dataset
        self.order = order if dataset.ndim == 4 else "kr"     # only a 4-D dataset has axes to reorder
        self._axes = DISK_AXES[self.order]
        ny, nx, py, px = canonical_dims(dataset.shape, self.order)
        self.scan_shape = (ny, nx) if dataset.ndim == 4 else (tuple(int(s) for s in dataset.shape[:-2]) or (1,))
        self.shape = (ny * nx, py * px)
        self.dtype = np.dtype(dataset.dtype)
        self._pattern = (py, px)

    def close(self) -> None:
        """Close the HDF5 file the dataset belongs to."""
        try:
            self.ds.file.close()
        except (AttributeError, ValueError):
            pass

    def __len__(self) -> int:
        return self.shape[0]

    def __getitem__(self, idx) -> np.ndarray:
        if isinstance(idx, (int, np.integer)):
            return self._read(np.array([int(idx)]))[0]
        if isinstance(idx, slice):
            return self._read(np.arange(*idx.indices(self.shape[0])))
        return self._read(np.asarray(idx, dtype=np.int64).ravel())

    def _read_reordered(self, flat: np.ndarray) -> np.ndarray:
        """Frames of a 4-D dataset stored in another axis order: one hyperslab per scan row."""
        nx = self.scan_shape[-1]
        py, px = self._pattern
        ry, rx = np.divmod(flat, nx)
        out = np.empty((flat.size, py, px), self.dtype)
        for r in np.unique(ry):
            sel = np.flatnonzero(ry == r)
            cols = rx[sel]
            lo, hi = int(cols.min()), int(cols.max()) + 1
            key = tuple(int(r) if a == "ry" else slice(lo, hi) if a == "rx" else slice(None) for a in self._axes)
            left = [a for a in self._axes if a != "ry"]
            block = np.asarray(self.ds[key]).transpose([left.index(a) for a in ("rx", "ky", "kx")])
            out[sel] = block[cols - lo]
        return out.reshape(flat.size, -1)

    def _read(self, flat: np.ndarray) -> np.ndarray:
        n = self.shape[0]
        if flat.size == 0:
            return np.empty((0, self.shape[1]), self.dtype)
        if flat.min() < 0 or flat.max() >= n:
            raise IndexError(f"frame index out of range 0..{n - 1}")
        if self.order != "kr":
            return self._read_reordered(flat)
        if self.ds.ndim == 2:                        # a single pattern
            return np.repeat(np.asarray(self.ds[()]).reshape(1, -1), flat.size, axis=0)
        multi = np.unravel_index(flat, self.scan_shape)
        lead, last = multi[:-1], multi[-1]
        if all((a == a[0]).all() for a in lead):      # one scan row: one hyperslab
            lo, hi = int(last.min()), int(last.max()) + 1
            key = tuple(int(a[0]) for a in lead) + (slice(lo, hi),)
            block = np.asarray(self.ds[key])
            out = block[last - lo]
        elif len(self.scan_shape) == 2:              # spans rows: one hyperslab of whole rows
            r0, r1 = int(lead[0].min()), int(lead[0].max()) + 1
            c0, c1 = int(last.min()), int(last.max()) + 1
            rows = r1 - r0
            if rows * (c1 - c0) <= 2 * flat.size + 2 * self.scan_shape[1]:   # little read in vain
                block = np.asarray(self.ds[r0:r1, c0:c1])
                out = block[lead[0] - r0, last - c0]
            else:                                    # scattered frames: one row at a time
                out = np.empty((flat.size,) + tuple(self.ds.shape[-2:]), self.dtype)
                for r in np.unique(lead[0]):
                    sel = np.flatnonzero(lead[0] == r)
                    cols = last[sel]
                    lo, hi = int(cols.min()), int(cols.max()) + 1
                    out[sel] = np.asarray(self.ds[int(r), lo:hi])[cols - lo]
        else:                                        # deeper scans: frame by frame
            out = np.stack([np.asarray(self.ds[tuple(int(a[i]) for a in multi)]) for i in range(flat.size)])
        return out.reshape(flat.size, -1)
