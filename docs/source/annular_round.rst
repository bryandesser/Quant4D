.. _annular_round:

Annular Detector
================

Annular integration produces a real-space image by summing the diffraction
intensity within a ring-shaped (annular) mask at each probe position.
Depending on the inner and outer radii chosen, this produces:

- **BF** (Bright-Field) — inner radius = 0, outer radius inside the direct beam
- **ABF** (Annular Bright-Field) — annulus partially overlapping the direct beam
- **ADF** (Annular Dark-Field) — annulus outside the direct beam
- **HAADF** (High-Angle ADF) — large-radius annulus

Detector setup
--------------

Select **Annular** from the detector mode list in the toolbar.  An interactive
annular annotation (two concentric draggable rings) appears on the
diffraction-pattern window.

- Drag the **inner ring** to set the inner radius (*Ri*)
- Drag the **outer ring** to set the outer radius (*Ro*)

The ``Ri`` and ``Ro`` values are synchronised with the spinboxes in the main
window.

The detector is made of whole rings, one **Annular Integration Step** wide, and
is what is drawn: a pixel belongs to it when the distance of its centre from the
beam centre is at least *Ri* and less than *Ro*.  Detectors that share a radius,
such as 0–10 and 10–40 mrad, therefore share no pixels.  The circles snap to the
rings when a drag ends, and at least one ring is always kept between them.  The
largest outer radius reaches the farthest corner of the pattern.

.. note::
   Earlier versions also counted the ring just outside the outer circle.  Images
   and values made with them (annular, CoM and DPC) differ slightly from the
   present ones for the same radii; set the outer radius one step
   larger to reproduce an earlier annular or CoM image.

Annular integration step
------------------------

The ring images behind the annular detector are pre-computed in steps of the
**Annular Integration Step** (mrad), shown on the Alignment tab in Alignment
mode and on the Annular/CoM/DPC tab otherwise.  It defaults to one pixel, but at
most 250 steps out to the farthest corner of the pattern (finer steps cost
computation time and memory).  The step is fitted so a whole number of steps
reaches the transmitted beam's edge, so an annulus can be set to α exactly.
When a round step (0.1, 0.2, 0.25, 0.5, 1, 2 mrad, ...) divides α and is within a
factor of four of the step asked for, the nearest one is used: with α = 10 mrad,
0.3 becomes 0.25; with α = 12 mrad on a 7.4 px beam (one pixel is 1.63 mrad),
2 mrad.  Only when none fits is the step α / n.  Changing it integrates the rings again; the
detector keeps its size (to the nearest ring), and the radius sliders and spin boxes
step one ring.  The same happens when the diffraction scale (mrad/px) is changed.

.. note::
   Full walkthrough with screenshots will be added in a future documentation
   update.
