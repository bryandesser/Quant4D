"""Quant4D from Python: ``quant4d.show(datacube)``.

>>> import py4DSTEM, quant4d
>>> datacube = py4DSTEM.read("scan.h5")
>>> win = quant4d.show(datacube)          # opens Quant4D with the data loaded

In a notebook, run ``%gui qt`` first: ``show`` then returns at once and the
window stays live.  Read the results back from the window afterwards:

>>> win.apply_calibration(datacube)        # beam centre, scale, semi-angle, scan step
>>> adf = win.image("Real")                # (Rx, Ry), as shown in Quant4D
>>> detector = win.mask()                  # the current detector, (Qx, Qy)
  In a plain script, ``show`` runs the Qt event loop until
Quant4D is closed (pass ``block=False`` to return the window instead).
"""
from __future__ import annotations

__all__ = ["show", "batch", "__version__"]

try:
    from importlib.metadata import version as _version
    __version__ = _version("quant4d")
except Exception:              # running from a source checkout without installing
    __version__ = "development version"


def _event_loop_running() -> bool:
    """True when an event loop already serves Qt (IPython ``%gui qt``)."""
    try:
        from IPython import get_ipython
    except ImportError:
        return False
    ip = get_ipython()
    return bool(ip is not None and getattr(ip, "active_eventloop", None))


def show(data, calibration=None, *, name: str = "py4DSTEM DataCube", kV: float | None = None,
         block: bool | None = None, copy: bool = True):
    """Open Quant4D with *data* loaded and return its main window.

    Parameters
    ----------
    data : py4DSTEM.DataCube or array of shape (ry, rx, py, px)
        A DataCube brings its calibration (beam centre, detector scale,
        convergence angle, scan step); py4DSTEM's (Rx, Ry, Qx, Qy) axes are
        Quant4D's (ry, rx, py, px), so the array is used as it is.
    calibration : callbacks.io.emd.EmdCalibration, optional
        Overrides the DataCube's calibration (Quant4D's (x, y) order).
    name : str
        Window title and file-name prefix for saving.
    kV : float, optional
        Accelerating voltage, to convert a calibration in Å⁻¹ to mrad.
    block : bool, optional
        Run the Qt event loop until the window is closed.  Default: only when
        no event loop is running already (a script, not ``%gui qt``).
    copy : bool
        Work on a copy (default), so the DataCube is never changed.  ``False``
        shares its array (no extra memory for a large dataset); the dataset
        options that change data in place (Set NaNs to 0, Swap Byte Order, and
        Swap Diffraction X/Y on a square detector) then make a copy first.

    Returns
    -------
    The main window.  Read results back with its methods (py4DSTEM's
    conventions): ``calibration()``, ``apply_calibration(datacube)``,
    ``image(id)``, ``images()`` and ``mask(id)``.
    """
    import os
    import sys

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    from PyQt5 import QtWidgets as qtw

    from .gui import theme
    if qtw.QApplication.instance() is None:
        theme.enable_high_dpi()
    app = qtw.QApplication.instance() or qtw.QApplication(sys.argv[:1] or ["quant4d"])
    if qtw.QApplication.windowIcon().isNull():      # dialogs fall back to the app's icon
        from .gui import window_icons
        qtw.QApplication.setWindowIcon(window_icons.icon())
    from .callbacks.guiClass import MainWindow
    from .callbacks.py4dstem_bridge import loadDataCube

    from . import _excepthook
    _excepthook.install()          # an error in a slot is reported instead of ending Python (IPython has its own)

    win = MainWindow()
    win.embedded = True            # closing it closes Quant4D's windows, not the Python session
    win.show()
    loadDataCube(win, data, name=name, calibration=calibration, kV=kV, copy=copy)
    if block is None:
        block = not _event_loop_running()
    if block:
        app.exec_()
    return win


def batch(session, files, out, *, images=None, formats=("tif",), refind_beam: bool = True,
          on_error: str = "skip", timeout: float = 600.0):
    """Run a saved analysis over many datasets.

    Quant4D's own windows open for the run and close after it; one that is open already is left alone.

    Parameters
    ----------
    session : str or dict
        Session file (``.q4d.json``, File > Save Session) or a state dict.
    files : iterable of str
        The datasets; each is imported with the session's import settings.
    out : str
        Output folder: ``<file>_<image>.tif``/``.png``, ``<file>.q4d.json`` per dataset and
        ``batch_log.csv`` for the run.
    images : iterable of str, optional
        Image ids to save (``"Real"``, ``"CoMPh"``, ...); default every image that was computed.
    formats : iterable of str
        ``"tif"`` (raw 32-bit float) and/or ``"png"`` (as displayed).
    refind_beam : bool
        Find the transmitted beam in each file; the detectors keep their place relative to it.
    on_error : str
        ``"skip"`` a file that fails (default) or ``"stop"`` the run.

    Returns
    -------
    The log: one dict per dataset (file, status, seconds, beam_x, beam_y, outputs, message).
    """
    import os
    import sys

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    from PyQt5 import QtWidgets as qtw
    app = qtw.QApplication.instance() or qtw.QApplication(sys.argv[:1] or ["quant4d"])  # noqa: F841
    from .callbacks.batch import runBatch
    from .callbacks.guiClass import MainWindow
    win = MainWindow()
    win.embedded = True            # closing it asks nothing and does not end the Python session
    try:
        return runBatch(win, session, files, out, images=images, formats=formats, refind_beam=refind_beam,
                        on_error=on_error, timeout=timeout)
    finally:
        win.close()
