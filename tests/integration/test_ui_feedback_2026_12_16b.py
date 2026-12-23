"""Second round of interface changes (2026-12-16, after the MATLAB run): Settings > Windows window
size page laid out as in MATLAB, Rotational symmetry label, Export dataset (file name, x₀/y₀, aligned
rows), Save Images angle boxes, Custom Detectors width, and the windows each detector mode opens."""
from PyQt5 import QtCore as qtc

from conftest import import_raw, set_mode, SCAN_X, SCAN_Y, DET_X, DET_Y


# ---------------------------------------------------------------------- Settings > Windows
def test_window_size_page_is_laid_out_as_in_matlab(app, qapp):
    sw = app.SettingsWindow
    for space in ("Diffraction", "Real"):
        for name in (f"Show{space}Axes", f"RvsX{space}", f"RvsY{space}"):
            button = getattr(sw, name)
            assert button.width() == button.height() and button.minimumWidth() == button.maximumWidth(), name  # square
            assert button.property("role") == "state", name                     # faint accent while ticked
        assert getattr(sw, f"WdwSetAll{space}").text() == "Set all"
        grid = sw.DiffractionWindowGrid if space == "Diffraction" else sw.RealWindowGrid
        # rows: axis buttons + rotation, W/H + Set + Set all, scale bar + tabs, scale / scan step
        assert grid.getItemPosition(grid.indexOf(getattr(sw, f"ScaleBar{space}")))[0] == 2
        assert grid.getItemPosition(grid.indexOf(getattr(sw, f"Group{space}")))[0] == 2
        units = sw.DfScaleUnits if space == "Diffraction" else sw.RsUnits
        assert grid.getItemPosition(grid.indexOf(units))[0] == 3


# ---------------------------------------------------------------------- Virtual aperture
def test_rotational_symmetry_label_on_the_left(app):
    assert app.VrApSymmLabel.alignment() & qtc.Qt.AlignmentFlag.AlignLeft


# ---------------------------------------------------------------------- Export dataset
def test_export_start_labels_and_rows(app, qapp):
    sv = app.SaveWindow
    for name in ("EPxX1Label", "EFrX1Label"):
        assert getattr(sv, name).text() == "x₀"
    for name in ("EPxY1Label", "EFrY1Label"):
        assert getattr(sv, name).text() == "y₀"
    sv.show()
    sv.SaveTabGroup.setTabVisible(sv.SaveTabGroup.indexOf(sv.ExportTab), True)
    sv.SaveTabGroup.setCurrentWidget(sv.ExportTab)
    qapp.processEvents()
    # the diffraction box has one more row (Normalise): the rows of the two boxes still line up
    for a, b in (("EPxD", "EFrD"), ("EPxX1", "EFrX1"), ("ENPxX", "ENFrX")):
        ya = getattr(sv, a).mapTo(sv, qtc.QPoint(0, 0)).y()
        yb = getattr(sv, b).mapTo(sv, qtc.QPoint(0, 0)).y()
        assert ya == yb, (a, b)
    sv.hide()


def test_export_file_name_is_prefilled(app, qapp, sample_raw_file):
    import os
    sv = app.SaveWindow
    sv.ExpFilename.clear()
    import_raw(app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    stem = os.path.splitext(os.path.basename(sample_raw_file))[0]
    assert sv.ExpFilename.text() == stem + "_export"
    sv.ExpFilename.setText("mine")                     # typed by the user: kept on the next import
    import_raw(app, qapp, sample_raw_file, SCAN_X, SCAN_Y, DET_X, DET_Y)
    assert sv.ExpFilename.text() == "mine"


# ---------------------------------------------------------------------- Save Images
def test_annular_angle_boxes_only_in_annular_modes(loaded_app, qapp):
    sv = loaded_app.SaveWindow
    for mode, on in (("AnnMod", True), ("CoMMod", True), ("DPCMod", True), ("VrApMod", False),
                     ("CustMod", False), ("AlignMod", False)):
        set_mode(loaded_app, qapp, mode)
        assert sv.SavePrfxRi.isEnabled() is on and sv.SavePrfxRo.isEnabled() is on, mode


# ---------------------------------------------------------------------- Custom Detectors
def test_custom_detectors_page_has_no_horizontal_scroll_bar(app):
    assert app.CDScrollArea.horizontalScrollBarPolicy() == qtc.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert app.CDScrollContents.minimumSizeHint().width() < 380


# ---------------------------------------------------------------------- windows per mode
def _forget_choices(win):
    for id in win.G.ImgID:
        win.Fig[id].userShown = None


def test_com_opens_real_icom_and_dcom(loaded_app, qapp):
    win = loaded_app
    _forget_choices(win)
    set_mode(win, qapp, "AnnMod")
    set_mode(win, qapp, "CoMMod")
    for id in ("Real", "iCoM", "dCoM"):
        assert win.Fig[id].isVisible(), id
    for id in ("CoMPhMag", "CoMX", "CoMY", "CoMMag", "CoMPh"):
        assert not win.Fig[id].isVisible(), id


def test_custom_opens_diffraction_and_real_space(loaded_app, qapp):
    win = loaded_app
    _forget_choices(win)
    set_mode(win, qapp, "AnnMod")
    win.Fig.DiffractionMask.show()                     # shown by code, not the user
    set_mode(win, qapp, "CustMod")
    assert win.Fig.Diffraction.isVisible() and win.Fig.Real.isVisible()
    assert not win.Fig.DiffractionMask.isVisible() and not win.Fig.RealMask.isVisible()


def test_windows_the_user_showed_or_closed_stay_so(loaded_app, qapp):
    from quant4d.callbacks.window_manager import setWindowShown
    win = loaded_app
    _forget_choices(win)
    set_mode(win, qapp, "CoMMod")
    setWindowShown(win, "iCoM", False)          # Window menu: hidden by the user
    setWindowShown(win, "CoMX", True)           # Window menu: shown by the user
    set_mode(win, qapp, "AnnMod")
    set_mode(win, qapp, "DPCMod")
    assert not win.Fig.iCoM.isVisible()
    assert win.Fig.CoMX.isVisible() and win.Fig.dCoM.isVisible()
    setWindowShown(win, "DiffractionMask", True)
    set_mode(win, qapp, "CustMod")
    assert win.Fig.DiffractionMask.isVisible()
    _forget_choices(win)


def test_window_close_button_is_a_choice(loaded_app, qapp):
    from PyQt5 import QtGui as qtg
    win = loaded_app
    _forget_choices(win)
    set_mode(win, qapp, "CoMMod")
    qapp.sendEvent(win.Fig.dCoM, qtg.QCloseEvent())       # not spontaneous: code closing it
    assert win.Fig.dCoM.userShown is None
    win.Fig.dCoM._closeByUser()                            # Ctrl+W
    assert win.Fig.dCoM.userShown is False
    set_mode(win, qapp, "AnnMod")
    set_mode(win, qapp, "CoMMod")
    assert not win.Fig.dCoM.isVisible()
    _forget_choices(win)


def test_com_names_outside_dpc(loaded_app, qapp):
    win = loaded_app
    sw = win.SettingsWindow
    set_mode(win, qapp, "DPCMod")
    assert sw.ShowWdwCoMLabel.text() == "DPC"
    assert "DPC" in win.Fig.CoMX.windowTitle()
    set_mode(win, qapp, "AnnMod")
    assert sw.ShowWdwCoMLabel.text() == "Center of Mass"
    assert sw.BandpassFilterBox.title() == "iCoM / dCoM bandpass filter"
    assert "DPC" not in win.Fig.CoMX.windowTitle()
    assert not any("DPC" in b.text() for b in win.G.CoM_btns)
