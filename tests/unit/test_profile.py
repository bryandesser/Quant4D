"""Unit tests for callbacks.compute.profile: the line profile maths and its export (no Qt)."""
import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute.profile import MIN_LENGTH, SNAP_STEP


@pytest.fixture()
def ramp():
    """image[y, x] = x, 6 rows by 10 columns."""
    return np.tile(np.arange(10.0), (6, 1))


@pytest.fixture()
def rows():
    """image[y, x] = 10 * y, 6 rows by 10 columns."""
    return np.tile(10.0 * np.arange(6)[:, None], (1, 10))


class TestLineProfile:
    @pytest.mark.parametrize("p0, p1", [((1, 2), (6, 2)), ((0, 5), (9, 5)), ((2, 0), (7, 0))])
    def test_horizontal_ramp(self, ramp, p0, p1):
        d, v = compute.line_profile(ramp, p0, p1)
        n = int(round(p1[0] - p0[0]))
        assert len(d) == len(v) == n
        np.testing.assert_allclose(d, (np.arange(n) + 0.5))              # from the first end, one px apart
        np.testing.assert_allclose(v, p0[0] + np.arange(n) + 0.5)         # the ramp at the segment centres

    def test_vertical(self, rows):
        d, v = compute.line_profile(rows, (4, 0), (4, 5))
        np.testing.assert_allclose(v, 10 * (np.arange(5) + 0.5))

    def test_diagonal_length_and_values(self):
        img = np.add.outer(np.arange(8.0), np.arange(8.0))               # image[y, x] = x + y
        d, v = compute.line_profile(img, (1, 1), (6, 6))
        length = 5 * np.sqrt(2)
        assert len(v) == int(round(length))
        np.testing.assert_allclose(d[-1], (len(v) - 0.5) * length / len(v))
        t = (np.arange(len(v)) + 0.5) / len(v)
        np.testing.assert_allclose(v, 2 * (1 + 5 * t))                    # (x + y) along the line

    def test_width_is_the_mean_across_the_line(self, rows):
        _, v1 = compute.line_profile(rows, (1, 3), (8, 3), width=1)
        _, v3 = compute.line_profile(rows, (1, 3), (8, 3), width=3)
        np.testing.assert_allclose(v1, 30.0)
        np.testing.assert_allclose(v3, (20 + 30 + 40) / 3)                # rows 2, 3, 4
        _, v2 = compute.line_profile(rows, (1, 3), (8, 3), width=2)
        np.testing.assert_allclose(v2, 30.0)                              # rows 2.5 and 3.5 interpolated: 25 and 35

    def test_mean_not_sum(self):
        img = np.full((20, 20), 7.0)
        for w in (1, 2, 5, 9):
            _, v = compute.line_profile(img, (5, 10), (12, 10), width=w)
            np.testing.assert_allclose(v, 7.0)

    def test_outside_the_image_is_zero(self, ramp):
        _, v = compute.line_profile(ramp, (8, 2), (14, 2))
        np.testing.assert_allclose(v[:1], 8.5)                           # inside
        assert np.all(v[2:] == 0.0)                                      # far outside
        _, v = compute.line_profile(ramp, (3, -10), (3, -4))
        assert np.all(v == 0.0)

    def test_band_over_the_edge_adds_zeros(self):
        img = np.full((5, 12), 4.0)
        _, v = compute.line_profile(img, (2, 0), (9, 0), width=3)          # rows -1, 0, 1: one is outside
        np.testing.assert_allclose(v, 4.0 * 2 / 3)

    def test_one_pixel_long_line_is_one_value(self, ramp):
        d, v = compute.line_profile(ramp, (3, 2), (4, 2))
        assert len(d) == len(v) == 1
        assert v[0] == pytest.approx(3.5)

    def test_zero_length_line_is_one_value(self, ramp):
        d, v = compute.line_profile(ramp, (3, 2), (3, 2))
        assert len(v) == 1 and v[0] == pytest.approx(3.0)

    def test_nan_pixels_are_ignored_in_the_mean(self):
        img = np.full((6, 6), 2.0)
        img[2, 3] = np.nan
        _, v = compute.line_profile(img, (1, 3), (5, 3), width=3)          # rows 2..4
        assert np.all(np.isfinite(v))
        np.testing.assert_allclose(v, 2.0)

    def test_needs_a_2d_image(self):
        with pytest.raises(ValueError):
            compute.line_profile(np.zeros((3, 3, 3)), (0, 0), (2, 2))

    def test_sample_count(self):
        assert [compute.sample_count(x) for x in (0, 0.4, 1, 1.49, 1.5, 10.2)] == [1, 1, 1, 1, 2, 10]


class TestSnapAndLength:
    @pytest.mark.parametrize("deg", [-170, -91, -44, -10, 0, 7, 22, 23, 44, 67, 88, 100, 135, 170])
    def test_snaps_to_multiples_of_45(self, deg):
        v = 12.0 * np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))])
        out = compute.snap_angle((5.0, -3.0), (5.0, -3.0) + v)
        d = out - (5.0, -3.0)
        angle = np.degrees(np.arctan2(d[1], d[0]))
        assert angle / SNAP_STEP == pytest.approx(round(angle / SNAP_STEP), abs=1e-9)
        assert np.hypot(*d) == pytest.approx(12.0)                         # length kept
        assert abs((angle - deg + 180) % 360 - 180) <= SNAP_STEP / 2 + 1e-9   # the nearest multiple

    def test_exact_directions(self):
        np.testing.assert_allclose(compute.snap_angle((0, 0), (10, 3)), [np.hypot(10, 3), 0], atol=1e-12)
        np.testing.assert_allclose(compute.snap_angle((0, 0), (1, 9)), [0, np.hypot(1, 9)], atol=1e-12)
        np.testing.assert_allclose(compute.snap_angle((0, 0), (6, 5)), [np.hypot(6, 5) / np.sqrt(2)] * 2, atol=1e-12)

    def test_zero_length_is_left_alone(self):
        np.testing.assert_array_equal(compute.snap_angle((2, 2), (2, 2)), [2, 2])

    def test_min_length(self):
        np.testing.assert_allclose(compute.enforce_min_length((1, 1), (1.2, 1.0)), [1 + MIN_LENGTH, 1])
        np.testing.assert_allclose(compute.enforce_min_length((1, 1), (1, 1)), [2, 1])      # along +x
        np.testing.assert_allclose(compute.enforce_min_length((1, 1), (4, 5)), [4, 5])      # long enough: unchanged


class TestExport:
    def test_table_and_text(self):
        x, y = np.array([0.5, 1.5]), np.array([3.0, 4.5])
        assert compute.profile_table(x, y).shape == (2, 2)
        text = compute.profile_text(x, y, "Distance (nm)", "Intensity", sep="\t", comments=["a line", "b"])
        assert text.splitlines() == ["# a line", "# b", "Distance (nm)\tIntensity", "0.5\t3.0", "1.5\t4.5"]

    def test_save_csv_and_npy(self, tmp_path):
        x, y = np.arange(4) + 0.5, np.array([1.0, 2.0, 3.0, np.nan])
        kind = compute.save_profile(tmp_path / "p.csv", x, y, "Distance (px)", "Intensity", ["from here"])
        assert kind == "csv"
        lines = (tmp_path / "p.csv").read_text().splitlines()
        assert lines[0] == "# from here" and lines[1] == "Distance (px),Intensity"
        assert [float(a) for a in lines[2].split(",")] == [0.5, 1.0]
        assert compute.save_profile(tmp_path / "p.npy", x, y) == "npy"
        arr = np.load(tmp_path / "p.npy")
        assert arr.shape == (4, 2)
        np.testing.assert_allclose(arr[:, 0], x)
        np.testing.assert_allclose(arr[:3, 1], y[:3])
