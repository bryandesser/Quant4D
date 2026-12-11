"""Intensity profile along a (wide) line through an image.

Pure NumPy/SciPy, no Qt: see :mod:`quant4d.callbacks.profile_tools` for the window.

Conventions
-----------
* Points are ``(x, y)`` in the image's pixel coordinates (0-based, pixel centres at integers, y down), so
  ``image[y, x]``.
* A line of length ``L`` pixels is sampled at ``n = max(1, round(L))`` points, the centres of ``n`` equal
  segments, so a line one pixel long gives one value.
* A line of width ``w`` is the mean of ``w`` parallel lines one pixel apart, centred on the line (as
  Digital Micrograph integrates).  Samples outside the image are zero.
"""
from __future__ import annotations

import warnings
from typing import Iterable

import numpy as np

__all__ = ["MIN_LENGTH", "SNAP_STEP", "snap_angle", "enforce_min_length", "sample_count", "line_profile",
           "profile_table", "profile_text", "save_profile"]

MIN_LENGTH = 1.0        # pixels: a shorter line is stretched to this
SNAP_STEP = 45.0        # degrees: Shift snaps an end to multiples of this


def snap_angle(fixed, moving, step: float = SNAP_STEP) -> np.ndarray:
    """*moving* turned about *fixed* to the nearest multiple of *step* degrees (0, 45, 90, ...), same length."""
    fixed = np.asarray(fixed, float)
    moving = np.asarray(moving, float)
    v = moving - fixed
    length = float(np.hypot(v[0], v[1]))
    if length == 0.0:
        return moving.copy()
    angle = np.round(np.arctan2(v[1], v[0]) / np.radians(step)) * np.radians(step)
    return fixed + length * np.array([np.cos(angle), np.sin(angle)])


def enforce_min_length(fixed, moving, min_length: float = MIN_LENGTH) -> np.ndarray:
    """*moving*, pushed out along its direction from *fixed* if it is closer than *min_length*
    (along +x when the two coincide)."""
    fixed = np.asarray(fixed, float)
    moving = np.asarray(moving, float)
    v = moving - fixed
    length = float(np.hypot(v[0], v[1]))
    if length >= min_length:
        return moving.copy()
    direction = v / length if length > 0 else np.array([1.0, 0.0])
    return fixed + min_length * direction


def sample_count(length: float) -> int:
    """Number of values of a profile along a line *length* pixels long (at least one)."""
    return max(1, int(round(float(length))))


def line_profile(image, p0, p1, width: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Mean intensity across *width* pixels along the line from *p0* to *p1*.

    Returns ``(distance, values)``: the distance of each sample from *p0* in pixels, and the profile.
    NaN pixels are left out of the mean.
    """
    from scipy.ndimage import map_coordinates
    img = np.asarray(image, dtype=np.float64)
    if img.ndim != 2:
        raise ValueError("line_profile needs a 2-D image")
    p0 = np.asarray(p0, float).reshape(2)
    p1 = np.asarray(p1, float).reshape(2)
    w = max(1, int(round(width)))
    v = p1 - p0
    length = float(np.hypot(v[0], v[1]))
    n = sample_count(length)
    t = (np.arange(n) + 0.5) / n
    along = p0[None, :] + t[:, None] * v[None, :]                                   # (n, 2) x, y
    normal = np.array([-v[1], v[0]]) / length if length > 0 else np.array([0.0, 1.0])
    offsets = np.arange(w) - (w - 1) / 2.0
    pts = along[None, :, :] + offsets[:, None, None] * normal[None, None, :]         # (w, n, 2)
    padded = np.pad(img, 1, constant_values=0.0)           # zeros outside the image, interpolated at the edge
    vals = map_coordinates(padded, [pts[..., 1].ravel() + 1, pts[..., 0].ravel() + 1],
                           order=1, mode="constant", cval=0.0).reshape(w, n)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)             # a column of NaN only
        values = np.nanmean(vals, axis=0)
    return (np.arange(n) + 0.5) * length / n, values


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def profile_table(x, y) -> np.ndarray:
    """The profile as an ``(N, 2)`` array of ``(x, y)`` rows."""
    return np.column_stack([np.asarray(x, float), np.asarray(y, float)])


def profile_text(x, y, xlabel: str = "distance", ylabel: str = "intensity", sep: str = "\t",
                 comments: Iterable[str] = ()) -> str:
    """The profile as text: ``# comment`` lines, a header row, then one ``x<sep>y`` row per sample."""
    lines = [f"# {c}" for c in comments]
    lines.append(f"{xlabel}{sep}{ylabel}")
    lines += [f"{a!r}{sep}{b!r}" for a, b in zip(np.asarray(x, float).tolist(), np.asarray(y, float).tolist())]
    return "\n".join(lines) + "\n"


def save_profile(path, x, y, xlabel: str = "distance", ylabel: str = "intensity",
                 comments: Iterable[str] = ()) -> str:
    """Write the profile to *path*: ``.npy`` as the ``(N, 2)`` array, anything else as CSV (with the comment lines).
    Returns the extension used (``"npy"`` or ``"csv"``)."""
    path = str(path)
    if path.lower().endswith(".npy"):
        np.save(path, profile_table(x, y))
        return "npy"
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write(profile_text(x, y, xlabel, ylabel, sep=",", comments=comments))
    return "csv"
