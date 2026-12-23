"""The analysis state (callbacks.state): capture, apply, JSON round trips and rescaling."""
import json
from pathlib import Path

import numpy as np
import pytest

from quant4d.callbacks import state as st
from conftest import set_mode

pytestmark = pytest.mark.ui

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sessions"


def _close(a, b, path=""):
    """Assert two captured states agree (floats to 1e-6, arrays element-wise)."""
    if isinstance(a, dict):
        assert set(a) == set(b), f"{path}: keys {sorted(a)} != {sorted(b)}"
        for k in a:
            _close(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, (list, tuple, np.ndarray)) and not isinstance(a, str):
        a, b = np.asarray(a), np.asarray(b)
        assert a.shape == b.shape, f"{path}: {a.shape} != {b.shape}"
        if a.dtype.kind in "biuf":
            np.testing.assert_allclose(a.astype(float), b.astype(float), atol=1e-6, err_msg=path)
        else:
            assert (a == b).all(), path
    elif isinstance(a, float):
        assert b == pytest.approx(a, abs=1e-6), path
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"


def test_capture_has_every_section(loaded_app, qapp):
    s = st.capture(loaded_app)
    assert s["schema_version"] == st.SCHEMA_VERSION
    for name in st.SECTIONS:
        assert name in s
    assert s["dataset"]["path"].endswith(".raw")
    assert s["dataset"]["import_"]["detector"] == [24, 16]


def test_json_round_trip_keeps_values_and_arrays():
    big = np.arange(5000, dtype=np.float32).reshape(50, 100)
    s = {"schema_version": 1, "dataset": {"import_": {"offset": 3}},
         "custom": {"masks": [{"file_mask": big, "p1": np.array([1.5, 2.0])}]}}
    text = st.dumps(s)
    raw = json.loads(text)
    assert "import" in raw["dataset"]                      # written as "import"
    assert "__npy__" in raw["custom"]["masks"][0]["file_mask"]
    back = st.loads(text)
    assert back["dataset"]["import_"]["offset"] == 3
    np.testing.assert_array_equal(back["custom"]["masks"][0]["file_mask"], big)
    assert back["custom"]["masks"][0]["p1"] == [1.5, 2.0]


def test_newer_schema_is_refused():
    with pytest.raises(st.StateError, match="newer"):
        st.loads(json.dumps({"schema_version": st.SCHEMA_VERSION + 1}))
    with pytest.raises(st.StateError):
        st.loads("{}")


def test_annular_state_round_trip(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "AnnMod")
    win.TBX.setValue(13.0)
    win.TBY.setValue(7.0)
    qapp.processEvents()
    saved = st.capture(win)
    # change everything the state holds, then put it back
    win.TBX.setValue(10.0)
    set_mode(win, qapp, "VrApMod")
    win.VrApR.setValue(2.0)
    qapp.processEvents()
    st.apply(win, saved)
    qapp.processEvents()
    assert win.DetrMode.currentData() == "AnnMod"
    again = st.capture(win)
    for name in ("calibration", "annular", "virtual", "mode"):
        _close(saved[name], again[name], name)
    assert win.Fig.Real.Image is not None


def test_virtual_aperture_round_trip(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "VrApMod")
    s = st.capture(win)
    s["virtual"].update(centre_px=[15.0, 9.0], radius_px=3.0, invert=True, mirror=True, mirror_angle_deg=30.0)
    st.apply(win, s)
    qapp.processEvents()
    v = st.capture(win)["virtual"]
    assert v["centre_px"] == pytest.approx([15.0, 9.0])
    assert v["radius_px"] == pytest.approx(3.0)
    assert v["invert"] and v["mirror"]
    assert v["mirror_angle_deg"] == pytest.approx(30.0)
    assert win.A.VrAp is not None
    assert np.asarray(win.A.VrAp.center) == pytest.approx([15.0, 9.0])


def test_rectangle_roi_round_trip(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "AnnMod")
    s = st.capture(win)
    s["roi"] = dict(shape="rectangle", invert=False, pattern="sum",
                    geometry=dict(center=[2.5, 1.5], size=[3.0, 2.0], angle=0.0))
    st.apply(win, s, sections=["roi"])
    qapp.processEvents()
    r = st.capture(win)["roi"]
    assert r["shape"] == "rectangle" and r["pattern"] == "sum"
    assert r["geometry"]["center"] == pytest.approx([2.5, 1.5])
    assert r["geometry"]["size"] == pytest.approx([3.0, 2.0])
    mask = win.Fig.RealMask.Image
    assert mask is not None and 0 < mask.sum() < mask.size
    # back to the whole scan for the other tests
    st.apply(win, dict(s, roi=dict(shape="full", invert=False, geometry=None, pattern="mean")), sections=["roi"])


def test_custom_masks_round_trip(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "CustMod")
    s = st.capture(win)
    b0 = s["calibration"]["beam_centre_px"]
    s["custom"] = dict(combine=win.CDInterMask.itemText(0), masks=[
        dict(id="A", type="Circle", label="BF", color=[1.0, 0.0, 0.0], enabled=True, shown=True, weight=1.0,
             mirrored=False, inverted=False, intra="Union", formula="1", p1=b0, p2=None, r1=3.0, r2=None,
             vertices=None, file_mask=None, axis=None, axisFree=False),
        dict(id="B", type="Bandpass", label="B", color=[0.0, 1.0, 0.0], enabled=True, shown=True, weight=0.5,
             mirrored=False, inverted=True, intra="Union", formula="1", p1=b0, p2=None, r1=2.0, r2=6.0,
             vertices=None, file_mask=None, axis=None, axisFree=False)])
    st.apply(win, s, sections=["custom"])
    qapp.processEvents()
    c = st.capture(win)["custom"]
    assert [m["id"] for m in c["masks"]] == ["A", "B"]
    assert c["masks"][0]["label"] == "BF" and c["masks"][1]["weight"] == 0.5 and c["masks"][1]["inverted"]
    assert all(m.mask is not None for m in win.A.Custom.values())
    assert win.CDT.rowCount() == 2
    assert [m["color"] for m in c["masks"]] == [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]


def test_display_round_trip(loaded_app, qapp):
    win = loaded_app
    s = st.capture(win, sections=["display"])
    s["display"]["Real"].update(cmap="viridis", brightness=60, contrast=40, gamma=0.5)
    st.apply(win, s, sections=["display"])
    d = st.capture(win, sections=["display"])["display"]["Real"]
    assert (d["cmap"], d["brightness"], d["contrast"], d["gamma"]) == ("viridis", 60, 40, 0.5)
    s["display"]["Real"].update(cmap="gray", brightness=50, contrast=50, gamma=1)
    st.apply(win, s, sections=["display"])


def test_windows_stay_where_they_are(loaded_app, qapp):
    """A session says which windows are shown, but does not move them (that is a layout's job)."""
    win = loaded_app
    fig = win.Fig["Diffraction"]
    here = fig.geometry()
    s = st.capture(win, sections=["windows"])
    s["windows"]["Diffraction"]["geometry"] = [here.x() + 80, here.y() + 60, here.width(), here.height()]
    st.apply(win, s, sections=["windows"])
    qapp.processEvents()
    assert (fig.geometry().x(), fig.geometry().y()) == (here.x(), here.y())


def test_wrong_detector_size_is_refused(loaded_app):
    s = st.capture(loaded_app)
    s["dataset"]["import_"]["detector"] = [64, 64]
    with pytest.raises(st.StateError, match="64 x 64"):
        st.apply(loaded_app, s)


def test_rescale_keeps_mrad_and_offsets():
    s = {"calibration": {"beam_centre_px": [10, 10], "beam_radius_px": 4.0, "mrad_per_px": 1.0,
                         "convergence_mrad": 4.0},
         "annular": {"inner_px": 8.0, "outer_px": 20.0},
         "virtual": {"centre_px": [14, 10], "radius_px": 2.0},
         "custom": {"masks": [{"p1": [12, 10], "r1": 3.0, "vertices": [[10, 10], [12, 10], [10, 12]]}]}}
    r = st.rescale(s, 0.5, beam_centre_px=[20, 20])
    assert r["calibration"]["beam_radius_px"] == pytest.approx(8.0)
    assert r["calibration"]["convergence_mrad"] == pytest.approx(4.0)
    assert (r["annular"]["inner_px"], r["annular"]["outer_px"]) == (16.0, 40.0)
    assert r["virtual"]["centre_px"] == pytest.approx([28, 20])
    assert r["custom"]["masks"][0]["p1"] == pytest.approx([24, 20])
    assert r["custom"]["masks"][0]["vertices"][2] == pytest.approx([20, 24])
    assert s["annular"]["inner_px"] == 8.0                  # the original is unchanged


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.q4d.json")), ids=lambda p: p.name)
def test_shared_fixtures_read(path):
    """The session files shared with MATLAB Quant4D (tests/fixtures/sessions) read and migrate."""
    s = st.loads(path.read_text())
    assert s["schema_version"] <= st.SCHEMA_VERSION
    assert s["mode"] in ("AlignMod", "AnnMod", "VrApMod", "CoMMod", "DPCMod", "CustMod", "PrvwMod")


def test_dpc_state_round_trip(loaded_app, qapp):
    win = loaded_app
    set_mode(win, qapp, "DPCMod")
    s = st.capture(win)
    s["annular"].update(segments=3, rotation_deg=20.0, scan_dir_deg=-30.0, scan_y_flip=True)
    st.apply(win, s)
    qapp.processEvents()
    a = st.capture(win)["annular"]
    assert (a["segments"], a["scan_y_flip"]) == (3, True)
    assert a["rotation_deg"] == pytest.approx(20.0)
    assert a["scan_dir_deg"] == pytest.approx(330.0)     # -30 deg, stored 0-360
    assert win.Fig.iCoM.Image is not None
    s["annular"].update(segments=4, rotation_deg=0.0, scan_dir_deg=0.0, scan_y_flip=False)
    st.apply(win, s)
