"""Results computed from the whole dataset, kept until the dataset changes.

Some images depend only on the dataset (the total-intensity image, the full
PACBED) or on the dataset and a few detector settings (the centre-of-mass field
before the scan rotation is applied).  Recomputing them means another pass over
every byte of the data, which on a large or lazily loaded dataset takes
seconds, so they are kept here.

An entry is valid for one dataset *and one version of it*: it records the
identity, shape and dtype of the array and :func:`backend.data_generation`,
which :func:`backend.release_device_data` advances.  Code that changes the
dataset in place already has to call ``release_device_data()`` (for the GPU
copy), so the same call makes every cached result stale.
"""
from __future__ import annotations

import threading
import weakref
from typing import Any, Callable, Hashable, Optional

import numpy as np

from . import backend

__all__ = ["cached", "clear_cache"]

_entries: dict[str, tuple[tuple, Any]] = {}
_owner: Optional[weakref.ref] = None
_lock = threading.Lock()        # the GUI thread and the compute thread both use the cache


def _dataset_key(data: np.ndarray) -> tuple:
    return (id(data), data.shape, data.dtype.str, backend.data_generation())


def cached(name: str, data: np.ndarray, params: Hashable, compute: Callable[[], Any]) -> Any:
    """``compute()``, or its result from an earlier call with the same dataset and *params*.

    *name* identifies the result (one entry per name is kept); *params* is everything
    besides the dataset that the result depends on, as a hashable value.  The cached
    object is returned as is: callers must not modify it in place.
    """
    global _owner
    with _lock:
        if _owner is None or _owner() is not data:
            _entries.clear()                 # another dataset: everything else is stale
            try:
                _owner = weakref.ref(data)
            except TypeError:                # not weak-referenceable: cache nothing
                _owner = None
        if _owner is None:
            cacheable = False
        else:
            cacheable = True
            key = (_dataset_key(data), params)
            hit = _entries.get(name)
            if hit is not None and hit[0] == key:
                return hit[1]
    value = compute()                        # outside the lock: may take seconds
    if cacheable:
        with _lock:
            if _owner is not None and _owner() is data and key[0] == _dataset_key(data):
                _entries[name] = (key, value)    # not if the data changed meanwhile
    return value


def clear_cache() -> None:
    """Forget every cached result (also done whenever the dataset or its version changes)."""
    global _owner
    with _lock:
        _entries.clear()
        _owner = None
