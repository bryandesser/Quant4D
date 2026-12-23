.. _sessions:

Sessions, layouts and batch processing
======================================

Sessions
--------

**File > Save Session** writes the whole analysis to a
``.q4d.json`` file: the calibration (beam centre, scale, convergence angle,
scan direction and step), the detector mode with the annular, virtual aperture
and custom detector settings (masks included), the real-space ROI, the display
settings of each image and which windows are shown, together with the dataset's
path and the settings it was imported with.  The data themselves are not in the
file.  **File > Open Session** puts it all back (the windows stay where they
are; **Window > Layouts** moves them): on the loaded dataset at once,
otherwise after importing the session's dataset with the session's import
settings.  A dataset that has moved is looked for beside the session file, and
then Quant4D asks where it is.  The MATLAB version reads and writes the same
files.  While a dataset is loaded, the analysis is also saved every two minutes
(and on quitting) to ``autosave.q4d.json`` beside Quant4D's settings;
**File > Restore Autosaved Session** opens it.  From Python, ``win.save_session(path)``,
``win.open_session(path)``, ``win.state()`` and ``win.apply_state(state)`` do the same.

What a session holds
^^^^^^^^^^^^^^^^^^^^

A session file is plain JSON (``schema_version`` 1), one section per part of the
analysis.  Detector geometry is in diffraction pixels and scan frames, with the
scale (mrad per pixel) beside it, so a session can be applied to a dataset of
another camera length.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Section
     - Contents
   * - ``dataset``
     - The dataset's path, size and modification time, and the settings it was
       imported with (format, scan and pattern size, byte order, binning, …).
   * - ``calibration``
     - Beam centre and radius, convergence semi-angle, mrad per pixel, voltage,
       scan step and units, annular ring step, band-pass.
   * - ``mode``
     - The detector mode (Alignment, Annular, Virtual Aperture, CoM, DPC, Custom).
   * - ``annular``
     - Inner and outer radii, segments, rungs, rotation, scan direction and flip.
   * - ``virtual``
     - Aperture centre and radius, symmetry, invert and mirror settings.
   * - ``custom``
     - Every custom detector (shape, geometry, weight, colour, label, masks from
       files) and how they are combined.
   * - ``roi``
     - The real-space ROI: shape, geometry, invert, pattern mode, a mask from a file.
   * - ``display``
     - Per image: colour map, invert, brightness, contrast, gamma, mask opacity.
   * - ``windows``
     - Per window: whether it is shown, and where.

**File > Open Session** applies every section but ``windows`` positions (it
shows and hides the windows as the session did); undo and redo use only the
geometry sections (``calibration`` to ``roi``).

Autosave
^^^^^^^^

While a dataset is loaded, the analysis is saved every two minutes and on
quitting to ``autosave.q4d.json`` in the folder of Quant4D's settings file
(on Windows ``%APPDATA%\Quant4D``, on macOS and Linux ``~/.config/Quant4D``).
**File > Restore Autosaved Session** opens it, e.g. after a crash.

From Python
^^^^^^^^^^^

.. code-block:: python

    win.save_session("analysis.q4d.json")
    win.open_session("analysis.q4d.json")
    state = win.state()          # the same, as a dictionary
    win.apply_state(state)

Recent files
------------

**File > Open Recent** lists the last ten datasets; each is reopened with the
import settings it was imported with.

Undo and redo
-------------

**Edit > Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z or Ctrl+Y)
step back and forth through changes of the calibration, the detector mode and
its settings, the custom detectors and the real-space ROI, up to 50 steps.  The
menu names what the step changes (e.g. *Undo Virtual Aperture*).  A drag is one
step, however long.  Display settings and window positions are not undone, and
the history starts again with each dataset.  In a text box, Ctrl+Z undoes the
typing first.

Layouts
-------

**Window > Layouts > Save Current Layout** keeps where every window
is, which image windows are open and whether the image windows are grouped into
tabs, under a name; choose the name in **Window > Layouts** to arrange the
windows that way again (also on another day: layouts are kept in Quant4D's
settings).  **Default** puts the main window at the top-left of its monitor, the Settings window beside it (tops aligned) and the image windows as at the first import.
**Delete Layout** removes one.

.. _batch:

Batch processing
----------------

.. image:: ../_static/batch_window.png
    :align: center
    :class: no-scaled-link
    :alt: The Batch Process window

**File > Batch Process** runs one analysis (the current
one, or a session file) over many datasets.  Each file is imported with the
session's import settings; the transmitted beam is found again in each file
(untick it to keep the session's beam centre), and the detectors keep their
place relative to it.  The chosen images (none chosen: every image of the
mode) are saved to the output folder as ``<file>_<image>.tif`` (raw) and/or
``.png`` (as displayed), with ``<file>.q4d.json`` holding the analysis of each
file and ``batch_log.csv`` listing each file's outcome, beam centre, outputs and
any message.  A file that fails is skipped (or stops the run, if asked) without
a dialog.  The last file stays loaded afterwards.  The same run from a terminal,
without windows::

    quant4d batch analysis.q4d.json "scans/*.raw" --out results --format tif,png

(``quant4d batch --help`` lists the options), or from Python:
``quant4d.batch("analysis.q4d.json", files, "results", images=["Real"])``.
MATLAB Quant4D's ``quant4d.batch`` writes the same files.

All options are in :ref:`launching`.

MATLAB version
--------------

The MATLAB version saves, opens and autosaves the same session files, keeps its
own layouts and recent files, and has the same undo and batch processing
(``quant4d.batch``).
