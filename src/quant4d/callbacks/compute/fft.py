"""2-D FFT of a region of an image, and how it is displayed.

Pure NumPy/SciPy, no Qt: see :mod:`quant4d.callbacks.fft_tools` for the window.

Conventions
-----------
* Points are ``(x, y)`` in the image's pixel coordinates (0-based, pixel centres at integers, y down).
* A region is a rectangle ``center, size = (width, height), rotation`` in degrees from +x towards +y, as
  :class:`~quant4d.annotationsClasses.interactiveRectangle.InteractiveRectangle` holds it.  Its crop is
  taken in the rectangle's *own* frame (columns along its width, rows along its height) at the image's pixel
  size, so a rotated rectangle gives the FFT of the pattern as seen along its own axes.  Pixels outside the
  image are zero.
* The FFT is ``fftshift``-ed: the zero frequency is at index ``(ny // 2, nx // 2)``.
* Frequencies are in cycles per pixel, or cycles per unit when the pixel size is given.
"""
from __future__ import annotations

import warnings
from typing import NamedTuple

import numpy as np

__all__ = ["MIN_SIZE", "DEFAULT_CLIP", "roi_crop", "hann_window", "roi_fft", "fft_axes", "bin_array",
           "FFTImage", "fft_display"]

MIN_SIZE = 8                    # pixels: the smallest region
DEFAULT_CLIP = (1.0, 99.0)      # percentiles of the displayed values that map to black and white
LOG_FLOOR = 1e-6                # log display: log10(|F| + LOG_FLOOR * max|F|), so zeros do not give -inf


# ---------------------------------------------------------------------------
# The crop
# ---------------------------------------------------------------------------
def roi_crop(image, center, size, rotation: float = 0.0) -> np.ndarray:
    """The pixels of *image* inside the rectangle (zero outside the image), as a 2-D array.

    The crop is ``round(h) x round(w)`` samples (at least one each), one pixel apart along the rectangle's own
    axes and centred on its centre.  An unrotated rectangle takes the nearest pixels (no interpolation); a rotated
    one is sampled bilinearly.
    """
    img = np.asarray(image, dtype=np.float64)
    if img.ndim != 2:
        raise ValueError("roi_crop needs a 2-D image")
    cx, cy = (float(v) for v in np.asarray(center, float).reshape(2))
    w, h = (abs(float(v)) for v in np.asarray(size, float).reshape(2))
    ny, nx = img.shape
    if abs(((rotation + 180.0) % 360.0) - 180.0) < 1e-9:
        cols, rows = max(1, int(round(w))), max(1, int(round(h)))
        x0, y0 = int(np.floor(cx - (cols - 1) / 2.0 + 0.5)), int(np.floor(cy - (rows - 1) / 2.0 + 0.5))
        x1, y1 = x0 + cols, y0 + rows            # the pixels nearest to the samples a rotated crop would take
        out = np.zeros((rows, cols))
        sx0, sx1, sy0, sy1 = max(x0, 0), min(x1, nx), max(y0, 0), min(y1, ny)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
        return out
    from scipy.ndimage import map_coordinates
    cols, rows = max(1, int(round(w))), max(1, int(round(h)))
    u = np.arange(cols) - (cols - 1) / 2.0
    v = np.arange(rows) - (rows - 1) / 2.0
    c, s = np.cos(np.radians(rotation)), np.sin(np.radians(rotation))
    uu, vv = np.meshgrid(u, v)                                  # (rows, cols)
    x = cx + c * uu - s * vv
    y = cy + s * uu + c * vv
    padded = np.pad(img, 1, constant_values=0.0)
    return map_coordinates(padded, [y + 1, x + 1], order=1, mode="constant", cval=0.0)


# ---------------------------------------------------------------------------
# The FFT
# ---------------------------------------------------------------------------
def hann_window(n: int) -> np.ndarray:
    """Periodic Hann window of length *n* (the right one before an FFT)."""
    k = np.arange(n)
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * k / max(n, 1))


def roi_fft(crop, window: bool = True, subtract_mean: bool = True) -> np.ndarray:
    """Centred 2-D FFT (complex) of *crop*, after subtracting its mean and applying a Hann window.

    With both, the mean subtracted is the window-weighted one, so the zero-frequency value is exactly zero.
    NaN and infinite pixels count as the mean."""
    a = np.array(crop, dtype=np.float64)
    if a.ndim != 2 or a.size == 0:
        raise ValueError("roi_fft needs a non-empty 2-D array")
    finite = np.isfinite(a)
    mean = float(a[finite].mean()) if finite.any() else 0.0
    a[~finite] = mean
    w2 = hann_window(a.shape[0])[:, None] * hann_window(a.shape[1])[None, :] if window else None
    if subtract_mean:           # the (window-weighted) mean, so the zero frequency is exactly zero afterwards
        a -= float((a * w2).sum() / w2.sum()) if w2 is not None and w2.sum() > 0 else float(a.mean())
    if w2 is not None:
        a *= w2
    return np.fft.fftshift(np.fft.fft2(a))


def fft_axes(ny: int, nx: int, pixel_size: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """``(kx, ky)``: the frequencies of the columns and rows of a centred FFT, cycles per *pixel_size*."""
    return (np.fft.fftshift(np.fft.fftfreq(nx, d=pixel_size)), np.fft.fftshift(np.fft.fftfreq(ny, d=pixel_size)))


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------
def bin_array(a, n: int, how: str = "mean") -> np.ndarray:
    """*a* (2-D) in ``n x n`` blocks, each reduced by ``"mean"`` or ``"max"``; a partial block at the far
    edges is dropped.  ``n == 1`` returns *a* unchanged."""
    a = np.asarray(a)
    n = max(1, int(n))
    if n == 1:
        return a
    ny, nx = (a.shape[0] // n) * n, (a.shape[1] // n) * n
    if ny == 0 or nx == 0:
        raise ValueError("the binning is larger than the FFT")
    blocks = a[:ny, :nx].reshape(ny // n, n, nx // n, n)
    return blocks.max(axis=(1, 3)) if how == "max" else blocks.mean(axis=(1, 3))


def _bin_axis(k, n: int) -> np.ndarray:
    """The centres of the blocks of *n* of the frequencies *k* (a partial block at the end is dropped)."""
    k = np.asarray(k, float)
    if n <= 1:
        return k
    m = (len(k) // n) * n
    return k[:m].reshape(-1, n).mean(axis=1)


class FFTImage(NamedTuple):
    """What to draw: ``image`` is (ny, nx) in 0..1 (modulus) or (ny, nx, 3) RGB (phase); ``kx`` and ``ky``
    are the frequencies of its columns and rows; ``values`` the quantity before clipping (modulus or log of it);
    ``vmin``/``vmax`` the clip limits in those units."""
    image: np.ndarray
    kx: np.ndarray
    ky: np.ndarray
    values: np.ndarray
    vmin: float
    vmax: float


def fft_display(F, mode: str = "mod", log: bool = True, clip=DEFAULT_CLIP, bin: int = 1, binning: str = "mean",
                pixel_size: float = 1.0) -> FFTImage:
    """The FFT *F* (from :func:`roi_fft`) ready to draw.

    *mode* ``"mod"``: the modulus (log10 of it when *log*), clipped at the *clip* percentiles of the shown values
    and scaled to 0..1.  *mode* ``"phase"``: colour, hue = phase, brightness = that scaled modulus.  *bin* n×n
    blocks of the FFT are averaged (or max, for modulus; the phase of a block is that of its mean) to bring weak
    spots up; the frequency axes are those of the block centres.
    """
    F = np.asarray(F)
    n = max(1, int(bin))
    amp = bin_array(np.abs(F), n, binning)
    kx, ky = fft_axes(F.shape[0], F.shape[1], pixel_size)
    kx = _bin_axis(kx, n)[:amp.shape[1]]
    ky = _bin_axis(ky, n)[:amp.shape[0]]
    if log:
        values = np.log10(amp + LOG_FLOOR * (float(amp.max()) if amp.size else 0.0) + 1e-300)
    else:
        values = amp
    lo, hi = (float(p) for p in np.percentile(values, [min(clip), max(clip)])) if values.size else (0.0, 1.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        scaled = np.clip((values - lo) / (hi - lo), 0.0, 1.0) if hi > lo else np.zeros_like(values)
    if mode == "phase":
        from matplotlib.colors import hsv_to_rgb
        Fc = np.asarray(F, dtype=complex)
        cplx = bin_array(np.real(Fc), n, "mean") + 1j * bin_array(np.imag(Fc), n, "mean")
        hue = (np.angle(cplx) + np.pi) / (2 * np.pi)
        image = hsv_to_rgb(np.dstack([hue % 1.0, np.ones_like(hue), scaled]))
    else:
        image = scaled
    return FFTImage(image, kx, ky, values, lo, hi)
