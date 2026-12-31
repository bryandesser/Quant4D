.. _dpc_com:

DPC and Centre-of-Mass
======================

Centre-of-Mass (CoM) and Differential Phase Contrast (DPC) modes compute the
intensity-weighted centroid of each diffraction pattern within the annular mask,
yielding direct access to the projected electric field and charge density.

Output images
-------------

CoM mode produces the following real-space images:

- **CoM X** — horizontal component of the centre-of-mass deflection
- **CoM Y** — vertical component of the centre-of-mass deflection
- **CoM Magnitude** — magnitude of the deflection vector
- **CoM Phase** — angle of the deflection vector
- **iCoM** — integrated CoM (Fourier reconstruction), proportional to the
  projected electrostatic potential
- **dCoM** — divergence of CoM, proportional to the projected charge density
  (a Fourier derivative)

The detector is the one drawn: CoM and DPC both use the pixels between the two
circles, the same as the annular image (see :ref:`annular_round`).

How iCoM and dCoM are computed
------------------------------

**Background.**  As the probe is scanned, the pattern usually drifts slowly over
the detector (descan), which adds a ramp to CoM X and Y; a beam centre that is
slightly off adds a constant.  Integrated, a ramp becomes a large curved
background that hides the specimen.  **Settings → Windows → iCoM background**
sets what is subtracted from CoM X and Y before they are integrated:

- **Plane (descan)** — the least-squares plane through each (the default);
- **Mean** — the average only;
- **None** — nothing.

Only iCoM is affected: the CoM images, the vector field and dCoM are always those
of the measured deflection.  Choose Mean or None if a real deflection changes
linearly over the scan, such as a uniform electric field gradient.  A session
stores the choice; a session saved before the option existed opens with Plane.

While a beam-position fit is in use (:ref:`beam-position`), the detector follows the
transmitted beam and CoM X and Y are measured from the beam's fitted position, so they
are free of the movement that was fitted.  The background then switches to Mean: a
plane would also take off the field that a fit to a vacuum area keeps.  It goes back to
your choice when the fit is turned off.  A fit to the **whole scan** also removes a
real field that changes linearly over the scan, as Plane does.

**Edges.**  A Fourier integration treats the scan as repeating, which a scan of a
real specimen does not do: the jump from one edge to the opposite one used to
spread ripples and streaks from the edges.  iCoM is integrated (and bandpass
filtered) on the scan extended by its mirror image, which has no such jump, and
then cropped.  Its mean is zero.

dCoM keeps the derivative of the scan taken as repeating, because mirroring makes
it less accurate at the edges.  dCoM is therefore **not** exactly the Laplacian of the
iCoM image shown, and the pixels along the edges of dCoM are the least reliable.

Set the outer radius slightly larger than the transmitted beam (by 2 pixels or more) for a
quantitative **CoM**.  With the circle on the beam's edge, the part of the beam that
moves across it is not counted, and the deflection comes out too small.

Show Image Windows
------------------

The images are opened with the buttons of the **Show Image Windows** panel in
the **Windows** tab of **Settings**, which is brought up when CoM or DPC mode is
entered.  The button names follow the mode (CoMX or DPCx, ...).

.. |diffraction| image:: ../_static/diffraction.png
    :height: 2ex
    :class: no-scaled-link
.. |diffraction_mask| image:: ../_static/diffraction_mask.png
    :height: 2ex
    :class: no-scaled-link
.. |bfdf| image:: ../_static/bfdf.png
    :height: 2ex
    :class: no-scaled-link
.. |bfdf_mask| image:: ../_static/bfdf_mask.png
    :height: 2ex
    :class: no-scaled-link
.. |CoMX| image:: ../_static/CoMX.png
    :height: 2ex
    :class: no-scaled-link
.. |CoMY| image:: ../_static/CoMY.png
    :height: 2ex
    :class: no-scaled-link
.. |CoM_magnitude| image:: ../_static/CoM_magnitude.png
    :height: 2ex
    :class: no-scaled-link
.. |CoM_phase| image:: ../_static/CoM_phase.png
    :height: 2ex
    :class: no-scaled-link
.. |colorwheel| image:: ../_static/colorwheel.png
    :height: 2ex
    :class: no-scaled-link
.. |CoM_phase_mag| image:: ../_static/CoM_phase_mag.png
    :height: 2ex
    :class: no-scaled-link
.. |dCoM| image:: ../_static/dCoM.png
    :height: 2ex
    :class: no-scaled-link
.. |iCoM| image:: ../_static/iCoM.png
    :height: 2ex
    :class: no-scaled-link

| |diffraction| - Main diffraction space image.
| |diffraction_mask| - Diffraction space mask used to generate the images.
| |bfdf| - Main real-space image.
| |bfdf_mask| - Real-space mask (when an ROI is used).
| |CoMX| - CoM/DPC image in the x direction.
| |CoMY| - CoM/DPC image in the y direction.
| |CoM_magnitude| - CoM/DPC magnitude image.
| |CoM_phase| - CoM/DPC phase image.
| |colorwheel| - Colour wheel legend for phase images.
| |CoM_phase_mag| - CoM/DPC phase image with opacity from the magnitude image.
| |dCoM| - Differential CoM/DPC image.
| |iCoM| - Integrated CoM/DPC image.


iCoM / dCoM bandpass filter
---------------------------

**Settings → Windows → iCoM / dCoM Bandpass Filter** keeps only the spatial
frequencies between the low and high limits in the iCoM and dCoM (iDPC/dDPC)
images: a lowpass, highpass or bandpass filter.  It covers every frequency
after an import; changing it updates the two images at once.  It is greyed
out in the other detector modes.

The dropdown beside the limits sets their unit:

- **px** — pixels of the scan's Fourier transform along x, i.e. cycles per scan
  width;
- **1/Å** — r px is r / (NFrX × scan step) 1/Å (needs a calibrated scan step,
  Settings → Windows → Real-space);
- **mrad** — the same frequency as a scattering angle, θ = λk with the
  relativistic wavelength at the accelerating voltage set on import.

The filter itself does not change with the unit.  It works in spatial
frequency, so it is round in every direction, also on a non-square scan (a
pixel of the transform along y is NFrX/NFrY of these units).

Segmented DPC
-------------

Segmented DPC mode emulates a segmented detector on the annulus: it is divided
into *rungs* (concentric rings) and *segments* (angular wedges, the first at the
detector rotation angle).  Each segment's integrated intensity is placed at the
segment's nominal centre of mass, which gives a coarse-grained centre of mass
and the same output images as CoM mode.  The number of segments and rungs and
the rotation are set in the main window; the dividers are drawn on the
diffraction pattern and follow the annulus when its radii change.  Drag the
handle at the end of the thicker divider to rotate the detector.

Scan direction
--------------

The deflection is measured in the detector's frame, while the images are in the
scan's frame: the scan direction (an angle, and whether the scan's Y direction
is flipped) relates the two.

- **Unlock** (the lock button) shows the scan X and Y arrows on the diffraction
  pattern; drag their handles, or use the angle slider and spin box, and the
  Y-flip button.  Lock again when done.
- **Auto** (also run automatically the first time CoM or DPC mode is entered
  with a dataset) estimates both, as MATLAB Quant4D's AutoCurl does: a
  deflection field is the gradient of a potential, so it has no curl in the
  scan's frame.  Every angle (refined to 0.01°) is tried with and without the Y
  flip, and the one with the least curl is chosen.  A plane is subtracted from the
  field for this fit, whatever the iCoM background is, because descan would turn
  the angle found.  The scan needs at least 3 × 3 positions; for a line scan, set
  the direction by hand.  A field that fits equally well with and without the flip
  (a symmetric one) keeps the current flip.  Auto also locks the scan direction.
- **+180°** (beside Auto) adds 180° to the scan direction, which inverts the
  contrast of iCoM and dCoM.

The curl cannot tell an angle from the same angle plus 180°: the deflection only
changes sign, and so does the contrast of iCoM and dCoM.  Auto takes the one of the
two that makes the atoms bright in iCoM, from the shape of the divergence: sharp
negative dips at the atoms on a flat background (a skewness below −0.3).

.. warning::
   This is an **assumption**: it holds for a thin, atomically resolved specimen.  With a
   thick or strongly scattering specimen, contrast reversals, or no atomic resolution it can
   pick the wrong one.  The line below the button says what was done: *180° chosen
   for bright atoms in iCoM*, or *180° ambiguous: nearest direction kept* when
   the contrast does not decide (the skewness is within ±0.3); then the
   one nearer the current direction is kept.  If the contrast is inverted, press
   **+180°**.  To be certain, compare with a known specimen, or calibrate the rotation
   once for each camera length.

Entering CoM or DPC mode always brings up the phase/magnitude, iCoM and dCoM
windows, and Settings → Windows, where the other CoM images can be shown.  The
Window menu's Center of Mass items are available only in these modes.

.. note::
   Full mathematical background will be added in a future documentation update.
