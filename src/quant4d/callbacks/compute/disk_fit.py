"""Centre a circle on the diffraction disk near a point: a local fit for "Snap to Disk".

Unlike :func:`quant4d.callbacks.imfindcircles.imfindcircles`, which searches a whole pattern, this
uses the two things known when someone points at a disk: roughly where it is, and its radius (every
disk has the transmitted beam's).  Only the pixels around the point are used, so a disk can be orders
of magnitude weaker than the beam, and unevenly bright.

How it works, on a cut-out around the point:

1. Dead or hot pixels, gaps between detector modules, non-finite values and the blank area outside a
   round detector are left out.
2. A square root evens out counting noise, so faint and bright parts of an edge count alike.
3. A circle's score is the intensity just inside it minus that just outside, averaged over angle.
   The strongest quarter is capped, so a bright neighbour or one bright arc cannot decide it.
4. The best circle on a grid is refined to a fraction of a pixel.
5. It is accepted if the edge stands out from the noise most of the way round, on every side.
"""
from __future__ import annotations

from typing import NamedTuple, Sequence

import numpy as np
from scipy import ndimage as ndi

__all__ = ["DiskFit", "fit_disk", "detector_area"]

N_ANGLES = 72           # directions in which the edge is sampled
RADIUS_TOL = 0.25       # the fitted radius stays within this fraction of the expected one
MIN_SCORE = 1.2         # smallest accepted edge contrast, in units of the pixel noise
MIN_COVERAGE = 0.7      # smallest accepted share of the visible edge that is brighter inside
MAX_BLANK = 0.5         # largest share of the pattern outside a round detector (inscribed: 0.21)
MIN_HALF = 0.5          # smallest accepted contrast of the weakest half circle, in units of the noise ...
MIN_BALANCE = 1 / 3     # ... and of the whole circle's (a straight edge: up to 0.25, an uneven disk: from 0.4)
MAX_GAP = 16            # widest gap between detector modules, pixels
MIN_VISIBLE = 0.5       # share of the edge that has to lie on the detector (0.05 more to be accepted)


class DiskFit(NamedTuple):
    """Result of :func:`fit_disk`.  Without a disk (*found* is False) the rest describes the best attempt."""
    center: np.ndarray      # (x, y), 0-based pixels
    radius: float           # pixels
    score: float            # edge contrast / pixel noise
    coverage: float         # share of the visible edge that is brighter inside than outside
    found: bool


def detector_area(image) -> np.ndarray:
    """True where *image* has data: not in a blank (zero) area that reaches the border, as around a
    round detector.  The zeros of a sparse pattern are data: a blank area counts only if most of the
    pixels along its rim are above zero and as bright as those further in
    (around a thresholded disk they rise slowly), and if it is the smaller part of the pattern."""
    image = np.asarray(image)
    blank = image == 0
    square = np.ones((3, 3), bool)
    outside = np.zeros(blank.shape, bool)
    labels = np.empty(blank.shape, np.int32)
    ndi.label(ndi.binary_opening(blank, square), output=labels)     # without scattered zeros
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    for k in border[border > 0]:
        region = ndi.binary_dilation(labels == k, square, iterations=2) & blank     # its corners too
        near = np.asarray(ndi.binary_dilation(region, square, iterations=2), bool)
        rim = near & ~region
        inner = np.asarray(ndi.binary_dilation(near, square, iterations=3), bool) & ~near
        if (rim.any() and inner.any() and np.mean(~blank[rim]) > 0.7
                and np.median(image[rim]) > 0.5 * np.median(image[inner])):
            outside |= region
    if outside.mean() > MAX_BLANK:              # a thresholded pattern: zero is its background
        return np.ones(blank.shape, bool)
    return ~np.asarray(ndi.binary_dilation(outside, square), bool)                    # nor the half-covered rim


def _gaps(image) -> np.ndarray:
    """True on whole rows or columns with one value (0, -1, the largest integer, ...) between lines with
    data: dead lines and gaps between detector modules.  Not the empty lines of a sparse or
    thresholded pattern, whose neighbours are mostly at that value too."""
    gaps = np.zeros(image.shape, bool)
    for a, g in ((image, gaps), (image.T, gaps.T)):
        constant = np.append(a.min(axis=1) == a.max(axis=1), False)
        k = 0
        while k < len(a):
            if not constant[k]:
                k += 1
                continue
            start = k
            while constant[k]:
                k += 1
            if start > 0 and k < len(a) and k - start <= MAX_GAP:
                sides = np.median(a[start - 1]), np.median(a[k])
                for line in range(start, k):
                    g[line] = a[line, 0] != sides[0] and a[line, 0] != sides[1]
    return gaps


def _noise(z, good) -> float:
    """Pixel noise of *z* from second differences, which a smooth background hardly changes."""
    parts = []
    for a, g in ((z, good), (z.T, good.T)):
        d = a[:, 2:] - 2 * a[:, 1:-1] + a[:, :-2]
        parts.append(d[g[:, 2:] & g[:, 1:-1] & g[:, :-2]])
    d = np.concatenate(parts)
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(6)) if d.size else 0.0


def _good_pixels(z, good) -> np.ndarray:
    """*good* without isolated outliers: far below the third-lowest, or above the third-highest, neighbour."""
    lo = np.where(good, z, np.inf)
    hi = np.where(good, z, -np.inf)
    ring = np.ones((3, 3), bool)
    ring[1, 1] = False
    third_low = ndi.rank_filter(lo, 2, footprint=ring, mode="nearest")
    third_high = ndi.rank_filter(hi, -3, footprint=ring, mode="nearest")
    span = float(np.ptp(z[good])) if good.any() else 0.0
    margin = max(6 * _noise(z, good), 0.05 * span)
    return good & ~(z < third_low - margin) & ~(z > third_high + margin)


def fit_disk(image, near: Sequence[float] | np.ndarray, radius: float, search: float | None = None,
             adapt: bool = False) -> DiskFit:
    """Fit a circle to the bright disk near a point.

    Parameters
    ----------
    image : (NPxY, NPxX) array
        The stored diffraction pattern (not the displayed one).  Its scale does not matter.
    near : (x, y)
        A point on or beside the disk, in 0-based pixels.
    radius : float
        The expected radius in pixels: the transmitted beam's.
    search : float, optional
        How far from *near* the centre may be; one radius (at least 3 pixels) by default.
    adapt : bool, optional
        *radius* is only a guess: radii from 0.4 to 2.8 times it are tried too, and the result has to
        have settled on one (not *found* otherwise).
    """
    if not adapt:
        return _fit(image, near, radius, search)
    best = None
    for factor in (1.0, 1 / 1.5, 1.5, 1 / 2.25, 2.25):
        guess = float(radius) * factor
        fit = _fit(image, near, guess, search)
        if not fit.found or abs(fit.radius - guess) >= 0.98 * RADIUS_TOL * guess:
            continue
        # the guess itself wins unless another radius is clearly better
        if best is None or fit.score > (1.5 if best[0] == 1.0 else 1.0) * best[1].score:
            best = factor, fit
    return best[1] if best is not None else _fit(image, near, radius, search)._replace(found=False)


def usable_pixels(image) -> tuple[np.ndarray, np.ndarray]:
    """*image* as float with 0 for non-finite values, and which of its pixels have data.  Of the whole
    pattern, so :func:`fit_lattice` does it once for all its disks."""
    img = np.asarray(image, dtype=float)
    finite = np.isfinite(img)
    img = np.where(finite, img, 0.0)
    gaps = _gaps(img)
    return img, finite & ~gaps & detector_area(np.where(gaps, 1.0, img))


def _fit(image, near, radius, search, usable=None) -> DiskFit:
    img = np.asarray(image, dtype=float)
    near = np.asarray(near, dtype=float).ravel()
    radius = float(radius)
    failed = DiskFit(near.copy(), radius, 0.0, 0.0, False)
    if img.ndim != 2 or near.size != 2 or not np.isfinite(near).all() or not radius > 0:
        return failed
    radius = max(radius, 1.0)
    search = max(radius, 3.0) if search is None else float(search)
    h = max(1.0, 0.12 * radius)                 # the edge is compared at radius -h and +h

    # 1. the cut-out and its usable pixels
    m = int(np.ceil(search + radius * (1 + RADIUS_TOL) + h + 4))
    x0, y0 = (int(v) for v in np.floor(near + 0.5))
    ys, xs = slice(max(0, y0 - m), y0 + m + 1), slice(max(0, x0 - m), x0 + m + 1)
    if ys.stop - ys.start < 3 or xs.stop - xs.start < 3 or min(img[ys, xs].shape) < 3:
        return failed
    img, usable = usable_pixels(img) if usable is None else (img, usable)
    cut, good = img[ys, xs], usable[ys, xs]
    if good.sum() < 9:
        return failed
    cut = np.where(good, cut, 0.0)
    if cut[good].min() < 0:                     # e.g. dark-subtracted: only differences matter
        cut = np.where(good, cut - cut[good].min(), 0.0)

    # 2. even out the noise, drop bad pixels, smooth lightly over the gaps
    z = np.sqrt(cut)
    good = _good_pixels(z, good)
    noise = _noise(z, good)
    counts = z[good & (z > 0)]
    if noise == 0 and counts.size:              # mostly zeros (a sparse pattern): the noise of single counts
        p = counts.size / np.count_nonzero(good)
        noise = float(counts.min() * np.sqrt(p * (1 - p)))
    weight = ndi.gaussian_filter(good.astype(float), 0.7, mode="constant")
    zs = ndi.gaussian_filter(np.where(good, z, 0.0), 0.7, mode="constant") / np.maximum(weight, 1e-9)
    ok = weight > 0.3
    zs = np.where(ok, zs, 0.0)
    origin = np.array([xs.start, ys.start], float)
    angle = np.arange(N_ANGLES) * 2 * np.pi / N_ANGLES
    ca, sa = np.cos(angle), np.sin(angle)

    def sample(c, r):
        x, y = c[:, :1] - origin[0] + r * ca, c[:, 1:] - origin[1] + r * sa
        w = ndi.map_coordinates(ok.astype(float), [y, x], order=1, mode="constant")
        v = ndi.map_coordinates(zs, [y, x], order=1, mode="constant")
        return np.where(w > 0.5, v / np.maximum(w, 1e-9), np.nan)

    def edge(c, r, h):                          # (n, N_ANGLES): inside minus outside, NaN where unseen
        return sample(c, r - h) - sample(c, r + h)

    # 3. score
    def score(c, r, h):
        d = np.sort(edge(c, r, h), axis=1)         # NaN last
        n = np.isfinite(d).sum(axis=1)
        cap = d[np.arange(len(d)), np.maximum(np.ceil(0.75 * n).astype(int) - 1, 0)]
        s = np.nansum(np.minimum(d, cap[:, None]), axis=1) / np.maximum(n, 1)
        return np.where(n >= MIN_VISIBLE * N_ANGLES, s, -np.inf)

    pitch = max(1.0, radius / 12)               # every pixel for a small disk, less often for a large one
    reach = np.floor(search / pitch)
    step = pitch * np.arange(-reach, reach + 1)
    gx, gy = np.meshgrid(step, step)
    inside = np.hypot(gx, gy) <= search
    grid = near + np.column_stack([gx[inside], gy[inside]])
    best, c, r = -np.inf, near, radius
    for rr in radius * np.linspace(1 - RADIUS_TOL, 1 + RADIUS_TOL, 7):
        s = score(grid, rr, h)
        k = int(np.argmax(s))
        if s[k] > best:
            best, c, r = float(s[k]), grid[k], rr
    if not np.isfinite(best):
        return failed

    # 4. refine: move to the best of the 26 neighbours in (x, y, radius), then halve the step
    rmin, rmax = radius * (1 - RADIUS_TOL), radius * (1 + RADIUS_TOL)
    moves = np.array([(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)], float)

    def refine(c, r, h, size):
        best = float(score(c[None], r, h)[0])
        while size > 0.005:
            for _ in range(20):
                top, c1, r1 = best, c, r
                for rr in (r, max(r - size, rmin), min(r + size, rmax)):
                    s = score(c + size * moves, rr, h)
                    k = int(np.argmax(s))
                    if s[k] > top + 1e-9 * abs(top):
                        top, c1, r1 = float(s[k]), c + size * moves[k], rr
                if top <= best:
                    break
                best, c, r = top, c1, r1
            size /= 2
        return c, r

    c, r = refine(c, r, h, 0.5 * pitch)
    if h > 1.5:     # a large disk: the wide comparison finds it, but is flat over several pixels; now a narrow one
        c1, r1 = refine(c, r, 1.5, 0.5 * h)
        if np.hypot(*(c1 - c)) <= h and abs(r1 - r) <= h:       # else it was lost in the noise
            c, r = c1, r1

    # 5. accept or not (on empty background the refinement drifts away, out of the search area)
    d = edge(c[None], r, h)[0]
    seen = np.isfinite(d)
    coverage = float(np.mean(d[seen] > 0)) if seen.any() else 0.0
    noise = max(noise, 1e-3 * float(np.ptp(z[good])), 1e-12)
    ratio = float(score(c[None], r, h)[0]) / noise
    half = np.inf                               # the weakest half circle: beside a straight edge there is one
    for start in range(0, N_ANGLES, 6):         # without contrast
        part = np.roll(d, -start)[:N_ANGLES // 2]
        if np.isfinite(part).sum() >= N_ANGLES // 4:
            half = min(half, float(np.nanmean(part)) / noise)
    # with less of the disk visible the fit is pushed against MIN_VISIBLE, off the disk
    visible = seen.sum() >= (MIN_VISIBLE + 0.05) * N_ANGLES
    found = (visible and ratio >= MIN_SCORE and coverage >= MIN_COVERAGE and half >= max(MIN_HALF, MIN_BALANCE * ratio)
             and np.hypot(*(c - near)) <= search)
    return DiskFit(c, r, ratio, coverage, bool(found))
