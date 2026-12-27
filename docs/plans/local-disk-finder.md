# Plan: centre an aperture on any diffraction disk

Status: phases 1 and 3 are implemented in both Quant4D (Python) and Quant4D_matlab. Phase 2 has been tried
on one pattern at two display contrasts (8-bit); raw detector counts are still to be tried. Phase 4 (the
lattice) is implemented as **Fit Lattice** in a Grid's right-click menu, and is still to be tried on real data. The text below is the plan as proposed; what changed since:

- The accepted radius range is 25% either side of the beam's, as weak disks look smaller than the beam,
  and the accept threshold is 1.2.
- Dead pixels, gaps between detector modules and the area outside a round detector are left out.
- A straight edge (a beam stop) is told from a disk by its weakest half circle.
- Disks above about 12 px radius are refined a second time, with the edge compared over 1.5 px.
- The double-click tries other radii, and checks the detected circle in case the beam radius is far off.
- A large disk only faintly above its background (60 px radius, 4 counts on 10) is refused.

## Goal

Put a circular aperture exactly on a diffraction disk other than the transmitted beam, including
one that is orders of magnitude weaker or unevenly bright, by pointing at it roughly.

## Why the current finder is not enough

Both apps look for circles over the whole pattern: Python with its own `callbacks/imfindcircles.py`,
MATLAB with the Image Processing Toolbox's `imfindcircles`. This suits the transmitted beam.
For a weak disk it has three problems:

- One edge threshold is set for the whole pattern, so the bright beam decides what counts as an edge.
- The radius is searched from 1 px up to a quarter of the pattern (Python) or half of it (MATLAB).
- If nothing is found near the double-click, the beam centre goes to the click itself, without saying so.

Custom-detector circles and grids have no centring at all: they are placed by hand.

## Proposal: a local fit, not a better global search

Two things are already known when a user points at a disk: roughly where it is, and its radius.
Every disk in the pattern has the transmitted beam's radius, because the convergence angle sets it.
So the problem is a small fit around the click, and a general `imfindcircles` replacement is not needed.

1. **Cut out** the area around the click. Only this area is used, so the beam has no influence.
2. **Even out the noise** with a square-root transform and light smoothing, so faint and bright parts
   of the edge count alike.
3. **Score** each possible centre within one radius of the click. The score compares the intensity just
   inside the circle with that just outside, at 72 angles. The strongest quarter is capped, so
   a bright neighbour or one bright arc cannot decide the result.
4. **Refine** centre and radius together to a fraction of a pixel, with the radius kept near the
   transmitted beam's.
5. **Decide** whether a disk was found: divide the score by the noise measured in the same cut-out, and
   accept it above a threshold (about 1.5 in the simulations). If it is lower, leave the aperture where
   it was and say so.

This replaces steps 1 to 5 of the first proposal (background removal, Hough votes over a radius
range, peak picking). The lattice step is kept, as phase 4.

## Evidence

A throwaway prototype was compared with the current Python finder on simulated 256 x 256 patterns:
disk radius 12 px, 50,000 electrons/px in the beam, Poisson noise, diffuse background, clicks up to 0.6
radii off. The table shows the share of 12 trials that landed within 1 px of the true centre.

| Disk | Brightness vs beam | Current finder, whole pattern | Current finder, cut-out and known radius | Local fit |
|---|---|---|---|---|
| Uniform | 1/100 | 8% | 83% | 100% |
| Uniform | 1/10,000 | 25% | 100% | 100% |
| Brightness gradient | 1/100 | 17% | 83% | 100% |
| Brightness gradient | 1/10,000 | 8% | 17% | 92% |
| Fringes | 1/100 | 17% | 25% | 100% |
| Fringes | 1/10,000 | 0% | 0% | 100% |

The local fit's median error was 0.1 to 0.4 px, in about 40 ms. A centre of mass inside the aperture
never came within 1 px (typically 1 to 5 px off), because uneven brightness and background pull it.

Further checks, with 60 to 80 trials each:

- **Radius and click:** it tolerates an expected radius 20% too small or 35% too large (98% or more
  within 1 px), and clicks up to 1.2 radii off.
- **Scale:** multiplying the values by 0.0001 to 1000 barely changes the centring, so the mean pattern
  works as well as the sum. The raw score does change with scale, which is why step 5 divides it by the noise.
- **Empty clicks:** on background alone the score divided by noise stayed below about 1.05 in 95% of trials,
  at all three scales tried (0.0001, 1 and 1000). For the disks it could centre reliably (97% or more
  within 1 px), 95% of trials scored above 1.59. The two are separate, but not by much.

### Known limits

- **A much brighter neighbour that touches the disk.** With a neighbour 10x brighter exactly 2 radii away,
  the result was about 1.3 px off, and never within 1 px. At 1.6 radii (overlapping) 22% of trials missed. At 2.2 radii or
  more, and for equally bright neighbours, it was fine.
- **Faint disks on strong background.** At 50 electrons/px of background, a disk adding 20% was found in
  98% of trials, one adding 10% in 59%, and one adding 5% in 22%.
- **A strong gradient biases the centre** by about 0.3 px at 12 px radius and 0.7 px at 20 px.
- **Small disks:** at 3 to 4 px radius the error is 0.6 to 0.7 px, a large part of the disk.

These are simulations. No real dataset has been tried yet, and MATLAB's `imfindcircles` was not tested.

## What the user would see

- **Snap to Disk** in the right-click menu of a custom Circle, and of either aperture of a Grid. It
  centres the aperture on the disk under it. The aperture's own radius stays as it is.
- The status bar reports the result, for example `Snapped to disk: moved 3.2 px, radius 11.8 px`,
  or `No disk found here`, in which case nothing moves.
- **Alignment mode:** a double-click uses the local fit first when a beam radius is already known. The
  current behaviour stays as the fallback.
- One undo step per snap. Sessions need no format change, because only the position changes.

## Phases

1. **The function, in Python.** `compute/disk_fit.py`: `fit_disk(image, near, radius)` returning centre,
   radius, score and found. No GUI code. Unit tests on fixed simulated patterns, including empty clicks,
   edges of the pattern and the limits above.
2. **Try it on real data.** A handful of patterns with weak and uneven disks, checked by eye. Set the
   accept threshold here. Go on only if it holds up.
3. **GUI and MATLAB.** The menu entry, status message, undo and double-click in Python, then
   `quant4d.fitDisk` and the same GUI in MATLAB. The two functions share test patterns through
   `tests/parity`, and must agree to 0.05 px after allowing for 0- and 1-based pixels.
4. **Lattice, optional.** With both Grid apertures snapped, fit the two lattice vectors to all
   visible disks, using predicted positions to look for the weak ones. This gives a better Grid, and is the
   first step towards strain mapping.

Auto-align and batch processing keep the current finder: they have no click to start from. The fit
could refine their result later, but that would change existing numbers, so it should be a separate decision.

## Points to watch

- Use the stored pattern, not the displayed one: gamma, log, inverted colours and contrast must not
  matter. MATLAB negates the pattern before its search when the colormap is inverted; the new code must not.
- Beam stops, dead pixels and NaN: leave those angles out of the score.
- Part of a disk outside the detector: score the visible part, and refuse if less than half is visible.
- A real-space ROI of one frame is much noisier than the full scan. The pattern on screen is used.

## Decisions needed

1. **How to start it.** Recommended: right-click > Snap to Disk. It cannot be triggered by accident,
   unlike snapping whenever an aperture is dropped.
2. **Aperture radius.** Recommended: keep the user's radius and only move the centre.
3. **Double-click in Alignment mode.** Recommended: use the local fit first. The beam centre it gives
   can differ slightly from today's.
4. **Phase 4.** Recommended: decide after phase 3.
5. **Test data.** Phase 2 needs two or three real patterns with weak or uneven disks. The exported
   diffraction patterns are enough; the full datasets are not needed.
