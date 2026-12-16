"""Reading 4D-STEM data stored as consecutive frames in a binary file.

Covers every format Quant4D imports by offset (raw/EMPAD, Medipix, MRC,
DM3/DM4, contiguous HDF5): the file holds ``n_frames`` records of
``[header][NPxY x NPxX elements][footer]`` starting at ``offset``.

Only the requested part of the file is read, a bounded block at a time, and
it can be cropped, binned (diffraction) and sampled (scan) on the way in, so a
dataset larger than memory can still be opened in reduced form.
"""
from __future__ import annotations

from typing import Callable, Literal, Optional

import numpy as np

from ..._debug import debug_timed
from .export import Region, _iter_blocks, exported_shape

#: Size of the blocks read from the file when importing a whole dataset, in bytes.
IMPORT_CHUNK_BYTES = 64 * 1024 ** 2

__all__ = ["frame_record_dtype", "open_frames", "open_frames_ordered", "read_frames", "float_type_for", "memory_type_for"]


def frame_record_dtype(dtype, n_pixels: int, header: int = 0, footer: int = 0,
                       byte_order: str = "l") -> np.dtype:
    """Structured dtype of one frame record: header bytes, the pixels, footer bytes."""
    order: Literal["<", ">", "="] = "<" if byte_order == "l" else ">" if byte_order == "b" else "="
    elem = np.dtype(dtype).newbyteorder(order) if np.dtype(dtype).itemsize > 1 else np.dtype(dtype)
    return np.dtype([("header", "u1", (header,)), ("data", elem, (n_pixels,)), ("footer", "u1", (footer,))])


def open_frames(path: str, offset: int, n_frames: int, n_pixels: int, dtype,
                header: int = 0, footer: int = 0, byte_order: str = "l") -> np.ndarray:
    """Memory-map the frames of a file as a read-only ``(n_frames, n_pixels)`` array (no data is read)."""
    rec = frame_record_dtype(dtype, n_pixels, header, footer, byte_order)
    return np.memmap(path, dtype=rec, mode="r", offset=offset, shape=(n_frames,))["data"]


def open_frames_ordered(path: str, offset: int, scan: tuple[int, int], detector: tuple[int, int], dtype,
                        header: int = 0, footer: int = 0, byte_order: str = "l", order: str = "kr"):
    """Like :func:`open_frames`, for a file whose axes are stored in *order* (see :mod:`.axis_order`).

    *scan* is (nx, ny) and *detector* (px, py), as the sizes of the dataset (not of the file's
    slowest or fastest axis).  A frame header and footer exist only in the frame-by-frame orders
    (``kr``, ``kr_inv``); with ``rk`` or ``rk_inv`` every pixel of every frame is interleaved with
    the others, so there is nowhere for them to be.
    """
    from .axis_order import OrderedFrames, check_order, disk_shape, to_canonical
    check_order(order)
    n_frames, n_pixels = scan[0] * scan[1], detector[0] * detector[1]
    if order == "kr":
        return open_frames(path, offset, n_frames, n_pixels, dtype, header, footer, byte_order)
    if order == "kr_inv":                # frames still follow each other, in the other pixel and scan order
        frames = open_frames(path, offset, n_frames, n_pixels, dtype, header, footer, byte_order)
        return OrderedFrames(to_canonical(frames.reshape(disk_shape(order, scan, detector)), order))
    if header or footer:
        raise ValueError("a frame header or footer needs frames stored one after the other: "
                         "use the (kx ky rx ry) or (ky kx ry rx) axis ordering")
    rec = frame_record_dtype(dtype, 1, 0, 0, byte_order)["data"].base       # the element type, with its byte order
    flat = np.memmap(path, dtype=rec, mode="r", offset=offset, shape=(n_frames * n_pixels,))
    return OrderedFrames(to_canonical(flat.reshape(disk_shape(order, scan, detector)), order))


def float_type_for(dtype) -> np.dtype:
    """Floating-point type for floating-point data: float64 for 64-bit data, otherwise float32."""
    return np.dtype(np.float64 if np.dtype(dtype).itemsize > 4 else np.float32)


def memory_type_for(dtype, binned: bool = False) -> np.dtype:
    """Type the dataset is held in memory as, in native byte order.

    Integer data keeps its type (uint16 takes half the memory of float32, uint8 a quarter): every
    calculation converts it to floating point a small block at a time, which is as fast as
    multiplying float32 data (measured).  Binned integer data is widened to at least 32 bits, so the
    sums of the binned pixels cannot overflow.  Floating-point data is float32 (float64 for 64-bit
    data), as before.
    """
    dtype = np.dtype(dtype)
    if dtype.kind in "ui":
        native = dtype.newbyteorder("=")
        if binned:
            native = np.result_type(native, np.uint32 if dtype.kind == "u" else np.int32)
        return np.dtype(native)
    if dtype.kind == "b":
        return np.dtype(np.uint32 if binned else np.uint8)
    return float_type_for(dtype)


@debug_timed
def read_frames(frames_on_disk: np.ndarray, scan: tuple[int, int], detector: tuple[int, int],
                frames: Optional[Region] = None, pixels: Optional[Region] = None,
                progress: Optional[Callable[[float], None]] = None) -> np.ndarray:
    """Read (part of) a dataset into memory in native byte order (see :func:`memory_type_for`).

    Parameters
    ----------
    frames_on_disk : array-like, shape (n_frames, n_pixels)
        Usually from :func:`open_frames`.
    scan, detector : (nx, ny)
        Size of the scan and of the diffraction pattern on disk.
    frames, pixels : Region, optional
        Which probe positions (start, count, sampling interval) and which
        detector pixels (start, count, binning by summation).  Default: all.
    progress : callable, optional
        Called with the fraction done after each block.

    Returns
    -------
    np.ndarray, shape (NFrY_out * NFrX_out, NPxY_out * NPxX_out)
    """
    from .export import full_region

    frames = frames or full_region(scan)
    pixels = pixels or full_region(detector)
    frames.check(scan, binned=False)
    pixels.check(detector, binned=True)
    ny, nx, py, px = exported_shape(frames, pixels)
    out_dtype = memory_type_for(frames_on_disk.dtype, binned=pixels.step > 1)
    out = np.empty((ny * nx, py * px), dtype=out_dtype)

    if frames == full_region(scan) and pixels == full_region(detector):
        # The whole file: copy (and convert the byte order / type) straight into the output, a
        # block at a time.  1.2-2.7x faster than the general path below, with no other temporaries.
        step = max(1, IMPORT_CHUNK_BYTES // max(1, out.shape[1] * out.itemsize))
        for start in range(0, out.shape[0], step):
            src = frames_on_disk[start:start + step]
            np.copyto(out[start:start + step], src if isinstance(src, np.ndarray) else np.asarray(src),
                      casting="unsafe")
            if progress is not None:
                progress(min(1.0, (start + step) / out.shape[0]))
        return out

    # Bin in the memory type (floating point, or integers widened): convert each block before summing.
    as_float = _FloatView(frames_on_disk, out_dtype)
    done = 0
    for row, col, block in _iter_blocks(as_float, scan, detector, frames, pixels):
        start = row * nx + col
        out[start:start + block.shape[0]] = block.reshape(block.shape[0], -1)
        done += block.shape[0]
        if progress is not None:
            progress(done / out.shape[0])
    return out


class _FloatView:
    """Wraps an on-disk array so that indexing returns the memory type (native byte order)."""

    def __init__(self, arr, dtype):
        self.arr, self.dtype = arr, np.dtype(dtype)
        self.shape = arr.shape

    def __getitem__(self, idx):
        return np.asarray(self.arr[idx], dtype=self.dtype)
