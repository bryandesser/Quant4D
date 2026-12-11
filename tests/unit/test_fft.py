"""Unit tests for callbacks.compute.fft: the region crop, the FFT and how it is displayed (no Qt)."""
import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute import fft as cf


def _cosine(ny, nx, kx, ky, phase=0.0):
    """cos(2 pi (kx x + ky y) + phase) with kx, ky in cycles per pixel."""
    y, x = np.mgrid[0:ny, 0:nx]
    return np.cos(2 * np.pi * (kx * x + ky * y) + phase)


class TestCrop:
    def test_unrotated_is_the_pixels_inside(self):
        img = np.arange(100.0).reshape(10, 10)                       # image[y, x] = 10 y + x
        c = compute.roi_crop(img, (5, 4), (5, 7))                    # odd sizes about pixel centres: x 3..7, y 1..7
        assert c.shape == (7, 5)
        np.testing.assert_array_equal(c, img[1:8, 3:8])

    def test_even_sizes_keep_their_size(self):
        img = np.arange(100.0).reshape(10, 10)
        c = compute.roi_crop(img, (5.5, 4.5), (4, 6))
        assert c.shape == (6, 4)
        np.testing.assert_array_equal(c, img[2:8, 4:8])

    def test_outside_the_image_is_zero(self):
        img = np.ones((6, 6))
        c = compute.roi_crop(img, (0, 0), (8, 8))                    # x -3..4, y -3..4: the corner is inside
        assert c.shape == (8, 8)
        assert c[:3].sum() == 0 and c[:, :3].sum() == 0
        assert c[3:, 3:].sum() == 25
        assert compute.roi_crop(img, (50, 50), (8, 8)).sum() == 0

    def test_rotated_by_90_is_the_image_turned(self):
        rng = np.random.default_rng(3)
        img = rng.random((21, 21))
        c = compute.roi_crop(img, (10, 10), (7, 11), rotation=90.0)  # 7 wide, 11 high in its own frame
        assert c.shape == (11, 7)
        # the rectangle's x axis points along the image's +y, its y axis along -x
        u = np.arange(7) - 3
        v = np.arange(11) - 5
        expect = np.array([[img[10 + ui, 10 - vi] for ui in u] for vi in v])
        np.testing.assert_allclose(c, expect, atol=1e-9)

    def test_rotated_zero_degrees_is_the_plain_crop_in_the_plain_sense(self):
        img = np.arange(400.0).reshape(20, 20)
        a = compute.roi_crop(img, (9.5, 9.5), (8, 8), rotation=0.0)           # samples fall on pixel centres
        b = compute.roi_crop(img, (9.5, 9.5), (8, 8), rotation=1e-4)     # barely turned: nearly the same numbers
        assert a.shape == b.shape == (8, 8)
        np.testing.assert_allclose(b, a, atol=0.05)

    def test_needs_a_2d_image(self):
        with pytest.raises(ValueError):
            compute.roi_crop(np.zeros((3, 3, 3)), (1, 1), (2, 2))


class TestFFT:
    @pytest.mark.parametrize("kx, ky", [(0.125, 0.0), (0.0, 0.25), (0.25, 0.125), (-0.125, 0.25)])
    def test_a_cosine_lands_at_plus_and_minus_k(self, kx, ky):
        ny, nx = 32, 48
        F = compute.roi_fft(_cosine(ny, nx, kx, ky), window=False, subtract_mean=True)
        assert F.shape == (ny, nx)
        mag = np.abs(F)
        i = np.unravel_index(np.argmax(mag), mag.shape)
        fx, fy = np.fft.fftshift(np.fft.fftfreq(nx))[i[1]], np.fft.fftshift(np.fft.fftfreq(ny))[i[0]]
        assert (abs(fx), abs(fy)) == pytest.approx((abs(kx), abs(ky)))
        assert mag[i] == pytest.approx(nx * ny / 2)                      # amplitude of a unit cosine
        assert np.sort(mag.ravel())[-3] < 1e-8 * mag[i]                  # only the +k, -k peaks

    def test_phase_of_a_cosine(self):
        ny = nx = 32
        F = compute.roi_fft(_cosine(ny, nx, 0.125, 0.0, phase=0.7), window=False)
        peak = np.argmax(np.abs(F[ny // 2, :]))
        assert abs(np.angle(F[ny // 2, peak])) == pytest.approx(0.7, abs=1e-9)

    def test_parseval_without_window_and_mean(self):
        rng = np.random.default_rng(1)
        a = rng.random((16, 20))
        F = compute.roi_fft(a, window=False, subtract_mean=False)
        assert np.sum(np.abs(F) ** 2) == pytest.approx(a.size * np.sum(a ** 2))

    def test_mean_subtraction_removes_the_dc_pixel(self):
        a = 5.0 + _cosine(16, 16, 0.25, 0.0)
        assert abs(compute.roi_fft(a, window=False, subtract_mean=True)[8, 8]) < 1e-9
        assert abs(compute.roi_fft(a, window=False, subtract_mean=False)[8, 8]) == pytest.approx(5.0 * 256)

    def test_dc_is_zero_with_the_window_too(self):
        rng = np.random.default_rng(5)
        a = 3.0 + rng.random((20, 17))
        F = compute.roi_fft(a, window=True, subtract_mean=True)
        assert abs(F[20 // 2, 17 // 2]) < 1e-9
        assert abs(compute.roi_fft(a, window=True, subtract_mean=False)[20 // 2, 17 // 2]) > 1.0

    def test_dc_is_at_n_over_2_for_odd_and_even_sizes(self):
        for ny, nx in ((16, 16), (15, 17), (9, 12)):
            F = compute.roi_fft(np.ones((ny, nx)), window=False, subtract_mean=False)
            assert np.unravel_index(np.argmax(np.abs(F)), F.shape) == (ny // 2, nx // 2)

    def test_window_reduces_the_edge_streaks(self):
        a = np.zeros((32, 32))
        a[8:24, 8:24] = 1.0                                              # a hard-edged square
        hard = np.abs(compute.roi_fft(a, window=False))
        soft = np.abs(compute.roi_fft(a, window=True))
        far = (slice(None), slice(26, 32))                               # a band far from the centre
        assert soft[far].sum() / soft.sum() < hard[far].sum() / hard.sum()

    def test_hann_window_is_periodic(self):
        w = compute.fft.hann_window(8)
        assert w[0] == 0 and w[4] == pytest.approx(1.0) and w[1] == pytest.approx(w[7])

    def test_non_finite_pixels_count_as_the_mean(self):
        a = np.arange(64.0).reshape(8, 8)
        a[2, 3] = np.nan
        a[5, 5] = np.inf
        F = compute.roi_fft(a)
        assert np.all(np.isfinite(F))

    def test_needs_a_2d_array(self):
        with pytest.raises(ValueError):
            compute.roi_fft(np.zeros(5))

    def test_axes_match_fftfreq(self):
        kx, ky = compute.fft.fft_axes(6, 8, pixel_size=0.5)
        np.testing.assert_allclose(kx, np.fft.fftshift(np.fft.fftfreq(8, 0.5)))
        assert kx[4] == 0 and ky[3] == 0 and len(ky) == 6
        assert kx[1] - kx[0] == pytest.approx(1 / (8 * 0.5))              # 1 / field of view


class TestDisplay:
    @pytest.fixture()
    def F(self):
        return compute.roi_fft(_cosine(32, 32, 0.125, 0.0) + 0.01 * np.random.default_rng(0).random((32, 32)))

    def test_log_never_gives_minus_infinity(self):
        F = np.zeros((16, 16), complex)
        F[4, 5] = 3.0
        out = compute.fft.fft_display(F, log=True)
        assert np.all(np.isfinite(out.values)) and np.all(np.isfinite(out.image))
        assert np.all(np.isfinite(compute.fft.fft_display(np.zeros((8, 8), complex), log=True).image))

    def test_modulus_image_is_scaled_to_zero_one(self, F):
        out = compute.fft.fft_display(F, mode="mod", log=False, clip=(0, 100))
        assert out.image.shape == F.shape
        assert out.image.min() == pytest.approx(0.0) and out.image.max() == pytest.approx(1.0)
        assert out.vmin == pytest.approx(np.abs(F).min()) and out.vmax == pytest.approx(np.abs(F).max())

    def test_clip_percentiles_set_black_and_white(self, F):
        out = compute.fft.fft_display(F, mode="mod", log=False, clip=(1, 99))
        lo, hi = np.percentile(np.abs(F), [1, 99])
        assert (out.vmin, out.vmax) == pytest.approx((lo, hi))
        assert out.image[np.abs(F) >= hi].min() == pytest.approx(1.0)
        assert out.image[np.abs(F) <= lo].max() == pytest.approx(0.0)

    def test_log_compresses_the_range(self, F):
        lin = compute.fft.fft_display(F, log=False, clip=(0, 100)).image
        log = compute.fft.fft_display(F, log=True, clip=(0, 100)).image
        weak = np.abs(F) < 0.05 * np.abs(F).max()
        assert log[weak].mean() > lin[weak].mean()                        # weak spots come up

    def test_phase_is_hue_and_modulus_is_brightness(self):
        F = np.zeros((16, 16), complex)
        F[8, 12] = 2.0 * np.exp(1j * 0.5)
        F[8, 4] = 2.0 * np.exp(-1j * 2.0)
        F[2, 2] = 0.0
        out = compute.fft.fft_display(F, mode="phase", log=False, clip=(0, 100))
        assert out.image.shape == (16, 16, 3)
        from matplotlib.colors import rgb_to_hsv
        hsv = rgb_to_hsv(out.image)
        assert hsv[8, 12, 2] == pytest.approx(1.0) and hsv[2, 2, 2] == pytest.approx(0.0)       # brightness
        assert hsv[8, 12, 0] == pytest.approx((0.5 + np.pi) / (2 * np.pi))
        assert hsv[8, 4, 0] == pytest.approx((-2.0 + np.pi) / (2 * np.pi))

    def test_binning_shapes_and_axes(self, F):
        for n in (1, 2, 3, 4):
            out = compute.fft.fft_display(F, bin=n)
            assert out.image.shape == (32 // n, 32 // n)
            assert len(out.kx) == out.image.shape[1] and len(out.ky) == out.image.shape[0]
        out = compute.fft.fft_display(F, bin=2)
        full = np.fft.fftshift(np.fft.fftfreq(32))
        np.testing.assert_allclose(out.kx[:3], [(full[0] + full[1]) / 2, (full[2] + full[3]) / 2, (full[4] + full[5]) / 2])

    def test_binning_mean_and_max(self):
        a = np.arange(16.0).reshape(4, 4)
        np.testing.assert_allclose(compute.fft.bin_array(a, 2), [[2.5, 4.5], [10.5, 12.5]])
        np.testing.assert_allclose(compute.fft.bin_array(a, 2, "max"), [[5, 7], [13, 15]])
        assert compute.fft.bin_array(a, 1) is a
        assert compute.fft.bin_array(np.ones((5, 7)), 2).shape == (2, 3)          # partial blocks dropped
        with pytest.raises(ValueError):
            compute.fft.bin_array(np.ones((3, 3)), 4)

    def test_binning_keeps_the_total_scale(self, F):
        amp = np.abs(F)
        out = compute.fft.fft_display(F, log=False, bin=2, clip=(0, 100))
        assert out.vmax == pytest.approx(compute.fft.bin_array(amp, 2).max())      # mean of 2 x 2 blocks

    def test_max_binning_keeps_the_peak(self, F):
        out = compute.fft.fft_display(F, log=False, bin=4, binning="max", clip=(0, 100))
        assert out.vmax == pytest.approx(np.abs(F).max())

    def test_pixel_size_calibrates_the_axes(self, F):
        a = compute.fft.fft_display(F, pixel_size=1.0)
        b = compute.fft.fft_display(F, pixel_size=0.25)
        np.testing.assert_allclose(b.kx, a.kx * 4)
