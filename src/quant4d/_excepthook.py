"""What happens to an error nobody caught: PyQt ends the program at an exception in a slot unless
``sys.excepthook`` is replaced.  Quant4D's hook writes the traceback to stderr, saves the analysis
(File > Restore Autosaved Session) and shows a message, and the program goes on."""
from __future__ import annotations

import os
import sys
import time
import traceback

__all__ = ["install", "listeners"]

#: Functions called with an error's text instead of showing a message (a batch run logs it)
listeners: list = []

#: Seconds in which the same error, e.g. raised at every mouse move, is not shown again
QUIET_SECONDS = 10.0


def _mainWindow():
    from PyQt5 import QtWidgets as qtw
    from .callbacks.guiClass import MainWindow
    windows = [w for w in qtw.QApplication.topLevelWidgets() if isinstance(w, MainWindow)]
    return next((w for w in windows if w.isVisible()), windows[0] if windows else None)


def _show(text: str) -> None:
    from .callbacks import utils
    from .callbacks.session import autosave
    win = _mainWindow()
    saved = win is not None and win.D is not None and win.Data is not None
    if saved:
        autosave(win)
    message = (f"Something went wrong, and the last action may not have finished:\n\n{text}\n\n"
               "Quant4D is still running.  The full error is on the terminal it was started from.")
    if saved:
        message += "\nThe analysis was saved (File > Restore Autosaved Session)."
    if win is not None:
        utils.notifDLG(win, win, "error", message, "Unexpected Error")


def install(replace: bool = False, dialog: bool = True):
    """*dialog*: False only writes to stderr (no one is there to close a message).  Install the hook, unless there is one already (IPython's, a debugger's) and not *replace*.
    Returns a function that puts the previous hook back."""
    from PyQt5 import QtCore as qtc
    from PyQt5 import QtWidgets as qtw
    previous = sys.excepthook
    if previous is not sys.__excepthook__ and not replace:
        return lambda: None

    class Reporter(qtc.QObject):
        """Shows the message from the event loop of the GUI thread: not inside the slot or paint
        event that failed, nor on another thread."""
        failed = qtc.pyqtSignal(str, str)

        def __init__(self):
            super().__init__()
            self.busy = False
            self.shown: dict = {}
            self.failed.connect(self.report, qtc.Qt.ConnectionType.QueuedConnection)   # pyright: ignore[reportCallIssue]

        @qtc.pyqtSlot(str, str)
        def report(self, key: str, text: str) -> None:
            if self.busy or time.monotonic() - self.shown.get(key, float("-inf")) < QUIET_SECONDS:
                return                  # one message at a time (all errors are on stderr)
            self.busy = True
            try:
                _show(text)
            except Exception:           # the report itself failed: nothing more to do than print it
                traceback.print_exc()
            finally:
                self.busy = False
                self.shown[key] = time.monotonic()

    reporter = Reporter()
    app = qtw.QApplication.instance()
    if app is not None:
        reporter.moveToThread(app.thread())

    def hook(kind, value, tb):
        sys.__excepthook__(kind, value, tb)
        if issubclass(kind, KeyboardInterrupt):         # Ctrl+C in the terminal ends the program, as ever
            if qtw.QApplication.instance() is not None:
                qtw.QApplication.exit(130)
            return
        if not issubclass(kind, Exception) or qtw.QApplication.instance() is None:
            return
        where = traceback.extract_tb(tb)
        line = f"{os.path.basename(where[-1].filename)}, line {where[-1].lineno}" if where else ""
        text = "".join(traceback.format_exception_only(kind, value)).strip()
        text = text[:500] + (f"\n({line})" if line else "")
        if listeners:
            for listener in list(listeners):
                listener(text)
        elif dialog:
            reporter.failed.emit(f"{kind.__name__} {line}", text)

    def restore():
        if sys.excepthook is hook:
            sys.excepthook = previous

    sys.excepthook = hook
    return restore
