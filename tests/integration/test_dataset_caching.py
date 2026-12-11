"""
Results kept between updates (performance plan, Phase 1): what must not read the dataset again,
and what must be computed again when the dataset changes.
"""
import numpy as np
import pytest

from conftest import set_mode
from quant4d.callbacks import compute

pytestmark = pytest.mark.ui


@pytest.fixture()
def count_passes(monkeypatch):
    """Count the CoM and DPC passes over the dataset."""
    calls = {"com": 0, "dpc": 0}
    real_com, real_dpc = compute.center_of_mass, compute.segmented_dpc

    def com(*a, **k):
        calls["com"] += 1
        return real_com(*a, **k)

    def dpc(*a, **k):
        calls["dpc"] += 1
        return real_dpc(*a, **k)

    monkeypatch.setattr(compute, "center_of_mass", com)
    monkeypatch.setattr(compute, "segmented_dpc", dpc)
    return calls


@pytest.mark.parametrize("mode, key", [("CoMMod", "com"), ("DPCMod", "dpc")])
def test_scan_direction_does_not_reread_the_data(loaded_app, qapp, count_passes, mode, key):
    win = loaded_app
    set_mode(win, qapp, mode)
    win.ScanDirUnlock.setChecked(True)                # the scan direction is edited while unlocked
    qapp.processEvents()
    win.UpdateImages.trigger()
    qapp.processEvents()
    before_x = np.array(win.Fig.CoMX.Image, copy=True)
    count_passes[key] = 0

    win.ScanDir.setValue((int(win.ScanDir.value()) + 30) % 360)
    qapp.processEvents()
    win.ScanDirYFlip.click()                          # (connected to clicked, as a user does)
    qapp.processEvents()

    assert count_passes[key] == 0                     # only the cached field was turned
    assert not np.allclose(win.Fig.CoMX.Image, before_x)

    # and the result is what a fresh calculation gives
    compute.clear_cache()
    win.A.comMoments = None                           # (CoM: not from the per-ring moments either)
    win.Prev.CoM_P = None
    expected = np.array(win.Fig.CoMX.Image, copy=True)
    win.UpdateImages.trigger()
    qapp.processEvents()
    assert count_passes[key] == 1
    np.testing.assert_allclose(win.Fig.CoMX.Image, expected, rtol=1e-5, atol=1e-6)   # float32 sums
    win.ScanDirUnlock.setChecked(False)
    qapp.processEvents()


def test_radius_change_recomputes_the_field(loaded_app, qapp, count_passes, monkeypatch):
    """Without the per-ring moments (no memory for them), a new radius is a new pass over the data."""
    from quant4d.callbacks import annularDetectorCallbacks as adc
    monkeypatch.setattr(adc, "RING_MOMENTS_RAM_FRACTION", 0.0)
    win = loaded_app
    set_mode(win, qapp, "CoMMod")
    win.A.comMoments = None
    ri, ro = win.AnnRi.value()
    count_passes["com"] = 0
    win.AnnRi.setValue((ri, max(ri + 1, ro - 1)))
    qapp.processEvents()
    assert count_passes["com"] == 1 and win.A.comMoments is None


def test_radius_change_with_ring_moments(loaded_app, qapp, count_passes):
    win = loaded_app
    set_mode(win, qapp, "CoMMod")
    win.Prev.CoM_P = None
    win.UpdateImages.trigger()                        # builds the moments (synchronously in the tests)
    qapp.processEvents()
    assert win.A.comMoments is not None
    ri, ro = win.AnnRi.value()
    count_passes["com"] = 0
    win.AnnRi.setValue((ri, max(ri + 1, ro - 1)))
    qapp.processEvents()
    assert count_passes["com"] == 0                   # from the moments, no pass over the data


def test_total_intensity_is_kept_until_the_data_change(loaded_app, qapp, monkeypatch):
    win = loaded_app
    set_mode(win, qapp, "AlignMod")
    calls = []
    real = compute.pixel_sum
    monkeypatch.setattr(compute, "pixel_sum", lambda *a, **k: calls.append(1) or real(*a, **k))
    compute.clear_cache()

    win.UpdateImages.trigger()
    qapp.processEvents()
    win.UpdateImages.trigger()
    qapp.processEvents()
    assert len(calls) == 1
    np.testing.assert_allclose(win.Fig.Real.Image.ravel(), win.Data.sum(axis=1, dtype=np.float64), rtol=1e-5)

    compute.release_device_data()                     # what every in-place change of the data calls
    win.UpdateImages.trigger()
    qapp.processEvents()
    assert len(calls) == 2
