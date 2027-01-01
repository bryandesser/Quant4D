Changelog
=========

Unreleased
----------

- **Example notebooks** (:ref:`examples`): five complete workflows on simulated data, for
  atomic resolution, strain and ptychography with py4DSTEM, custom detectors, and magnetic fields.
- **Batch runs and sessions on raw files the size of an EMPAD file.**  An EMPAD file has no header
  and is known by its size.  A ``.raw`` file of another detector can have such a size too, for
  example 128 × 128 pixels of uint16 with an even number of patterns.  With a session of *another*
  file, 1.7.0 read it as EMPAD float32, with half the scan, and the results were wrong without
  an error (the log said ``this file has scan …``).  It now keeps the session's layout when
  that gives exactly the size of the file.
- ``quant4d.batch`` on a screen no longer asks "Are you sure you want to quit?" at the end of the run.
  Answering Yes ended the Python session or notebook kernel it was called from.
- Linux with X11: Quant4D crashed when its first window opened with PyQt5 5.15.13.
- **Notebooks**: opening Quant4D no longer changes matplotlib's backend, so figures made after
  ``quant4d.show`` are still shown in the notebook.

1.7.0 (2026-12-31)
------------------

Matches the MATLAB version 3.9.

- **Results change: iCoM/iDPC.**  The scan is integrated together with its mirror
  images, so an image whose opposite edges differ is no longer bent, and a
  background is subtracted from CoM X and Y first: **Plane** (default; removes
  descan), **Mean** or **None** (Settings, below the bandpass filter).  The CoM and
  dCoM images are of the field as measured.  Sessions keep the choice
  (``icom_background``); those saved by an earlier version open with Plane.
  In scripts, ``quant4d.callbacks.compute.integrate_field`` uses the mirror images too
  (``boundary="periodic"`` gives the earlier result) and subtracts a background only when
  asked (``background="plane"``).
- **Results change: Auto scan direction** ignores descan, and of the two directions 180° apart
  takes the one with bright atoms in iCoM.  This assumes a thin, atomically resolved
  specimen; the panel says when the sign was assumed or is ambiguous, and **+180°**
  changes it.  Scans with fewer than 3 positions along an axis can enter CoM and
  DPC (they raised an error); their direction is set by hand.
- **Sessions and batch runs on other files.**  A DM3/DM4, HDF5/EMD, MRC, MIB or
  EMPAD file opened with another file's session keeps the data offset, type, byte
  order, sizes, voltage and scan step of its own header.  Only the choices made in
  the Import window come from the session, and the scan size where the header gives
  only the number of frames.  Raw files are read as the session says.
  Earlier versions used the session's values for files with a header too, so results they
  made this way can be wrong, and they stored those values with the file: run such batches
  again from the original session, do not reuse the ``.q4d.json`` files they wrote, and
  choose **File > Open Recent > Clear Recent** before importing those files again.
  The iCoM/dCoM bandpass filter keeps its spatial frequencies on a scan of another
  size, and the batch log says when the session's image is not in a file.
- **Batch** no longer overwrites results of datasets that share a name
  (``<folder>_<file>``, then a number), nor the datasets or the session file.
- **Images follow the data.**  They are computed again after a change of scale or
  byte order and after NaNs are set to 0.  Math masks follow the masks they use.
- **Unexpected errors**: the analysis is also saved when one is reported (File > Restore
  Autosaved Session), and an error during a batch run goes into its log.
  An error in a window opened with ``quant4d.show`` from a script is reported too; it
  ended Python before.
- **Swap Diffraction X/Y** on a square detector transposes the patterns.  Before, only
  the beam centre and the masks moved, so they no longer matched the pattern.
  A dataset opened with Virtual Mapping has to be imported into Physical Memory for this.
  The undo history starts again after it.
  Sessions remember the swap; sessions saved after such a swap by an earlier version
  have transposed detectors without saying so: align the beam and place the detectors
  again.
- **Detector radii** no longer drift when the scale is edited or the beam is moved in
  many small steps, and Swap Dataset keeps them with a ring width set by hand.
  An outer radius at its maximum stays there when the beam, the scale or the Annular
  Integration Step is changed; before, the outermost pixels could be left out.
- An image of a single probe position no longer raises an error.
- **Auto-align** finds discs with a radius of up to half the detector, and says so when no
  disc stands out.  For a disc with a radius above a quarter of the detector it set a
  smaller circle, off its centre: check the beam of such datasets, also in saved
  sessions, and align them again if it is wrong.
- Quant4D no longer changes the working directory when a file is opened.

1.6.0 (2026-12-28)
------------------

- **Results change: annular and CoM detectors end at the drawn outer circle.**  They
  also counted the pixels up to one Annular Integration Step beyond it, so BF, ABF and
  ADF values were too high, and detectors that share a radius overlapped.  To reproduce
  an earlier image, make the outer radius one step larger.  DPC images do not change, but
  their mask is now shown as it is used.  For CoM, set the outer radius slightly larger than
  the beam.  Saved sessions keep their radii, so their annular and CoM values change too.
- The inner and outer radius stay at least one step apart, and the outermost pixels can
  be selected.
- An image label with an absurd width, such as ``{image:99999999999}``, is left as typed.  On a
  computer with a lot of memory it filled about 100 GB.

1.5.0 (2026-12-27)
------------------

- **Snap to Disk.**  Right-click a custom **Circle**, either draggable aperture
  of a **Grid**, or the aperture in **Virtual Aperture** mode, to centre it on the
  diffraction disk under it, even one that is far weaker than the transmitted beam or unevenly bright.  Nothing
  moves if no disk is found.
- **Fit Lattice.**  Right-click a draggable aperture of a **Grid** to fit the grid to
  all the diffraction disks that can be seen, from two roughly placed apertures.  The status
  bar gives the two spacings and the angle between them.
- **Picking the beam.**  A double-click in Alignment mode fits the disk that was
  clicked, so weak disks are found too.  The centre can differ slightly from
  before.
- **Typing slips in the tables.**  Something that is not a number (``,7`` for
  ``.7``, or nothing) typed as the radius of a custom mask closed the program.
  Such an entry is now put back and the status bar says why, also in the mask
  weights and the vertices of a real-space polygon.  Editing one number of a mask
  no longer rounds its others to the four digits shown.
- **Unexpected errors** no longer close the program: a window says what happened
  and the analysis can still be saved.
- **8-bit HDF5 datasets** can be imported (they raised an error).
- **Fixed crashes**: saving images under a name that is not allowed, at a DPI of 0,
  or with some label texts; saving a profile, FFT, measurement or region statistics
  where it cannot be written (such as a file open in Excel); importing a folder, a
  bare file name, an empty ``.dm3``/``.dm4`` or an HDF5 file without a usable
  dataset; opening a ``.json`` that is not a session; and a very deeply nested mask
  formula.

1.4.0 (2026-12-24)
------------------

- **PyQt5 5.15.12 is excluded.**  That release (2026-12-22) crashes as soon as an
  application starts.  If Quant4D stops at startup, install 5.15.11:
  ``pip install PyQt5==5.15.11``.
- **Units in the tool windows (2026-12-23).**  The line profile, FFT, Measure and
  Region Statistics windows write Å and µm (they showed ``A`` and ``um``), also
  in what they copy and in the column names of their CSV files.
- **Feedback fixes (2026-12-23, second round).**  Ctrl+M arms **Measure** on
  the focused image (Custom Aperture Maths no longer has a key) and Ctrl+Home is
  **Window > Layouts > Default**, from any window.  Opening the Import window
  hides the mask windows too.  A point ROI's **Edit** X and Y fields keep to the
  scan.  The annular integration step finds round steps again when the shown
  scale is rounded (α = 12 mrad on a 7.37 px beam: 2 mrad, not 12/7).
  Opening a session with a real-space ROI from a file allows **Invert**.
  **Home** in a line profile or FFT window shows the whole plot; **Delete** in a
  line profile, FFT, Measure or Region Statistics window closes it and removes
  its line or rectangle.  The arrow keys move a polygon ROI (they raised an
  error).
- **Dfrn is now Diffraction everywhere** (breaking): the diffraction windows
  are ``Diffraction`` and ``DiffractionMask`` in the code, ``win.image(...)``,
  sessions, layouts, figure panels, batch output (``<file>_Diffraction.tif``)
  and saved file names, as in the MATLAB version.  Sessions and layouts saved
  with the old names are not translated.
- **Docs.**  *Launching the application* (after Installation): ``quant4d``,
  ``python -m quant4d``, ``--debug``, ``--help``, ``--version``, batch mode and
  its options, and the environment variables.  *Sessions, layouts and batch
  processing* gathers sessions (with what a session file holds and where the
  autosave is), recent files, undo, layouts and batch processing.
- **Feedback fixes (2026-12-22).**
  The diffraction window's toolbar has only the Pattern list and the cursor
  readout (its navigation buttons went; the mouse wheel and keys still zoom
  and pan).
  **median** is gone from the Pattern list: on a 128 × 128 × 256 × 256 dataset
  it took about 24 s.  Clicking into a number field selects its value.  Delete
  removes the selected custom mask; Ctrl+W closes the Settings, Import, Save,
  Keyboard Shortcuts and tool windows.  The status bar names a file as soon as
  its import starts, and an import closes the line profiles, FFTs and
  measurements (Hide All and the Import window hide them).  Both Grid
  apertures show the grab cursor.  Vector-field arrows keep their size when
  zoomed.  Mask shading follows annotations while they are dragged, and the
  virtual aperture's controls update it.  Closing an FFT removes its
  rectangle at once.  Save Figure Panel starts in the chosen format and
  takes the images in the order they are clicked in the Save list (each shows
  its panel letter).  The Save and Import windows
  open whole on the main window's screen.  Opening a session made on another
  import of the same file (another size or part) imports it again.  File >
  Open Session, Open Recent and Layouts work before any import.  No dead "?"
  button on dialogs, no debug menu entry, and Bandpass masks grey out flip
  and transpose.  Swap Diffraction X/Y on a square detector transposes the
  alignment and masks and asks whether the beam is still right (a non-square
  detector goes to Alignment).  Arrow keys move the annotation last clicked
  (one pixel, ten with Shift); Shift while rotating an ROI turns it in 45°
  steps; a point ROI sits on whole pixels.  Show All Windows is Ctrl+U
  (Ctrl+A was taken back for select-all).  The FFT and line-profile plots zoom
  with the wheel, pan with a drag and show everything again on a double-click.
  The annular integration step is fitted so a whole number of steps reaches the
  transmitted beam's edge, preferring a round step (0.1, 0.25, 0.5 mrad, ...)
  when one divides α.  The wheel steps the numbers in the custom mask
  coordinate table.  The FFT window starts linear with the mean kept, is
  calibrated for a diffraction pattern too (1/mrad, or Å with the scale in 1/Å)
  and links to the calibration when there is none.  dCoM is the Fourier
  divergence, the operator iCoM's integration inverts, so dCoM = ∇²(iCoM)
  (it was central differences, which damp fine detail and treat the scan's
  edges differently).  The API reference drops the deprecated ``allFunctions`` and
  ``displayCallbacks`` shims and documents sessions, layouts and recent files.
- **File > Open Session** no longer moves the windows. It still shows and hides
  them as the session did; **Window > Layouts** puts them in place.
- **Batch processing.**  **File > Batch Process**, ``quant4d batch`` on the
  command line and ``quant4d.batch(...)`` run a session's analysis over many
  datasets: each is imported with the session's settings, the beam is found
  again, and the chosen images, a session file per dataset and a CSV log are
  written.  A file that fails is skipped and logged.
- **Publication export.**  Annotated images can be PNG, SVG or PDF, with a
  scale bar, the colour wheel (CoM phase), an inset of the detector mask and a
  label from a template (``{mode} {inner}-{outer} {unit}, {voltage} kV``).
  **Save Figure Panel** tiles the selected images into one labelled figure
  with a shared scale bar.  Saved PNGs and TIFFs carry the analysis that made
  them (PNG text chunk ``Quant4D``, TIFF ImageDescription).
- **Measure** and **Region Statistics** in the image windows' right-click
  menu: a line's calibrated length, direction and (in mrad) lattice spacing;
  a rectangle's pixel count, area, sum, mean, std, median, min and max.  Both
  copy to the clipboard or save as CSV.
- The diffraction window's **Pattern** list adds **min**.
- **Sessions.**  **File > Save Session** / **Open Session** keep the whole
  analysis (calibration, detectors and masks, ROI, display, windows) in a
  ``.q4d.json`` file with the dataset's path and import settings; opening one
  imports the dataset if needed.  The MATLAB version uses the same files.  The
  analysis is autosaved every two minutes (**File > Restore Autosaved Session**).
- **Edit > Undo / Redo** (Ctrl+Z, Ctrl+Shift+Z) for the calibration, detector,
  mask and ROI settings, 50 steps.
- **Window > Layouts**: save the window arrangement under a name and return to
  it, or to the default arrangement.
- **File > Open Recent** lists the last ten datasets.  Opening one, or picking
  the same file again in the Import window, fills in the import settings it was
  imported with (axis ordering, offset, header and footer, data type, byte
  order, sizes, partial import, voltage and scan step), as long as the file has
  not changed since.  A file that no longer exists is greyed out.
- **Help > Keyboard Shortcuts** (Ctrl+/) lists every key, with a search box.
  The list is read from the menus, so it is always complete; the docs have the
  same table (Graphical User Interface > Main window).
- **Calibrated cursor readout.**  Beside the pixel and its value, the image
  windows show where the cursor is in physical units: on the diffraction
  pattern the scattering vector from the beam centre in mrad (x, y, length,
  direction) and the lattice spacing it corresponds to in Å; on real-space
  images the probe position in the scan step's unit.  The full text is in the
  readout's tooltip when a narrow window cuts it short.
- **Analysis state** (for developers): ``callbacks.state.capture`` and
  ``apply`` read and set the whole analysis (calibration, detector mode and
  geometry, real-space ROI, display, window layout) as versioned JSON, the same
  format MATLAB Quant4D reads and writes.  Sessions, undo and batch processing
  are built on it.

1.3.0 (2026-12-19)
------------------

Keyboard shortcuts, menu wording and several layouts now match the MATLAB
version (3.5); a real-space ROI editor; and a fix to reading py4DSTEM
calibrations.

- **Fixed: py4DSTEM calibration.**  Reading a py4DSTEM ``DataCube`` took
  ``probe_semiangle`` as the convergence semi-angle (a regression in 1.2.0).
  The angle now comes from ``convergence_semiangle_mrad`` and the transmitted
  disk's radius in pixels from ``probe_semiangle`` (or
  ``convergence_semiangle_pixels``), as py4DSTEM defines them.
- **Real-space ROI Edit panel.**  A flap in the main window sets the ROI's
  centre, size and angle and a polygon's vertices, in calibrated units with a
  link to the scan step; a summary line describes the current ROI.  Ellipse
  handles only resize.
- **Annular radii:** a typed radius recomputes the image at once (it lagged one
  edit behind).
- **Colormaps:** diffraction images default to inferno, and the Display tab's
  colormap list shows the selected image's colormap.
- **Import:** **Pixels** and **Frames** rows; the preview is binned as the import
  will be; flat file-picker buttons; no real-space controls in Import Preview;
  free memory is checked again just before importing; dataset sizes are
  computed in 64-bit integers, so large datasets no longer overflow on Windows.
- **Save Images** lists Diffraction.  Every button that stays on uses a faint
  accent; the DPC rotation handle sits off the outer ring; image statistics
  never wrap; the histogram has no outline; the scan step shows five decimals.

- **Import: axis ordering.**  A new **Axis ordering** list says how the file
  stores its axes, fastest first: (kₓ kᵧ rₓ rᵧ) is the usual layout (the
  pixels of one pattern, pattern after pattern); (kᵧ kₓ rᵧ rₓ), (rₓ rᵧ kₓ kᵧ) and
  (rᵧ rₓ kᵧ kₓ) read files written the other ways, raw or HDF5.  Frame header and
  footer apply only where frames are stored one after the other, and a
  reordered dataset is read into memory (not mapped).
- **Import: no file-type buttons.**  The type comes from the extension (and,
  for ``.raw``, the size); offset, header, footer, data type and byte order stay
  editable.  The size boxes are labelled kₓ, kᵧ, rₓ, rᵧ, the partial-import
  starts x₀, y₀, "bytes" sits inside the offset box, headings are left aligned,
  and a GPU is listed with its memory (``NVIDIA ... 8.0 GiB``).  The preview
  frame starts at 0.
- **Settings menu:** Calculation Policy is above Theme, a separator on each side.
  The toolbar's Preferences button is a state button: a faint green background
  while the Settings window is open, click again to close it.
- **Alignment** starts at a convergence semi-angle of 1 mrad (it was 12).
  The virtual aperture's mrad fields show three decimals.
- **Ellipse ROI** starts as a circle (it can still be stretched).  **Polygon
  ROI:** right-click its outline for **Add Vertex**, a vertex for **Delete
  Vertex**.
- **Line profile:** the bare + - = _ keys change the width whenever the window
  has a line profile (selected or not); Ctrl with the same keys still zooms.
- **Faster point ROI drag:** only the windows that are shown are repainted
  while it moves (about four times faster with all windows open).
- **Windows each mode opens.**  Center of Mass and DPC open the real-space,
  iCoM and dCoM images (no longer the phase/magnitude image); Custom Detectors
  opens the diffraction and real-space images (not the masks).  A window you
  showed or closed by hand (Window menu, Settings > Windows, its close button
  or Ctrl+W) stays that way when the mode changes.  Outside DPC mode the
  windows, buttons and labels say CoM / Center of Mass again.
- **Settings > Windows > Window size and orientation** is laid out as in MATLAB:
  the axis buttons (square, a faint green background while on) and the
  rotation, then W, H, **Set** and **Set all**, then the scale bar and tabs, then
  the scale or scan step.
- **Virtual aperture:** **Rotational symmetry** is left aligned.
- **Export Dataset:** the file name starts as ``<dataset>_export`` (a name you
  type is kept); the starts are labelled x₀, y₀; the rows of the diffraction
  and real-space boxes line up.
- **Save Images:** the annular angle boxes (Inner, Outer) are available only
  in Annular, CoM and DPC modes, where they apply.
- **Custom Detectors:** narrower mask buttons, so the page has no horizontal
  scroll bar.

- **Window shortcuts Ctrl+3 to Ctrl+9** follow the MATLAB order: CoM X, CoM Y,
  iCoM, dCoM, \|CoM\| φ, \|CoM\|, CoM φ.  The Center of Mass menu and the Settings >
  Windows buttons are in the same order.
- **F5** updates the images from every window, as Ctrl+R does.
- **Ctrl+F** (Cmd+F) in an image window starts **FFT of Region** on that image.
- **Menu wording:** no trailing ellipses; major words capitalised (Line Profile,
  FFT of Region, Reset View, Fix Aspect Ratio, Match System, ...).
- **Documentation:** new screenshots, the main window modes as tabs, the
  Preview window and the ROI Edit panel; a contributing guide, security policy
  and issue/pull request templates.
- **CI:** coverage is measured with py4DSTEM and CPU PyTorch on Linux and
  Windows and reported to Codecov.

1.2.0 (2026-12-16)
------------------

Windows that fit their contents at any display scale, a calmer toolbar, and
smaller fixes.

- **Window sizes follow the contents.**  The main, Settings, Import and Export
  Data windows open at the narrowest width their controls need at the running
  font and display scale, instead of a width drawn for one font.

  - Main: the real-space ROI row sets the width; the detector-mode selector is
    at the right end of the toolbar, a gap away from the Settings button.
  - Settings: the image-window buttons are one width, set by the widest
    (**Wheel**, icon and text), and no longer clip.
  - Import: the GPU box is short and a long GPU name is cut off in the box and
    shown in full in the drop-down list.
  - Export Data opens at its minimum width.

- **Fix: toolbar icons at 125-200 % display scaling.**  The matplotlib icons at
  the bottom of image windows shrank into a corner of their buttons.  They fill
  their buttons at every scale.
- **Fix: histogram log button** stays in the histogram's top-right corner
  instead of sliding out of view when the Settings window is narrow.
- **Import path field** is editable from first launch (paste a path), shows
  ``/path/to/dataset`` as a placeholder, and switches the rest of the window on
  when the path is a real file.
- **Calculation policy** (Active, Reduced, Passive) moved from the Settings
  window to **Settings > Calculation Policy**.
- **Delete a real-space ROI** by selecting it (click or drag) and pressing
  **Delete** in its image window, as well as from the right-click menu.
- **Line profile** shows an arrow for the direction of the line.
- **Debug:** the Debug menu and its shortcuts are only there with
  ``quant4d --debug``, which also prints operation timings, crash tracebacks and
  the display scale and font in use.
- **Dependencies:** ``py4dstem`` extra requires 0.14.3 or later (needed for EMD
  export round trips).

1.1.0 (2026-12-12)
------------------

Faster and leaner on large datasets, responsive while dragging, and two new
image tools: an FFT of a region and a line profile.

- **Fix: annular detector rings.**  Dragging the outer ring no longer moves the
  inner ring in by one ring each time (down to 0): the ring numbers were
  truncated from the drawn radii instead of rounded.  A ring handle that has
  been at radius 0 (CoM and DPC start there) now comes back out on its side
  instead of vanishing or jumping to a random side.

- **Faster and leaner on large datasets** (performance work, phase 1):

  - Changing the scan direction or Y flip in CoM and DPC mode, and the second
    pass of **Auto** (scan direction from the curl), no longer read the
    dataset again: the deflection field is kept and only turned.  A step that
    took one full pass over the data (seconds on a large CPU dataset) is now
    immediate.
  - The total-intensity image (Alignment mode) and the patterns of the whole
    scan are computed once per dataset instead of on every update.
  - Finding the transmitted beam no longer makes a full-size copy of the
    dataset (7x faster).
  - **Set NaNs to 0** works a block at a time: 10x faster, and it no longer
    needs extra memory the size of the dataset.
  - Lazily loaded (memory-mapped) integer or byte-swapped data is processed in
    small blocks: about 2x faster, with 32 MB instead of 512 MB of temporary
    memory.
  - Image display: about 6x faster normalisation of large images.
  - ``tests/manual/bench_perf.py`` times these operations and their memory use,
    and compares runs (``--json`` / ``--compare``).

- **Responsive while dragging** (phase 2): calculations on the dataset run in
  the background.  Dragging a virtual aperture, a custom mask, the CoM/DPC
  rings or segments, or a real-space ROI faster than the images can be computed
  skips the positions in between and shows the latest one; the windows never
  freeze while a large dataset is processed.
- **CoM radii without touching the data**: after the first CoM image of a beam
  centre, the centre of mass of every ring is kept (when it fits in 10% of the
  free memory), so changing the inner or outer CoM radius is immediate.
- **Integer data stay integers** (phase 3): 8- and 16-bit data (Medipix, MRC,
  DM) are held in memory in their own type instead of 32-bit floats: half
  (16-bit) or a quarter (8-bit) of the memory, at the same speed.  On the GPU
  they are kept as 32-bit floats (4-17x faster there), and in their own type
  only when that does not fit, which is still faster than the CPU.
  Binned integer data are widened to 32 bits so the sums cannot overflow.
  Exported datasets keep the integer type (they were 32-bit floats).
- Ring images for large detectors are built in blocks (at most 64 MB of
  weights at a time instead of about 380 MB for a 512 x 512 detector).
- **Virtual Mapping for more files**: datasets larger than the memory can now
  be mapped (not read) also with frame headers/footers (EMPAD v1), integer data
  and the other byte order, not only native floating-point data.
- **Faster import**: a whole raw/EMPAD/MRC/DM dataset is copied straight from
  the file (1.3-1.4x faster, no temporaries besides a 64 MB block), and the
  import progress bar shows how far it has got.  Compressed HDF5 datasets with
  chunks spanning several scan rows import about 6x faster (each chunk is
  decompressed once instead of once per frame).
- The pattern of a small real-space region uses the GPU copy of the dataset
  when there is one, and otherwise reads only the region's frames a block at a
  time (no copy of the region).
- When the GPU runs out of memory in one large calculation (many weight
  columns, e.g. the ring images of a large detector), the calculation is split
  into smaller parts instead of moving the dataset off the GPU.

- **FFT of a region** (right-click an image > FFT of region): drag a rectangle
  (it moves, resizes and rotates like the other rectangles) on a real-space image
  or a diffraction pattern and see its 2-D FFT live in its own window: log or
  linear modulus, or phase in colour; mean subtracted and Hann-windowed (both
  optional); clip percentiles, binning of the FFT; frequency, spacing and angle by
  clicking; PNG and ``.npy`` export.  See :ref:`fft-tool`.
- **Line profile** (right-click an image > Line profile): draw a line on any
  image and read the mean intensity along it in its own window, calibrated or in
  pixels, updating live.  ``+`` / ``-`` (line selected) change the width by one
  pixel, Shift snaps an end to 45° steps, and the profile can be copied or saved
  as CSV or ``.npy``.  See :ref:`line-profile`.
- **Zoom keys changed** to ``Ctrl++`` / ``Ctrl+=`` (zoom in) and ``Ctrl+-``
  (zoom out), as in Digital Micrograph.  The plain ``+`` and ``-`` keys no
  longer zoom; they are reserved for the line-profile width.  The mouse wheel,
  Home and the toolbar are unchanged.
- **App icon**: a Q drawn as a diffraction disc, with "4D" in the disc; at
  24 px and smaller (title bars, small taskbar buttons) the plain disc, where
  the letters would be unreadable.  On Windows, Quant4D gets its own taskbar
  button with this icon instead of Python's.
- **Window icons**: each window's title bar and taskbar entry show what it
  holds: diffraction (the diffraction pattern, the preview and their window
  group), real space, mask, CoM/DPC (all CoM and DPC images and the colour
  wheel), Settings, Import, and Save and Export.
- A Windows ``quant4d.ico`` ships in the package
  (``quant4d/gui/appicons``); ``tools/build_icons.py`` rebuilds it from the
  SVG masters.
- The Save / Export window is titled **Export Data** (it read "Form"), to
  match Import Data, and Esc closes it as it does Import Data.
- The docs use the app icon as their logo and browser-tab icon, and list the
  window icons (Graphical User Interface > Window icons); the README shows the
  app icon.
- **GPU setup**: when Quant4D finds an NVIDIA GPU but PyTorch is missing or
  is a CPU-only build (what pip installs on Windows), it shows the commands
  that install PyTorch's CUDA build, once per PyTorch version
  (``QUANT4D_NO_GPU_HINT=1`` turns it off).  ``uv pip install -e .[gpu]``
  installs the CUDA build by itself (``[tool.uv.sources]`` in
  ``pyproject.toml``).  The install docs give the CUDA 13.0 commands.

1.0.0 (2026-12-10)
------------------

The first stable release.  A redesigned interface: more compact, consistent and readable, with a dark
theme.  Every function is still there; some moved (listed below).

- **Look**: one style on every platform (Qt Fusion) with a single colour
  scheme; the accent is the yellow-green of a TEM phosphor screen.  Checked
  buttons, primary buttons (Import Data, Save Images) and section headings are
  styled consistently, and status colours (green / amber / red) meet WCAG AA
  contrast.  High-DPI displays are scaled.
- **Dark theme**: Settings > Theme > Match system, Light or Dark, kept for next
  time; Match system follows Windows, macOS or GNOME.  ``QUANT4D_THEME``
  (``light``, ``dark``, ``system``) overrides it.  Image windows keep a black
  surround in both themes.
- **Icons**: a vector icon set (Phosphor and Material Design Icons, through
  QtAwesome) replaces the PNG icons and follows the theme.  New dependency:
  ``qtawesome>=1.3``.
- **Rotate cursor**: just outside a rectangle's or polygon's corner, a curved
  double arrow wrapped round that corner (it turns with the shape while you
  drag), drawn sharp at any display scaling.
- **Main window**: the detector mode list and the calculation policy are in
  the toolbar; the window keeps one height in every mode (the Custom
  Detectors page scrolls); a status bar summarises the loaded dataset and
  holds the progress bar; before a dataset is loaded the window offers
  **Import Data…** (or a dropped file).  The annular step moved next to the
  other calibration controls on the Alignment page.  The Import Preview
  position buttons show where in the scan each previewed frame is.
- **Settings window**: the **Misc** tab is gone.  The calculation policy is in
  the main toolbar, the detector coordinate options are on the Custom
  Detectors page (above the details table), and the byte-order and X/Y swaps
  are in File > Dataset Operations.  Settings > Miscellaneous is now Settings > **Dataset
  Info**, and **Show all variables** is in the Debug menu.  The image-window
  buttons are toggles grouped by space (highlighted while their window is
  open), and a Diffraction / Real-space switch replaces the window-size tabs.
- **Custom Detectors**: the details table uses the theme's colours (its text
  was white until a cell was clicked) and its cells are never highlighted; the
  selected mask's row is outlined instead of filled, so its Label keeps the
  mask colour; new masks get well-separated hues (random RGB could give two
  masks the same-looking colour); **Duplicate** sits beside Delete.
- **Real-space ROIs**: right-click a point, rectangle, ellipse or polygon ROI
  for **Delete ROI** (back to Full Image).  The right-click menu now opens only
  on the ROI itself.  Just outside an ellipse's handle, a drag only turns it (with the rotation
  cursor), as at a rectangle's corner.
- **Windows**: the mask windows open just below their image instead of over
  it; the Settings window's image-window buttons close their window on a
  second click; grouped (tabbed) windows keep the image's size, so no black
  bars, stay on screen (a title bar above the screen could not be grabbed), and
  put the image first, then its mask.
- **Import**: the Settings window waits for a valid file path, as the preview
  does; the hidden Preview button (a MATLAB holdover used as a signal) is
  gone.
- Icon-only buttons are larger (30 px, 18 px icons).  The iCoM/dCoM bandpass
  filter is greyed out outside CoM and DPC.  File > Dataset is now File >
  **Dataset Operations...**.
- **Fixed**: Swap Byte Order crashed when the swapped data had no finite
  value (the image statistics); the overflow warnings it printed are gone.
- **Line-scan view**: a real-space image one probe position wide (a series or
  a 1-D scan) is shown as a line plot instead of a one-pixel strip.
- **Fixed**: the CoM/DPC image buttons read DPC in DPC mode; entering
  Annular, CoM or DPC after Virtual Aperture recomputes the real-space image
  (it stayed blank).
- **Export**: the partial-export regions show as yellow boxes on the image
  windows of their space while the Export tab is open; drag or resize a box
  to set the region (as in MATLAB).
- **Images**: right-click an image > **Reset view** shows the whole image.
- **Swap X/Y** (diffraction or real space) keeps the detector mode instead of
  returning to Alignment.
- **Import**: the Settings window comes up with the first frame shown in the
  Preview window.  Fixed: after an invalid path, a valid one left the preview
  panel disabled.
- **Main window**: the real-space controls are on one row (ROI, Frame X / Y,
  Invert, mask window).
- **Custom Detectors**: a handle between the mask list and the details shares
  the height between them (the list was a fixed 133 px); the mask-type buttons
  are larger (24 px icons), with Grid, Grid (x) and Wedge icons drawn from the
  MATLAB app's (Grid (x): spots on the sites kept, faint rings on those left out); the Math tab shows only while a Math mask exists (Window >
  Custom Aperture Maths adds one if there is none); dragging the centre axis
  no longer leaves a phantom of the mask behind.  Double-click the centre axis to put it back on the beam.  The Draw Polygon
  instructions are in the button's tooltip instead of a pop-up.  Fixed: resizing
  one grid basis aperture left the other at its old radius (an extra circle,
  and a stale click area).
- In Import Preview the CoM/DPC image buttons, the bandpass filter and the
  vector field are greyed out from the start (they were enabled until a mode
  change).
- For a point ROI the Pattern list offers sum (the frame itself), not mean or
  max; Window > Show All Windows shows only the current mode's windows.
- **Fixed**: a ``.raw`` file was always taken for EMPAD (128 x 128 frames), so a
  file such as ``sto_801x801x80x80.raw`` came in as 128 x 128 x 1 x 1.  It is
  EMPAD only when its size fits EMPAD and its name gives no other detector
  size; otherwise a custom import with the dimensions from its name.
- The Settings window's "Center of Mass" heading and the bandpass filter's
  title read DPC (iDPC / dDPC) in DPC mode, as the image buttons do.
- The main window is as tall as the Settings window from the start.  The
  Custom Detectors details start just tall enough for two rows of their
  table, the mask list taking the rest (and any extra height).
- **Image windows**: the image runs to the window edges; one toolbar along the
  bottom has Home, Back, Forward, Pan and Zoom (subplot, axis-editing and
  save buttons removed: the Save window saves images), the Pattern list
  first in the diffraction window, and the cursor readout on the right (the
  separate status bar is gone).
- **Clearer wording**: a tooltip on every control, sentence-case labels,
  ``Browse…`` buttons, the Import window's sizes as plain labels, and Tab
  moving through controls in reading order.

0.5.0 (2026)
------------

Two-way parity with MATLAB Quant4D 3.1: the fixes MATLAB 3.0 made, checked
here, and the decisions taken for both versions.

- **iCoM/dCoM bandpass**: the filter radius is now a spatial frequency in
  cycles per scan width, so the filter is round on a non-square scan as well
  (it was in index units of each axis, so a radius along y was a different
  frequency from the same radius along x).  On a square scan nothing changes.
  The upper limit after an import is the corner of the transform in these
  units.
- **File sizes** in the Import window are shown in bytes and GiB (GB
  dropped), as in the MATLAB version.
- A **constant image** (e.g. all 5) was displayed unscaled, and so saturated;
  it is now shown black, as in the MATLAB version, and an image that is
  constant within [0, 1] is shown at that grey level.
- The **histogram** and the image statistics no longer fail on a float32
  image whose range overflows float32 (they work in float64).
- **Preview, "Set NaNs to 0"**: the answer to the NaN/Inf warning was ignored
  on a preview; it now zeroes the NaN/Inf of the previewed frame (and never
  the loaded dataset, which is a different file).
- **Inverted point ROI**: std (Pattern dropdown) was greyed out as for a single
  frame; an inverted point selects every frame but one, so std is available.
- Regression tests for these, and for Color Mix orientation on a non-square
  scan (already right here).  Not applicable to this version: re-saving the
  DPC mask TIFF stack (single images are written) and closing the progress
  window (the progress bar is part of the main window).

0.4.2 (2026)
------------

- Import window, HDF5 files: the estimated file size counted the dataset's
  elements where it needed its bytes, so any dataset wider than one byte was
  over-estimated (a 512 x 512 EMPAD float32 file, 17.2 GB, showed about
  28 GiB) and never turned green.  A contiguous dataset now gives an estimate
  equal to the file size.
- The actual and estimated file sizes are shown in bytes, GB and GiB.

0.4.0 (2026)
------------

- **Renamed: pyQuant4D is now Quant4D.**  The Python version takes the name
  (repository https://github.com/bryandesser/Quant4D, documentation
  https://quant4d.readthedocs.io, ``pip install quant4d``); the MATLAB
  version is now https://github.com/bryandesser/Quant4D_matlab.  The import
  name changes from ``pyquant4d`` to ``quant4d``: ``pyquant4d.show(dc)``
  becomes ``quant4d.show(dc)``.  The ``quant4d`` command is unchanged.
- One package: everything now lives in ``quant4d`` (``quant4d.callbacks``,
  ``quant4d.annotationsClasses``, ``quant4d.gui``, ``quant4d.app``).  The
  generic top-level names ``callbacks``, ``annotationsClasses``, ``gui`` and
  ``Quant4D_app`` are no longer installed.  Scripts that imported them change
  ``from callbacks.x import y`` to ``from quant4d.callbacks.x import y``.
- ``python -m quant4d`` starts the app (as the ``quant4d`` command does).
- py4DSTEM EMD exports keep Quant4D's session record in a ``quant4d`` group
  (``pyquant4d`` in files from 0.3.0; neither is needed to read the file).
- The drag-and-drop debug switch is now ``QUANT4D_DEBUG_DROP=1``.
- Package metadata: licence given as ``GPL-3.0-or-later`` (SPDX).
- The documentation takes its version from ``pyproject.toml``.

0.3.0 (2026)
------------

- Draggable points (wedge handles, custom-mask axis, DPC segment and scan-direction
  handles, virtual-aperture mirror) followed the mouse only for a single move:
  over a longer drag they ran ahead of it, and a band-pass ring moved by its
  axis stayed behind as a phantom.  They now track the mouse exactly.
- Histogram: dragging the display box or its edges updates the brightness and
  contrast sliders and the image live (gamma already did).
- Settings > Windows > W/H is the display area (the canvas); Set adds each
  window's own toolbar, status bar and margins, so no black bars are left
  (the diffraction window's taller status bar was not allowed for).
- First window layout: the other windows of each space are staggered behind
  the diffraction pattern / real-space image instead of hidden exactly behind.
- Notebook round trip: the window ``quant4d.show`` returns has
  ``calibration()``, ``apply_calibration(datacube)``, ``image(id)``,
  ``images()`` and ``mask(id)``, in py4DSTEM's conventions (new page "From
  Python and notebooks").
- ``quant4d.show(..., copy=True)``: Quant4D works on a copy by default;
  with ``copy=False`` it shares the DataCube's array and copies it before Set
  NaNs to 0 or Swap Byte Order (which used to change the caller's DataCube).
- py4DSTEM calibration: the convergence semi-angle is read and written as
  ``convergence_semiangle_mrad``, and ``probe_semiangle`` as the transmitted
  disk's radius in pixels (py4DSTEM's meaning; it was treated as mrad).
- Cross alignment (X): two lines with draggable end points (MATLAB's), for
  Kikuchi lines; the beam centre follows their crossing.  Click X again to
  finish.
- Custom detectors: **Centre axis** button above Mirror (Circle, Grid,
  Bandpass, Wedge): show a + and drag the mask's axis off the beam centre;
  press again to lock it; right-click the + to reset it to the beam centre.
  Bandpass rings are now moved with it.
- Dragging a polygon mask no longer leaves its dotted outline behind.
- Image windows first open beside the Settings window, at the top of the
  screen (diffraction column, then real space); the real-space image comes up
  last in CoM/DPC.
- Diffraction Scale gains ``px`` (detector values in pixels); the mrad/pixel
  choice left the Detector Coordinate Options.
- Settings > Windows: the Diffraction and Real-space tabs lay out identically.
- Fix: a transmitted-beam refresh with no beam annotation yet raised an error.
- Settings > Windows > Diffraction / Real-space: **Group into tabs** gathers
  that space's image windows into one tabbed window (off by default).  Tabs
  tear off by dragging out or double-clicking; closing a torn-off window
  returns it to the group.  "Show scale bar" is now "Scale bar".
- Export to py4DSTEM: a "py4DSTEM EMD (``*.h5``)" export format that
  ``py4DSTEM.read`` opens as a ``DataCube``, with the beam centre, detector
  pixel size (mrad) and convergence angle as its calibration and the images
  selected on the Save Images tab embedded.  Written with h5py alone.
- Drag and drop: drop a dataset file on any window to open it in the Import
  window; ``.hdf5`` and ``.emd`` files are now recognised as HDF5.
- Import from py4DSTEM: an EMD file's DataCube calibration (beam centre,
  mrad/px, convergence angle) sets the transmitted beam after import, allowing
  for partial import and binning; the import notes describe it.
- Accelerating voltage field in the Import window; a py4DSTEM calibration in
  Å⁻¹ is converted to mrad with the relativistic electron wavelength.
- Real-space calibration: **Scan Step** of the file in the Import window
  (filled in from calibrated py4DSTEM/Quant4D files) and of the loaded data
  in Settings > Misc (editable after import); scaled by import and export
  sampling, listed in the Info tab and written on export.
- Info tab: the real-space size was shown as Y⨯X under an X⨯Y label.
- Scan step read from DM3/DM4 calibrations (with the microscope voltage).
- Settings > Windows: diffraction **Scale** (mrad/px, synced with the main
  window; edits recalculate the angle and every value in mrad) and the
  detector coordinate options on the Diffraction tab, the scan step on the
  Real-space tab (both moved from Misc); the rotation icons are gone (the
  dropdown sets the rotation).  Changing the scale now also updates the
  annular radii shown in mrad.
- Image windows: cursor position and raw value in a status bar; the
  diffraction Pattern dropdown sits there too, no longer hidden behind ">>".
- Histogram: the axis extends 5 % past the image range, the limits carry
  round handles, and the cursor shows resize/move over them.
- Display: the mask button resets the mask opacity to 0 % (like brightness,
  contrast and gamma) instead of opening the mask window.
- Drag and drop: console warning when running as Administrator on Windows
  (Explorer cannot drop on elevated programs); ``QUANT4D_DEBUG_DROP=1``
  logs drag events.
- Window menu: the Center of Mass items only in CoM/DPC mode.  Keyboard
  shortcuts work from every Quant4D window (Ctrl+1 then Ctrl+2 from the
  diffraction window).
- Swap Dataset: the box can be ticked and unticked (it never enabled: the size
  check compared the wrong things), is cleared on Cancel, and a swapped dataset
  now keeps the detector, alignment, ROI, export ranges, display and mode.
- First CoM/DPC visit runs AutoCurl (no orange highlight); entering CoM/DPC
  shows the phase/magnitude, iCoM and dCoM windows and Settings > Windows.  The
  Auto button sits in the top row only.  AutoCurl keeps the current flip for a
  symmetric field.
- The scan-direction lock icon no longer vanishes (icons were loaded relative
  to the current folder).
- Real-space ROI right-click menu: Fix aspect ratio, Fix circle / Fix square.
- iCoM/dCoM bandpass limits in px, 1/Å or mrad (unit dropdown).
- Diffraction Scale in mrad/px or 1/Å/px; detector coordinate options back in
  Misc, so the Diffraction and Real-space tabs match.
- Histogram: draggable gamma handle on the gamma curve.
- Tooltips on the ROI invert, show image, lock and invert-colour-map buttons.
- Settings window minimum height 600 px.
- DM3/DM4 detector calibration sets the diffraction scale after import (mrad,
  rad, or 1/nm and Å⁻¹ converted at the accelerating voltage); the beam centre
  still comes from auto-alignment.
- Scale bars on the real-space and diffraction windows (scan step / mrad, or
  pixels when uncalibrated), with Show scale bar toggles in Settings > Windows.
- Binned diffraction masks in the py4DSTEM export: raw sums by default, or
  normalised to 0..1.
- File > Open with py4DSTEM Reader... (when py4DSTEM is installed) and
  ``quant4d.show(datacube)`` from Python; ``pip install quant4d[py4dstem]``.
- The diffraction scale (mrad/px) shows 4 decimals.
- A path typed into the Import window starts the HDF5 dataset list again for a
  new file; the dataset picked is kept otherwise (also across file-type changes).

0.2.0 (2026)
------------

Structural cleanup, full feature parity with the 2026 MATLAB release, and
many fixes from interactive testing.

Data and layout

- Canonical ``(ry, rx, py, px)`` data layout; fixes transposed pixel grids in
  CoM, DPC, annular integration and virtual apertures.
- Slotted dataclass application state; 0-based UI coordinates.
- Pure ``compute`` sub-package; ``allFunctions.py`` kept only as a deprecated
  alias table.

Import, export and saving

- Offset-based reader with partial, binned and sampled import and lazy
  loading; DM3/DM4 header reader; EMPAD v1/v2 detection.
- Compressed, chunked and fewer-than-4-D HDF5 files read via h5py.
- Byte-order swap and diffraction/real X-Y swap options, also for lazy data.
- Image saving and dataset export (HDF5/raw, partial, binned).

GPU

- Dataset kept resident on the GPU with chunked upload and out-of-memory
  recovery; falls back to the CPU when the dataset does not fit.
- GPUs detected at startup are now usable from the Import window.
- Faster max/std patterns, on the GPU when resident.

Detector modes

- Custom detector mode ported from ``Quant4D.mlapp`` (all mask types, mask
  maths without ``eval``, Color Mix, duplicate and invert masks).
- DPC weighted by segment centroid with the scan direction applied.
- AutoCurl scan-direction estimate (**Auto** button).
- Annular Integration Step (mrad) for ring width.
- iCoM/dCoM Fourier bandpass filter.
- Virtual-aperture position/radius fields, rotation, mirror and reset;
  calculation policy (active/reduced/passive).
- Diffraction Pattern dropdown (sum/mean/max/std/sqrt/ln/log10).
- Double-click a disk to pick the transmitted beam.

Display and interaction

- Wheel/key zoom and drag-to-pan, with one linked view per space.
- Image orientation (reverse X/Y, rotate view, axis and scan-direction
  arrows) and per-space window size from Settings.
- Rotatable rectangle and true ellipse ROIs, editable polygon vertices,
  Shift to keep the aspect ratio while resizing.
- Double-click the histogram to reset its range.
- Settings window reorganised to match MATLAB: new Windows tab (show
  windows, vector field, bandpass filter, window size/orientation), slimmer
  Misc tab, Info tab with **Show all variables** and a Variables tab.
- Window menu shows and hides image windows.

Development

- Integration test suite against a loaded dataset (650 tests).
- pyright (basic) in CI; GPU CI job for the torch tests.

0.1.0 (2026)
------------

Initial Python release.

- Ported all GUI and analysis functions from the original MATLAB Quant4D
  application.
- PyQt5 GUI with matplotlib-embedded image windows.
- Annular integration, CoM/DPC, iCoM, dCoM, and segmented-DPC modes.
- Real-space ROI selection and masking.
- Save images as 32-bit float TIFF or annotated PNG.
- Export datasets as HDF5 (gzip-compressed) or raw binary.
- Optional GPU acceleration via PyTorch.
- pip-installable package (``pip install quant4d``).
- GitHub Actions CI for lint and import tests on Linux and Windows.
- ReadTheDocs documentation.
