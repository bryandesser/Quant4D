"""Run the dataset calculations off the GUI thread, newest request first.

Dragging an annotation (a virtual aperture, the CoM/DPC rings, a real-space ROI)
asks for a new image on every mouse move.  On a large dataset one image can take
longer than the time between two moves, and computing every one of them on the
GUI thread froze the interface until the queue of moves was worked off.

:class:`ComputeThread` runs each calculation on one worker thread instead:

* Requests are named (``"real"``, ``"deflection"``, ``"pattern"``).  While the
  worker is busy, a new request replaces the waiting one of the same name, so a
  fast drag skips the positions in between and goes straight to the latest one.
* A finished result is shown (``apply`` runs on the GUI thread) unless the
  dataset, its version or the detector mode changed in the meantime; then it
  is thrown away.
* NumPy (BLAS) and PyTorch release the GIL while they work, so the interface
  stays responsive during the calculation.
* Results are handed over through a thread-safe queue, which the GUI thread
  empties when the worker signals (and on a short timer while a calculation is
  running, as a fallback).  So :meth:`waitIdle` can discard a cancelled result
  at once, without going through the event loop.

The calculation (``fn``) must only read the dataset and plain values captured
when the request was made: no widgets, no matplotlib.  Code that changes the
dataset in place, or unloads it, calls :meth:`ComputeThread.waitIdle` first.
"""
from __future__ import annotations

import queue
import threading
import traceback
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Hashable, Optional

from PyQt5 import QtCore as qtc

from .._debug import debug_operation

__all__ = ["ComputeThread"]


@dataclass(eq=False)
class _Job:
    key: str
    fn: Optional[Callable[[], Any]]
    apply: Callable[[Any], None]
    context: Hashable
    discard: Optional[Callable[[], None]] = None
    cancelled: bool = False
    serial: int = 0
    now: Optional[Callable[[], Hashable]] = None    # its own context function, if it has one
    stop: Optional[Callable[[], None]] = None

    def cancel(self) -> None:
        self.cancelled = True
        if self.stop is not None:
            self.stop()


class ComputeThread(qtc.QObject):
    """One worker thread for the dataset calculations of a main window.

    Parameters
    ----------
    context :
        Called on the GUI thread when a request is made and again when its result
        arrives; the result is applied only if both values are equal.  The app
        passes the identity and version of the dataset, the detector mode and the
        beam-position fit the detectors follow.
    """

    #: Run every request immediately on the calling thread.  The test suite sets this so that an
    #: image is up to date as soon as the control that asked for it has changed.
    synchronous = False

    #: Show the busy bar when a calculation has been running for this long (ms).
    BUSY_DELAY_MS = 250

    #: While a calculation runs, also look for its result this often (ms): a fallback for the
    #: signal, which is delivered behind every event already waiting in the GUI thread's queue.
    POLL_MS = 20

    busyChanged = qtc.pyqtSignal(bool)
    # A finished calculation: (serial, result, error text) go through self._results; only plain
    # data cross threads.  The worker never holds the job's callbacks (which refer to widgets), so
    # no Qt object is ever released on it.
    _finished = qtc.pyqtSignal()

    def __init__(self, context: Callable[[], Hashable], parent: Optional[qtc.QObject] = None):
        super().__init__(parent)
        self._context = context
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue()
        self._results: "queue.Queue[tuple]" = queue.Queue()
        self._serial = 0
        self._pending: "OrderedDict[str, _Job]" = OrderedDict()
        self._current: Optional[_Job] = None
        self._idle = threading.Event()
        self._idle.set()
        self._thread: Optional[threading.Thread] = None
        self._finished.connect(self._drain)
        self._poll = qtc.QTimer(self)
        self._poll.setInterval(self.POLL_MS)
        self._poll.timeout.connect(self._drain)
        self._busyTimer = qtc.QTimer(self)
        self._busyTimer.setSingleShot(True)
        self._busyTimer.timeout.connect(lambda: self.busyChanged.emit(True))
        self.skipped = 0            # requests replaced before they ran (for tests and diagnostics)

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------
    def submit(self, key: str, fn: Callable[[], Any], apply: Callable[[Any], None],
               discard: Optional[Callable[[], None]] = None, *, context: Optional[Callable[[], Hashable]] = None,
               stop: Optional[Callable[[], None]] = None) -> bool:
        """Compute ``fn()`` and pass the result to ``apply`` on the GUI thread.

        Returns True if it was done before returning (synchronous mode), False if it
        was queued.  A waiting request with the same *key* is replaced.  *discard* is
        called (on the GUI thread) instead of *apply* when the result is thrown away
        (dataset or mode changed, :meth:`waitIdle`, an error), so that the caller can
        forget that it asked for it.

        *context* replaces the thread's own for this request (a result that outlasts a change of
        the detector mode).  *stop* is called when the request is cancelled while it runs: it
        tells a long calculation to end early, by raising.
        """
        if self.synchronous:
            with debug_operation(f"ComputeThread calculation {key!r}"):
                result = fn()
            apply(result)
            return True
        now = context or self._context
        job = _Job(key, fn, apply, now(), discard, now=now, stop=stop)
        if self._current is None:
            self._start(job)
        else:
            if key in self._pending:
                self.skipped += 1           # replaced by a newer request: nothing to forget
            self._pending[key] = job
            self._pending.move_to_end(key)
        return False

    def runNow(self, fn: Callable[[], Any]) -> Any:
        """``fn()`` on the calling thread, for code that needs the result straight away (Auto align)."""
        return fn()

    def cancel(self, key: str) -> None:
        """Forget the requests named *key*: the waiting one is dropped and the running one's result
        is not applied (its *discard* is called when it ends)."""
        job = self._pending.pop(key, None)
        if job is not None and job.discard is not None:
            job.discard()
        if self._current is not None and self._current.key == key:
            self._current.cancel()

    def isPending(self, key: str) -> bool:
        """A request named *key* is running or waiting."""
        return key in self._pending or (self._current is not None and self._current.key == key)

    @property
    def busy(self) -> bool:
        """A calculation is running or waiting."""
        return self._current is not None or bool(self._pending)

    def waitIdle(self, timeout: Optional[float] = None) -> bool:
        """Drop the waiting requests and wait for the running one, whose result is then not applied.

        Call before changing the dataset in place or unloading it.  Returns False on timeout.
        """
        for job in self._pending.values():
            if job.discard is not None:
                job.discard()
        self._pending.clear()
        if self._current is not None:
            self._current.cancel()
        if not self._idle.wait(timeout):
            return False
        self._drain()                   # the cancelled result is discarded now, not on the next timer tick
        return True

    def shutdown(self) -> None:
        """Stop the worker thread (after the running calculation)."""
        self.waitIdle()
        if self._thread is not None:
            self._queue.put(None)
            self._thread = None

    # ------------------------------------------------------------------
    # Worker side
    # ------------------------------------------------------------------
    def _start(self, job: _Job) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="quant4d-compute", daemon=True)
            self._thread.start()
        self._serial += 1
        job.serial = self._serial
        self._current = job
        self._idle.clear()
        self._busyTimer.start(self.BUSY_DELAY_MS)
        self._poll.start()
        fn, job.fn = job.fn, None                 # the worker gets the calculation only
        self._queue.put((job.serial, job.key, fn))

    def _loop(self) -> None:
        q, done, results, finished = self._queue, self._idle, self._results, self._finished
        while True:
            item = q.get()
            if item is None:
                return
            serial, key, fn = item
            del item
            result, error = None, ""
            try:
                with debug_operation(f"ComputeThread calculation {key!r} (request {serial})"):
                    result = fn()
            except BaseException:                 # reported on the GUI thread
                error = traceback.format_exc() or "error"
            del fn
            results.put((serial, result, error))
            del result
            done.set()
            try:
                finished.emit()                   # wake the GUI thread (the poll timer is the fallback)
            except RuntimeError:                  # the QObject was deleted (window closed)
                return

    # ------------------------------------------------------------------
    # Back on the GUI thread
    # ------------------------------------------------------------------
    def _drain(self) -> None:
        """Hand every finished calculation to :meth:`_onFinished` (GUI thread)."""
        while True:
            try:
                serial, result, error = self._results.get_nowait()
            except queue.Empty:
                return
            self._onFinished(serial, result, error)

    def _onFinished(self, serial: int, result: Any, error: str) -> None:
        job = self._current
        if job is None or job.serial != serial:   # (cannot happen: one job at a time)
            return
        self._current = None
        try:
            if error and not job.cancelled:
                print(f"Quant4D: calculation '{job.key}' failed:\n{error}")
            if not error and not job.cancelled and job.context == (job.now or self._context)():
                job.apply(result)
            elif job.discard is not None:
                job.discard()
        finally:
            if self._pending and self._current is None:
                _, nxt = self._pending.popitem(last=False)
                self._start(nxt)
            elif self._current is None:
                self._busyTimer.stop()
                self._poll.stop()
                self.busyChanged.emit(False)
