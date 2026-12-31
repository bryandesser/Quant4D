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

.. note::
   Full alignment walkthrough with screenshots will be added in a future
   documentation update.
