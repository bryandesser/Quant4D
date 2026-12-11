"""
callbacks.compute_thread.ComputeThread: calculations off the GUI thread, newest request first.
"""
import threading

import pytest

from conftest import wait_until
from quant4d.callbacks.compute_thread import ComputeThread

# Waiting is done with processEvents (conftest.wait_until), not qtbot.waitUntil: its nested event
# loop also works off every pending deferred deletion, which late in the test session (after many
# main windows) can take longer than the timeout.


@pytest.fixture()
def runner(qapp, threaded_compute):
    state = {"context": 1}
    r = ComputeThread(lambda: state["context"])
    r.state = state
    yield r
    r.shutdown()


def _gate():
    """A calculation that waits until released, to keep the worker busy."""
    ev = threading.Event()
    return ev, (lambda: ev.wait(5) and "slow")


def test_result_is_applied_on_the_gui_thread(runner, qapp):
    seen = []
    main = threading.get_ident()
    assert not runner.submit("a", lambda: threading.get_ident(),
                             lambda tid: seen.append((tid, threading.get_ident())))     # queued
    assert wait_until(qapp, lambda: bool(seen), 5)
    worker_tid, applied_tid = seen[0]
    assert worker_tid != main                    # computed on the worker
    assert applied_tid == main                   # shown on the GUI thread
    assert not runner.busy


def test_fast_requests_skip_to_the_latest(runner, qapp):
    ev, slow = _gate()
    applied, ran = [], []
    runner.submit("a", slow, applied.append)
    for i in range(5):                           # a fast drag: five moves while the first is computed
        runner.submit("a", lambda i=i: ran.append(i) or i, applied.append)
    assert runner.isPending("a") and runner.skipped == 4
    ev.set()
    assert wait_until(qapp, lambda: len(applied) == 2, 5)
    assert applied == ["slow", 4]                # the first, then straight to the latest
    assert ran == [4]                            # the positions in between were never computed


def test_requests_with_different_names_all_run(runner, qapp):
    ev, slow = _gate()
    applied = []
    runner.submit("a", slow, applied.append)
    runner.submit("b", lambda: "b", applied.append)
    runner.submit("c", lambda: "c", applied.append)
    ev.set()
    assert wait_until(qapp, lambda: len(applied) == 3, 5)
    assert applied == ["slow", "b", "c"]


def test_result_for_another_context_is_discarded(runner, qapp):
    ev, slow = _gate()
    applied, forgotten = [], []
    runner.submit("a", slow, applied.append, lambda: forgotten.append(1))
    runner.state["context"] = 2                  # e.g. another dataset, or another detector mode
    ev.set()
    assert wait_until(qapp, lambda: bool(forgotten), 5)
    assert applied == []


def test_wait_idle_cancels(runner, qapp):
    ev, slow = _gate()
    applied, forgotten = [], []
    runner.submit("a", slow, applied.append, lambda: forgotten.append("a"))
    runner.submit("b", lambda: "b", applied.append, lambda: forgotten.append("b"))
    threading.Timer(0.1, ev.set).start()
    assert runner.waitIdle(timeout=5)            # returns once the running calculation has finished
    assert wait_until(qapp, lambda: not runner.busy, 5)
    wait_until(qapp, lambda: False, 0.05)
    assert applied == []
    assert sorted(forgotten) == ["a", "b"]


def test_an_error_is_reported_and_the_next_request_runs(runner, qapp, capsys):
    applied, forgotten = [], []

    def boom():
        raise ValueError("bad detector")

    runner.submit("a", boom, applied.append, lambda: forgotten.append(1))
    runner.submit("b", lambda: "b", applied.append)
    assert wait_until(qapp, lambda: applied == ["b"], 5)
    assert forgotten == [1]
    assert "bad detector" in capsys.readouterr().out


def test_synchronous_mode(qapp):
    r = ComputeThread(lambda: 0)
    old = ComputeThread.synchronous
    ComputeThread.synchronous = True
    try:
        out = []
        assert r.submit("a", lambda: 3, out.append)
        assert out == [3] and not r.busy
    finally:
        ComputeThread.synchronous = old


def test_busy_signal(runner, qapp):
    runner.BUSY_DELAY_MS = 10
    ev, slow = _gate()
    states = []
    runner.busyChanged.connect(states.append)
    runner.submit("a", slow, lambda r: None)
    assert wait_until(qapp, lambda: states == [True], 5)
    ev.set()
    assert wait_until(qapp, lambda: states == [True, False], 5)
