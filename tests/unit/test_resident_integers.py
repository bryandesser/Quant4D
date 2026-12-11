"""
Integer datasets held on the device in their own type (compute.backend.RESIDENT_NATIVE_INTEGERS).

By default ("auto") they are held as float32 when that fits (faster on a GPU) and in their own type
only when it does not.  In their own type, 8- and 16-bit integer data are uploaded as they are
(uint16 as an int16 view of the same bits) and converted to float32 a block at a time.  Every operation that uses the device copy must give the
NumPy result, including uint16 values above 32767 (negative in the int16 view).  Torch's CPU
device stands in for a GPU; with CUDA available the tests also run there.
"""
import numpy as np
import pytest

torch = pytest.importorskip("torch")

from quant4d.callbacks import compute                    # noqa: E402
from quant4d.callbacks.compute import backend            # noqa: E402

NFR, NPX = 37, 48
DEVICES = ["cpu"] + (["cuda:0"] if torch.cuda.is_available() else [])


@pytest.fixture(params=DEVICES)
def device(request, monkeypatch):
    """A device on which integer data are always held in their own type (unless a test says otherwise)."""
    monkeypatch.setattr(backend, "RESIDENT_NATIVE_INTEGERS", True)
    compute.release_device_data()
    yield request.param
    compute.release_device_data()


@pytest.fixture()
def small_device_blocks(monkeypatch):
    monkeypatch.setattr(backend, "DEVICE_CHUNK_BYTES", 5 * NPX * 4)     # several blocks on the test data


def _data(dtype):
    rng = np.random.default_rng(11)
    info = np.iinfo(dtype)
    return rng.integers(info.min, info.max, (NFR, NPX), endpoint=True, dtype=dtype)


@pytest.mark.parametrize("dtype, held", [(np.uint16, torch.int16), (np.uint8, torch.uint8), (np.int16, torch.int16),
                                         (np.int8, torch.int8)])
def test_held_in_its_own_type(device, dtype, held):
    d = _data(dtype)
    compute.project(d, np.ones(NPX, np.float32), device)
    info = compute.device_data_info()
    assert info["bytes"] == d.nbytes                           # not 4 bytes per value
    assert backend._resident.tensor.dtype == held


@pytest.mark.parametrize("dtype", [np.uint16, np.uint8, np.int16])
def test_products_match_numpy(device, dtype, small_device_blocks):
    d = _data(dtype)
    ref = d.astype(np.float64)
    w = np.random.default_rng(1).random((NPX, 3)).astype(np.float32)
    tol = 1e-5 * np.abs(ref).max() * NPX                       # float32 sums (signed data can cancel)
    np.testing.assert_allclose(compute.project(d, w, device), ref @ w, rtol=1e-5, atol=tol)
    np.testing.assert_allclose(compute.project(d, w[:, 0], device), ref @ w[:, 0], rtol=1e-5, atol=tol)
    fw = np.random.default_rng(2).random(NFR).astype(np.float32)
    np.testing.assert_allclose(compute.project_frames(d, fw, device), fw @ ref, rtol=1e-5, atol=tol)


def test_uint16_above_32767(device):
    d = np.full((NFR, NPX), 65535, dtype=np.uint16)
    d[::2] = 40000
    np.testing.assert_allclose(compute.pixel_sum(d, device), d.astype(np.float64).sum(axis=1), rtol=1e-6)
    np.testing.assert_allclose(compute.frame_sum(d, device), d.astype(np.float64).sum(axis=0), rtol=1e-6)


@pytest.mark.parametrize("mode", ["max", "std", "mean"])
def test_roi_patterns_match_numpy(device, mode):
    d = _data(np.uint16)
    w = np.zeros(NFR)
    w[[0, 3, 4, 9, 20, 21, 36]] = 1
    on_device = compute.combine_frames(d, w, mode, device)
    on_cpu = compute.combine_frames(d, w, mode, None)
    np.testing.assert_allclose(on_device, on_cpu, rtol=1e-4)


def test_float32_when_switched_off(device, monkeypatch):
    monkeypatch.setattr(backend, "RESIDENT_NATIVE_INTEGERS", False)
    d = _data(np.uint16)
    compute.project(d, np.ones(NPX, np.float32), device)
    assert backend._resident.tensor.dtype == torch.float32
    np.testing.assert_allclose(compute.pixel_sum(d, device), d.astype(np.float64).sum(axis=1), rtol=1e-5)


@pytest.mark.parametrize("dtype", [np.uint32, np.int32, np.float64])
def test_wider_types_are_held_as_float32(device, dtype):
    d = (np.random.default_rng(4).random((NFR, NPX)) * 1000).astype(dtype)
    compute.project(d, np.ones(NPX, np.float32), device)
    assert backend._resident.tensor.dtype == torch.float32


# ---------------------------------------------------------------------------
# "auto": float32 when it fits, integers when only they fit, else the CPU
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("free, held", [(10 * NFR * NPX * 4, torch.float32),        # float32 fits
                                        (2 * NFR * NPX * 2, torch.int16),           # only uint16 fits
                                        (NFR * NPX, None)])                         # nothing fits
def test_auto_storage(device, monkeypatch, free, held):
    monkeypatch.setattr(backend, "RESIDENT_NATIVE_INTEGERS", "auto")
    monkeypatch.setattr(backend, "_free_bytes", lambda dev: free)
    d = _data(np.uint16)
    out = compute.pixel_sum(d, device)
    np.testing.assert_allclose(out, d.astype(np.float64).sum(axis=1), rtol=1e-5)
    if held is None:
        assert backend._resident.tensor is None                  # computed on the CPU
    else:
        assert backend._resident.tensor.dtype == held


def test_auto_is_the_default():
    assert backend.RESIDENT_NATIVE_INTEGERS == "auto"        # (each test above restores it)


# ---------------------------------------------------------------------------
# Out of device memory during one product: smaller blocks of weight columns first
# ---------------------------------------------------------------------------
def _oom_above(monkeypatch, max_cols):
    """The device 'runs out of memory' for products with more than *max_cols* weight columns."""
    real = backend._matmul
    error = getattr(torch, "OutOfMemoryError", RuntimeError)

    def matmul(rows, w):
        if w.ndim == 2 and w.shape[1] > max_cols:
            raise error("CUDA out of memory (simulated)")
        return real(rows, w)
    monkeypatch.setattr(backend, "_matmul", matmul)


@pytest.mark.parametrize("native", [False, True])
def test_large_product_is_split_instead_of_leaving_the_device(device, monkeypatch, native):
    monkeypatch.setattr(backend, "RESIDENT_NATIVE_INTEGERS", native)
    d = _data(np.uint16)
    w = np.random.default_rng(5).random((NPX, 9)).astype(np.float32)
    _oom_above(monkeypatch, 2)
    out = compute.project(d, w, device)
    np.testing.assert_allclose(out, d.astype(np.float64) @ w, rtol=1e-5)
    assert backend._resident.tensor is not None              # still on the device
    assert compute.device_data_info() is not None


def test_one_column_that_does_not_fit_falls_back_to_the_cpu(device, monkeypatch):
    d = _data(np.uint16)
    w = np.random.default_rng(6).random((NPX, 3)).astype(np.float32)
    _oom_above(monkeypatch, 0)
    out = compute.project(d, w, device)
    np.testing.assert_allclose(out, d.astype(np.float64) @ w, rtol=1e-5)
    assert backend._resident.tensor is None                  # given up: the CPU from now on
