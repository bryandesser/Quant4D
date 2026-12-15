"""Opt-in timing logs for interactive operations."""

import logging
from contextlib import contextmanager
from functools import wraps
from time import perf_counter
from typing import Callable, ParamSpec, TypeVar


_logger = logging.getLogger("quant4d.debug")
_P = ParamSpec("_P")
_R = TypeVar("_R")


@contextmanager
def debug_logging():
    """Write debug logs to stderr for the lifetime of the CLI session."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s DEBUG [%(threadName)s] %(message)s",
                                           datefmt="%H:%M:%S"))
    level, propagate = _logger.level, _logger.propagate
    _logger.setLevel(logging.DEBUG)
    _logger.propagate = False
    _logger.addHandler(handler)
    try:
        yield
    finally:
        _logger.removeHandler(handler)
        handler.close()
        _logger.setLevel(level)
        _logger.propagate = propagate


@contextmanager
def debug_operation(name: str):
    """Log when an operation starts, finishes or raises, with wall-clock timing."""
    if not _logger.isEnabledFor(logging.DEBUG):
        yield
        return

    _logger.debug("%s started", name)
    start = perf_counter()
    try:
        yield
    except BaseException as exc:
        _logger.debug("%s raised %s after %.1f ms", name, type(exc).__name__,
                      (perf_counter() - start) * 1000)
        raise
    else:
        _logger.debug("%s finished in %.1f ms", name, (perf_counter() - start) * 1000)


def debug_timed(fn: Callable[_P, _R]) -> Callable[_P, _R]:
    name = f"{fn.__module__}.{fn.__qualname__}"

    @wraps(fn)
    def timed(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        with debug_operation(name):
            return fn(*args, **kwargs)

    return timed
