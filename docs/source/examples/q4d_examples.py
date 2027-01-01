"""Simulated datasets and small helpers for the Quant4D example notebooks.

Keep this file beside the notebooks.  Every ``simulate_*`` function returns a :class:`Scan`: the
dataset ``data`` with the axes ``(ry, rx, py, px)`` that Quant4D and py4DSTEM share, what an
experimenter would know (voltage, convergence angle, scan step), and ``truth``, what an
experimenter would not know, so that each notebook can check its result.

The physics is deliberately simple, and each function says what it leaves out.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.fft as sfft
from scipy.ndimage import gaussian_filter, map_coordinates


@dataclass
class Scan:
    """A simulated 4D-STEM scan; ``data`` is ``(ry, rx, py, px)``."""
    data: np.ndarray
    kV: float
    semiangle_mrad: float
    step: float                             # scan step, in `step_units`
    step_units: str
    truth: dict = field(default_factory=dict)

    def __repr__(self):
        ry, rx, py, px = self.data.shape
        return (f"Scan of {rx} x {ry} positions, step {self.step:g} {self.step_units}; "
                f"{px} x {py} detector, {self.data.dtype}, {self.data.nbytes / 1e6:.0f} MB; "
                f"{self.kV:g} kV, {self.semiangle_mrad:g} mrad")


# ---------------------------------------------------------------------------
# Electrons
# ---------------------------------------------------------------------------
def wavelength(kV: float) -> float:
    """Relativistic electron wavelength, in Å."""
    V = kV * 1e3
    return 12.2643 / np.sqrt(V * (1 + 0.978476e-6 * V))


def interaction(kV: float) -> float:
    """Interaction constant sigma, in rad / (V Å)."""
    V = kV * 1e3
    return 2 * np.pi / (wavelength(kV) * V) * (510998.95 + V) / (2 * 510998.95 + V)


def _rotation(deg: float) -> np.ndarray:
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[c, -s], [s, c]])


# ---------------------------------------------------------------------------
# Atomic resolution: a multislice simulation
# ---------------------------------------------------------------------------
_A0, _CELL = 0.529177, 3.905               # Bohr radius and the perovskite cell, Å


def _transmission(atoms, n, size, kV, rng, rms):
    """exp(i sigma V) of one slice; *atoms* is a list of (Z, x, y).  Screened Coulomb (Thomas-Fermi) atoms."""
    k = sfft.fftfreq(n, size / n)
    k2 = k[None, :] ** 2 + k[:, None] ** 2
    vk = np.zeros((n, n), complex)
    for Z in sorted({a[0] for a in atoms}):
        xy = np.array([a[1:] for a in atoms if a[0] == Z], float)
        xy = xy + rng.normal(0, rms, xy.shape)
        screen = 0.8853 * _A0 / Z ** (1 / 3)
        f = 47.878 * Z / (2 * np.pi ** 2 * _A0) / (k2 + 1 / (2 * np.pi * screen) ** 2)      # V Å^2
        vk += f * np.einsum("aj,ai->ji", np.exp(-2j * np.pi * np.outer(xy[:, 1], k)),
                            np.exp(-2j * np.pi * np.outer(xy[:, 0], k)))
    keep = k2 < (k.max() * 2 / 3) ** 2                                                     # no aliasing
    v = sfft.ifft2(vk * keep).real * (n / size) ** 2
    return sfft.ifft2(sfft.fft2(np.exp(1j * interaction(kV) * v)) * keep).astype(np.complex64)


def simulate_perovskite(scan=(64, 64), step=0.2, semiangle=21.0, defocus=0.0, kV=300.0, cells=6, dose=20000.0,
                        scan_rotation=12.0, beam_offset=(3.0, -2.0), descan=0.0, phonons=3, seed=1) -> Scan:
    """A thin SrTiO3 / BaTiO3 interface along [001]: a multislice simulation with Poisson noise.

    The left half of the 4 x 4 cell model has Sr on its A sites and the right half Ba, on one common
    lattice.  The atoms vibrate (``phonons`` frozen configurations).

    *scan* (ry, rx); *step* and *defocus* in Å (positive: underfocus); *cells*: thickness in unit cells of
    3.9 Å; *dose*: electrons per pattern; *scan_rotation*: degrees between the scan and the detector;
    *beam_offset*: of the transmitted beam from the middle of the detector, whole pixels (x, y); *descan*: how far
    the pattern drifts over the detector from one side of the scan to the other, in pixels.

    Left out: bonding, inelastic scattering, source size and the detector's point spread.
    """
    rng = np.random.default_rng(seed)
    n, n_det, size = 160, 126, 4 * _CELL
    lam = wavelength(kV)
    k = sfft.fftfreq(n, size / n)
    kx, ky = k[None, :], k[:, None]
    k2 = kx ** 2 + ky ** 2
    keep = k2 < (k.max() * 2 / 3) ** 2
    dk_mrad = lam / size * 1e3

    def model():
        """The atoms of the two slices of a unit cell: the AO layer and the TiO2 layer."""
        ao, tio2 = [], []
        for i in range(4):
            for j in range(4):
                x, y = i * _CELL, j * _CELL
                ao += [(38 if i < 2 else 56, x, y), (8, x + _CELL / 2, y + _CELL / 2)]
                tio2 += [(22, x + _CELL / 2, y + _CELL / 2), (8, x + _CELL / 2, y), (8, x, y + _CELL / 2)]
        return ao, tio2

    # the probe: a flat aperture with a soft edge one pixel wide, so its disk is not jagged
    edge = np.clip((semiangle - lam * np.sqrt(k2) * 1e3) / dk_mrad + 0.5, 0, 1)
    aperture = np.sqrt(edge) * np.exp(1j * np.pi * lam * defocus * k2)
    aperture = (aperture / np.sqrt((np.abs(aperture) ** 2).sum())).astype(np.complex64)
    step_through = (np.exp(-1j * np.pi * lam * (_CELL / 2) * k2) * keep).astype(np.complex64)

    # probe positions: the scan grid, turned by the scan rotation, about the middle of the model
    ny, nx = scan
    gx, gy = np.meshgrid((np.arange(nx) - (nx - 1) / 2) * step, (np.arange(ny) - (ny - 1) / 2) * step)
    px, py = np.tensordot(_rotation(scan_rotation), np.stack([gx, gy]), 1) + size / 2
    px = px - _CELL / 2                                          # the interface is in the middle
    shift = np.stack([gx / max(nx * step, 1e-9), gy / max(ny * step, 1e-9)]) * descan

    lo = (n - n_det) // 2
    intensity = np.zeros((ny * nx, n_det, n_det), np.float32)
    flat_x, flat_y = px.ravel(), py.ravel()
    sx, sy = shift[0].ravel(), shift[1].ravel()
    for c in range(phonons):
        ao, tio2 = model()
        slices = [_transmission(layer, n, size, kV, rng, 0.08) for _ in range(cells) for layer in (ao, tio2)]
        for s in range(0, ny * nx, 128):
            sel = slice(s, s + 128)
            x, y = flat_x[sel, None], flat_y[sel, None]
            psi = aperture * (np.exp(-2j * np.pi * k * y)[:, :, None] * np.exp(-2j * np.pi * k * x)[:, None, :])
            psi = psi.astype(np.complex64)
            for t in slices:
                psi = sfft.ifft2(psi, workers=-1, overwrite_x=True) * t
                psi = sfft.fft2(psi, workers=-1, overwrite_x=True) * step_through
            if descan:                                          # a phase ramp about the probe moves the pattern
                r = sfft.ifft2(psi, workers=-1)
                grid = np.arange(n) * size / n
                wx = (grid - x + size / 2) % size - size / 2
                wy = (grid - y + size / 2) % size - size / 2
                r *= (np.exp(2j * np.pi * wy * sy[sel, None] / size)[:, :, None]
                      * np.exp(2j * np.pi * wx * sx[sel, None] / size)[:, None, :]).astype(np.complex64)
                psi = sfft.fft2(r, workers=-1)
            I = sfft.fftshift(np.abs(psi) ** 2, axes=(1, 2))
            ox, oy = (int(round(v)) for v in beam_offset)
            intensity[sel] += I[:, lo - oy: lo - oy + n_det, lo - ox: lo - ox + n_det] / phonons

    # the truth: the projected potential's phase, smeared by the vibrations, seen on the scan grid
    still = [_transmission(layer, n, size, kV, np.random.default_rng(0), 0.0) for layer in model()]
    total_phase = cells * sum(np.angle(t) for t in still)
    total_phase = gaussian_filter(total_phase, 0.08 / (size / n), mode="wrap")
    probe = np.abs(sfft.ifft2(aperture)) ** 2
    probe /= probe.sum()
    blurred = sfft.ifft2(sfft.fft2(total_phase) * np.conj(sfft.fft2(probe))).real

    def on_scan(image):
        at = np.stack([py, px]) / (size / n)
        return map_coordinates(image, at, order=3, mode="grid-wrap")

    def phase_at(fine_step, shape):
        """The true phase of the scanned area in *shape* pixels of *fine_step* Å, scan axes."""
        fx, fy = np.meshgrid(*((np.arange(m) - (m - 1) / 2) * fine_step for m in shape[::-1]))
        x, y = np.tensordot(_rotation(scan_rotation), np.stack([fx, fy]), 1) + size / 2
        return map_coordinates(total_phase, np.stack([y, x - _CELL / 2]) / (size / n), order=3, mode="grid-wrap")

    data = rng.poisson(intensity * dose).astype(np.uint16).reshape(ny, nx, n_det, n_det)
    centre = np.array([n_det / 2 + ox, n_det / 2 + oy])
    return Scan(data, kV, semiangle, step, "A", dict(
        beam_xy=centre, mrad_per_px=dk_mrad, scan_rotation=scan_rotation, defocus=defocus,
        phase=on_scan(total_phase), phase_at=phase_at, phase_probe=on_scan(blurred), thickness=cells * _CELL,
        cell=_CELL, patterns=intensity.reshape(ny, nx, n_det, n_det), BaTiO3=(px + _CELL / 2) % size >= size / 2))


def series_of(scan: Scan, doses, shifts, seed=2):
    """The same area recorded again with other *doses* (electrons per pattern) and the beam moved by
    *shifts* (whole pixels, x and y): a list of datasets."""
    rng = np.random.default_rng(seed)
    clean = scan.truth["patterns"]
    return [rng.poisson(np.roll(clean, (sy, sx), axis=(2, 3)) * d).astype(np.uint16) for d, (sx, sy) in zip(doses, shifts)]


# ---------------------------------------------------------------------------
# Nanobeam diffraction: disks on a lattice
# ---------------------------------------------------------------------------
def _disk_patterns(shape, centres, amps, radius, soft=1.0):
    """Sum of soft-edged disks for many patterns: *centres* (n, spots, 2) as (x, y), *amps* (n, spots)."""
    ny, nx = shape
    out = np.zeros((len(centres), ny, nx), np.float32)
    R = int(np.ceil(radius + 2 * soft)) + 1
    w = np.arange(-R, R + 1)
    frame = np.arange(len(centres))
    for s in range(centres.shape[1]):
        c, a = centres[:, s], amps[:, s]
        base = np.round(c).astype(int)
        dx = w[None, :] - (c[:, 0] - base[:, 0])[:, None]
        dy = w[None, :] - (c[:, 1] - base[:, 1])[:, None]
        d = np.hypot(dy[:, :, None], dx[:, None, :])
        disk = np.clip((radius - d) / soft + 0.5, 0, 1) * a[:, None, None]
        iy, ix = base[:, 1, None] + w, base[:, 0, None] + w
        ok = ((iy >= 0) & (iy < ny))[:, :, None] & ((ix >= 0) & (ix < nx))[:, None, :]
        f, j, i = np.nonzero(ok)
        out[frame[f], iy[f, j], ix[f, i]] += disk[f, j, i]
    return out


def _grain_texture(shape, sigma, rng):
    t = gaussian_filter(rng.standard_normal(shape), sigma, mode="reflect")
    return t / t.std()


def simulate_strained_layer(scan=(40, 80), step=1.0, n_det=128, semiangle=1.5, mrad_per_px=0.28, kV=300.0,
                            dose=4000.0, misfit=0.015, descan=(3.0, 2.0), seed=3) -> Scan:
    """Nanobeam diffraction of a strained layer between two slabs of its substrate (Si [001]-like).

    The scan is 80 nm x 40 nm; the layer is 24 nm wide and its lattice is stretched by *misfit* along
    x (the growth direction) with diffuse interfaces, and not at all along y.  The pattern drifts over the detector by
    *descan* pixels (x, y) during the scan, as on a real microscope, and every spot's intensity varies
    with position (bending, thickness).

    Kinematical: the disks are uniform and only their positions carry the strain.
    """
    rng = np.random.default_rng(seed)
    ny, nx = scan
    X, Y = np.meshgrid(np.arange(nx) * step, np.arange(ny) * step)
    edge = lambda x0: 0.5 * (1 + np.tanh((X - x0) / 2.0))                          # noqa: E731
    layer = edge(28.0) - edge(52.0)
    exx = misfit * layer
    g = wavelength(kV) / 1.920 * 1e3 / mrad_per_px                                 # (220) spacing, in pixels
    order = 3
    hk = np.array([(h, k) for h in range(-order, order + 1) for k in range(-order, order + 1)])
    turn = _rotation(8.0)                                                          # crystal to detector
    u = X / X.max() - 0.5
    v = Y / Y.max() - 0.5
    ox = n_det / 2 + 1.6 + descan[0] * (u + 0.25 * u * v)
    oy = n_det / 2 - 2.3 + descan[1] * (v - 0.3 * u ** 2)
    spots = np.stack([hk[:, 0][None, None] * g / (1 + exx[..., None]),
                      np.broadcast_to(hk[:, 1] * g, (ny, nx, len(hk)))], -1)
    spots = spots @ turn.T + np.stack([ox, oy], -1)[:, :, None]
    r2 = (hk ** 2).sum(1)
    amp = np.where(r2 == 0, 1.0, 0.16 * np.exp(-r2 / 7.0))
    wobble = np.stack([np.ones(scan) if r == 0 else np.exp(0.15 * _grain_texture(scan, 5, rng)) for r in r2], -1)
    composition = 1 + 0.45 * layer[..., None] * (r2 > 0)                            # the layer scatters more
    amps = amp * wobble * composition
    radius = semiangle / mrad_per_px
    clean = _disk_patterns((n_det, n_det), spots.reshape(-1, len(hk), 2), amps.reshape(-1, len(hk)), radius)
    yy, xx = np.mgrid[:n_det, :n_det]
    clean += 0.012 * np.exp(-np.hypot(xx - n_det / 2, yy - n_det / 2) / 22.0).astype(np.float32)
    clean *= dose / clean.sum((1, 2)).mean()
    data = rng.poisson(clean).astype(np.uint16).reshape(ny, nx, n_det, n_det)
    return Scan(data, kV, semiangle, step, "nm", dict(
        exx=exx, layer=layer, origin_x=ox, origin_y=oy, mrad_per_px=mrad_per_px, radius_px=radius, g_px=g,
        crystal_rotation=8.0))


def vacuum_probe(scan: Scan, n=40, dose=20000.0, seed=4) -> np.ndarray:
    """The probe recorded through vacuum beside the specimen: *n* patterns added up."""
    rng = np.random.default_rng(seed)
    shape = scan.data.shape[2:]
    centre = np.array([[[shape[1] / 2, shape[0] / 2]]])
    disk = _disk_patterns(shape, centre, np.ones((1, 1)), scan.truth["radius_px"])[0]
    return rng.poisson(disk / disk.sum() * dose * n).astype(np.float32)


def simulate_superalloy(scan=(64, 64), step=4.0, n_det=128, semiangle=1.2, mrad_per_px=0.28, kV=300.0,
                        dose=3000.0, seed=5) -> Scan:
    """Ordered gamma' cuboids (L1_2) in a disordered gamma matrix (fcc), a nickel superalloy along [001].

    Both phases share one fcc lattice, so both give the spots with h and k even; only the ordered
    precipitates give the weak superlattice spots (100, 110, ...).  Spot intensities also vary with
    bending, equally in both phases, which is what hides the precipitates in an ordinary dark-field image.
    """
    rng = np.random.default_rng(seed)
    ny, nx = scan
    X, Y = np.meshgrid(np.arange(nx) * step, np.arange(ny) * step)
    order_map = np.zeros(scan)
    pitch, half = 64.0, 22.0
    for cx in np.arange(pitch / 2, nx * step, pitch):
        for cy in np.arange(pitch / 2, ny * step, pitch):
            x0, y0 = np.array([cx, cy]) + rng.uniform(-6, 6, 2)
            a = half * rng.uniform(0.75, 1.1)
            # a superellipse: a cuboid with rounded corners
            r = (np.abs((X - x0) / a) ** 5 + np.abs((Y - y0) / a) ** 5) ** 0.2
            order_map = np.maximum(order_map, np.clip((1 - r) * a / step + 0.5, 0, 1))
    g = wavelength(kV) / 3.58 * 1e3 / mrad_per_px                                  # (100) spacing, in pixels
    hk = np.array([(h, k) for h in range(-4, 5) for k in range(-4, 5)])
    fundamental = (hk % 2 == 0).all(1)
    r2 = (hk ** 2).sum(1)
    centre = np.array([n_det / 2 - 1.3, n_det / 2 + 2.2])
    spots = np.broadcast_to(hk @ _rotation(17.0).T * g + centre, (ny * nx, len(hk), 2))
    amp = np.where(r2 == 0, 1.0, np.where(fundamental, 0.15, 0.011) * np.exp(-r2 / 18.0))
    bend = np.stack([np.ones(scan) if r == 0 else np.exp(0.4 * _grain_texture(scan, 7, rng)) for r in r2], -1)
    amps = amp * bend * np.where(fundamental, 1.0, order_map[..., None])
    clean = _disk_patterns((n_det, n_det), spots, amps.reshape(ny * nx, -1), semiangle / mrad_per_px)
    yy, xx = np.mgrid[:n_det, :n_det]
    diffuse = np.exp(-np.hypot(xx - centre[0], yy - centre[1]) / 20.0).astype(np.float32)
    thickness = np.exp(0.12 * _grain_texture(scan, 12, rng)).ravel()[:, None, None]
    clean += (0.01 * thickness * diffuse).astype(np.float32)
    clean *= dose / clean.sum((1, 2)).mean()
    data = rng.poisson(clean).astype(np.uint16).reshape(ny, nx, n_det, n_det)
    return Scan(data, kV, semiangle, step, "nm", dict(
        ordered=order_map, beam_xy=centre, g_px=g, mrad_per_px=mrad_per_px,
        a_xy=_rotation(17.0) @ [g, 0], b_xy=_rotation(17.0) @ [0, g]))


# ---------------------------------------------------------------------------
# Lorentz (field-free) STEM: a magnetic film
# ---------------------------------------------------------------------------
def simulate_vortex(scan=(64, 64), step=16.0, n_det=96, semiangle=0.4, mrad_per_px=0.0125, kV=300.0,
                    Bs_t=20.0, dose=8000.0, scan_rotation=35.0, grains=0.05, descan=2.0, film=True, seed=6) -> Scan:
    """A square soft-magnetic film in its flux-closure (Landau) state: four domains about a vortex.

    The field lies in the film and turns the beam by ``e lambda B t / h`` at right angles to it:
    about 9.5 microradians for *Bs_t* = 20 T nm at 300 kV.  The crystal grains of a real film also
    redistribute the intensity inside the disk (*grains*), which a segmented detector mistakes for a
    deflection.  The pattern drifts by *descan* pixels over the scan.  ``film=False`` gives the reference:
    the same scan through vacuum.  Diffraction out of the disk is left out.
    """
    rng = np.random.default_rng(seed)
    ny, nx = scan
    gx, gy = np.meshgrid((np.arange(nx) - (nx - 1) / 2) * step, (np.arange(ny) - (ny - 1) / 2) * step)
    x, y = gx / (nx * step / 2), gy / (ny * step / 2)
    # flux runs round the square along its edges; walls of finite width on the diagonals
    w = 0.06
    s = 0.5 * (1 + np.tanh((np.abs(y) - np.abs(x)) / w))
    mx, my = -s * np.tanh(y / w), (1 - s) * np.tanh(x / w)
    norm = np.hypot(mx, my)
    mx, my = mx / np.maximum(norm, 1e-6), my / np.maximum(norm, 1e-6)
    core = np.hypot(x, y) < w / 2
    mx[core] *= 0.3
    my[core] *= 0.3
    beta = 1.602177e-19 * wavelength(kV) * 1e-10 * Bs_t * 1e-9 / 6.62607e-34       # rad
    if not film:
        grains, mx, my = 0.0, 0 * mx, 0 * my
    # Lorentz force on an electron (charge -e) moving along +z, x right and y down: F is along (By, -Bx)
    bx, by = beta * my, -beta * mx
    dx, dy = np.tensordot(_rotation(scan_rotation), np.stack([bx, by]), 1) * 1e3 / mrad_per_px
    ox = n_det / 2 + 1.4 + descan * gx / (nx * step)
    oy = n_det / 2 - 0.8 - 0.6 * descan * gy / (ny * step)
    centres = np.stack([ox + dx, oy + dy], -1).reshape(-1, 1, 2)
    radius = semiangle / mrad_per_px
    clean = _disk_patterns((n_det, n_det), centres, np.ones((ny * nx, 1)), radius)
    if grains:
        # a smooth pattern of bright and dark bands in the disk, different in each grain (about 50 nm)
        seeds = rng.uniform(0, 1, (400, 2)) * [nx * step, ny * step]
        px, py = gx + nx * step / 2, gy + ny * step / 2
        which = np.argmin((px.ravel()[:, None] - seeds[:, 0]) ** 2 + (py.ravel()[:, None] - seeds[:, 1]) ** 2, 1)
        bands = np.stack([_grain_texture((n_det, n_det), radius / 4, rng) for _ in range(40)]).astype(np.float32)
        clean *= np.clip(1 + grains * bands[which % 40], 0.1, None)
    clean *= dose / clean.sum((1, 2)).mean()
    data = rng.poisson(clean).astype(np.uint16).reshape(ny, nx, n_det, n_det)
    return Scan(data, kV, semiangle, step, "nm", dict(
        bx=Bs_t * mx, by=Bs_t * my, beta_urad=beta * 1e6, deflection_x=bx * 1e6, deflection_y=by * 1e6,
        scan_rotation=scan_rotation, mrad_per_px=mrad_per_px, Bs_t=Bs_t))


# ---------------------------------------------------------------------------
# Working with an open Quant4D window
# ---------------------------------------------------------------------------
def avoid_stall():
    """Call once, straight after ``%gui qt``, so that Run All does not stop at the next cell.

    Now and then ipykernel (seen with 7.4) misses the request for the cell that follows ``%gui qt`` and waits
    until another cell is run.  This makes it look again every second.
    """
    from IPython import get_ipython
    from PyQt5.QtCore import QTimer
    app = getattr(getattr(get_ipython(), "kernel", None), "app", None)
    loop = getattr(app, "qt_event_loop", None)
    if loop is None:
        return
    timer = QTimer(loop)
    timer.timeout.connect(lambda: loop.quit() if getattr(app, "_in_event_loop", False) else None)
    timer.start(1000)


def configure(win, **sections):
    """Set up the analysis in an open Quant4D window, as the controls would.

    Each keyword is a section of Quant4D's analysis state (``mode``, ``calibration``, ``annular``,
    ``virtual``, ``custom``, ``roi``) with the values to change, the same ones a session file holds.
    Returns when the images are up to date.
    """
    from quant4d.callbacks.state import apply, capture
    state = capture(win)
    for name, value in sections.items():
        if name not in state:
            raise KeyError(f"no section {name!r} in the analysis state")
        state[name] = {**state[name], **value} if isinstance(value, dict) else value
    apply(win, {k: v for k, v in state.items() if k not in ("display", "windows")})
    settle(win)


def settle(win, timeout=120.0):
    """Wait until Quant4D has finished computing and its images are up to date."""
    import time
    from PyQt5.QtWidgets import QApplication
    end = time.time() + timeout
    while True:
        QApplication.processEvents()
        if not win.computeThread.busy or time.time() > end:
            QApplication.processEvents()
            return
        time.sleep(0.01)


def snapshot(win, *ids, width=330):
    """Quant4D's main window and the image windows *ids* (shown if they are hidden), side by side."""
    from io import BytesIO
    from PIL import Image
    from PyQt5.QtCore import QBuffer
    from quant4d.callbacks.window_manager import setWindowShown
    settle(win)
    for i in ids:
        setWindowShown(win, i, True)
    settle(win)
    shots = []
    for w in [win] + [win.Fig[i] for i in ids]:
        buf = QBuffer()
        buf.open(QBuffer.ReadWrite)
        w.grab().save(buf, "PNG")
        im = Image.open(BytesIO(bytes(buf.data()))).convert("RGB")
        shots.append(im.resize((width, round(im.height * width / im.width)), Image.LANCZOS))
    out = Image.new("RGB", (sum(s.width + 10 for s in shots) - 10, max(s.height for s in shots)), "white")
    x = 0
    for s in shots:
        out.paste(s, (x, 0))
        x += s.width + 10
    return out


def panels(images, *, titles=None, cmaps="gray", step=None, units="", size=3.1, limits=None, cols=None, labels=None):
    """Images side by side with a scale in *units* (*step* per pixel) and a colour bar for each."""
    import matplotlib.pyplot as plt
    n = len(images)
    cols = cols or n
    rows = -(-n // cols)
    height = max(0.8 * size * max(np.shape(im)[0] / np.shape(im)[1] for im in images) + 0.6, 0.6 * size)
    fig, axes = plt.subplots(rows, cols, figsize=(size * cols, height * rows), squeeze=False, layout="constrained")
    for i, ax in enumerate(axes.ravel()):
        if i >= n:
            ax.axis("off")
            continue
        im = np.asarray(images[i])
        ext = None if step is None else (-step / 2, (im.shape[1] - .5) * step, (im.shape[0] - .5) * step, -step / 2)
        lim = limits[i] if limits and limits[i] is not None else (None, None)
        h = ax.imshow(im, cmap=cmaps if isinstance(cmaps, str) else cmaps[i], extent=ext, vmin=lim[0], vmax=lim[1])
        ax.set_title(titles[i] if titles else "", fontsize=10)
        if im.ndim == 2:
            fig.colorbar(h, ax=ax, shrink=0.75, label=labels[i] if labels else None)
        if step is None:
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            ax.set_xlabel(units)
    return fig, axes


def correlation(a, b, mask=None) -> float:
    """Pearson correlation of two images."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if mask is not None:
        a, b = a[mask], b[mask]
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])
