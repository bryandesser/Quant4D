"""
The import worker (callbacks.threading_workers.importThread) called on the test's own thread.

In the app it runs on a QThread, which coverage.py cannot trace, so these tests call ``run()``
directly and check the signals it emits.
"""
from typing import Any

import numpy as np

from quant4d.callbacks.io.raw import read_frames
from quant4d.callbacks.threading_workers import importThread


class _Closable(np.ndarray):
    closed = False

    def close(self):
        type(self).closed = True


def _record(worker):
    got = {"result": [], "failed": [], "progress": [], "finished": 0}
    worker.result.connect(got["result"].append)
    worker.failed.connect(got["failed"].append)
    worker.progress.connect(got["progress"].append)

    def done():
        got["finished"] += 1
    worker.finished.connect(done)
    return got


def _frames(scan=(4, 3), detector=(5, 2)):
    n, p = scan[0] * scan[1], detector[0] * detector[1]
    return np.arange(n * p, dtype=np.uint16).reshape(n, p), scan, detector


def test_reads_the_data_and_reports_progress(qapp):
    on_disk, scan, detector = _frames()
    worker = importThread(on_disk, scan, detector, None, None)
    got = _record(worker)
    worker.run()
    assert got["failed"] == [] and got["finished"] == 1
    np.testing.assert_array_equal(got["result"][0], read_frames(on_disk, scan, detector))
    assert got["progress"] and got["progress"][-1] == 100
    assert got["progress"] == sorted(set(got["progress"]))      # each percent once, increasing
    assert worker.on_disk is None                               # the file is released


def test_a_read_error_is_reported_not_raised(qapp):
    on_disk, scan, detector = _frames()
    worker = importThread(on_disk, (9, 9), detector, None, None)  # scan larger than the data
    got = _record(worker)
    worker.run()
    assert got["result"] == [] and len(got["failed"]) == 1
    assert got["failed"][0].split(":")[0] in ("ValueError", "OSError", "MemoryError")
    assert got["finished"] == 1


def test_any_other_error_is_reported_too(qapp):
    """Such as TypeError for a compound HDF5 dataset; unreported, the windows stayed disabled."""
    _, scan, detector = _frames()
    on_disk: Any = 5                    # no array at all
    worker = importThread(on_disk, scan, detector, None, None)
    got = _record(worker)
    worker.run()
    assert got["result"] == [] and len(got["failed"]) == 1 and got["finished"] == 1


def test_closes_an_hdf5_like_source(qapp):
    on_disk, scan, detector = _frames()
    src = on_disk.view(_Closable)
    _Closable.closed = False
    worker = importThread(src, scan, detector, None, None)
    _record(worker)
    worker.run()
    assert _Closable.closed


def test_runs_only_once(qapp):
    on_disk, scan, detector = _frames()
    worker = importThread(on_disk, scan, detector, None, None)
    worker.run()
    got = _record(worker)
    try:
        worker.run()
    except AssertionError:
        pass                         # AssertionError is not caught by the worker: it is a programming error
    assert got["result"] == [] and got["finished"] == 1
