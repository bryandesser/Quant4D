"""Centre-of-mass (CoM) imaging and the images derived from a deflection field."""
from __future__ import annotations

from typing import Any

import numpy as np

from .backend import project
from ..layout import pixel_grids

__all__ = ["center_of_mass", "weighted_mean_position", "rotate_field", "magnitude_phase", "subtract_background",
           "integrate_field", "divergence", "curl", "scan_rotation_by_curl", "resolve_half_turn", "fourier_radius",
           "fourier_bandpass", "fourier_divergence", "BACKGROUNDS", "HALF_TURN_SKEWNESS"]

#: What :func:`subtract_background` can take off a deflection field.
BACKGROUNDS = ("plane", "mean", "none")
#: :func:`resolve_half_turn` decides only when |skewness| of the divergence is larger than this.
HALF_TURN_SKEWNESS = 0.3

_EPS = float(np.finfo(np.float32).eps)


def center_of_mass(data: np.ndarray, mask: np.ndarray, center, device: Any = None,
                   ) -> tuple[np.ndarray, np.ndarray]:
    """Intensity-weighted centre of mass of every frame, relative to *center*.

    Parameters
    ----------
    data : np.ndarray, shape (n_frames, n_pixels)
    mask : np.ndarray of bool, shape (NPxY, NPxX)
        Detector pixels to include.
    center : (x, y)
        Origin of the coordinates, normally the transmitted-beam centre.

    Returns
    -------
    com_x, com_y : np.ndarray, shape (n_frames,)
        ``com_x`` is the shift along detector columns (display x) and ``com_y``
        along detector rows (display y, pointing down the screen).  Frames with
        no intensity inside the mask give 0.
    """
    mask = np.asarray(mask, dtype=bool)
    xx, yy = pixel_grids(mask.shape, center)
    return weighted_mean_position(data, mask, xx, yy, device)


def weighted_mean_position(data: np.ndarray, mask: np.ndarray, x: np.ndarray, y: np.ndarray,
                           device: Any = None) -> tuple[np.ndarray, np.ndarray]:
    """Intensity-weighted mean of the per-pixel coordinates *x*, *y* within *mask*.

    The general form of :func:`center_of_mass` for caller-supplied coordinate
    grids; *mask*, *x* and *y* all have one entry per diffraction pixel.
    """
    m = np.asarray(mask, dtype=bool).ravel().astype(np.float32)
    x_flat = np.asarray(x, dtype=np.float32).ravel()
    y_flat = np.asarray(y, dtype=np.float32).ravel()
    weights = np.stack([m * x_flat, m * y_flat, m], axis=1)     # (n_pixels, 3)
    sums = project(data, weights, device)
    norm = np.clip(sums[:, 2], _EPS, None)
    return sums[:, 0] / norm, sums[:, 1] / norm


def rotate_field(fx: np.ndarray, fy: np.ndarray, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Rotate the vector field ``(fx, fy)`` by *angle_deg* (counter-clockwise for x right, y up)."""
    c, s = np.cos(np.radians(angle_deg)), np.sin(np.radians(angle_deg))
    fx = np.asarray(fx, dtype=np.float64)
    fy = np.asarray(fy, dtype=np.float64)
    return c * fx - s * fy, s * fx + c * fy


def magnitude_phase(fx: np.ndarray, fy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Magnitude and direction (radians, ``arctan2(fy, fx)``) of a vector field."""
    return np.hypot(fx, fy), np.arctan2(fy, fx)


def subtract_background(fx: np.ndarray, fy: np.ndarray, background: str = "plane") -> tuple[np.ndarray, np.ndarray]:
    """The deflection field ``(fx, fy)`` without its background, each component on its own.

    ``"plane"`` subtracts the least-squares plane, which is what descan (the beam wandering on the
    detector as the scan moves) and an offset beam centre add; ``"mean"`` only the offset;
    ``"none"`` returns the field unchanged.  Only finite positions are fitted, and no slope along
    an axis with fewer than 3 positions.
    """
    if background not in BACKGROUNDS:
        raise ValueError(f"background must be one of {', '.join(BACKGROUNDS)}, not {background!r}")
    fx, fy = np.asarray(fx, dtype=np.float64), np.asarray(fy, dtype=np.float64)
    if background == "none":
        return fx, fy
    ny, nx = fx.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    terms = [np.ones(fx.shape)]
    if background == "plane":
        terms += [t for t, n in ((xx - (nx - 1) / 2, nx), (yy - (ny - 1) / 2, ny)) if n >= 3]
    basis = np.stack([t.ravel() for t in terms], axis=1)

    def without(f):
        ok = np.isfinite(f).ravel()
        if not ok.any():
            return f
        coef = np.linalg.lstsq(basis[ok], f.ravel()[ok], rcond=None)[0]
        return f - (basis @ coef).reshape(f.shape)

    return without(fx), without(fy)


def integrate_field(fx: np.ndarray, fy: np.ndarray, background: str = "none", boundary: str = "mirror") -> np.ndarray:
    """Fourier integration of a 2-D vector field (iCoM / iDPC).

    Returns the scalar image whose gradient best matches ``(fx, fy)``, with its
    mean set to zero.  ``fx`` varies along columns (axis 1), ``fy`` along rows
    (axis 0).

    Parameters
    ----------
    background : "none", "plane" or "mean"
        Taken off the field first (:func:`subtract_background`).
    boundary : "mirror" or "periodic"
        A Fourier integral repeats the scan without end, so on an ordinary scan, whose opposite
        edges do not match, ``"periodic"`` bends the whole image.  ``"mirror"`` integrates the
        image and its mirror images (twice the size each way: the component across an edge changes
        sign there, the one along it does not), which always match, and keeps the scan itself.
    """
    if boundary not in ("mirror", "periodic"):
        raise ValueError(f"boundary must be 'mirror' or 'periodic', not {boundary!r}")
    fx, fy = subtract_background(fx, fy, background)
    shape = fx.shape
    if boundary == "mirror":
        fx = _mirrored(fx, x_sign=-1)
        fy = _mirrored(fy, y_sign=-1)
    ny, nx = fx.shape
    KX, KY = np.meshgrid(np.fft.fftfreq(nx), np.fft.fftfreq(ny))
    k2 = KX ** 2 + KY ** 2
    k2[0, 0] = 1.0      # avoid 0/0; the numerator is 0 there, so the mean comes out as 0
    out = np.fft.ifft2(
        (KX * np.fft.fft2(fx) + KY * np.fft.fft2(fy)) / (2j * np.pi * k2)
    ).real[:shape[0], :shape[1]]
    return out - out.mean()


def _mirrored(f: np.ndarray, x_sign: int = 1, y_sign: int = 1) -> np.ndarray:
    """*f* followed by its mirror image along each axis (the edge pixel twice), times the sign given."""
    f = np.concatenate([f, x_sign * f[:, ::-1]], axis=1)
    return np.concatenate([f, y_sign * f[::-1]], axis=0)


def fourier_divergence(fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    """Divergence of a 2-D vector field by the Fourier derivative (dCoM / dDPC), with zero mean:
    the operator ``integrate_field(..., boundary="periodic")`` inverts, so it is the Laplacian of
    that image (for any field: the curl-free part is all the divergence sees).  The scan is taken as
    periodic, so where its opposite edges do not match the outermost pixels are not reliable.

    Central differences (:func:`divergence`) have the transfer function ``i sin(2πk)`` instead
    of ``2πik``: they damp fine detail to nothing at the Nyquist frequency.  Noise at high frequencies is no longer damped:
    the bandpass filter (Settings > Windows) sets how much fine detail to keep."""
    fx = np.asarray(fx, dtype=np.float64)
    fy = np.asarray(fy, dtype=np.float64)
    ny, nx = fx.shape
    KX, KY = np.meshgrid(np.fft.fftfreq(nx), np.fft.fftfreq(ny))
    return np.fft.ifft2(2j * np.pi * (KX * np.fft.fft2(fx) + KY * np.fft.fft2(fy))).real


def divergence(fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    """Divergence of a 2-D vector field (dCoM / dDPC): ``d(fx)/dx + d(fy)/dy``."""
    return np.gradient(fx, axis=1) + np.gradient(fy, axis=0)


def curl(fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    """Curl of a 2-D vector field: ``d(fy)/dx - d(fx)/dy`` (x along columns, y along rows)."""
    return np.gradient(fy, axis=1) - np.gradient(fx, axis=0)


def _mean_abs_curl(curl_p, div_p, angles_deg, batch=64):
    """Mean |curl| of the field turned by each angle: ``cos·curl + sin·div`` of the unturned field
    (curl and divergence are linear, so one pair of derivatives serves every angle)."""
    ok = np.isfinite(curl_p) & np.isfinite(div_p)
    c_p, d_p = curl_p[ok].astype(np.float64), div_p[ok].astype(np.float64)
    out = np.empty(len(angles_deg))
    for k in range(0, len(angles_deg), batch):
        a = np.radians(np.asarray(angles_deg[k:k + batch], float))[:, None]
        out[k:k + batch] = np.abs(np.cos(a) * c_p + np.sin(a) * d_p).mean(axis=1)
    return out


def scan_rotation_by_curl(fx: np.ndarray, fy: np.ndarray, prefer_deg: float = 0.0,
                          step_deg: float = 0.01, prefer_flip: bool = False,
                          background: str = "none") -> tuple[float, bool, float]:
    """Scan rotation (and Y flip) that makes a deflection field curl-free (MATLAB Quant4D's AutoCurl).

    A CoM/DPC deflection field is the gradient of a potential, so it has no curl once it is
    expressed in the scan's frame.  *fx*, *fy* are the field in the detector frame, before the
    scan rotation and Y flip (``rotate_field(fx, fy * (-1 if flip else 1), angle)`` is the field
    in the scan frame).  Every angle (1° steps, refined to *step_deg*) is tried with and without
    the flip; the smallest mean |curl| wins.  A field and its negative have the same curl, so
    the angle is found only up to 180°: of the two, the one nearer *prefer_deg* (the current scan
    direction) is returned.  A field fits equally well with and without the flip only when it is
    symmetric (e.g. purely radial); then *prefer_flip* (the current setting) is kept.

    *background* is taken off the field first (:func:`subtract_background`): the curl of a descan
    that is not aligned with the scan turns the fitted angle.  A field that is nothing but
    background says nothing about the direction: the preferred one is returned.  The curl cannot
    tell which of the two half turns is right; :func:`resolve_half_turn` can.

    Returns
    -------
    angle_deg : float in [0, 360)
    flip : bool
        Whether the scan's Y direction is flipped.
    mean_abs_curl : float
        The remaining mean |curl| (relative to the field's mean magnitude it tells how good the fit is).
    """
    fx = np.asarray(fx, dtype=np.float64)
    fy = np.asarray(fy, dtype=np.float64)
    if fx.ndim != 2 or fx.shape != fy.shape or min(fx.shape) < 3:
        raise ValueError("the deflection images must be 2-D, of the same shape, at least 3 x 3")
    if not (np.isfinite(fx) & np.isfinite(fy)).any():
        raise ValueError("the deflection images have no finite values")
    magnitude = float(np.nanmean(np.hypot(fx, fy)))
    fx, fy = subtract_background(fx, fy, background)
    if not np.nanmax(np.hypot(fx, fy)) > 1e-6 * magnitude:
        return float(prefer_deg % 360.0), bool(prefer_flip), 0.0
    fits = {}
    for flip in (False, True):
        py = -fy if flip else fy
        curl_p, div_p = curl(fx, py), divergence(fx, py)
        coarse = np.arange(0.0, 180.0, 1.0)                 # θ and θ+180 have the same |curl|
        m = _mean_abs_curl(curl_p, div_p, coarse)
        a0 = coarse[int(np.argmin(m))]
        fine = np.arange(a0 - 1.0, a0 + 1.0 + step_deg / 2, step_deg)
        mf = _mean_abs_curl(curl_p, div_p, fine)
        k = int(np.argmin(mf))
        fits[flip] = (float(fine[k]), flip, float(mf[k]))
    keep, other = fits[bool(prefer_flip)], fits[not prefer_flip]
    scale = float(np.nanmean(np.hypot(fx, fy))) or 1.0
    tie = abs(keep[2] - other[2]) <= 1e-9 * scale              # symmetric field: no evidence either way
    angle, flip, residual = keep if (tie or keep[2] <= other[2]) else other
    return _nearer_half_turn(angle, prefer_deg), flip, residual


def _nearer_half_turn(angle: float, prefer_deg: float) -> float:
    """Of *angle* and *angle* + 180, the nearer to the preferred (current) direction, in [0, 360)."""
    candidates = np.array([angle, angle + 180.0]) % 360.0
    dist = np.abs((candidates - prefer_deg + 180.0) % 360.0 - 180.0)
    return float(candidates[int(np.argmin(dist))])


def resolve_half_turn(fx: np.ndarray, fy: np.ndarray, angle_deg: float, flip: bool, prefer_deg: float = 0.0,
                      background: str = "none") -> tuple[float, float]:
    """Choose between a scan direction and the one 180° from it, which the curl cannot tell apart.

    The rule is an assumption about the specimen: in a thin, atomically resolved one the beam is
    deflected towards the atoms, so the deflection field converges on them and its divergence (dCoM)
    has sharp negative peaks there, and iCoM comes out bright at the atoms.  The skewness of the
    divergence (central differences, smoothed twice with [1 2 1]/4 along each axis, 3 pixels at
    each border left out) is negative in the right frame and positive in the opposite one.

    *fx*, *fy* are the field in the detector frame and *angle_deg*, *flip* the fit, as for
    :func:`scan_rotation_by_curl`; *background* is taken off first.

    Returns
    -------
    angle_deg : float in [0, 360)
    skewness : float
        In the frame of the *angle_deg* given.  Within ±``HALF_TURN_SKEWNESS`` the contrast does not
        decide, and the direction nearer *prefer_deg* is returned; so it is, with 0, for a field that
        is nothing but background.
    """
    magnitude = float(np.nanmean(np.hypot(fx, fy)))
    fx, fy = subtract_background(fx, fy, background)
    if not np.nanmax(np.hypot(fx, fy)) > 1e-6 * magnitude:      # (only rounding errors are left)
        return _nearer_half_turn(angle_deg, prefer_deg), 0.0
    sx, sy = rotate_field(fx, -fy if flip else fy, angle_deg)
    s = _skewness(_trimmed(_smoothed(_smoothed(divergence(sx, sy)))))
    if s < -HALF_TURN_SKEWNESS:
        return float(angle_deg % 360.0), s
    if s > HALF_TURN_SKEWNESS:
        return float((angle_deg + 180.0) % 360.0), s
    return _nearer_half_turn(angle_deg, prefer_deg), s


def _smoothed(f: np.ndarray) -> np.ndarray:
    """*f* smoothed with [1 2 1]/4 along both axes (the edge pixels repeated outwards)."""
    for axis in (0, 1):
        p = np.pad(f, [(1, 1) if k == axis else (0, 0) for k in (0, 1)], mode="edge")
        p = np.moveaxis(p, axis, 0)
        f = np.moveaxis((p[:-2] + 2 * p[1:-1] + p[2:]) / 4, 0, axis)
    return f


def _trimmed(f: np.ndarray, border: int = 3, shortest: int = 12) -> np.ndarray:
    """*f* without *border* pixels at each end of the axes at least *shortest* long."""
    return f[tuple(slice(border, -border) if n >= shortest else slice(None) for n in f.shape)]


def _skewness(f: np.ndarray) -> float:
    """Population skewness of the finite values (0 for a constant)."""
    v = f[np.isfinite(f)]
    v = v - v.mean() if v.size else np.zeros(1)
    var = float(np.mean(v ** 2))
    return float(np.mean(v ** 3) / var ** 1.5) if var > 0 else 0.0


def fourier_radius(shape) -> np.ndarray:
    """Spatial frequency of every Fourier component (``fft2`` order) in cycles per scan width:
    ``nx * hypot(fx, fy)`` with ``fx``, ``fy`` in cycles per pixel.  Along x this is the index of
    the transform (-nx/2 .. nx/2 - 1); along y a pixel of the transform is nx/ny of these units, so
    a radius is the same spatial frequency in every direction, also on a non-square scan (as the
    MATLAB version's ``quant4d.integrateCoM``)."""
    ny, nx = int(shape[0]), int(shape[1])
    kx, ky = np.meshgrid(np.fft.fftfreq(nx) * nx, np.fft.fftfreq(ny) * nx)
    return np.hypot(kx, ky)


def fourier_bandpass(image: np.ndarray, low: float, high: float, boundary: str = "periodic") -> np.ndarray:
    """Keep the spatial frequencies with ``low <= |k| <= high`` (cycles per scan width, see
    :func:`fourier_radius`), as MATLAB Quant4D's iCoM/dCoM bandpass filter.  A filter that keeps everything returns *image*.

    ``boundary="mirror"`` filters the image together with its mirror images, as
    :func:`integrate_field` makes it, so an image whose opposite edges do not match gets no ringing
    from them.  The limits are the same spatial frequencies either way."""
    image = np.asarray(image, dtype=np.float64)
    ny, nx = image.shape
    if boundary == "mirror":
        kr = fourier_radius((2 * ny, 2 * nx)) / 2           # cycles per width of the scan, not of the mirrored image
    elif boundary == "periodic":
        kr = fourier_radius(image.shape)
    else:
        raise ValueError(f"boundary must be 'mirror' or 'periodic', not {boundary!r}")
    keep = (kr >= low) & (kr <= high)
    if keep.all():
        return image
    padded = _mirrored(image) if boundary == "mirror" else image
    return np.real(np.fft.ifft2(np.fft.fft2(padded) * keep))[:ny, :nx]
