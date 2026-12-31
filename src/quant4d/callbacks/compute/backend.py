"""CPU/GPU dispatch for the one operation every detector reduces to.

Annular integration, virtual apertures, centre-of-mass and segmented DPC are
all weighted sums over the diffraction pixels of every frame, i.e. a single
matrix product ``data @ weights``.  :func:`project` performs that product on
the CPU (BLAS) or on a torch device.

GPU strategy
------------
The first GPU call uploads the dataset once, as ``float32``, and keeps it on
the device; every later call only sends the (small) weights and brings back the
(small) result.  The upload is done a bounded chunk at a time, so no temporary
copy larger than :data:`CHUNK_BYTES` is made on the host.

If the dataset does not fit in the device's free memory, or the device runs
out of memory later, the calculation is done in NumPy instead.  Re-uploading
the data in pieces on every call was measured to be 2-5x *slower* than the CPU
(the host-to-device transfer dominates), so there is no streaming mode.

The resident copy is keyed on the identity of the NumPy array, so loading a new
dataset replaces it automatically.  Code that modifies the dataset **in place**
(byte swapping, zeroing NaNs) must call :func:`release_device_data` afterwards,
as must code that unloads the dataset.
"""
from __future__ import annotations

import threading
import weakref
from typing import Any, Optional

import numpy as np

try:
    import torch as _torch
    _TORCH_AVAILABLE = True
except (ImportError, OSError):  # optional (pip install quant4d[gpu]); or installed but its DLLs will not load
    _torch = None
    _TORCH_AVAILABLE = False
torch: Any = _torch      # only used behind _TORCH_AVAILABLE / resolve_device

__all__ = ["resolve_device", "project", "project_frames", "project_frames_on_device", "release_device_data",
           "device_data_info",
           "data_generation", "frame_sum", "pixel_sum", "zero_nonfinite", "transpose_patterns"]

#: Upper bound on the size of any temporary copy of the data made to upload it to a device, in bytes.
CHUNK_BYTES = 256 * 1024 ** 2

#: Size of the blocks the CPU converts (integer or byte-swapped data) and multiplies, in bytes.  Small
#: enough to stay in the processor's cache: measured 2.4x faster than 256 MB blocks for uint16 data,
#: and as fast as multiplying float32 data directly.
COMPUTE_CHUNK_BYTES = 16 * 1024 ** 2

#: The same for a product with a single weight vector (a virtual aperture, the total intensity, a
#: pattern of a region): the conversion then dominates, and blocks small enough for the processor's
#: level-2 cache make integer data as fast as float32 (measured: 512 KiB 36 ms, 16 MB 75 ms, float32
#: 42 ms for 9216 frames of 128 x 128 uint16).
VECTOR_CHUNK_BYTES = 512 * 1024

#: How 8- and 16-bit integer data are held on the device:
#:
#: * ``"auto"`` (default): as float32 when that fits, otherwise in their own type (half or a quarter
#:   of the memory), converted a block at a time for every calculation;
#: * ``True``: always in their own type;  ``False``: always as float32 (else the CPU is used).
#:
#: Measured on an RTX PRO 1000 (96² scan of 128² uint16 patterns): float32 is 4-17x faster (virtual
#: aperture 2 ms vs 34 ms, CoM 5 ms vs 21 ms), but integers on the GPU are still faster than the CPU
#: (CoM 21 ms vs ~130 ms), so they are the fallback for datasets too large for float32 on the card.
#: Compare with ``tests/manual/bench_perf.py --device cuda:0 --resident native|float32|auto``.
RESIDENT_NATIVE_INTEGERS: "bool | str" = "auto"

#: Size of the blocks of an integer resident dataset converted to float32 on the device, in bytes.
DEVICE_CHUNK_BYTES = 64 * 1024 ** 2

#: Fraction of the device's free memory the resident dataset may occupy.  The
#: rest is left for the weights, the products and whatever else uses the GPU.
RESIDENT_FRACTION = 0.8


# ---------------------------------------------------------------------------
# Device selection
# ---------------------------------------------------------------------------
def resolve_device(device: Any) -> Optional[Any]:
    """Return a ``torch.device`` for *device*, or ``None`` to use NumPy.

    ``None`` is returned when *device* is ``None``, when torch is not
    installed, or when a CUDA device is requested but CUDA is not available,
    so callers can pass the user's GPU setting straight through.  Asking for
    ``"cpu"`` explicitly runs the torch code path on the CPU, which is how that
    path is tested on machines without a GPU.
    """
    if device is None or not _TORCH_AVAILABLE:
        return None
    dev = torch.device(device)
    if dev.type == "cuda" and not torch.cuda.is_available():
        return None
    return dev


def _free_bytes(dev: Any) -> int:
    """Memory currently available on *dev*."""
    if dev.type == "cuda":
        return int(torch.cuda.mem_get_info(dev)[0])
    import psutil
    return int(psutil.virtual_memory().available)


def _is_out_of_memory(exc: BaseException) -> bool:
    oom = getattr(torch, "OutOfMemoryError", None) or getattr(torch.cuda, "OutOfMemoryError", ())
    return (bool(oom) and isinstance(exc, oom)) or "out of memory" in str(exc).lower()


def _frames_per_chunk(n_pixels: int, itemsize: int, chunk_bytes: int = CHUNK_BYTES) -> int:
    return max(1, chunk_bytes // max(1, n_pixels * itemsize))


# ---------------------------------------------------------------------------
# The dataset kept on the device
# ---------------------------------------------------------------------------
class _Resident:
    """One dataset held on a device, remembered by the identity of its NumPy array."""

    def __init__(self) -> None:
        self.ref: Optional[weakref.ref] = None
        self.key: Optional[tuple] = None
        self.tensor: Any = None
        self.too_big: Optional[tuple] = None    # (key, weakref) of a dataset that does not fit
        self.unsigned16 = False                 # uint16 data held as an int16 view (see _storage)

    @staticmethod
    def storage(dtype: np.dtype, native: bool) -> tuple[np.dtype, bool]:
        """``(NumPy type uploaded, uint16-as-int16)`` for a dataset of *dtype*.

        With *native*, 8- and 16-bit integers are kept as they are; uint16 is uploaded as an int16
        *view* of the same bits, because CUDA builds of torch implement few operations (indexing
        among them) for uint16, and :func:`as_float` undoes the view.  Everything else (and every
        type without *native*) is held as float32.
        """
        dtype = np.dtype(dtype)
        if native and dtype.kind in "ui" and dtype.itemsize == 1:
            return dtype.newbyteorder("="), False
        if native and dtype.kind == "i" and dtype.itemsize == 2:
            return np.dtype(np.int16), False
        if native and dtype.kind == "u" and dtype.itemsize == 2:
            return np.dtype(np.int16), True
        return np.dtype(np.float32), False

    @classmethod
    def choose_storage(cls, dtype: np.dtype, n_values: int, free_bytes: float) -> Optional[tuple[np.dtype, bool]]:
        """The storage for a dataset of *n_values* of *dtype* given the device's free memory
        (see :data:`RESIDENT_NATIVE_INTEGERS`), or ``None`` if it cannot be held."""
        mode = RESIDENT_NATIVE_INTEGERS
        options = [True] if mode is True else [False] if mode is False else [False, True]
        for native in options:
            held = cls.storage(dtype, native)
            if n_values * held[0].itemsize <= RESIDENT_FRACTION * free_bytes:
                return held
        return None

    def as_float(self, block: Any) -> Any:
        """A block of the resident tensor as float32 (a view when it already is)."""
        if block.dtype == torch.float32:
            return block
        if self.unsigned16:
            return (block.to(torch.int32) & 0xFFFF).to(torch.float32)
        return block.to(torch.float32)

    @staticmethod
    def key_for(data: np.ndarray, dev: Any) -> tuple:
        return (id(data), data.shape, data.dtype.str, str(dev))

    def get(self, data: np.ndarray, dev: Any) -> Any:
        """The tensor for *data* on *dev*, uploading it if needed; ``None`` if it cannot be held."""
        key = self.key_for(data, dev)
        if self.tensor is not None and self.key == key and self.ref is not None and self.ref() is data:
            return self.tensor
        if self._known_too_big(data, key):
            return None

        self.release()      # a different dataset or device: free the old copy before measuring
        choice = self.choose_storage(data.dtype, data.shape[0] * data.shape[1], _free_bytes(dev))
        if choice is None:
            self.mark_too_big(data, dev)
            return None
        held, unsigned16 = choice
        try:
            tensor = torch.empty(data.shape, dtype=_TORCH_TYPES[held.str.lstrip("<>=|")], device=dev)
            step = _frames_per_chunk(data.shape[1], max(4, held.itemsize))
            for start in range(0, data.shape[0], step):
                # native byte order (torch refuses others, e.g. a byte-swapped memory map)
                block = np.ascontiguousarray(data[start:start + step], dtype=data.dtype.newbyteorder("="))
                if unsigned16:
                    block = block.view(np.int16)        # the same bits; as_float() reads them as unsigned
                elif block.dtype != held:
                    block = block.astype(held)
                tensor[start:start + step] = torch.from_numpy(block).to(dev)
        except RuntimeError as exc:
            if not _is_out_of_memory(exc):
                raise
            tensor = None
            self.release()
            self.mark_too_big(data, dev)
            return None
        self.ref, self.key, self.tensor, self.unsigned16 = weakref.ref(data), key, tensor, unsigned16
        return tensor

    def _known_too_big(self, data: np.ndarray, key: tuple) -> bool:
        return self.too_big is not None and self.too_big[0] == key and self.too_big[1]() is data

    def mark_too_big(self, data: np.ndarray, dev: Any) -> None:
        """Remember that *data* does not fit on *dev*, so later calls go straight to NumPy."""
        self.too_big = (self.key_for(data, dev), weakref.ref(data))

    def release(self) -> None:
        had = self.tensor is not None
        self.ref = self.key = self.tensor = self.too_big = None
        if had and _TORCH_AVAILABLE and torch.cuda.is_available():
            torch.cuda.empty_cache()


_TORCH_TYPES = {} if not _TORCH_AVAILABLE else {
    "f4": torch.float32, "i1": torch.int8, "u1": torch.uint8, "i2": torch.int16,
}

_resident = _Resident()
_generation = 0


def _rows_float(t: Any) -> Any:
    """Blocks ``(start, float32 rows)`` of the resident tensor *t* (one block if it is float32)."""
    if t.dtype == torch.float32:
        yield 0, t
        return
    step = _frames_per_chunk(t.shape[1], 4, DEVICE_CHUNK_BYTES)
    for start in range(0, t.shape[0], step):
        yield start, _resident.as_float(t[start:start + step])


#: Serialises everything that touches the device copy: calculations run on a worker thread
#: (callbacks.compute_thread) while the GUI thread may compute too, or release the copy.
_device_lock = threading.RLock()


def release_device_data() -> None:
    """Drop the copy of the dataset held on the GPU, if any, and free its memory.

    Call this when the dataset is unloaded and after any in-place change to it;
    the next GPU call uploads the current contents again, and every result kept in
    :mod:`callbacks.compute.cache` is computed again.  Safe to call at any time,
    with or without torch.
    """
    global _generation
    with _device_lock:
        _generation += 1
        _resident.release()
    from .cache import clear_cache
    clear_cache()


def data_generation() -> int:
    """A number that changes every time :func:`release_device_data` is called (the dataset changed)."""
    return _generation


def device_data_info() -> Optional[dict]:
    """Describe the dataset currently held on a device, or ``None`` if there is none.

    Returns ``{"device", "shape", "bytes"}``.
    """
    t = _resident.tensor
    if t is None:
        return None
    return {"device": str(t.device), "shape": tuple(t.shape), "bytes": int(t.numel() * t.element_size())}


# ---------------------------------------------------------------------------
# data @ weights  (sums over pixels, one value per frame)
# ---------------------------------------------------------------------------
def project(data: np.ndarray, weights: np.ndarray, device: Any = None) -> np.ndarray:
    """Weighted sums over the diffraction pixels of every frame: ``data @ weights``.

    Parameters
    ----------
    data : np.ndarray, shape (n_frames, n_pixels)
        The dataset; may be a ``np.memmap`` and may have an integer dtype.
    weights : np.ndarray, shape (n_pixels,) or (n_pixels, m)
        One weight per pixel, or *m* weight vectors as columns.
    device :
        Torch device, or ``None`` for NumPy (see :func:`resolve_device`).

    Returns
    -------
    np.ndarray, shape (n_frames,) or (n_frames, m)
        Floating point: ``float32`` on a torch device and for
        ``float32``/small-integer data in NumPy, ``float64`` otherwise.
        Integer data is never summed in its own dtype, so the result cannot
        overflow.
    """
    weights = np.asarray(weights)
    if data.ndim != 2 or weights.shape[0] != data.shape[1]:
        raise ValueError(
            f"weights of shape {weights.shape} do not match data of shape {data.shape}; "
            "expected weights.shape[0] == data.shape[1]"
        )

    dev = resolve_device(device)
    if dev is not None:
        result = _on_device(data, dev, lambda: _project_torch(data, weights, dev))
        if result is not None:
            return result
    return _project_numpy(data, weights)


def _project_numpy(data: np.ndarray, weights: np.ndarray) -> np.ndarray:
    out_dtype = np.result_type(data.dtype, np.float32)
    w = np.ascontiguousarray(weights, dtype=out_dtype)
    if data.dtype == out_dtype:
        return np.asarray(data @ w)         # straight into BLAS, no copy of the data

    # Integer (or otherwise mismatched) data: convert a bounded block at a time
    # rather than letting NumPy make a floating-point copy of the whole dataset.
    out = np.empty((data.shape[0],) + w.shape[1:], dtype=out_dtype)
    one_vector = w.ndim == 1 or w.shape[1] == 1
    step = _frames_per_chunk(data.shape[1], out_dtype.itemsize, VECTOR_CHUNK_BYTES if one_vector else COMPUTE_CHUNK_BYTES)
    with np.errstate(over="ignore", invalid="ignore"):     # wrong byte order: reported by the NaN check
        for start in range(0, data.shape[0], step):
            block = np.asarray(data[start:start + step], dtype=out_dtype)
            out[start:start + step] = block @ w
    return out


def _matmul(rows: Any, w: Any) -> Any:
    """``rows @ w`` on the device (a seam for the out-of-memory tests)."""
    return rows @ w


def _project_torch(data: np.ndarray, weights: np.ndarray, dev: Any) -> Optional[np.ndarray]:
    """``data @ weights`` with the dataset held on *dev*.

    If the device runs out of memory, the weight columns are done in smaller and smaller blocks
    (many weight columns, e.g. the ring images of a large detector, can need more memory than the
    dataset itself) before giving up: only an out-of-memory error with one column at a time reaches
    :func:`_on_device`, which then drops the device copy and uses the CPU.
    """
    resident = _resident.get(data, dev)
    if resident is None:
        return None
    weights = np.ascontiguousarray(weights, dtype=np.float32)
    n_cols = 1 if weights.ndim == 1 else weights.shape[1]
    block = n_cols
    while True:
        try:
            return _project_torch_columns(resident, weights, dev, block)
        except RuntimeError as exc:
            if not _is_out_of_memory(exc) or block == 1:
                raise
            block = max(1, block // 2)
            if dev.type == "cuda":
                torch.cuda.empty_cache()


def _project_torch_columns(resident: Any, weights: np.ndarray, dev: Any, block: int) -> np.ndarray:
    """``resident @ weights``, *block* weight columns at a time."""
    if weights.ndim == 1:
        blocks = [(None, weights)]
    else:
        blocks = [(slice(c, c + block), weights[:, c:c + block]) for c in range(0, weights.shape[1], block)]
    out = np.empty((resident.shape[0],) + weights.shape[1:], dtype=np.float32)
    for cols, w_np in blocks:
        w = torch.from_numpy(np.ascontiguousarray(w_np)).to(dev)
        if resident.dtype == torch.float32:
            part = _matmul(resident, w)
        else:
            part = torch.empty((resident.shape[0],) + tuple(w.shape[1:]), dtype=torch.float32, device=dev)
            for start, rows in _rows_float(resident):
                part[start:start + rows.shape[0]] = _matmul(rows, w)
        if cols is None:
            out[:] = part.cpu().numpy()
        else:
            out[:, cols] = part.cpu().numpy()
        del part, w
    return out


# ---------------------------------------------------------------------------
# frame_weights @ data  (sums over frames, one value per pixel)
# ---------------------------------------------------------------------------
def project_frames(data: np.ndarray, frame_weights: np.ndarray, device: Any = None) -> np.ndarray:
    """Weighted sum of frames: ``frame_weights @ data``, shape ``(n_pixels,)``.

    The counterpart of :func:`project` along the other axis; used for the
    diffraction pattern of a real-space region.  Same dtype rules as
    :func:`project`.
    """
    frame_weights = np.asarray(frame_weights).ravel()
    if data.ndim != 2 or frame_weights.shape[0] != data.shape[0]:
        raise ValueError(f"{frame_weights.shape[0]} frame weights for data of shape {data.shape}")

    dev = resolve_device(device)
    if dev is not None:
        result = _on_device(data, dev, lambda: _project_frames_torch(data, frame_weights, dev))
        if result is not None:
            return result
    return _project_frames_numpy(data, frame_weights)


def project_frames_on_device(data: np.ndarray, frame_weights: np.ndarray, device: Any) -> Optional[np.ndarray]:
    """:func:`project_frames` on the device holding (or able to hold) the dataset, or ``None`` when
    there is no such device; then the caller chooses the CPU method (e.g. reading only some frames)."""
    dev = resolve_device(device)
    if dev is None:
        return None
    frame_weights = np.asarray(frame_weights).ravel()
    return _on_device(data, dev, lambda: _project_frames_torch(data, frame_weights, dev))


def _project_frames_numpy(data: np.ndarray, frame_weights: np.ndarray) -> np.ndarray:
    out_dtype = np.result_type(data.dtype, np.float32)
    w = np.ascontiguousarray(frame_weights, dtype=out_dtype)
    if data.dtype == out_dtype:
        # weights in the data's own dtype: no copy of the data.  Overflow to Inf/NaN (e.g. data read with
        # the wrong byte order) is reported by the app's NaN check, not as console warnings
        with np.errstate(over="ignore", invalid="ignore"):
            return np.asarray(w @ data)

    total = np.zeros(data.shape[1], dtype=out_dtype)
    step = _frames_per_chunk(data.shape[1], out_dtype.itemsize, VECTOR_CHUNK_BYTES)    # one weight per frame
    with np.errstate(over="ignore", invalid="ignore"):     # wrong byte order: reported by the NaN check
        for start in range(0, data.shape[0], step):
            block = np.asarray(data[start:start + step], dtype=out_dtype)
            total += w[start:start + step] @ block
    return total


def _project_frames_torch(data: np.ndarray, frame_weights: np.ndarray, dev: Any) -> Optional[np.ndarray]:
    resident = _resident.get(data, dev)
    if resident is None:
        return None
    w = torch.from_numpy(np.ascontiguousarray(frame_weights, dtype=np.float32)).to(dev)
    if resident.dtype == torch.float32:
        return (w @ resident).cpu().numpy()
    total = torch.zeros(resident.shape[1], dtype=torch.float32, device=dev)
    for start, rows in _rows_float(resident):
        total += w[start:start + rows.shape[0]] @ rows
    return total.cpu().numpy()


# ---------------------------------------------------------------------------
# Plain sums, and cleaning the data
# ---------------------------------------------------------------------------
def frame_sum(data: np.ndarray, device: Any = None) -> np.ndarray:
    """Sum of all frames (the full PACBED), shape ``(n_pixels,)``, ignoring NaN and Inf.

    One pass with :func:`project_frames` (on the device if the dataset is held there), without the
    full-size copy ``np.nansum`` makes.  Only when the sum is not finite (the data hold NaN/Inf) are
    the frames summed again, a block at a time, with the non-finite values counted as 0.
    """
    total = np.asarray(project_frames(data, np.ones(data.shape[0], dtype=np.float32), device))
    if np.isfinite(total).all():
        return total
    out_dtype = np.result_type(data.dtype, np.float32)
    total = np.zeros(data.shape[1], dtype=np.float64)
    step = _frames_per_chunk(data.shape[1], out_dtype.itemsize, COMPUTE_CHUNK_BYTES)
    for start in range(0, data.shape[0], step):
        block = np.array(data[start:start + step], dtype=out_dtype)       # a copy: zeroed below
        block[~np.isfinite(block)] = 0
        total += block.sum(axis=0, dtype=np.float64)
    return total.astype(out_dtype)


def pixel_sum(data: np.ndarray, device: Any = None) -> np.ndarray:
    """Sum of every frame's pixels (the total-intensity image), shape ``(n_frames,)``."""
    return np.asarray(project(data, np.ones(data.shape[1], dtype=np.float32), device))


def zero_nonfinite(data: np.ndarray) -> int:
    """Set NaN and +/-Inf to 0 in place, a block at a time; returns how many values were changed.

    Unlike ``data[np.ma.masked_invalid(data).mask] = 0`` this makes no dataset-sized mask or
    masked array.  Call :func:`release_device_data` afterwards, as for any in-place change.
    """
    if data.dtype.kind not in "fc":
        return 0                                             # integers cannot hold NaN or Inf
    changed = 0
    step = _frames_per_chunk(data.shape[1], data.dtype.itemsize, COMPUTE_CHUNK_BYTES)
    for start in range(0, data.shape[0], step):
        block = data[start:start + step]
        bad = ~np.isfinite(block)
        n = int(np.count_nonzero(bad))
        if n:
            block[bad] = 0
            changed += n
    return changed


def transpose_patterns(data: np.ndarray) -> None:
    """Swap the x and y axes of every (square) pattern of *data* in place, a block of frames at a time.

    Call :func:`release_device_data` afterwards, as for any in-place change.
    """
    n = int(round(data.shape[1] ** 0.5))
    if n * n != data.shape[1]:
        raise ValueError(f"patterns of {data.shape[1]} pixels are not square")
    step = _frames_per_chunk(data.shape[1], data.dtype.itemsize, COMPUTE_CHUNK_BYTES)
    for start in range(0, data.shape[0], step):
        block = data[start:start + step].reshape(-1, n, n)      # a view: the data are C-contiguous
        block[...] = block.transpose(0, 2, 1).copy()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def _on_device(data: np.ndarray, dev: Any, compute) -> Optional[np.ndarray]:
    """Run *compute* on the device.

    Returns its result, or ``None`` when the dataset is not (or can no longer
    be) held on the device; the caller then does the calculation in NumPy.
    """
    with _device_lock:
        try:
            return compute()
        except RuntimeError as exc:
            if not _is_out_of_memory(exc):
                raise
            # Out of memory during the product: give the memory back and remember
            # not to try this dataset on this device again.
            _resident.release()
            _resident.mark_too_big(data, dev)
            return None
