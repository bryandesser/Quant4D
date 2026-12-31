.. _alignment:

Beam Alignment
==============

Before running any quantitative analysis, the direct beam centre should be
aligned to the centre of the diffraction pattern.

Alignment mode
--------------

Select **Alignment** from the detector mode list in the toolbar.  Quant4D displays the
probe-averaged convergent-beam electron diffraction (PACBED) pattern — the
incoherent sum of all diffraction frames.

An interactive circle annotation appears on the diffraction-pattern window.
Drag the circle to position it over the direct beam, and use the radius handle
to match the bright-field disc.

The beam-centre coordinates (TBX, TBY) and beam radius (TBR) are synchronised
with the spinboxes in the main window and can also be entered manually.

**Auto** finds the transmitted beam with a circular Hough transform: discs of
any size up to about half the pattern, those near the current radius first.  A
circle is accepted only if the pattern falls off across its edge most of the way
round and it stands out from the noise; single hot pixels are ignored.  If no
disc qualifies (also right after an import), Quant4D says so and keeps the beam
centre and radius as they were: set them by hand.  If Auto chooses the wrong
disk, **double-click the right disk** on the diffraction pattern: the beam is
fitted to the disk there, even one much weaker than the others or unevenly
bright (or, if no disk is found there, centred on the click with the current
radius).

**X** (cross alignment) puts the beam centre where two lines cross: two red
lines appear, crossing at the current beam centre.  Drag each line's end points
onto a Kikuchi line (drag a line elsewhere to move it whole); the beam centre
follows the intersection as you drag.  Click **X** again, or leave Alignment
mode, to remove the lines.  Pan and zoom still work while they are shown.

.. _beam-position:

Fit beam position (descan)
--------------------------

While the probe scans, the transmitted beam usually drifts slowly over the
detector (descan).  With one beam centre for the whole scan, the detectors are
then off-centre in part of it, and the CoM images carry a ramp.  Tick **Fit
beam position** to measure the movement and let every detector follow it.  The
option is off for every new dataset, and while it is off nothing changes.

Set the beam centre and radius first: with a radius much too large, intensity beside the
beam is measured with it and the movement comes out too small.  Quant4D then

1. sums the patterns of neighbouring probe positions in blocks, large enough for
   the beam to be found.  At low signal the blocks become larger, so patterns too weak
   for a fit one by one can still be used;
2. measures the position of the transmitted beam in each block;
3. fits a smooth surface (a plane) through these positions, leaving out blocks that do
   not agree with the others.  Each probe position gets its beam centre from the
   surface.

The line below the beam centre gives the result: how far the beam moves (RMS over the scan)
and how well that is known, for example *Movement 0.79 px, known to ±0.04 px*.
A fit that is **not good enough is not used**: the box is unticked, the line
says why, and every image stays as it was.  The same holds if the beam
hardly moves.  Among the reasons are

- *The beam position jumps within the scan*: in part of it a Bragg disc is brighter than
  the transmitted beam, or grains shift the intensity within the disc;
- *Part of the beam is hidden*, or *a gap in the detector crosses the beam*: a beam stop
  or the gap between detector modules.  Hot and dead pixels, small clusters of them and
  single dead rows and columns are bridged;
- *The beam looks much smaller than its radius*: set the radius, then fit again;
- *The movement is curved*: choose the surface *Parabola* in **Details**.

With a fit in use

- the Annular, CoM, DPC, Virtual Aperture and Custom detectors move with the beam.
  The beam centre X and Y stay the mean position and can still be changed.  Masks
  from files and formulas are moved as images, and so are the DPC segments;
- pixels on the edge of a detector count in part.  Otherwise they would drop out and come
  in one by one as the detector moves, which shows as steps in the images where the edge
  crosses the transmitted disc.  Images with a fit therefore differ slightly from those
  without one even where the beam is at its mean position.  A CoM or DPC detector whose
  edge lies inside the bright disc is best avoided: it is little sensitive to the beam's
  position, and small steps (up to about 0.1 px) remain;
- the diffraction pattern, the drawn detectors and the mask image are not
  moved: they show the mean position;
- CoM and DPC are measured from the beam's fitted position at each probe position, with
  the detector centred there, so the movement no longer appears in the CoM images.  This
  is not the same as subtracting the fitted position from a CoM measured with a fixed
  detector, which takes off too much when there is diffuse intensity in the detector;
- **iCoM background** (Settings → Windows) switches to **Mean**, and back to your
  choice when the fit is turned off.  You can choose another one while the fit is in
  use; that choice then stays.

.. warning::
   A long-range electric or magnetic field in the specimen moves the beam just as
   descan does, and **the same patterns cannot tell the two apart**.  Fitted to the
   whole scan, the surface contains both, and such a field is removed from the CoM along
   with descan.  Only a reference without the field can
   separate them: draw a real-space ROI in vacuum and choose **Details → Area →
   Real-space ROI**.

   Diffraction contrast that varies over the scan (thickness, tilt, grains) can also
   imitate descan, because it shifts the intensity within the transmitted disc.  Strong
   cases raise the uncertainty and the fit is not used, but a smooth change is not
   recognised.  A vacuum area avoids this too.

**Details** opens maps of the measured x and y positions, relative to their
mean, and of the residuals (what the fit leaves), in detector pixels, one value per
block.  Blank blocks had no beam that could be found; crossed ones were left out of the
fit.  Good residuals show no pattern and are much smaller than the movement.  The
settings are used when **Fit** is pressed:

- **Surface**: *Plane*, or *Parabola* if the residuals show a bow.  The window says when
  a parabola fits significantly better;
- **Block**: the side of a block in probe positions; *Auto* chooses it from the signal;
- **Area**: the whole scan, or the probe positions in the current real-space ROI.  The
  surface is extended from there over the scan, so the area should span at
  least a quarter of it in both directions, and more at low signal.  Because the surface is
  extended, the fit has to be known better than for the whole scan (to a fifth of the movement instead
  of a third).  Moving the ROI later does not change the fit.  The line below the beam
  centre says that an area was used.

Ticking the box fits with the settings of the last fit that was good enough, or with the
defaults.

**PNG** saves the maps, and **NPY** the fitted position (x, y) of every probe position.

The fit is made again when the dataset is swapped, its byte order changes or NaNs are set
to 0.  It is turned off by a new import and by Swap Real X/Y; Swap Diffraction X/Y turns it
off too, unless the analysis is kept (square detectors), when it is made again.  After a change of the beam
radius, the line asks you to fit again.

.. note::
   Full alignment walkthrough with screenshots will be added in a future
   documentation update.
