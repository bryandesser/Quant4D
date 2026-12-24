.. _launching:

Launching the application
=========================

Once Quant4D is installed (:ref:`installation`), start it from a terminal in
the environment it was installed into (e.g. after ``conda activate quant4d``).

Starting Quant4D
----------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Command
     - What it does
   * - ``quant4d``
     - Starts the application: the main window, with **No dataset loaded** and an
       **Import Data…** button.
   * - ``python -m quant4d``
     - The same, through the Python interpreter of the active environment.  Useful
       when the ``quant4d`` command is not on the ``PATH`` (e.g. a user install), or
       to be sure which Python runs it (``path/to/python -m quant4d``).
   * - ``quant4d --debug``
     - Debug mode: prints the Quant4D, Python, PyTorch, CUDA and Qt versions at
       startup, then a timing line for each operation (import, detector updates,
       exports, …) and the full traceback of any error, on the terminal (stderr).
       Also ``python -m quant4d --debug``.  Attach this output to a bug report.
       (Without it, an unexpected error is still printed there and shown in a
       message; the analysis is autosaved and Quant4D keeps running.)
   * - ``quant4d batch SESSION FILE… --out DIR``
     - Batch mode: runs the analysis saved in a session file over many datasets,
       without opening any window (:ref:`batch`).
   * - ``quant4d --help``
     - Lists the options above.  ``quant4d batch --help`` lists the batch options.
   * - ``quant4d --version``
     - Prints the installed version (e.g. ``quant4d 1.4.0``) and exits.

Batch mode
----------

::

    quant4d batch analysis.q4d.json "scans/*.raw" --out results --format tif,png

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Option
     - Meaning
   * - ``session``
     - The session file (``.q4d.json``) whose analysis is run (**File > Save Session**).
   * - ``files``
     - The datasets.  Glob patterns (``"scans/*.raw"``) are expanded; quote them so
       the shell leaves them alone.
   * - ``--out DIR``, ``-o DIR``
     - The output folder (required).  Relative paths, here and for the session and
       the datasets, start from the current folder.
   * - ``--images IDS``
     - The images to save, comma separated (e.g. ``Real,iCoM``); default: every image
       the analysis computes.
   * - ``--format FMT``
     - ``tif`` (raw values, the default), ``png`` (as displayed) or ``tif,png``.
   * - ``--keep-beam``
     - Use the session's beam centre in every file instead of finding the beam again.
   * - ``--stop-on-error``
     - Stop at the first file that fails (otherwise it is logged and skipped).
   * - ``--timeout SECONDS``
     - The time allowed for one import (default 600).

The exit status is 0 when every file was processed, 1 when any failed (see
``batch_log.csv``) and 2 when the session or the files could not be read.  What
is written is described in :ref:`batch`.

From Python
-----------

``quant4d.show(data)`` opens the windows from a Python session or a Jupyter
notebook on an array or a py4DSTEM DataCube, and returns at once
(:ref:`notebook`); ``quant4d.batch(...)`` runs a batch from Python.

Environment variables
---------------------

``QUANT4D_THEME``
    ``light``, ``dark`` or ``system``: start in that theme, whatever was chosen
    in **Settings > Theme**.
``QUANT4D_NO_GPU_HINT``
    ``1``: no reminder at startup when an NVIDIA GPU is found but PyTorch has no
    CUDA (:ref:`gpu-setup`).

MATLAB version
--------------

The MATLAB version starts with ``Quant4D`` at the MATLAB prompt (or from the
Apps tab once installed as an app); see its own documentation.
