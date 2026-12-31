"""
Unit tests for callbacks.compute — pure functions, no Qt.

The dataset is a deliberately non-square scan of non-square patterns with an
off-diagonal beam centre.  Each function is checked against a slow,
obviously-correct reference written out in the test.
"""
import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute import backend

NFY, NFX, NPY, NPX = 3, 5, 8, 12
CENTER = (5.3, 2.6)       # (x, y)


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(7)
    return rng.random((NFY * NFX, NPY * NPX), dtype=np.float32)


@pytest.fixture(scope="module")
def k():
    return compute.radial_index((NPY, NPX), CENTER, 0.5)


def _cube(data):
    return data.reshape(NFY * NFX, NPY, NPX)


# --------------------------------------------------------------------- project
def test_project_matches_matmul(data):
    w = np.random.default_rng(1).random((NPY * NPX, 3)).astype(np.float32)
    np.testing.assert_allclose(compute.project(data, w), data @ w, rtol=1e-5)
    np.testing.assert_allclose(compute.project(data, w[:, 0]), data @ w[:, 0], rtol=1e-5)


def test_project_integer_data_does_not_overflow():
    d = np.full((4, 300), 250, dtype=np.uint8)
    out = compute.project(d, np.ones(300, dtype=bool))
    assert out.dtype == np.float32
    np.testing.assert_array_equal(out, 250 * 300)


def test_project_chunks_give_the_same_answer(data, monkeypatch):
    ints = (data * 1000).astype(np.uint16)
    w = np.arange(NPY * NPX, dtype=np.float32)
    whole = compute.project(ints, w)
    monkeypatch.setattr(backend, "CHUNK_BYTES", 1)      # one frame per chunk
    np.testing.assert_array_equal(compute.project(ints, w), whole)


def test_project_rejects_mismatched_weights(data):
    with pytest.raises(ValueError, match="do not match"):
        compute.project(data, np.ones(5))


def test_project_frames_matches_matmul(data, monkeypatch):
    w = np.linspace(0.0, 1.0, NFY * NFX)
    np.testing.assert_allclose(compute.project_frames(data, w), w @ data, rtol=1e-5)
    ints = (data * 1000).astype(np.uint16)
    whole = compute.project_frames(ints, w)
    np.testing.assert_allclose(whole, w @ ints.astype(np.float64), rtol=1e-5)
    monkeypatch.setattr(backend, "CHUNK_BYTES", 1)      # one frame per chunk
    np.testing.assert_allclose(compute.project_frames(ints, w), whole, rtol=1e-6)
    with pytest.raises(ValueError):
        compute.project_frames(data, np.ones(3))


def test_resolve_device_none_is_cpu():
    assert compute.resolve_device(None) is None


def test_gpu_request_falls_back_to_cpu_without_cuda(data, monkeypatch):
    monkeypatch.setattr(backend, "_TORCH_AVAILABLE", False)
    mask = np.ones((NPY, NPX), bool)
    np.testing.assert_allclose(compute.masked_sum(data, mask, "cuda:0"), data.sum(axis=1), rtol=1e-5)


# --------------------------------------------------------------------- annular
def test_radial_index_is_centred_on_xy(k):
    assert k.shape == (NPY, NPX)
    assert k[3, 5] == 0                                  # pixel (x=5, y=3) is nearest the centre
    assert k[0, 11] == int(np.hypot(11 - 5.3, 0 - 2.6) / 0.5)


def test_ring_integrals_sum_to_annular_image(data, k):
    rings = compute.ring_integrals(data, k)
    assert rings.shape == (NFY * NFX, k.max() + 1)
    for ri, ro in ((0, k.max() + 1), (2, 7), (5, 6)):
        mask = compute.annular_mask(k, ri, ro)
        expected = _cube(data)[:, mask].sum(axis=1)
        np.testing.assert_allclose(rings[:, ri:ro].sum(axis=1), expected, rtol=1e-5)
        np.testing.assert_allclose(compute.masked_sum(data, mask), expected, rtol=1e-5)


def test_annular_mask_ends_at_the_outer_radius():
    """Rings ri .. ro - 1: the disc drawn at the outer radius (it used to hold one ring more)."""
    shape, center, width, n = (90, 100), (47.3, 44.1), 12.6 / 13, 13
    kk = compute.radial_index(shape, center, width)
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    r = np.hypot(xx - center[0], yy - center[1])
    disc = compute.annular_mask(kk, 0, n)
    np.testing.assert_array_equal(disc, r < 12.6)
    assert disc.sum() == pytest.approx(np.pi * 12.6 ** 2, rel=0.02)
    outside = compute.annular_mask(kk, n, kk.max() + 1)
    np.testing.assert_array_equal(disc.astype(int) + outside, 1)            # [0, a] and [a, max] share nothing
    np.testing.assert_array_equal(compute.annular_mask(kk, 5, 5), kk == 5)  # never less than one ring


# ------------------------------------------------------------------------- CoM
def test_center_of_mass_reference(data, k):
    mask = compute.annular_mask(k, 1, 9)
    cx, cy = compute.center_of_mass(data, mask, CENTER)
    for f, frame in enumerate(_cube(data)):
        tot = sx = sy = 0.0
        for y in range(NPY):
            for x in range(NPX):
                if mask[y, x]:
                    tot += frame[y, x]
                    sx += frame[y, x] * (x - CENTER[0])
                    sy += frame[y, x] * (y - CENTER[1])
        assert cx[f] == pytest.approx(sx / tot, rel=1e-4, abs=1e-5)
        assert cy[f] == pytest.approx(sy / tot, rel=1e-4, abs=1e-5)


def test_center_of_mass_of_a_single_spot():
    d = np.zeros((1, NPY * NPX), np.float32)
    d[0, 6 * NPX + 9] = 3.0                              # spot at x=9, y=6
    cx, cy = compute.center_of_mass(d, np.ones((NPY, NPX), bool), (0, 0))
    assert (cx[0], cy[0]) == pytest.approx((9, 6))


def test_center_of_mass_empty_frame_is_zero():
    cx, cy = compute.center_of_mass(np.zeros((2, NPY * NPX), np.float32), np.ones((NPY, NPX), bool), CENTER)
    assert not cx.any() and not cy.any()


def test_rotate_field_quarter_turn():
    fx, fy = compute.rotate_field(np.array([1.0, 0.0]), np.array([0.0, 1.0]), 90)
    np.testing.assert_allclose(fx, [0, -1], atol=1e-12)
    np.testing.assert_allclose(fy, [1, 0], atol=1e-12)


def test_integrate_field_recovers_a_periodic_potential():
    ny, nx = 16, 24
    y, x = np.mgrid[0:ny, 0:nx]
    phi = np.sin(2 * np.pi * x / nx) + 0.5 * np.cos(2 * np.pi * 2 * y / ny)
    fx = np.fft.ifft2(2j * np.pi * np.fft.fftfreq(nx)[None, :] * np.fft.fft2(phi)).real    # exact d/dx
    fy = np.fft.ifft2(2j * np.pi * np.fft.fftfreq(ny)[:, None] * np.fft.fft2(phi)).real    # exact d/dy
    out = compute.integrate_field(fx, fy, boundary="periodic")
    np.testing.assert_allclose(out, phi - phi.mean(), atol=1e-10)


def test_divergence_of_a_linear_field():
    y, x = np.mgrid[0:6, 0:9].astype(float)
    np.testing.assert_allclose(compute.divergence(2 * x, 3 * y), 5.0)


# ------------------------------------------------------------------------- DPC
def _dpc_reference(data, k, center, ri, ro, ann_width, nseg, nrung, dr):
    """Segment by segment: integrate each segment, place it at its analytic centroid."""
    ann = ((k >= ri) & (k < ro)).ravel()
    yy, xx = np.mgrid[0:NPY, 0:NPX]
    x, y = (xx - center[0]).ravel(), (yy - center[1]).ravel()
    ang = np.degrees(np.arctan2(y, x)) % 360.0
    rad = np.hypot(x, y)
    edges = np.linspace(ri * ann_width, ro * ann_width, nrung + 1)
    width = 360.0 / nseg
    starts = np.array([dr + i * width for i in range(nseg)]) % 360.0
    half = np.pi / nseg
    X = np.zeros(data.shape[0])
    Y = np.zeros_like(X)
    N = np.zeros_like(X)
    for r in range(nrung):
        lo_r, hi_r = edges[r], edges[r + 1]
        r_c = (2 / 3) * (hi_r ** 3 - lo_r ** 3) / (hi_r ** 2 - lo_r ** 2) * np.sin(half) / half
        rung = (rad >= lo_r) & (rad < hi_r)
        for s in range(nseg):
            lo, hi = starts[s], (starts[s] + width) % 360.0
            wedge = (ang >= lo) & (ang < hi) if lo < hi else (ang >= lo) | (ang < hi)
            sel = ann & rung & wedge
            mid = np.radians((starts[s] + 0.5 * width) % 360.0)
            seg = data[:, sel].astype(np.float64).sum(axis=1)       # this segment's signal
            X += r_c * np.cos(mid) * seg
            Y += r_c * np.sin(mid) * seg
            N += seg
    N = N.clip(np.finfo(np.float32).eps, None)
    return X / N, Y / N


@pytest.mark.parametrize("nseg, nrung, dr", [(4, 1, 0), (4, 3, 45), (8, 2, 30), (6, 1, 200), (3, 4, 359.5)])
def test_segmented_dpc_matches_segment_by_segment_reference(data, k, nseg, nrung, dr):
    ri, ro, ann_width = 1, 9, 0.5
    w = compute.segment_weights(compute.annular_mask(k, ri, ro), CENTER, ri * ann_width, ro * ann_width, nseg, nrung, dr)
    got_x, got_y = compute.segmented_dpc(data, w)
    ref_x, ref_y = _dpc_reference(data, k, CENTER, ri, ro, ann_width, nseg, nrung, dr)
    np.testing.assert_allclose(got_x, ref_x, rtol=1e-4, atol=1e-5)
    np.testing.assert_allclose(got_y, ref_y, rtol=1e-4, atol=1e-5)


def test_dpc_integrates_the_detector_mask_exactly():
    """Pixels on a ring edge (here at 1, 2, 3 ... px, a whole number of rings of width 1/n) were
    dropped or not by rounding, so DPC and CoM did not integrate the same pixels."""
    for n in range(3, 40):
        width = 1.0 / n
        kk = compute.radial_index((13, 13), (6, 6), width)
        mask = compute.annular_mask(kk, n, 5 * n)
        for rungs in (1, 3):
            w = compute.segment_weights(mask, (6, 6), n * width, 5 * n * width, 4, rungs)
            np.testing.assert_array_equal(w[:, 2].reshape(13, 13).astype(bool), mask)
            assert (np.hypot(w[:, 0], w[:, 1]) > 0).sum() == mask.sum(), "a pixel in no segment"


def test_sector_centroid_radius_known_values():
    # quadrant of a full disc of radius R: 4*sqrt(2)*R / (3*pi)
    assert compute.sector_centroid_radius(0, 3.0, 4) == pytest.approx(4 * np.sqrt(2) * 3.0 / (3 * np.pi))
    # half disc: 4R / (3*pi)
    assert compute.sector_centroid_radius(0, 2.0, 2) == pytest.approx(4 * 2.0 / (3 * np.pi))
    # a full ring is centred on the detector
    assert compute.sector_centroid_radius(1.0, 2.0, 1) == pytest.approx(0, abs=1e-12)
    # thin, narrow sector sits at its mean radius
    assert compute.sector_centroid_radius(9.99, 10.01, 3600) == pytest.approx(10.0, rel=1e-4)


def test_segment_weights_have_the_centroid_radius_of_their_rung(k):
    ri_px, ro_px, nseg, nrung = 0.5, 4.5, 4, 2
    w = compute.segment_weights(compute.annular_mask(k, 1, 9), CENTER, ri_px, ro_px, nseg, nrung, 10)
    on = w[:, 2].astype(bool)
    assert not w[~on, :2].any()
    yy, xx = np.mgrid[0:NPY, 0:NPX]
    rad = np.hypot(xx - CENTER[0], yy - CENTER[1]).ravel()
    mid = (ri_px + ro_px) / 2
    for lo, hi in ((ri_px, mid), (mid, ro_px)):
        sel = on & (rad >= lo) & (rad < hi)
        assert sel.any()
        np.testing.assert_allclose(np.hypot(w[sel, 0], w[sel, 1]),
                                   compute.sector_centroid_radius(lo, hi, nseg), rtol=1e-6)


def test_rungs_change_the_dpc_signal(data, k):
    mask = compute.annular_mask(k, 1, 9)
    one = compute.segmented_dpc(data, compute.segment_weights(mask, CENTER, 0.5, 4.5, 4, 1))
    three = compute.segmented_dpc(data, compute.segment_weights(mask, CENTER, 0.5, 4.5, 4, 3))
    assert not np.allclose(one[0], three[0])


def test_finely_segmented_dpc_converges_to_center_of_mass():
    """Many small segments on a smooth pattern reproduce the true centre of mass."""
    ny = nx = 96
    c = (47.5, 47.5)
    yy, xx = np.mgrid[0:ny, 0:nx]
    shifts = [(0.0, 0.0), (2.5, -1.0), (-3.0, 4.0)]
    frames = np.stack([np.exp(-(((xx - c[0] - sx) ** 2 + (yy - c[1] - sy) ** 2) / (2 * 9.0 ** 2))).ravel()
                       for sx, sy in shifts]).astype(np.float32)
    kk = compute.radial_index((ny, nx), c, 0.5)
    mask = compute.annular_mask(kk, 0, 80)                # disc of radius 40 px
    com = compute.center_of_mass(frames, mask, c)
    coarse = compute.segmented_dpc(frames, compute.segment_weights(mask, c, 0.0, 40.0, 4, 1))
    fine = compute.segmented_dpc(frames, compute.segment_weights(mask, c, 0.0, 40.0, 32, 20))
    for axis in (0, 1):
        np.testing.assert_allclose(fine[axis], com[axis], atol=0.05)
        # and the fine detector is closer to the truth than four quadrants
        assert np.abs(fine[axis] - com[axis]).max() < np.abs(coarse[axis] - com[axis]).max()


# ----------------------------------------------------------------------- masks
def test_circle_mask_centre_is_xy():
    m = compute.circle_mask((NPY, NPX), (9, 2), 1.0)
    ys, xs = np.nonzero(m)
    assert sorted(zip(xs.tolist(), ys.tolist())) == [(8, 2), (9, 1), (9, 2), (9, 3), (10, 2)]


def test_circles_mask_is_the_union():
    a = compute.circle_mask((NPY, NPX), (2, 2), 1.5)
    b = compute.circle_mask((NPY, NPX), (9, 5), 1.5)
    np.testing.assert_array_equal(compute.circles_mask((NPY, NPX), [(2, 2), (9, 5)], 1.5), a | b)


def test_rectangle_mask_width_is_along_x():
    m = compute.rectangle_mask((NPY, NPX), (6, 4), (6, 2))
    ys, xs = np.nonzero(m)
    assert (xs.min(), xs.max(), ys.min(), ys.max()) == (3, 9, 3, 5)


def test_rectangle_mask_rotated_quarter_turn_swaps_sides():
    m = compute.rectangle_mask((NPY, NPX), (6, 4), (6, 2), 90)
    ys, xs = np.nonzero(m)
    assert (xs.min(), xs.max(), ys.min(), ys.max()) == (5, 7, 1, 7)


def test_polygon_mask_triangle():
    m = compute.polygon_mask((NPY, NPX), [(1, 1), (9, 1), (1, 6)])
    assert m[2, 2] and m[1 + 1, 6] and not m[6, 9] and not m[0, 0]


def test_ellipse_mask_is_a_disc():
    np.testing.assert_array_equal(compute.ellipse_mask((NPY, NPX), (5, 4), 2.0), compute.circle_mask((NPY, NPX), (5, 4), 2.0))


# ------------------------------------------------------------------------- ROI
def test_roi_pattern_point_is_that_frame(data):
    w = np.zeros((NFY, NFX))
    w[2, 3] = 1
    np.testing.assert_allclose(compute.roi_pattern(data, w), data[2 * NFX + 3], rtol=1e-6)


def test_roi_pattern_full_is_the_mean(data):
    np.testing.assert_allclose(compute.roi_pattern(data, np.ones((NFY, NFX))), data.mean(axis=0), rtol=1e-5)


def test_roi_pattern_small_and_large_selections_agree(data):
    small = np.zeros(NFY * NFX)
    small[[1, 4]] = 1                                    # takes the "read only those frames" path
    np.testing.assert_allclose(compute.roi_pattern(data, small), data[[1, 4]].mean(axis=0), rtol=1e-5)
    weighted = np.linspace(0.1, 1.0, NFY * NFX)          # takes the matrix-product path
    np.testing.assert_allclose(compute.roi_pattern(data, weighted), weighted @ data / weighted.sum(), rtol=1e-5)


def test_roi_pattern_empty_selection_is_zero(data):
    assert not compute.roi_pattern(data, np.zeros((NFY, NFX))).any()


def test_roi_pattern_rejects_wrong_frame_count(data):
    with pytest.raises(ValueError):
        compute.roi_pattern(data, np.ones(4))


# ---------------------------------------------------------------------------
# combine_frames: the diffraction "Pattern" dropdown
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("weights_kind", ["binary", "weighted", "single"])
def test_combine_frames(data, weights_kind):
    rng = np.random.default_rng(3)
    n = data.shape[0]
    if weights_kind == "binary":
        w = (rng.random(n) > 0.5).astype(float)
    elif weights_kind == "weighted":
        w = rng.random(n) * (rng.random(n) > 0.3)
    else:
        w = np.zeros(n)
        w[4] = 1
    d = np.asarray(data, float)
    sel = w != 0
    rows = d[sel] * w[sel, None]
    s = w @ d
    expected = {
        "sum": s, "mean": s / w.sum(), "max": rows.max(axis=0),
        "std": rows.std(axis=0, ddof=1) if sel.sum() > 1 else np.zeros(d.shape[1]),
        "sqrt": np.sqrt(s), "ln": np.clip(np.log(s), 0, None), "log10": np.clip(np.log10(s), 0, None),
    }
    for mode, ref in expected.items():
        assert np.allclose(compute.combine_frames(data, w, mode), ref, rtol=1e-6, atol=1e-9), mode


def test_combine_frames_edge_cases(data):
    n = data.shape[0]
    assert not compute.combine_frames(data, np.zeros(n), "max").any()
    neg = -np.ones((n, 3))
    assert np.allclose(compute.combine_frames(neg, np.ones(n), "sqrt"), 0)
    assert np.allclose(compute.combine_frames(neg, np.ones(n), "ln"), np.log(n)), "log of the magnitude, as MATLAB real(log(x))"
    with pytest.raises(ValueError):
        compute.combine_frames(data, np.ones(n), "mode")


# ------------------------------------------------------------------ AutoCurl
def _potential_field(ny=48, nx=60, seed=1):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:ny, :nx]
    phi = np.zeros((ny, nx))
    for _ in range(20):
        cx, cy = rng.uniform(4, nx - 4), rng.uniform(4, ny - 4)
        phi += np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / 8.0)
    return np.gradient(phi, axis=1), np.gradient(phi, axis=0)


@pytest.mark.parametrize("angle, flip", [(37.5, False), (200.0, True), (355.2, False), (90.0, True)])
def test_scan_rotation_by_curl_recovers_rotation_and_flip(angle, flip):
    gx, gy = _potential_field()                       # curl-free in the scan frame
    u, v = compute.rotate_field(gx, gy, -angle)       # the same field in the detector frame
    raw_y = -v if flip else v
    got, got_flip, residual = compute.scan_rotation_by_curl(u, raw_y, prefer_deg=angle + 20)
    assert got_flip == flip
    assert abs((got - angle + 180) % 360 - 180) < 0.05
    sx, sy = compute.rotate_field(u, raw_y * (-1 if got_flip else 1), got)
    assert np.abs(compute.curl(sx, sy)).mean() == pytest.approx(residual)


def test_scan_rotation_by_curl_picks_the_nearer_of_the_two_halves():
    """A field and its negative have the same curl: of angle and angle+180, the nearer to the current one."""
    gx, gy = _potential_field()
    u, v = compute.rotate_field(gx, gy, -30.0)
    assert compute.scan_rotation_by_curl(u, v, prefer_deg=20)[0] == pytest.approx(30.0, abs=0.05)
    assert compute.scan_rotation_by_curl(u, v, prefer_deg=200)[0] == pytest.approx(210.0, abs=0.05)


def test_scan_rotation_by_curl_rejects_empty_fields():
    with pytest.raises(ValueError):
        compute.scan_rotation_by_curl(np.full((5, 5), np.nan), np.full((5, 5), np.nan))


# ------------------------------------------------------------------ iCoM/dCoM bandpass
def test_fourier_radius_in_cycles_per_scan_width():
    kr = compute.fourier_radius((4, 6))                 # ny = 4, nx = 6
    assert kr[0, 0] == 0 and kr[0, 3] == 3              # along x: the index of the transform
    assert kr[2, 0] == pytest.approx(3)                 # along y: 2 cycles per height = 3 per width
    assert kr[1, 1] == pytest.approx(np.hypot(1, 1.5))
    np.testing.assert_allclose(compute.fourier_radius((5, 5)),          # square: index units
                               np.hypot(*np.meshgrid(np.fft.fftfreq(5) * 5, np.fft.fftfreq(5) * 5)))


def test_fourier_bandpass_isotropic_on_a_non_square_scan():
    # the same period along x and along y must be kept or removed together
    ny, nx = 32, 64
    y, x = np.mgrid[0:ny, 0:nx]
    period = 8.0                                        # pixels: nx/8 = 8 cycles per width
    along_x = np.cos(2 * np.pi * x / period)
    along_y = np.cos(2 * np.pi * y / period)
    for img in (along_x, along_y):
        np.testing.assert_allclose(compute.fourier_bandpass(img, 0, 8.5), img, atol=1e-12)
        np.testing.assert_allclose(compute.fourier_bandpass(img, 0, 7.5), 0, atol=1e-12)


def test_fourier_bandpass():
    rng = np.random.default_rng(0)
    img = rng.random((16, 20))
    np.testing.assert_array_equal(compute.fourier_bandpass(img, 0, 100), img)       # all-pass: untouched
    low = compute.fourier_bandpass(img, 0, 0)
    np.testing.assert_allclose(low, np.full_like(img, img.mean()))                   # only the mean
    band = compute.fourier_bandpass(img, 2, 5) + compute.fourier_bandpass(img, 0, 1.99) \
        + compute.fourier_bandpass(img, 5.01, 100)
    np.testing.assert_allclose(band, img, atol=1e-12)                                 # bands add up


def test_fourier_divergence_is_the_laplacian_of_icom():
    """dCoM is the Fourier divergence (feedback 2026-12-22): the Laplacian of the field integrated as
    periodic, exactly for a periodic potential, on a non-square scan too."""
    ny, nx = 24, 40
    y, x = np.mgrid[0:ny, 0:nx].astype(float)
    ax, ay = 2 * np.pi * 3 / nx, 2 * np.pi * 2 / ny
    phi = np.sin(ax * x) * np.cos(ay * y)
    gx = ax * np.cos(ax * x) * np.cos(ay * y)
    gy = -ay * np.sin(ax * x) * np.sin(ay * y)
    lap = -(ax ** 2 + ay ** 2) * phi
    d = compute.fourier_divergence(gx, gy)
    np.testing.assert_allclose(d, lap, atol=1e-10)
    icom = compute.integrate_field(gx, gy, boundary="periodic")
    np.testing.assert_allclose(icom, phi - phi.mean(), atol=1e-10)
    # the spectral Laplacian of iCoM is dCoM, for any field (a curl part is invisible to both)
    rng = np.random.default_rng(0)
    fx, fy = rng.normal(size=(ny, nx)), rng.normal(size=(ny, nx))
    KX, KY = np.meshgrid(np.fft.fftfreq(nx), np.fft.fftfreq(ny))
    icom = compute.integrate_field(fx, fy, boundary="periodic")
    lap_icom = np.fft.ifft2(-(2 * np.pi) ** 2 * (KX ** 2 + KY ** 2) * np.fft.fft2(icom)).real
    np.testing.assert_allclose(compute.fourier_divergence(fx, fy), lap_icom, atol=1e-9)


# ------------------------------------------------------------------ iCoM background and boundary
def _lattice(ny, nx, deg=17.0, spacing=9.3, sigma=1.6):
    """A potential with atoms on a turned lattice, which fits no period of the scan, and its gradient."""
    y, x = np.mgrid[0:ny, 0:nx].astype(float)
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    phi, gx, gy = np.zeros((3, ny, nx))
    for i in range(-15, 16):
        for j in range(-15, 16):
            dx, dy = x - spacing * (i * c - j * s), y - spacing * (i * s + j * c)
            g = np.exp(-(dx ** 2 + dy ** 2) / (2 * sigma ** 2))
            phi += g
            gx -= dx / sigma ** 2 * g
            gy -= dy / sigma ** 2 * g
    return phi - phi.mean(), gx, gy


def _error(image, truth):
    return float(np.sqrt(np.mean((image - image.mean() - truth) ** 2) / np.mean(truth ** 2)))


@pytest.mark.parametrize("shape", [(40, 40), (37, 44), (60, 51)])
def test_mirror_boundary_integrates_a_scan_that_is_not_periodic(shape):
    phi, gx, gy = _lattice(*shape)
    mirrored = compute.integrate_field(gx, gy)                       # the default
    assert mirrored.shape == shape and abs(mirrored.mean()) < 1e-12
    assert _error(mirrored, phi) < 0.04
    assert _error(compute.integrate_field(gx, gy, boundary="periodic"), phi) > 0.12


def test_integrate_field_of_a_line_scan():
    x = np.arange(50.0)
    phi = np.exp(-(x - 20) ** 2 / 30)
    for axis in (0, 1):
        f, truth = np.expand_dims(np.gradient(phi), axis), np.expand_dims(phi - phi.mean(), axis)
        zero = np.zeros_like(f)
        out = compute.integrate_field(*((f, zero) if axis == 0 else (zero, f)))
        assert _error(out, truth) < 0.05
    assert compute.integrate_field(np.ones((1, 1)), np.ones((1, 1)), "plane") == pytest.approx(0)


def test_subtract_background():
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:14, 0:20].astype(float)
    fx, fy = rng.normal(size=(2, 14, 20))
    ref = compute.subtract_background(fx, fy, "plane")
    tilted = fx + 0.3 * x - 0.2 * y + 5, fy - 0.1 * x + 0.4 * y - 2
    np.testing.assert_allclose(compute.subtract_background(*tilted), ref, atol=1e-10)      # plane is the default
    np.testing.assert_allclose(compute.subtract_background(*tilted, "mean")[0], tilted[0] - tilted[0].mean())
    np.testing.assert_array_equal(compute.subtract_background(*tilted, "none")[0], tilted[0])
    holed = np.array(tilted)
    holed[:, 3, 4] = np.nan                                             # fitted on the finite positions
    plane = 0.3 * x - 0.2 * y
    out = compute.subtract_background(plane + holed[0] * 0, holed[1] * 0)[0]
    assert np.isnan(out[3, 4]) and np.nanmax(np.abs(out)) < 1e-10
    line = compute.subtract_background(fx[:1], fy[:1])[0]              # one row: only a slope along x
    np.testing.assert_allclose([line.sum(), (line * x[:1]).sum()], 0, atol=1e-10)
    two = compute.subtract_background(fx[:2], fy[:2])[0]               # two rows: no slope along y
    assert abs(two[0].mean()) > 1e-3 and two.mean() == pytest.approx(0, abs=1e-12)
    with pytest.raises(ValueError):
        compute.subtract_background(fx, fy, "line")


def test_plane_background_removes_descan_from_icom():
    phi, gx, gy = _lattice(48, 44)
    y, x = np.mgrid[0:48, 0:44].astype(float)
    ramp = 0.5 * x / 44, 0.3 * x / 44 - 0.4 * y / 48
    assert _error(compute.integrate_field(gx + ramp[0], gy + ramp[1], "plane"), phi) < 0.1
    assert _error(compute.integrate_field(gx + ramp[0], gy + ramp[1]), phi) > 1


def test_bandpass_of_the_mirrored_image():
    phi, gx, gy = _lattice(37, 44)
    img = compute.integrate_field(gx, gy)
    np.testing.assert_array_equal(compute.fourier_bandpass(img, 0, 100, boundary="mirror"), img)
    parts = sum(compute.fourier_bandpass(img, lo, hi, boundary="mirror") for lo, hi in ((0, 3), (3.0001, 100)))
    np.testing.assert_allclose(parts, img, atol=1e-12)
    # the same spatial frequency as without mirroring: cos(2 pi 5.5 x / nx) has 5.5 cycles per width
    y, x = np.mgrid[0:24, 0:40].astype(float)
    wave = np.cos(np.pi * 11 * (x + 0.5) / 40)
    np.testing.assert_allclose(compute.fourier_bandpass(wave, 5.4, 5.6, boundary="mirror"), wave, atol=1e-12)
    np.testing.assert_allclose(compute.fourier_bandpass(wave, 0, 5.4, boundary="mirror"), 0, atol=1e-12)


def _angle_error(a, b):
    return abs((a - b + 180) % 360 - 180)


def test_descan_does_not_turn_the_fitted_direction():
    _, gx, gy = _lattice(50, 46)
    gx, gy = 0.1 * gx / gx.std(), 0.1 * gy / gx.std()
    y, x = np.mgrid[0:50, 0:46].astype(float)
    u, v = compute.rotate_field(gx, gy, -30)
    u, v = u + 0.5 * x / 46, v + 0.5 * y / 50                           # 0.5 px over the scan
    assert _angle_error(compute.scan_rotation_by_curl(u, v, 30, background="plane")[0], 30) < 0.5
    assert _angle_error(compute.scan_rotation_by_curl(u, v, 30)[0], 30) > 1
    ramp = compute.scan_rotation_by_curl(0.01 * x, 0.02 * y, prefer_deg=77, prefer_flip=True, background="plane")
    assert ramp[:2] == (77.0, True)                                     # nothing left to fit: as set now


@pytest.mark.parametrize("seed", range(6))
def test_half_turn_makes_icom_bright_at_atoms(seed):
    rng = np.random.default_rng(seed)
    angle, flip = float(rng.uniform(0, 360)), bool(rng.integers(2))
    phi, gx, gy = _lattice(48, 56, deg=float(rng.uniform(0, 90)))
    u, v = compute.rotate_field(gx, gy, -angle)
    v = -v if flip else v
    for prefer in (angle, angle + 180):                                 # whatever it is set to now
        fit, got_flip, _ = compute.scan_rotation_by_curl(u, v, prefer, prefer_flip=flip, background="plane")
        got, s = compute.resolve_half_turn(u, v, fit, got_flip, prefer, background="plane")
        assert got_flip == flip and _angle_error(got, angle) < 0.5
        assert abs(s) > compute.HALF_TURN_SKEWNESS and (s < 0) == (_angle_error(fit, angle) < 90)


def test_half_turn_ambiguous_keeps_the_nearer_direction():
    y, x = np.mgrid[0:40, 0:40]
    gx, gy = np.sin(2 * np.pi * x / 8), np.sin(2 * np.pi * y / 8)        # as many bright as dark spots
    for prefer, expected in ((10, 0), (200, 180)):
        got, s = compute.resolve_half_turn(gx, gy, 0.0, False, prefer)
        assert abs(s) <= compute.HALF_TURN_SKEWNESS and got == expected


def test_half_turn_of_a_field_that_is_only_background_is_ambiguous():
    y, x = np.mgrid[0:16, 0:53].astype(float)
    for a, b, c, d in np.random.default_rng(1).normal(size=(60, 4)):    # (the skewness is that of rounding errors)
        for u, v in ((a * x + b, c * y + d), (np.full_like(x, a), np.full_like(x, b))):
            assert compute.resolve_half_turn(u, v, 53.0, False, 233.0, background="plane") == (233.0, 0.0)
