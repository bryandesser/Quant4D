"""
Whole-dataset reductions and the dataset cache (performance plan, Phase 1).

``frame_sum`` / ``pixel_sum`` / ``zero_nonfinite`` replace ``np.nansum``,
``data.sum(axis=1)`` and the masked-array NaN fill; ``compute.cache`` keeps
results until the dataset changes.  Each is checked against the expression it
replaces, on float32, integer and memory-mapped data.
"""
import numpy as np
import pytest

from quant4d.callbacks import compute
from quant4d.callbacks.compute import backend

NFR, NPX = 23, 40


@pytest.fixture()
def data():
    rng = np.random.default_rng(3)
    return rng.random((NFR, NPX), dtype=np.float32)


@pytest.fixture(autouse=True)
def fresh():
    compute.release_device_data()
    yield
    compute.release_device_data()


@pytest.fixture()
def small_chunks(monkeypatch):
    """Blocks of a few frames, so that the loops run more than once on the test data."""
    monkeypatch.setattr(backend, "COMPUTE_CHUNK_BYTES", 3 * NPX * 4)
    monkeypatch.setattr(backend, "VECTOR_CHUNK_BYTES", 2 * NPX * 4)


# ---------------------------------------------------------------------------
# frame_sum (full PACBED), pixel_sum (total-intensity image)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("dtype", ["float32", "uint16", "int16", "float64"])
def test_frame_sum_matches_nansum(data, dtype, small_chunks):
    d = (data * 1000).astype(dtype)
    np.testing.assert_allclose(compute.frame_sum(d), np.nansum(d.astype(np.float64), axis=0), rtol=1e-5)


@pytest.mark.parametrize("dtype", ["float32", "uint16", "float64"])
def test_pixel_sum_matches_sum(data, dtype, small_chunks):
    d = (data * 1000).astype(dtype)
    np.testing.assert_allclose(compute.pixel_sum(d), d.astype(np.float64).sum(axis=1), rtol=1e-5)


def test_frame_sum_ignores_nan_and_inf(data, small_chunks):
    d = data.copy()
    d[2, 5] = np.nan
    d[7, 9] = np.inf
    d[11, 9] = -np.inf
    expected = np.where(np.isfinite(d), d, 0).astype(np.float64).sum(axis=0)
    out = compute.frame_sum(d)
    assert np.isfinite(out).all()
    np.testing.assert_allclose(out, expected, rtol=1e-5)
    assert np.isnan(d[2, 5])                         # the data are not modified


def test_frame_sum_of_byte_swapped_memmap(tmp_path, data, small_chunks):
    path = tmp_path / "big_endian.raw"
    data.astype(">f4").tofile(path)
    mm = np.memmap(path, dtype=">f4", mode="r", shape=data.shape)
    np.testing.assert_allclose(compute.frame_sum(mm), data.sum(axis=0, dtype=np.float64), rtol=1e-5)
    np.testing.assert_allclose(compute.pixel_sum(mm), data.sum(axis=1, dtype=np.float64), rtol=1e-5)


def test_frame_sum_makes_no_dataset_sized_copy():
    import tracemalloc
    d = np.ones((512, 4096), dtype=np.float32)       # 8 MiB
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    compute.frame_sum(d)
    extra = tracemalloc.get_traced_memory()[1] - base
    tracemalloc.stop()
    assert extra < d.nbytes / 4


# ---------------------------------------------------------------------------
# zero_nonfinite
# ---------------------------------------------------------------------------
def test_zero_nonfinite_matches_masked_fill(data, small_chunks):
    d = data.copy()
    d[::5, ::7] = np.nan
    d[3, 3] = np.inf
    d[4, 4] = -np.inf
    reference = d.copy()
    reference[np.ma.masked_invalid(reference).mask] = 0
    n_bad = int((~np.isfinite(d)).sum())
    assert compute.zero_nonfinite(d) == n_bad
    np.testing.assert_array_equal(d, reference)
    assert compute.zero_nonfinite(d) == 0


def test_zero_nonfinite_leaves_integers_alone():
    d = np.arange(12, dtype=np.uint16).reshape(3, 4)
    assert compute.zero_nonfinite(d) == 0
    np.testing.assert_array_equal(d, np.arange(12).reshape(3, 4))


# ---------------------------------------------------------------------------
# Small compute blocks give the same products
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("dtype", ["uint16", ">f4"])
def test_project_in_small_blocks(data, dtype, small_chunks):
    d = (data * 1000).astype(dtype)
    w = np.random.default_rng(1).random((NPX, 3)).astype(np.float32)
    np.testing.assert_allclose(compute.project(d, w), d.astype(np.float64) @ w, rtol=1e-5)
    fw = np.random.default_rng(2).random(NFR)
    np.testing.assert_allclose(compute.project_frames(d, fw), fw @ d.astype(np.float64), rtol=1e-5)


def test_combine_frames_in_small_blocks(data, small_chunks):
    w = np.zeros(NFR)
    w[[1, 2, 3, 9, 15, 16]] = 1
    sel = data[w > 0].astype(np.float64)
    np.testing.assert_allclose(compute.combine_frames(data, w, "max"), sel.max(axis=0), rtol=1e-6)
    np.testing.assert_allclose(compute.combine_frames(data, w, "std"), sel.std(axis=0, ddof=1), rtol=1e-4)


# ---------------------------------------------------------------------------
# The dataset cache
# ---------------------------------------------------------------------------
def test_cache_returns_the_stored_result(data):
    calls = []

    def run():
        calls.append(1)
        return compute.pixel_sum(data)

    a = compute.cached("total", data, None, run)
    b = compute.cached("total", data, None, run)
    assert a is b and len(calls) == 1


def test_cache_follows_parameters(data):
    calls = []
    for p in (1, 1, 2, 1):
        compute.cached("p", data, p, lambda: calls.append(p) or p)
    assert calls == [1, 2, 1]                        # one entry per name: the last parameters


def test_cache_is_cleared_by_release_device_data(data):
    calls = []
    compute.cached("total", data, None, lambda: calls.append(1))
    gen = compute.data_generation()
    compute.release_device_data()                    # what in-place changes (swap bytes, NaN to 0) call
    assert compute.data_generation() == gen + 1
    compute.cached("total", data, None, lambda: calls.append(1))
    assert len(calls) == 2


def test_cache_is_per_dataset(data):
    other = data.copy()
    assert compute.cached("x", data, None, lambda: "first") == "first"
    assert compute.cached("x", other, None, lambda: "second") == "second"
    assert compute.cached("x", data, None, lambda: "third") == "third"   # replaced, not mixed up


def test_cache_does_not_keep_the_dataset_alive():
    import gc
    import weakref
    d = np.ones((4, 4))
    compute.cached("x", d, None, lambda: 1)
    ref = weakref.ref(d)
    del d
    gc.collect()
    assert ref() is None


# ---------------------------------------------------------------------------
# On a torch device (torch's CPU device stands in for a GPU)
# ---------------------------------------------------------------------------
def test_reductions_on_torch_device(data):
    pytest.importorskip("torch")
    d = data.copy()
    np.testing.assert_allclose(compute.frame_sum(d, "cpu"), d.sum(axis=0, dtype=np.float64), rtol=1e-5)
    np.testing.assert_allclose(compute.pixel_sum(d, "cpu"), d.sum(axis=1, dtype=np.float64), rtol=1e-5)
    d[0, 0] = np.nan                                 # NaN: the NumPy fallback zeroes it
    compute.release_device_data()
    out = compute.frame_sum(d, "cpu")
    assert np.isfinite(out).all()
    assert out[0] == pytest.approx(float(d[1:, 0].sum()), rel=1e-5)


# ---------------------------------------------------------------------------
# Patterns of small real-space selections
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("dtype", ["float32", "uint16"])
@pytest.mark.parametrize("device", [None, "cpu"])
def test_small_selection_patterns(data, dtype, device, small_chunks):
    if device is not None:
        pytest.importorskip("torch")
    d = (data * 1000).astype(dtype)
    w = np.zeros(NFR)
    w[[2, 3, 7]] = [1.0, 0.5, 2.0]                     # weighted, and under a quarter of the frames
    ref = w @ d.astype(np.float64)
    np.testing.assert_allclose(compute.roi_pattern(d, w, device), ref / w.sum(), rtol=1e-5)
    np.testing.assert_allclose(compute.combine_frames(d, w, "sum", device), ref, rtol=1e-5)
    point = np.zeros(NFR)
    point[5] = 1
    np.testing.assert_allclose(compute.roi_pattern(d, point, device), d[5].astype(np.float64), rtol=1e-6)


def test_small_selection_is_not_copied_whole(monkeypatch):
    """The selected frames are read a block at a time (here 1 MiB blocks), not all at once."""
    import tracemalloc
    from quant4d.callbacks.compute import roi
    monkeypatch.setattr(roi, "DIRECT_READ_BYTES", 0)
    monkeypatch.setattr(backend, "COMPUTE_CHUNK_BYTES", 1024 ** 2)
    d = np.ones((1024, 16384), dtype=np.uint16)       # 32 MiB; a 25% selection is 16 MiB as float32
    w = np.zeros(1024)
    w[:256] = 1
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    out = compute.roi_pattern(d, w)
    extra = tracemalloc.get_traced_memory()[1] - base
    tracemalloc.stop()
    np.testing.assert_allclose(out, 1.0)
    assert extra < 4 * 1024 ** 2                     # a few blocks, not the 16 MiB selection
