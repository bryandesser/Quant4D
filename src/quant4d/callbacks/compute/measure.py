"""Measurements on an image: the length and direction of a line, and the statistics of a region.

Positions are image pixels, 0-based, ``image[y, x]``: pixel (x, y) covers x-0.5..x+0.5, so the
pixel centres are the integer positions, as the image windows draw them.  MATLAB Quant4D
(``quant4d.measureLine`` / ``quant4d.regionStats``) gives the same numbers, with 1-based positions.
"""
from __future__ import annotations

import numpy as np

__all__ = ["measure_line", "rect_mask", "region_stats", "STAT_NAMES", "stats_text"]

#: The statistics of :func:`region_stats`, in the order they are shown and exported.
STAT_NAMES = ("pixels", "sum", "mean", "std", "median", "min", "max")


def measure_line(p0, p1, pixel_size: float = 1.0, units: str = "px", kV: float | None = None) -> dict:
    """Length and direction of the line from *p0* to *p1* (pixels).

    Returns ``dx``, ``dy``, ``length_px``, ``angle_deg`` (from +x towards +y, -180..180) and, with a
    calibration (*units* other than ``px``), ``length`` in *units*.  On a diffraction pattern in mrad
    with the voltage *kV*, ``d_A`` is the lattice spacing whose reflection is that far from the
    centre (d = λ/θ)."""
    p0 = np.asarray(p0, float).reshape(2)
    p1 = np.asarray(p1, float).reshape(2)
    dx, dy = (p1 - p0)
    length_px = float(np.hypot(dx, dy))
    out = dict(dx=float(dx), dy=float(dy), length_px=length_px,
               angle_deg=float(np.degrees(np.arctan2(dy, dx))), units=units)
    if units != "px":
        out["length"] = length_px * float(pixel_size)
        if units == "mrad" and kV and out["length"] > 0:
            from ..io.emd import electron_wavelength_A
            out["d_A"] = electron_wavelength_A(float(kV)) / (out["length"] * 1e-3)
    return out


def rect_mask(shape, center, size, rotation: float = 0.0) -> np.ndarray:
    """Boolean mask of the pixels of an image of *shape* (ny, nx) whose centres are inside the
    rectangle of *center* (x, y), *size* (width, height) turned by *rotation* degrees.  Along each
    of the rectangle's axes the start edge is inside and the end edge outside."""
    ny, nx = (int(v) for v in shape)
    cx, cy = (float(v) for v in np.asarray(center, float).reshape(2))
    w, h = (abs(float(v)) for v in np.asarray(size, float).reshape(2))
    c, s = np.cos(np.radians(rotation)), np.sin(np.radians(rotation))
    y, x = np.mgrid[0:ny, 0:nx]
    u = c * (x - cx) + s * (y - cy)               # along the rectangle's own axes
    v = -s * (x - cx) + c * (y - cy)
    # half-open, [-w/2, w/2): a rectangle n pixels wide takes n pixel centres, never n + 1
    eps = 1e-9
    return (u >= -w / 2 - eps) & (u < w / 2 - eps) & (v >= -h / 2 - eps) & (v < h / 2 - eps)


def region_stats(image, mask) -> dict:
    """Pixel count, sum, mean, standard deviation (N-1), median, min and max of *image* in *mask*.
    Non-finite pixels are left out.  An empty region gives a count of 0 and NaN for the rest."""
    values = np.asarray(image, dtype=np.float64)[np.asarray(mask, bool)]
    values = values[np.isfinite(values)]
    n = int(values.size)
    if n == 0:
        return dict(pixels=0, sum=float("nan"), mean=float("nan"), std=float("nan"),
                    median=float("nan"), min=float("nan"), max=float("nan"))
    return dict(pixels=n, sum=float(values.sum()), mean=float(values.mean()),
                std=float(values.std(ddof=1)) if n > 1 else 0.0, median=float(np.median(values)),
                min=float(values.min()), max=float(values.max()))


def stats_text(rows, sep: str = "\t") -> str:
    """*rows* of ``(name, value)`` as text: one row per line, for the clipboard or a CSV file."""
    lines = []
    for name, value in rows:
        if isinstance(value, float):
            value = f"{value:.10g}"
        lines.append(f"{name}{sep}{value}")
    return "\n".join(lines) + "\n"
