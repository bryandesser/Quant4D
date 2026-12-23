.. _graphical_user_interface:

Graphical User Interface
========================

Quant4D presents four main windows that work together to let you load,
explore, and analyse 4D-STEM data.

Main window
-----------

.. tab-set::

   .. tab-item:: Import Preview

      .. figure:: ../_static/main_window_preview.png
         :alt: Main window in Import Preview mode
         :align: center
         :width: 255px

         **Import Preview:** Check individual diffraction frames before importing.

   .. tab-item:: Alignment

      .. figure:: ../_static/main_window_alignment.png
         :alt: Main window in Alignment mode
         :align: center
         :width: 255px

         **Alignment:** Fit and calibrate the transmitted beam.

   .. tab-item:: Annular

      .. figure:: ../_static/main_window_annular.png
         :alt: Main window in Annular mode
         :align: center
         :width: 255px

         **Annular:** BF and DF imaging with a round or annular detector.

   .. tab-item:: Center of Mass

      .. figure:: ../_static/main_window_com.png
         :alt: Main window in Center of Mass mode
         :align: center
         :width: 255px

         **Center of Mass:** CoM images from an annular or round detector.

   .. tab-item:: Segmented (DPC)

      .. figure:: ../_static/main_window_dpc.png
         :alt: Main window in Segmented (DPC) mode
         :align: center
         :width: 255px

         **Segmented (DPC):** Segmented annular detector and DPC images.

   .. tab-item:: Virtual Aperture

      .. figure:: ../_static/main_window_virtual.png
         :alt: Main window in Virtual Aperture mode
         :align: center
         :width: 255px

         **Virtual Aperture:** A round aperture with rotational and mirror symmetry.

   .. tab-item:: Custom Detectors

      .. figure:: ../_static/main_window_custom.png
         :alt: Main window in Custom Detectors mode
         :align: center
         :width: 255px

         **Custom Detectors:** Any number of masks combined into one detector.

(choose a tab to see each one)

The main window holds the controls of the current detector mode, under a
toolbar:

- **Import Data** (Ctrl+O), **Save Images** (Ctrl+S) and **Auto Save Images**
  (Ctrl+Shift+S)
- **Update All Images** (Ctrl+R or F5, from any Quant4D window) refreshes the images.
- **Brightness and Contrast** and **Preferences** open the Settings window
- the **detector mode** list, on the right: :ref:`alignment`,
  :ref:`annular_round`, :ref:`dpc_com`, :ref:`virtual_apertures`,
  :ref:`custom_apertures` and Import Preview

Under **Settings > Calculation Policy**, **Active** recalculates on every
change, including during a drag. **Reduced** waits for the drag to finish.
**Passive** updates only with **Update All Images** or when the detector mode
changes. Calculations run in the background. If a slider or annotation is
dragged faster than the images can be computed, Quant4D skips straight to
the latest position. The status bar shows a busy indicator after a quarter
of a second.

Below the toolbar are the mode's controls and the **real-space controls**
on one row (the ROI shape, the Frame X / Y fields for a point ROI, Invert and
the real-space mask window).  The window
keeps the same height in every mode; the Custom Detectors page scrolls when
its mask table grows.  Make the window taller to give the mode page more
room (the Custom Detectors tables grow); the real-space controls stay at the
bottom, and the height is kept across modes and imports.  Before a dataset is loaded the window shows **No
dataset loaded** with an **Import Data…** button.  The status bar at the
bottom summarises the loaded dataset (file, scan and pattern size, memory and
whether it is on the CPU or a GPU) and shows the progress of long
calculations.  Hover over any control for a short description.

**Menus.**  **File** has Import Data, **Open Recent** (the last ten datasets,
each reopened with the import settings it was imported with), Swap Dataset, Open with py4DSTEM
Reader, **Dataset Operations** (Swap Byte Order, Swap Diffraction X/Y and Swap
Real-space X/Y of the loaded data), the session commands (below) and the save
commands.  Swapping the diffraction axes of a square detector transposes the
beam alignment and every mask with them and asks, in Alignment mode, whether
the transmitted beam is still right: **Yes** goes back to the mode in use with
its masks transposed, **No** stays in Alignment as after a fresh import.  A
non-square detector goes straight to Alignment.  **Edit** has Undo and Redo (below).  **Settings** has
Preferences, **Dataset Info** (the Settings window's Info tab) and **Theme**.
**Window** shows any image window; **Show All Windows** shows those of the
current mode (the CoM/DPC images and colour wheel only in CoM and DPC).  The
window shortcuts are the same in the MATLAB version: Ctrl+1 diffraction pattern,
Ctrl+2 real-space image (add Shift for the mask), then Ctrl+3 CoM X, Ctrl+4 CoM Y,
Ctrl+5 iCoM, Ctrl+6 dCoM, Ctrl+7 \|CoM\| φ, Ctrl+8 \|CoM\|, Ctrl+9 CoM φ and Ctrl+0
the colour wheel.

**Sessions.**  **File > Save Session** writes the whole analysis to a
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

**Batch processing.**  **File > Batch Process** runs one analysis (the current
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

**Undo and redo.**  **Edit > Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z or Ctrl+Y)
step back and forth through changes of the calibration, the detector mode and
its settings, the custom detectors and the real-space ROI, up to 50 steps.  The
menu names what the step changes (e.g. *Undo Virtual Aperture*).  A drag is one
step, however long.  Display settings and window positions are not undone, and
the history starts again with each dataset.  In a text box, Ctrl+Z undoes the
typing first.

**Layouts.**  **Window > Layouts > Save Current Layout** keeps where every window
is, which image windows are open and whether the image windows are grouped into
tabs, under a name; choose the name in **Window > Layouts** to arrange the
windows that way again (also on another day: layouts are kept in Quant4D's
settings).  **Default** puts the main window at the top-left of its monitor, the Settings window beside it (tops aligned) and the image windows as at the first import.
**Delete Layout** removes one.

**Keyboard shortcuts.**  **Help > Keyboard Shortcuts** (Ctrl+/) lists every key, with a search
box.  On macOS, Cmd takes the place of Ctrl.

.. list-table::
   :header-rows: 1
   :widths: 22 48 30

   * - Keys
     - Action
     - Where
   * - Ctrl+O
     - Import Data
     - Any window
   * - Ctrl+Shift+O
     - Swap Dataset
     - Any window
   * - Ctrl+S / Ctrl+Shift+S
     - Save Images / Auto Save Images
     - Any window
   * - Ctrl+Q
     - Quit
     - Any window
   * - Ctrl+R / F5
     - Update All Images
     - Any window
   * - Ctrl+U / Ctrl+H
     - Show All Windows / Hide All Windows
     - Any window
   * - Ctrl+1 … Ctrl+0
     - Show an image window (see Menus above); Shift for the masks
     - Any window
   * - Ctrl+M
     - Custom Aperture Maths
     - Any window
   * - F1
     - Quant4D Help
     - Any window
   * - Ctrl+/
     - Keyboard Shortcuts
     - Any window
   * - Ctrl+Z
     - Undo (detector, calibration and ROI settings)
     - Any window
   * - Ctrl+Shift+Z / Ctrl+Y
     - Redo
     - Any window
   * - Ctrl++ / Ctrl+= and Ctrl+-
     - Zoom in and out (also the mouse wheel)
     - Image windows
   * - Home
     - Reset view
     - Image windows
   * - Ctrl+W
     - Close the window
     - Image windows
   * - Ctrl+F
     - FFT of Region on this image
     - Image windows
   * - Ctrl+L
     - Line Profile on this image
     - Image windows
   * - Delete
     - Delete the selected real-space ROI
     - Image windows
   * - \+ / = and - / _
     - Line profile one pixel wider / narrower
     - Image windows with a line profile
   * - Shift+drag
     - Snap a line-profile end to 45° steps
     - Image windows with a line profile
   * - Esc
     - Cancel drawing a polygon; close Import Data, Export Data, line profile and FFT windows
     - Those windows

**Theme.**  Settings > Theme > **Match System**, **Light** or **Dark**.
Match System (the default) follows the operating system's light or dark mode
when Quant4D starts (Windows, macOS and GNOME).  The choice applies at once
and is kept for next time.  Image windows keep a black surround in both
themes, as in exported images.  The ``QUANT4D_THEME`` environment variable
(``light``, ``dark`` or ``system``) overrides the saved choice.

Import window
-------------

.. image:: ../_static/import_window.png
    :align: right
    :width: 306
    :class: no-scaled-link

Opened via the Import button.  The preview panel appears once a valid file
path is chosen; the Preview window and the Settings window (for the preview's
brightness, contrast and gamma) appear once a frame is shown, with a position
button or the frame fields.  Lets you:

- Browse for a dataset file (DM4, DM3, raw binary, HDF5, MRC, Medipix), or
  drop one onto any Quant4D window (see below)
- Set real-space and diffraction-pattern dimensions
- Choose a partial frame or pixel sub-range
- Choose **Physical Memory** (read into memory; integer data stay integers, so
  a 16-bit dataset takes half the memory of 32-bit floats) or **Virtual
  Mapping** (the file is mapped, not read: a dataset larger than the memory can
  be opened, at the cost of reading from disk for every new image; offered for
  any whole dataset stored at an offset, including frame headers/footers such as
  EMPAD v1, integer data and either byte order, but not for a partial import
  or a compressed HDF5 dataset).  A mapped file is never written to, so **Set
  NaNs to 0** needs Physical Memory.
- Say how the file stores its axes with **Axis ordering**, fastest first:
  (kₓ kᵧ rₓ rᵧ) is the usual layout, one pattern after another; the other three
  read files written with the pixels or the scan in the other order.  A frame
  header and footer exist only where frames follow each other, and a reordered
  dataset is read into memory.  The file type itself (EMPAD, Medipix, MRC,
  DM3/DM4, HDF5 or custom) is taken from the extension and size.
- Estimate memory requirements before loading
- Enable GPU loading when a compatible device is present
- Set the **Accelerating Voltage** (kV, default 300), used to convert a
  detector calibration in Å⁻¹ to mrad
- Set the **Scan Step** of the file (pm, Å, nm or µm; ``px`` means
  uncalibrated).  Partial import multiplies it by the sampling step (cropping
  leaves it unchanged).  A new file fills it in when it carries a scan
  calibration, and starts at ``px`` otherwise:

  - **py4DSTEM / Quant4D EMD**: ``R_pixel_size``;
  - **DM3/DM4**: the calibration of the 3rd dimension (the scan's X; a
    different Y step is noted).  The microscope voltage also fills the
    **Accelerating Voltage**, and the detector calibration (1st dimension) sets
    the diffraction scale after import: mrad (or rad) directly, ``1/nm`` and
    Å⁻¹ converted at the Accelerating Voltage, scaled by binning.  The DM
    origin is not used: auto-alignment finds the beam centre and disk radius,
    and the convergence angle follows as scale × radius.  With angles shown to
    0.01 mrad the scale matches the file to about 0.1 % for angles of 5 mrad
    and more;
  - **MRC** files carry no scan step and stay uncalibrated (``px``).

**Drag and drop.**  Drop a dataset file on any Quant4D window (main,
Import, Settings, Save/Export or an image window) to open it in the Import
window, exactly as if it had been picked with **Browse…**: the file type is
chosen from the extension and the dimensions are read from the file.  Nothing
is loaded until you press **Import Data**.  ``.h5``, ``.hdf5`` and ``.emd``
open as HDF5, so a py4DSTEM file selects its 4-D ``DataCube``.  If several
files are dropped, only the first is opened (the import notes say so).
Folders are not accepted, and drops are ignored while an import is running.

.. note::

   On Windows, a program started as Administrator (for example from an
   elevated Anaconda Prompt) cannot receive drops from Explorer: the cursor
   shows a no-entry sign.  Start Quant4D from a normal prompt; it prints a
   warning on the console when it runs elevated.  Set
   ``QUANT4D_DEBUG_DROP=1`` before starting it to print every drag event it
   sees.

**py4DSTEM files.**  An EMD 1.0 file written by py4DSTEM (0.14.1 or later) or by
Quant4D's py4DSTEM export opens as HDF5 with its 4-D ``DataCube`` selected,
and the file notes list its calibration.  After import, in Alignment mode,
the calibration sets the transmitted beam:

- the beam centre is py4DSTEM's mean origin (``qx0_mean``, ``qy0_mean``;
  py4DSTEM's ``qx0`` is Quant4D's **y**).  If the origin varies over the
  scan the notes say by how much; Quant4D uses the mean;
- a detector pixel size in mrad is used as the diffraction scale.  A size in
  Å⁻¹ (py4DSTEM's ``A^-1``) is converted at the **Accelerating Voltage**:
  θ = λk (small angles; py4DSTEM's k has no 2π), with the relativistic
  wavelength λ = hc / √(E(E + 2mc²)) (1.9687 pm at 300 kV, 2.5079 pm at
  200 kV).  The notes show the converted value and follow the field; a file
  exported by Quant4D fills the field with the voltage it recorded;
- the convergence semi-angle sets the angle;
- the scan step (py4DSTEM's ``R_pixel_size``) fills the **Scan Step** field.

With the centre, the scale and the angle all given, the disk radius follows
(angle / scale) and no auto-alignment is run.  Otherwise auto-alignment fits
the disk first and the file's values are applied on top.  Partial import and
binning are taken into account.  The scale is angle / radius with both
fields shown to 0.01, so it matches the file to about 0.1 %.  Picking another
dataset of the file (an embedded image) imports it without the calibration.

**Open with py4DSTEM Reader...** (File menu, shown only when py4DSTEM is
installed) reads a file with ``py4DSTEM.read`` and loads its first 4-D
DataCube with its calibration.  Use it for legacy py4DSTEM files (0.12 and
earlier) and anything else py4DSTEM reads; EMD 1.0 files also open through
the Import window without py4DSTEM.  The whole dataset is loaded (no partial
import).

**From Python.**  ``quant4d.show`` opens Quant4D with a py4DSTEM DataCube
(or any 4-D array ``(ry, rx, py, px)``) already loaded, calibration
included::

    import py4DSTEM, quant4d
    datacube = py4DSTEM.read("scan.h5")
    win = quant4d.show(datacube)          # kV=200 to convert an Å⁻¹ calibration

In a script ``show`` runs until Quant4D is closed; in a notebook run
``%gui qt`` first and it returns at once (or pass ``block=False``).  Closing
the window closes Quant4D's windows without ending the Python session.
Results (calibration, images, detectors) can be read back into the notebook:
see :ref:`notebook`.

Preview window
--------------

.. image:: ../_static/import_preview.png
    :align: center
    :class: no-scaled-link

Once a file is chosen in the Import window and before **Import Data** is
clicked, individual frames of the dataset can be viewed to check that the file
parameters are right.  If the header, footer, offset or data type are wrong,
frames display incorrectly, especially further into the dataset.  Buttons
for the corners, edges and centre of the scan select a frame, or type any probe
position.  Image statistics update, and the Settings window offers the preview's
brightness, contrast and gamma.  The main window is in **Import Preview** mode
meanwhile (greyed out in the mode list, and removed from it once data is
loaded).

Settings window
---------------

Contains the Display, Windows and Info tabs (it does not shrink below 600 px
tall, so its controls are never squeezed):

.. list-table::
   :widths: 33 33 34

   * - .. image:: ../_static/settings_display_tab.png
          :width: 100%
          :class: no-scaled-link
     - .. image:: ../_static/settings_windows_tab.png
          :width: 100%
          :class: no-scaled-link
     - .. image:: ../_static/settings_info_tab.png
          :width: 100%
          :class: no-scaled-link
   * - **Display** tab
     - **Windows** tab
     - **Info** tab

- **Display** — image selection (and lock), colour map, histogram, brightness,
  contrast, gamma and mask opacity.  Each slider's button resets it (the mask
  button sets the opacity to 0 %; the mask windows open from the Show
  buttons).  On the histogram, the shaded box is the display range: drag a
  round handle (or its edge) to move one limit, drag inside the box to shift
  both; the cursor shows which.  The yellow handle on the gamma curve sets
  gamma: drag it up or down.  The sliders and the image follow while you
  drag.  The axis extends a little past the image's range so the default
  limits can be grabbed
- **Windows** — a button for each image window, grouped by space (it is
  highlighted while that window is open; clicking it opens the window, and
  clicking it again closes it), and the vector-field overlay;
  the iCoM/dCoM bandpass filter (CoM and DPC modes only); and per space, window size and orientation
  (axis directions, reversal, rotation, size), **Scale bar**, **Group into
  tabs** (see `Image windows`_) and the calibration.  The **Diffraction** /
  **Real-space** switch picks which space these settings apply to:

  - **Diffraction**: **Scale**, the same value as the main window's mrad/px,
    shown in mrad/px or 1/Å/px (at the accelerating voltage) — changing either
    recalculates the convergence angle, every detector value shown in mrad, the
    scale bars and the export calibration.  ``px`` shows every detector value
    (radii, angles, custom-mask coordinates) and the scale bar in pixels; the
    calibration is kept for when you switch back
  - **Real-space**: **Scan Step** of the loaded data (the file's step × the
    import sampling), editable after import; export multiplies it by the
    export sampling; choosing ``px`` returns to uncalibrated

- **Info** — dataset information, including both scan steps (e.g.
  ``Scan Step: 0.5 nm (file 0.25 nm × sampling 2)``).

- **Math** — formula for custom-detector Math masks (shown in Custom Detectors
  mode while a Math mask exists)

The options of the former **Misc** tab moved to where they are used: the
calculation policy to the main window's Settings menu, the detector coordinate options
(polar/Cartesian, relative/absolute) to the Custom Detectors page, and the
byte-order and X/Y swaps to File > Dataset Operations.

Variables
^^^^^^^^^

.. image:: ../_static/settings_variables_window.png
   :align: right
   :width: 380px
   :class: no-scaled-link

**Debug > Show all variables** adds a **Variables** tab to the Settings window,
listing the dataset parameters and the application's settings.  The Debug menu
only appears when Quant4D is started with ``quant4d --debug``.  In the MATLAB
version the same tool opens as a separate **Variables** window beside Settings.

The tab shows a tree of the application's variables above a table of the value
of the selected one.  Top-level nodes are the main groups of the running
application, and each node's name is the path to that variable, so a value
seen here can be read back from a script or notebook with the same name.  The
values are read-only.

Image windows
-------------

.. image:: ../_static/image_windows.png
    :align: center
    :width: 80%
    :class: no-scaled-link

Each analysis mode opens a set of image windows (diffraction pattern,
real-space image, CoM channels, etc.).  The image fills the window; a toolbar
along the bottom holds Home, Back, Forward, Pan and Zoom (after the
**Pattern** list in the diffraction window) and, on the right, the pixel
under the cursor.  After the first import they open at the top of the
screen, right of the Settings window: the diffraction-space windows in one
column, the real-space windows in the next (overlapping it on a narrow
screen).  In each column the diffraction pattern or real-space image sits at
the corner and the other windows are staggered behind it, a title bar's height
apart, so they can all be seen and picked.  The mask windows open just below
their image (the diffraction mask below the diffraction pattern, the
real-space mask below the real-space image), whenever they are opened.  Later
imports leave the other windows where you put them.  Entering CoM/DPC brings the real-space image up last, on top.

**Window size** (Settings > Windows, W and H) is the display area: the image
canvas itself, with the toolbar added below it.
Entering the data's size (or a multiple with the same aspect ratio) and
pressing **Set** makes the image fill the window with no black bars; resizing
a window by hand shows its display area in the fields.

- **Scale bar**: bottom right, a round length (1, 2 or 5 × 10ⁿ) of about a
  fifth of the window, recomputed as you zoom, resize or rotate the view and
  in annotated PNGs at any DPI.  Real-space windows use the scan step
  (Settings > Windows > Real-space), relabelled in pm, nm, µm or mm as the
  length needs; pixels while the step is not set.  Diffraction windows use
  mrad once the transmitted beam is set (or a file calibrated it) and the
  detector coordinates are in mrad (Settings > Windows > Diffraction); pixels
  otherwise.  Turn each on or off in Settings > Windows > Diffraction /
  Real-space.
- **Group into tabs** (Settings > Windows > Diffraction / Real-space; off at
  start): collects that space's open windows into one window with a tab each:
  the diffraction pattern or real-space image first, then its mask, then the
  others.  The image keeps its size (and so its aspect ratio), and the window
  is kept on screen.  The Window menu, the Show buttons and mode changes add and remove tabs;
  choosing a tab selects its image on the Display tab (unless locked).  Drag
  a tab out of the bar, double-click it, or right-click > Float in its own
  window to tear it off; closing a torn-off window returns it to the tabs.
  Untick to float every window again where it was.
- **Cursor readout** (right of the toolbar): the pixel under the cursor and
  its raw value (``x=12, y=8  1.23e+04``).  The diffraction window has no
  navigation buttons or readout, only its **Pattern** list (sum, mean, max,
  min, std, sqrt, ln, log10: how the patterns of the real-space ROI are
  combined, the per-pixel statistic over the ROI's frames); the mouse wheel and
  keys zoom and pan it.  For a point ROI (one frame) mean, max, min and std are
  greyed out
  and sum shows the frame itself; the choice made before comes back with a
  larger ROI.

- **Pan**: drag the image (anywhere that is not an annotation) when zoomed in.
- **Zoom**: the mouse wheel zooms about the cursor; ``Ctrl++`` (or ``Ctrl+=``)
  and ``Ctrl+-`` zoom about the centre of the view, as in Digital Micrograph;
  ``Home`` (or the toolbar's Home, or right-click > **Reset View**) shows the
  whole image again.  Views never extend past the image.  The plain ``+`` and
  ``-`` keys (also ``=`` and ``_``) are not zoom keys: they change the width of
  the window's line profile (see :ref:`line-profile`).
- **One view per space**: zooming or panning one diffraction-space image applies
  the same view to the other (pattern and mask); likewise for all real-space
  images (image, mask, CoM/DPC images).
- **Histogram**: double-click the histogram in Settings → Display to reset the
  brightness, contrast and gamma of the selected image.

.. note::
   Full screenshot walkthroughs will be added in a future documentation update.

.. _line-profile:

Line profile
------------

The intensity along a line on any image (diffraction pattern, real-space
image, CoM/DPC images, masks).

1. Right-click the image and choose **Line Profile** (or press **Ctrl+L**, Cmd+L on macOS); the cursor becomes a
   cross.
2. Drag on the image to draw the line (a plain click makes a horizontal line
   of a default length).  The **Line profile** window opens with the profile.
3. The profile is the mean across the line's *width* against distance along
   it.  It follows the line as you move it and the image as it changes (a new
   detector, a different diffraction pattern).  It is taken from the image
   data, not the brightness, contrast and gamma of the display.

Controls, as in Digital Micrograph:

- **Select** the line by clicking it (it turns yellow); clicking elsewhere on
  the image deselects it.
- ``+`` and ``-`` change the width by one pixel, **only while the line is
  selected** (otherwise they do nothing).  There is no upper limit; once the
  band runs off the image the missing pixels count as zero, so the contrast
  can look odd.  The width box in the profile window does the same.  The band
  is drawn shaded around the line once it is wider than one pixel.
- Drag an end to move it; hold **Shift** to snap the line to multiples of 45°
  (0°, 45°, 90°, ...).  Dragging the line or its band moves the whole line, and
  Shift then has no effect.  The line is never shorter than one pixel (its
  profile is then a single value).
- Distance is in the calibrated units (nm for real space, mrad for the
  diffraction pattern, when the dataset has a scale); untick **Calibrated** in
  the profile window for pixels.  Without a calibration the box is greyed and
  the distance is in pixels.
- **Copy** puts the profile on the clipboard (tab-separated, ready for a
  spreadsheet); **CSV...** and **NPY...** save it (the CSV starts with comment
  lines giving the line's end points and width; the NumPy file is an N × 2
  array of distance and intensity, in the units on screen).
- The arrow points in the direction of increasing profile distance. Click the
  line and press **Delete**, or close the profile window, to remove it. Drawing
  a new line replaces the previous one on that image. The line turns with the image when the
  view is flipped or rotated (Settings > Windows).  The tool is not available
  on the line plot for a one-probe-position-wide real-space image. The arrow
  on that plot's horizontal axis points toward increasing scan position.

.. note::
   When a real-space ROI or another annotation lies under the first press of a
   line, that annotation also reacts; start the line away from them.

.. _fft-tool:

FFT of a region
---------------

The 2-D Fourier transform of a rectangle on any image: the periodicities of a
real-space image (lattice fringes, moiré) or of a diffraction pattern.

1. Right-click the image and choose **FFT of Region**, or press **Ctrl+F** (Cmd+F on macOS) in the image window.
2. Drag a rectangle on the image (a click makes a default square, half the
   short side of the image, at least 8 pixels).  The **FFT** window opens.
3. Move the rectangle (drag inside it), resize it (drag a corner) or **rotate**
   it (drag just outside a corner), as the real-space ROI rectangles: the FFT
   follows live, and follows the image when it changes.  The region is never
   smaller than 8 × 8 pixels.  It is a separate rectangle from the real-space
   ROI, so it never changes the diffraction pattern.

What is shown:

- The FFT is of the image data, not the brightness, contrast and gamma of the
  display.  A Hann window is applied before the transform, so that the streaks
  from the region's edges do not hide the rest (untick **Window** to leave it
  out); tick **Subtract mean** to remove the zero-frequency spot as well.
- A rotated rectangle is cut out along its own axes, so its FFT is drawn in the
  rectangle's frame.  A region that runs off the image is padded with zeros.
- Linear modulus (the default), **Log** modulus, or **Phase (colour)**: the hue is the
  phase and the brightness the modulus.  The shown values are clipped at the
  **Clip %** percentiles (1 % and 99 % by default), which set black and white.
- **Bin** combines n × n pixels of the FFT (their mean, or the maximum) to
  bring weak spots up; the array saved with **NPY...** is not binned.
- The axes are in the true aspect: a rectangle that is not square gives
  frequency pixels that are not square.  They are in the reciprocal of the
  image's calibration: 1/nm (or the scan step's other unit) for a real-space
  image; 1/mrad for a diffraction pattern, or Å when the diffraction scale is
  shown in 1/Å.  Untick **Calibrated** for cycles per pixel.  An image without
  a calibration is in cycles per pixel, and the window links to where the
  calibration is set (the scan step, or the diffraction scale).
- The wheel zooms, a drag pans and a double-click shows the whole FFT again;
  the zoom is kept while the region moves.
- Click in the FFT for the frequency, the spacing ``d = 1/|k|`` and the angle of
  that point (angle from the kx axis, measured towards ky, which points down
  as in the image).
- **PNG...** saves the picture, **NPY...** the complex FFT (zero frequency at
  the centre, index ``(ny // 2, nx // 2)``).
- Closing the FFT window removes the rectangle; there is one region per image
  window (drawing another replaces it), alongside a line profile on the same
  image.

.. _measure-tools:

Measure and region statistics
-----------------------------

Two more tools in an image's right-click menu.  Each draws its own line or
rectangle, separate from the real-space ROI, and opens a small window with a
table; **Copy** puts the table on the clipboard (tab-separated, for a
spreadsheet), **CSV...** saves it.  Closing the window removes the line or
rectangle; there is one of each per image window.

**Measure**: drag a line on the image (a click makes a horizontal line of a
default length).  The window gives the end points, Δx and Δy and the length in
pixels, and once the image is calibrated the length and Δx, Δy in its units
(nm, mrad, …), and the direction (degrees from +x towards +y, which points
down as in the image).  On a diffraction pattern in mrad it also gives the
lattice spacing ``d = λ/θ`` whose reflection lies that far from the centre
(λ from the accelerating voltage).  Drag an end to move it; **Shift** snaps the
line to multiples of 45°.

**Region Statistics**: drag a rectangle (a click makes a default square).  Move,
resize or rotate it as the FFT region.  The window gives its centre, size and
rotation, the number of pixels whose centres are inside, the area in
calibrated units, and the sum, mean, standard deviation (N − 1), median,
minimum and maximum of the image there (pixels that are not finite are left
out).  The values follow the rectangle and the image.  They are of the image
data, not of the display's brightness, contrast and gamma.

Window icons
------------

Each window's title bar and taskbar entry show what it holds, so its entry can
be found among many open image windows.  The app icon (the main window and
Quant4D's taskbar button) is a Q drawn as a diffraction disc, with "4D" in the
disc; at title-bar size it is the plain disc.

.. |app| image:: ../../src/quant4d/gui/appicons/app.svg
   :width: 32px
.. |appsmall| image:: ../../src/quant4d/gui/appicons/app-small.svg
   :width: 32px
.. |diffraction| image:: ../../src/quant4d/gui/appicons/diffraction.svg
   :width: 32px
.. |realspace| image:: ../../src/quant4d/gui/appicons/realspace.svg
   :width: 32px
.. |mask| image:: ../../src/quant4d/gui/appicons/mask.svg
   :width: 32px
.. |com| image:: ../../src/quant4d/gui/appicons/com.svg
   :width: 32px
.. |settings| image:: ../../src/quant4d/gui/appicons/settings.svg
   :width: 32px
.. |import| image:: ../../src/quant4d/gui/appicons/import.svg
   :width: 32px
.. |export| image:: ../../src/quant4d/gui/appicons/export.svg
   :width: 32px

.. list-table::
   :header-rows: 1
   :widths: 12 88

   * - Icon
     - Windows
   * - |app| |appsmall|
     - Quant4D (the main window); the plain disc at 24 px and smaller
   * - |diffraction|
     - Diffraction pattern, Preview, and the diffraction window group
   * - |realspace|
     - Real-space image and the real-space window group
   * - |mask|
     - Diffraction mask and real-space mask
   * - |com|
     - CoM and DPC images (iCoM, dCoM, CoM X/Y, magnitude, phase) and the colour wheel
   * - |settings|
     - Settings
   * - |import|
     - Import Data
   * - |export|
     - Export Data (save images, export datasets)

Export Data window
------------------

.. image:: ../_static/export_window.png
    :align: center
    :class: no-scaled-link

Opened by **Save Images** (Ctrl+S); Esc closes it, as it does the Import Data
window.  See :ref:`export` for full details.
