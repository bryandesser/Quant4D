"""Changes asked for on 2026-12-17: typed detector radii, Import window size rows, the preview binned as the
import, no real-space controls on Import Preview, flat preview buttons, "Diffraction" in the Save Images list,
state buttons with the faint accent."""
import numpy as np
from PyQt5 import QtCore as qtc

from conftest import DET_X, DET_Y, SCAN_X, SCAN_Y


def test_radius_boxes_apply_typed_values_when_finished(app):
    """Typing "50" used to apply "5" first and rewrite the box mid-typing: they update when editing ends."""
    assert not app.AnnRi_NF.keyboardTracking()
    assert not app.AnnRo_NF.keyboardTracking()


def test_real_space_controls_hidden_on_import_preview(app, qapp):
    assert app.DetrMode.currentData() == "PrvwMod"
    qapp.processEvents()
    assert app.RealSpacePanel.isHidden()


def test_preview_buttons_are_flat_and_filled_by_their_icon(app):
    for name in ("PvTL", "PvCC", "PvBR"):
        button = getattr(app, name)
        assert button.isFlat()
        assert button.iconSize().width() == button.maximumWidth()


def test_preview_frame_is_cropped_and_binned_as_the_import(app, qapp, sample_raw_file):
    iw = app.ImportWindow
    app.ShowImportWdw.trigger()
    iw.ImpFilePath.setText(str(sample_raw_file))
    iw.ImpFilePath.editingFinished.emit()
    iw.ImpDataType.setCurrentIndex(iw.ImpDataType.findData("f4"))
    for name, val in (("DNPxX", DET_X), ("DNPxY", DET_Y), ("DNFrX", SCAN_X), ("DNFrY", SCAN_Y)):
        getattr(iw, name).setValue(val)
    iw.ImpPxPart.setChecked(True)
    iw.IPxD.setValue(2)
    qapp.processEvents()
    app.PvTL.click()
    qapp.processEvents()
    frame = np.fromfile(sample_raw_file, "<f4", DET_X * DET_Y).reshape(DET_Y, DET_X)
    binned = frame[: DET_Y // 2 * 2, : DET_X // 2 * 2].reshape(DET_Y // 2, 2, DET_X // 2, 2).sum(axis=(1, 3))
    assert app.Fig.Preview.Image.shape == (iw.INPxY.value(), iw.INPxX.value())
    assert np.allclose(app.Fig.Preview.Image, binned[: iw.INPxY.value(), : iw.INPxX.value()])


def test_save_list_shows_diffraction_and_keeps_the_ids(loaded_app):
    lst = loaded_app.SaveWindow.SaveImgList
    items = [lst.item(i) for i in range(lst.count())]
    shown = {it.text(): it.data(qtc.Qt.ItemDataRole.UserRole) for it in items}
    assert shown["Diffraction"] == "Diffraction"
    assert shown["DiffractionMask"] == "DiffractionMask"
    assert shown["Real"] == "Real"


def test_checked_state_buttons_use_the_faint_accent():
    from pathlib import Path
    import quant4d.gui as gui
    qss = (Path(gui.__file__).parent / "quant4d.qss").read_text(encoding="utf-8")
    assert "QPushButton:checked, QToolButton:checked { background-color: $phosphor_soft" in qss
    assert 'QPushButton[role="toggle"]:checked { background-color: $phosphor_soft' in qss


def test_typed_radius_recomputes_the_image_for_the_new_radius(loaded_app, qapp):
    """The image followed the previous radius after an edit of a radius box (the radii were read before
    the box's value was applied), which also made the outer radius look one ring larger than MATLAB's."""
    w = loaded_app
    w.DetrMode.setCurrentIndex(w.DetrMode.findData("AnnMod"))
    qapp.processEvents()
    ring = w.D.annWidth * w.DfPxR
    w.AnnRi_NF.setValue(ring)               # (the outer radius stays at least a ring from the inner one)
    qapp.processEvents()
    for ro in (6, 4, 5):
        w.AnnRo_NF.setValue(ro * ring)
        qapp.processEvents()
        ri, ro_now = w.AnnRi.value()
        assert ro_now == ro
        expected = w.adfImages[:, :, ri: ro].sum(axis=2)
        assert np.allclose(w.Fig.Real.Image, expected)


def test_colormap_list_shows_the_selected_images_colormap(app, loaded_app, qapp):
    """Diffraction patterns default to inferno; the Display tab's list said gray (its first item) until
    an image was picked by hand (2026-12-18)."""
    assert app.SettingsWindow.DispCMap.currentText() == app.Fig.Preview.cmap == "inferno"
    w = loaded_app
    w.DetrMode.setCurrentIndex(w.DetrMode.findData("AnnMod"))
    qapp.processEvents()
    sw = w.SettingsWindow
    id = sw.DispImage.currentData()
    assert sw.DispCMap.currentText() == w.Fig[id].cmap
