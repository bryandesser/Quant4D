.. _virtual_apertures:

Virtual Apertures
=================

Virtual aperture mode places a circular aperture on the diffraction pattern and
integrates intensity within it at each probe position to form a real-space
image.  Moving or resizing the aperture updates the image in real time.

This is equivalent to placing a virtual detector at an arbitrary position on
the diffraction plane, allowing post-acquisition simulation of any detector
geometry supported by a circular aperture.

**Snap to Disk**: right-click the draggable aperture to centre it on the
diffraction disk under it, to a fraction of a pixel.  It keeps its radius, and
its symmetry and mirror copies follow.  It works as for the custom apertures
(see :ref:`custom_apertures`): align the beam first, and if no disk is found
nothing moves.

.. note::
   This mode is currently under active development.  Full documentation will be
   added when the feature is complete.
