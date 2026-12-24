.. _export:

Saving and Exporting
====================

Open the **Export Data** window with **Save Images** on the toolbar (Ctrl+S); Esc
closes it.

Launching the application
-------------------------

After installation, launch Quant4D from the command line::

    quant4d

or, equivalently::

    python -m quant4d

Save images
-----------

.. image:: ../_static/save_window.png
    :align: center
    :class: no-scaled-link
    :alt: The Save Images tab of the Save/Export window

Select one or more images from the list, choose a directory and filename
prefix, then save as:

- **TIFF** — 32-bit float, lossless
- **PNG** — 8-bit, with optional annotations (scale bar, colourbar)

Every file records how it was made: the analysis (calibration, detector mode
and geometry, real-space ROI, display; the same JSON as a session file) is in a
PNG's ``Quant4D`` text chunk and a TIFF's ImageDescription tag.  Read it back
with ``PIL.Image.open(path).text["Quant4D"]`` or ``.tag_v2[270]``.

**Annotated export.**  With **PNG** and **As displayed, annotated** ticked, the
image window's whole figure is saved (with the detectors, ROI and tools drawn
on it), at the DPI chosen, as **PNG**, **SVG** or **PDF** (SVG and PDF keep the
overlays as vectors).  The *Annotated export* box adds, for the time of the
save:

- **Scale bar** — as set in Settings > Windows;
- **Colour wheel** — in a corner of the CoM phase images;
- **Detector inset** — the diffraction mask that made a real-space image;
- **Label** — from a template such as ``{mode} {inner}-{outer} {unit}, {voltage} kV``.
  The fields are ``{image} {id} {mode} {inner} {outer} {unit} {voltage}
  {scan_step} {scan_units} {mrad_per_px} {file} {date}``; an unknown field is
  written as it is.

The choices are remembered.

**Save Figure Panel…** tiles the images selected in the list into one figure
(PNG, PDF, SVG or TIFF) in the order they were clicked: each selected image
shows its panel letter in the list, and the line under the panel controls
spells the order out (click an image off and on again to move it to the end).
It uses the number of **Panel columns** chosen, a/b/c
labels and the image names; when every image has the same scale the panel has
one scale bar (on the last tile), otherwise each tile has its own.  The last
panel is remembered.  In Python, ``callbacks.figure_export.savePanel(app, path,
dict(ids=["Real", "CoMPh"], columns=2, labels=True, titles=True, dpi=300))``;
MATLAB Quant4D takes the same description.

Export dataset
--------------

Export the 4-D dataset (everything, or a part of it) from the **Export** tab.
**Part of the scan** takes a start point, a number of positions and a
sampling step; **part of the pattern** a start point, a number of pixels and
a binning factor.  Coordinates are 0-based ``(x, y)``.  While the Export tab
is open, each part shows as a yellow box on that space's image windows (not
the masks): drag it to move the region, or a corner to resize it, and the
fields follow; changing the fields moves the box.  The notes box shows
the file name, the shape ``(NFrY, NFrX, NPxY, NPxX)``, the data type and the
size before anything is written.  Integer data are widened when binning, so
binned sums cannot overflow.

Formats:

- **HDF5** (``.h5``) — the dataset ``/data``, stored contiguously and
  uncompressed (so Quant4D can import it again quickly), with the session
  (source file, export region, beam centre, ``mrad``/px, convergence angle)
  as attributes of ``/metadata``.
- **Raw binary** (``.raw``) — headerless, little- or big-endian, frame after
  frame.  Tick **dimension suffix** to add ``_<NPxX>x<NPxY>x<NFrX>x<NFrY>``
  to the name, which the importer reads back.
- **py4DSTEM EMD** (``.h5``) — an EMD 1.0 file that ``py4DSTEM.read`` opens
  as a ``DataCube`` with py4DSTEM 0.14.3 or later. Writing uses h5py.

py4DSTEM export
^^^^^^^^^^^^^^^

Once the transmitted beam has been set, the file carries a py4DSTEM
calibration of the *exported* pixels:

- detector pixel size ``Q_pixel_size`` in mrad: ``mrad/px`` × binning;
- the beam centre as py4DSTEM's origin (``qx0_mean``/``qy0_mean`` and
  ``qx0``/``qy0`` maps over the scan: constant, or those of the beam-position fit
  if one is in use, :ref:`beam-position`), shifted and scaled for the exported region;
- the convergence semi-angle as ``convergence_semiangle_mrad``, and the
  transmitted disk's radius in exported pixels as ``probe_semiangle`` (what
  py4DSTEM's ``get_probe_size`` stores there);
- scan step ``R_pixel_size``: the loaded data's scan step (Settings > Windows >
  Real-space) × the export sampling, in its units; uncalibrated,
  in positions of the source scan.  Cropping changes neither scale.

Before the beam is set, the detector is left uncalibrated (pixels).

The images selected on the **Save Images** tab are stored with the dataset:
real-space images as ``VirtualImage`` and diffraction images as
``DiffractionSlice``, cropped, sampled or binned like the dataset (binned
diffraction images are summed).  Images not computed yet are skipped; the
notes box lists what will be embedded.

Binned diffraction **masks** are summed like the data by default (raw: a
binned pixel holds 0 to *b*² for binning *b*, consistent with the summed
intensities).  Tick **Normalise binned masks (0 to 1)** in the partial
pattern group to divide by the bin area instead, giving the fraction of each
binned pixel inside the mask.  Real-space masks are sampled, not binned, and
stay as they are.  In py4DSTEM::

    import py4DSTEM
    datacube = py4DSTEM.read("export.h5")
    datacube.calibration.get_origin_mean()   # (row, column) = Quant4D (y, x)
    datacube.tree("Real")                    # an embedded image

.. note::

   py4DSTEM names its axes in matrix order: ``(Rx, Ry, Qx, Qy)`` is
   Quant4D's ``(ry, rx, py, px)``.  The array is the same, but every
   coordinate pair swaps: py4DSTEM's ``qx0`` is Quant4D's beam **y**.

The Quant4D session record is stored alongside, in the metadata bundle
``quant4d`` (it includes the scan step and the accelerating voltage, also
written to the plain HDF5 export's ``/metadata``).  A progress indicator is
shown during export.
