"""Shared utility functions: dialogs, NaN checks, diff-to-prev, Qt workers."""
import os
import sys
import traceback
from typing import Any
import numpy as np
from PyQt5 import QtWidgets as qtw
from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from . import appClass
from .appClass import *


def statusBarOf(self) -> Any:
    """The main window's status bar (the .ui names it ``statusBar``, which hides QMainWindow's method)."""
    bar = self.statusBar
    return bar() if callable(bar) else bar


def notifDLG(self, parent, icon="", msg="", ttl="", opt=[]):
    """ Wrapper for notification dialogs; use `sprintf()` before calling this function to process "\n" in `msg` """
    sel = ''

    # predefined Qt icons
    icons = dict()
    icons[""] = qtw.QMessageBox.NoIcon
    icons["help"] = qtw.QMessageBox.Question  # TODO ?
    icons["quest"] = qtw.QMessageBox.Question
    icons["none"] = qtw.QMessageBox.Information
    icons["warn"] = qtw.QMessageBox.Warning
    icons["error"] = qtw.QMessageBox.Critical

    from .window_manager import enableWindows  # noqa: E402  (deferred to avoid circular import)
    enableWindows(self, False)  # disable windows

    if icon == 'list':
        sel, ok = qtw.QInputDialog().getItem(parent, ttl, msg, opt, 0, False)  # default option 0, multiselect=False
        if not ok:
            enableWindows(self, True)  # enable windows
            return None

    else:
        dlg = qtw.QMessageBox(parent)  # establish a messagebox
        dlg.setIcon(icons[icon])  # set messagebox icon type
        dlg.setText(msg)  # set the message
        dlg.setWindowTitle(ttl)  # set the title

        match icon:
            case 'quest':
                for ii in opt:
                    dlg.addButton(ii, qtw.QMessageBox.YesRole)

            case '':
                pass

            case 'help' | 'warn' | 'error' | 'none':
                dlg.setStandardButtons(qtw.QMessageBox.Ok)  # only allow for an "Ok" button

        sel = dlg.exec_()  # Block background process until `msgbox()` is gone

    enableWindows(self, True)  # re-enable windows

    # convert from integer return to text
    match icon:
        case 'list':
            pass  # QInputDialog() will return the selected item text
        case 'quest':
            sel = opt[sel]
        case other:
            sel = 'Ok'

    return sel


def checkNaN(self, image, preview=False):
    """ Function to check nan/inf in data/image """

    if np.ma.masked_invalid(image).mask.any():
        ttl = 'NaN/Inf in Data!'
        msg = "There are NaN/Inf values in the data, which may indicate that the data structure is not correctly set " + \
            "(e.g. wrong Data Type, Byte Order, Data Offset, Frame Header/Footer etc).\n\nIf any data are corrupt, NaNs can be set to 0."

        if preview:  # For preview only
            opt = ["Continue", "Set NaNs to 0"]

        elif (self.D.PxD > 1) or (self.D.FrFoot + self.D.FrHead > 0):
            msg += "\n\nRe-importing with corrected configuration is suggested."
            opt = ["Continue", "Set NaNs to 0"]

        else:
            msg += "\n\nDo you want to swap the byte-order?"
            opt = ["Yes, try to swap the byte-order", "No"]
            self.SettingsWindow.activateWindow()
            self.SettingsWindow.SettingsTabGroup.setCurrentWidget(
                self.SettingsWindow.InfoTab)  # Select the Data Info tab

        sel = notifDLG(self, self.ImportWindow, 'quest', msg, ttl, opt)

        # Execute the swap byte order callbacks
        if str(sel or "").startswith("Yes"):   # None when the dialog is dismissed
            self.SettingsWindow.SwapByteOrder.click()

        return sel  # string of button, will be checked outside function for further action

    else:
        return None


def _same(a, b) -> bool:
    """True if *a* and *b* hold the same value; arrays must match in shape and in every element."""
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        a, b = np.ma.getdata(a), np.ma.getdata(b)
        if np.shape(a) != np.shape(b):
            return False
        try:
            return bool(np.array_equal(a, b, equal_nan=True))
        except TypeError:   # non-numeric dtype
            return bool(np.array_equal(a, b))
    try:
        return bool(a == b)
    except (TypeError, ValueError):
        return False


def isDiffToPrev(self, name, val):
    """Function to check whether the named given value is changed compared to the previous value, and store the new value"""
    prev = getattr(self.Prev, name)   # AttributeError here means `name` is not declared on appClass.Prev
    c = not _same(prev, val)
    if c:
        # keep our own copy so in-place edits of `val` are still detected next time
        setattr(self.Prev, name, val.copy() if isinstance(val, np.ndarray) else val)
    return c


class WorkerSignals(qtc.QObject):
    finished = qtc.pyqtSignal()
    error = qtc.pyqtSignal(tuple)
    result = qtc.pyqtSignal(np.ndarray)
    progress = qtc.pyqtSignal(int)


class Worker(qtc.QRunnable):
    def __init__(self, fn, *args):
        super(Worker, self).__init__()

        # Store constructor arguments (re-used for processing)
        self.fn = fn
        self.args = args[0]
        self.signals = WorkerSignals()

    def run(self):
        # run the function, return results, and signal finished
        try:
            adfImages = self.fn(self.args)
        except BaseException:
            traceback.print_exc()
            exctype, value = sys.exc_info()[:2]
            self.signals.error.emit((exctype, value, traceback.format_exc()))
        else:
            self.signals.result.emit(adfImages)  # Return the result of the processing
        finally:
            self.signals.finished.emit()  # Done


def refreshCanvas(canvas, *annotations) -> None:
    """Show changes made to artists on *canvas*.  While one of *annotations* is dragged it blits
    (with the artists that move with it); a full redraw then would drop the dragged artists."""
    for ann in annotations:
        if ann is not None and getattr(ann, "dragging", False):
            ann.restoreBackground()
            return
    canvas.draw_idle()


def tableNumber(text: str) -> float:
    """The finite number typed into a table cell; ValueError says what is wrong with it."""
    try:
        value = float(text)
    except ValueError:
        value = np.nan
    if not np.isfinite(value):
        raise ValueError(f"\u201c{text.strip()}\u201d is not a number" if text.strip() else "A number is needed here")
    return value


def clearNotChanged(self) -> None:
    """An entry was accepted: take back the status bar's word that an earlier one was not."""
    if self.statusBar.currentMessage().startswith("Not changed: "):
        self.statusBar.clearMessage()


def saved(self, parent, write) -> bool:
    """Run *write()*, which writes a file.  False when that fails (no such folder, a file open in another
    program, ...), after telling so in a dialog over *parent*."""
    try:
        write()
    except OSError as exc:
        notifDLG(self, parent, "warn", f"The file could not be saved:\n{exc}", "Save")
        return False
    return True
