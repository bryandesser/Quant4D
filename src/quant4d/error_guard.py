"""Keep Quant4D open after an unexpected error.

PyQt5 aborts the program when an exception leaves a slot, unless ``sys.excepthook`` was replaced.
:func:`install` replaces it (for the ``quant4d`` program only, not the notebook API): the traceback is
still printed, the analysis is saved and a window says what happened, once for every different error.
(The notebook API and batch runs use :mod:`quant4d._excepthook`.)
"""
from __future__ import annotations

import sys
import threading
import traceback
import weakref

from PyQt5 import QtCore as qtc
from PyQt5 import QtWidgets as qtw

from ._excepthook import listeners

_ADVICE = ("Quant4D is still running, but this action was not completed. Saving a session now "
           "(File > Save Session) keeps your analysis; with a dataset open it was also saved automatically "
           "(File > Restore Autosaved Session).\n\n"
           "If it happens again, please report it with the details below.")


def install(window) -> None:
    """Report unhandled exceptions over the main *window* from now on."""
    seen: set = set()
    alive = weakref.ref(window)         # sys keeps the hook to the very end: the window must not outlive Qt with it

    def report(title: str, details: str, new: bool) -> None:
        window = alive()
        if window is None:
            return
        try:
            from .callbacks.window_manager import enableWindows
            enableWindows(window, True)                 # the action may have disabled them
            if getattr(window, "D", None) is not None and getattr(window, "Data", None) is not None:
                from .callbacks.session import autosave
                autosave(window)
            window.statusBar.showMessage(f"Error: {title}", 8000)
            if new:
                box = qtw.QMessageBox(qtw.QMessageBox.Icon.Warning, "Unexpected Error", title, parent=window)
                box.setInformativeText(_ADVICE)
                box.setDetailedText(details)
                box.setAttribute(qtc.Qt.WidgetAttribute.WA_DeleteOnClose)
                box.setModal(False)
                box.show()
        except Exception:                               # never an error about an error
            traceback.print_exc()

    def hook(kind, exc, tb) -> None:
        sys.__excepthook__(kind, exc, tb)
        for name in ("last_exc", "last_value", "last_traceback"):       # they keep every variable of the calls alive:
            if hasattr(sys, name):                                      # the window, and any image or dataset in use
                setattr(sys, name, None)
        if issubclass(kind, KeyboardInterrupt):         # Ctrl+C in the terminal: quit (the last autosave still runs)
            qtw.QApplication.exit(130)
            return
        if not issubclass(kind, Exception) or threading.current_thread() is not threading.main_thread():
            return
        if listeners:                                   # a batch run logs it instead
            for listener in list(listeners):
                listener("".join(traceback.format_exception_only(kind, exc)).strip()[:500])
            return
        last = traceback.extract_tb(tb)[-1:] or [None]
        where = (kind, last[0] and (last[0].filename, last[0].lineno))
        new = where not in seen                         # one window for an error that a drag repeats
        seen.add(where)
        text = str(exc).strip().split("\n")[0][:300]
        details = "".join(traceback.format_exception(kind, exc, tb))
        # later, not from inside a paint or mouse handler
        qtc.QTimer.singleShot(0, lambda: report(f"{kind.__name__}: {text}" if text else kind.__name__, details, new))

    sys.excepthook = hook
