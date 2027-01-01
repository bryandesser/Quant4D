.. _examples:

Example workflows
=================

Complete analyses as Jupyter notebooks.  They use simulated data, so each one ends by comparing its
result with the right answer, and nothing has to be downloaded.  Every step says what to do in the
app and is followed by a cell that does the same from Python: work along by hand, or run the
notebook from top to bottom.

.. list-table::
   :header-rows: 1
   :widths: 34 40 26

   * - Notebook
     - Shows
     - Technique
   * - :doc:`01_quant4d_atomic_resolution`
     - The whole of Quant4D on one scan: alignment, BF/ABF/ADF, CoM, iCoM, DPC, ROIs, sessions and a
       batch run
     - Atomic-resolution STEM
   * - :doc:`02_py4dstem_strain`
     - Passing calibration, regions and results between Quant4D and py4DSTEM
     - Nanobeam diffraction, strain
   * - :doc:`03_custom_detectors_ordering`
     - Detectors that follow the lattice, mask formulas, measuring precipitates
     - Nanobeam diffraction, ordering
   * - :doc:`04_magnetic_dpc`
     - Quantitative fields, a vacuum reference, and where the automatic settings do not apply
     - Lorentz STEM, CoM and DPC
   * - :doc:`05_ptychography_handoff`
     - Finding the scan rotation in Quant4D for a py4DSTEM reconstruction
     - Defocused probe, ptychography

To run them
-----------

1. ``pip install "quant4d[py4dstem]" jupyter`` (notebooks 1, 3 and 4 do not need py4DSTEM), on the computer you sit
   at: Quant4D opens desktop windows.
2. Download the notebooks and :download:`q4d_examples.py <q4d_examples.py>` into one folder, or clone the
   repository and open ``docs/source/examples``.
3. Start ``jupyter lab`` there.

``q4d_examples.py`` holds the simulations and a few helpers.  Two of them are useful with your own data:
``configure(win, ...)`` sets the controls of an open window, and ``snapshot(win, ...)`` puts pictures of its windows
into the notebook.

.. toctree::
   :maxdepth: 1
   :hidden:

   01_quant4d_atomic_resolution
   02_py4dstem_strain
   03_custom_detectors_ordering
   04_magnetic_dpc
   05_ptychography_handoff
