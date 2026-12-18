.. _rois:

Real-Space ROIs
===============

Real-space Region-of-Interest (ROI) selection allows you to restrict the
diffraction pattern to frames from a chosen sub-region of the scan.  Only
frames within the ROI contribute to the displayed diffraction pattern.

ROI types
---------

- **Full** — all frames (default)
- **Point** — single frame at (FrameX, FrameY)
- **Rectangle** — drag inside to move, a corner handle to resize (the opposite
  corner stays put; hold ``Shift`` to keep the aspect ratio); just outside a corner the cursor turns into a curved double
  arrow wrapped round that corner: drag there to rotate the rectangle about its centre (the arrow turns with it)
- **Ellipse** — drag inside to move; each of the two handles sits at the end of a
  semi-axis: dragging it sets that semi-axis and turns the ellipse towards the cursor
  (hold ``Shift`` to scale the other semi-axis with it, keeping the aspect ratio); just outside a handle
  the rotation cursor shows: drag there to only turn the ellipse about its centre
- **Polygon** — click to place vertices, click the first vertex to close it
  (``Esc`` cancels).  When more than one real-space image is shown you are asked
  which one to draw on.  Afterwards drag a vertex to move it, drag inside to
  move the polygon, or drag just outside a vertex (curved double-arrow cursor)
  to rotate it about its centre
- **File** — load a boolean mask from a file

Click or drag a point, rectangle, ellipse or polygon ROI and press **Delete**
in that image window to return to **Full Image**. **Delete ROI** in the
right-click menu does the same. A rectangle or ellipse also offers **Fix Aspect Ratio** (resizing
keeps its current width:height, as holding ``Shift`` does) and **Fix square**
/ **Fix circle** (the sides become equal and stay so).  Both apply to the ROI
on every real-space window; untick to resize freely again.  The menu opens
only when you right-click on the ROI itself.

The mask can be **inverted** using the Invert ROI button, selecting all frames
*outside* the drawn region instead.

Editing an ROI numerically
--------------------------
The **Edit** button beside the ROI shape list opens a panel with every number
of the ROI, which can be typed instead of dragged (the ROI on the images
follows, and the other way round):

* **Point**: its position (X, Y).
* **Rectangle**: centre (X, Y), **Width**, **Height** and **Angle**.
* **Ellipse**: centre (X, Y), **Axis 1**, **Axis 2** (full lengths) and
  **Angle**.
* **Polygon**: a table of the vertices; edit a number to move one vertex.

Positions are frame numbers (the first frame is 0). Sizes are measured
between the outer edges of the frames covered, so a rectangle over frames 10
to 19 is 10 wide; a frame is inside the ROI when its centre is. The angle is
in degrees from the scan's +x axis towards +y, the same convention as the scan
rotation of CoM/DPC mode. A one-line status beside the Edit button summarises
the ROI.

Tick **Calibrated units** to show the numbers in the units of the scan step
(nm, Å, ...) instead of frames; calibrated positions start at 0 in both
versions of Quant4D. The box is greyed out until the data has a scan step; the
link beside it opens the **Scan Step** field in **Settings > Windows >
Real-space**.

Usage
-----

1. Select the desired ROI type from the Real-space ROI dropdown in the main
   window.
2. If drawing a shape, an interactive annotation appears on the real-space image
   window.  Drag to position and resize.
3. The diffraction pattern updates live as the ROI is moved.

.. note::
   Full walkthrough with screenshots will be added in a future documentation
   update.
