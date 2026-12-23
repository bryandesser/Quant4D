"""Publication export (callbacks.figure_export): overlays, metadata in the files, figure panels."""
import json

import numpy as np
import pytest
from PIL import Image
from PyQt5.QtCore import Qt

import quant4d.callbacks.figure_export as fe
from conftest import set_mode

pytestmark = pytest.mark.ui


@pytest.fixture()
def sw(loaded_app, qapp, tmp_path):
    set_mode(loaded_app, qapp, "AnnMod")
    w = loaded_app.SaveWindow
    loaded_app.ShowSaveWdw.trigger()
    w.SaveDir.setText(str(tmp_path))
    w.SaveImgPrefix.setText("t_")
    w.SavePrfxRi.setChecked(False)
    w.SavePrfxRo.setChecked(False)
    qapp.processEvents()
    return w


def _save(sw, qapp, ids, tif=False, png=False, annot=False):
    sw.SaveTabGroup.setCurrentWidget(sw.SaveImgTab)
    sw.SaveImgList.clearSelection()
    for i in range(sw.SaveImgList.count()):
        item = sw.SaveImgList.item(i)
        item.setSelected((item.data(Qt.UserRole) or item.text()) in ids)
    sw.SaveImgTIF.setChecked(tif)
    sw.SaveImgPNG.setChecked(png)
    sw.SaveImgPNGAnnot.setChecked(annot)
    sw.SaveExport.click()
    qapp.processEvents()


def test_format_label_keeps_unknown_fields():
    fields = dict(mode="Annular", inner="10", outer="40", unit="mrad")
    assert fe.formatLabel("{mode} {inner}-{outer} {unit}", fields) == "Annular 10-40 mrad"
    assert fe.formatLabel("{mode} {nope}", dict(mode="CoM")) == "CoM {nope}"
    assert fe.formatLabel("bad {", {}) == "bad {"


def test_label_fields(loaded_app, sw):
    f = fe.labelFields(loaded_app, "Real")
    for key in ("image", "mode", "inner", "outer", "unit", "date"):
        assert key in f
    assert f["mode"] == loaded_app.DetrMode.currentText()


def test_controls_follow_the_annotated_choice(sw):
    sw.SaveImgPNG.setChecked(True)
    sw.SaveImgPNGAnnot.setChecked(False)
    assert not sw.OverlayLabel.isEnabled() and not sw.AnnotFormat.isEnabled()
    sw.SaveImgPNGAnnot.setChecked(True)
    assert sw.OverlayLabel.isEnabled() and sw.AnnotFormat.isEnabled()


def test_overlay_choices_remembered(sw):
    sw.OverlayLabel.setChecked(True)
    sw.OverlayTemplate.setText("{mode} at {voltage} kV")
    s = fe._settings()
    assert s.value("export/label", False, type=bool) is True
    assert s.value("export/template", "", type=str) == "{mode} at {voltage} kV"


def test_overlays_are_removed_after_saving(loaded_app, qapp, sw, tmp_path):
    fig = loaded_app.Fig.Real.fig
    n_axes, n_texts = len(fig.axes), len(fig.texts)
    sw.OverlayScaleBar.setChecked(True)
    sw.OverlayInset.setChecked(True)
    sw.OverlayLabel.setChecked(True)
    sw.OverlayTemplate.setText("{mode}")
    with fe.overlays(loaded_app, "Real", scale_bar=True, inset=True, label="Annular") as f:
        assert len(f.axes) == n_axes + 1 and len(f.texts) == n_texts + 1
    assert len(fig.axes) == n_axes and len(fig.texts) == n_texts
    _save(sw, qapp, ["Real"], png=True, annot=True)
    assert (tmp_path / "t_Real.png").exists()
    assert len(fig.axes) == n_axes and len(fig.texts) == n_texts


def test_wheel_only_on_phase_images(loaded_app, sw):
    fig = loaded_app.Fig.Real.fig
    n = len(fig.axes)
    with fe.overlays(loaded_app, "Real", wheel=True) as f:
        assert len(f.axes) == n


@pytest.mark.parametrize("fmt", ["svg", "pdf"])
def test_annotated_vector_formats(loaded_app, qapp, sw, tmp_path, fmt):
    sw.AnnotFormat.setCurrentIndex(sw.AnnotFormat.findData(fmt))
    sw.OverlayLabel.setChecked(True)
    _save(sw, qapp, ["Real"], png=True, annot=True)
    out = tmp_path / f"t_Real.{fmt}"
    assert out.exists()
    head = out.read_bytes()[:200]
    assert (b"<svg" in head or b"<?xml" in head) if fmt == "svg" else head.startswith(b"%PDF")


def test_png_and_tiff_carry_the_analysis(loaded_app, qapp, sw, tmp_path):
    _save(sw, qapp, ["Real"], tif=True, png=True)
    png = Image.open(tmp_path / "t_Real.png")
    state = json.loads(png.text["Quant4D"])
    assert "mode" in state and "annular" in state and state["schema_version"] == 1
    assert png.text["Software"].startswith("Quant4D")
    tif = Image.open(tmp_path / "t_Real.tif")
    assert json.loads(tif.tag_v2[270]) == state
    sw.SaveImgPNGAnnot.setChecked(True)
    sw.AnnotFormat.setCurrentIndex(sw.AnnotFormat.findData("png"))
    _save(sw, qapp, ["Diffraction"], png=True, annot=True)
    assert "Quant4D" in Image.open(tmp_path / "t_Diffraction.png").text


def test_panel(loaded_app, qapp, sw, tmp_path):
    spec = fe.panelSpec(dict(ids=["Real", "Diffraction", "Nope"], columns=2, dpi=50))
    assert spec["labels"] and spec["titles"] and spec["columns"] == 2
    fig = fe.buildPanel(loaded_app, spec)
    tiles = [ax for ax in fig.axes if ax.images]
    assert len(tiles) == 2                                  # the missing image is left out
    assert [t.get_text() for t in tiles[0].texts] == ["a"]
    assert [t.get_text() for t in tiles[1].texts] == ["b"]
    path = fe.savePanel(loaded_app, str(tmp_path / "panel.png"), spec)
    im = Image.open(path)
    assert json.loads(im.text["Quant4DPanel"])["ids"] == ["Real", "Diffraction", "Nope"]
    assert fe.lastPanel()["columns"] == 2
    with pytest.raises(ValueError):
        fe.buildPanel(loaded_app, dict(ids=["Nope"]))


def test_panel_shares_one_scale_bar(loaded_app, sw):
    from quant4d.callbacks.scale_bar import ScaleBar
    fig = fe.buildPanel(loaded_app, dict(ids=["Real", "RealMask"], columns=2))
    bars = [a for ax in fig.axes for a in ax.artists if isinstance(a, ScaleBar)]
    same = fe._scaleOf(loaded_app, "Real") == fe._scaleOf(loaded_app, "RealMask")
    if fe._scaleOf(loaded_app, "Real") is not None:
        assert len(bars) == (1 if same else 2)
