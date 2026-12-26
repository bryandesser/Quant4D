"""Typing slips in the custom-mask tables and the real-space vertex table (",7" typed for ".7" closed
the program): the old value comes back and the status bar says why."""
import time

import numpy as np
import pytest

from conftest import set_mode
from quant4d.callbacks.customDetectorCallbacks import _WEIGHT


@pytest.fixture()
def cust(loaded_app, qapp):
    w = loaded_app
    set_mode(w, qapp, "CustMod")
    yield w
    while w.A.Custom:
        w.CDT.selectRow(0)
        w.CDDelMask.click()
        qapp.processEvents()
    set_mode(w, qapp, "AnnMod")


def _new(w, qapp, button):
    getattr(w, button).click()
    qapp.processEvents()
    return list(w.A.Custom.values())[-1]


def _geometry(m):
    return [None if v is None else np.array(v, float).tolist() for v in (m.p1, m.p2, m.r1, m.r2)]


def _texts(d):
    return [[d.item(r, c).text() for c in range(3)] for r in range(d.rowCount())]


@pytest.mark.parametrize("button", ["CDNewCircle", "CDNewGrid", "CDNewGridNoCenter", "CDNewBandpass", "CDNewWedge"])
def test_an_entry_that_is_no_number_is_put_back(cust, qapp, button):
    w = cust
    m = _new(w, qapp, button)
    d = w.CDDTable
    geometry, texts, mask = _geometry(m), _texts(d), m.mask.copy()
    for row in range(d.rowCount()):
        for col in range(3 if button != "CDNewWedge" else 2):
            for text in (",7", "", " ", "abc", "1,5", "nan", "inf", "-inf", "1e300"):
                if text == "1e300" and "°" in d.horizontalHeaderItem(col).text():
                    continue                                    # an angle, whatever its size
                w.statusBar.clearMessage()
                d.item(row, col).setText(text)
                assert _geometry(m) == geometry and _texts(d) == texts, (row, col, text)
                assert w.statusBar.currentMessage().startswith("Not changed: "), (row, col, text)
    np.testing.assert_array_equal(m.mask, mask)
    if button != "CDNewWedge":
        d.item(0, 2).setText("-2")
        assert _geometry(m) == geometry and "negative" in w.statusBar.currentMessage()


def test_a_huge_grid_radius_does_not_freeze_the_window(cust, qapp):
    w = cust
    m = _new(w, qapp, "CDNewGrid")
    r = m.r1
    start = time.perf_counter()
    w.CDDTable.item(1, 2).setText("700")
    assert time.perf_counter() - start < 2 and m.r1 == r
    assert "larger than the pattern" in w.statusBar.currentMessage()


@pytest.mark.parametrize("row", [0, 1])
def test_a_grid_radius_edit_keeps_the_exact_positions(cust, qapp, row):
    """The table shows four digits; the other numbers must not be rounded to them."""
    from quant4d.callbacks import customDetectorCallbacks as cd
    w = cust
    m = _new(w, qapp, "CDNewGrid")
    m.p1, m.p2, m.r1 = np.array([17.123456, 6.654321]), np.array([14.987654, 9.123456]), 1.2345678
    cd._update(w, m)
    p1, p2 = m.p1.copy(), m.p2.copy()
    w.CDDTable.item(row, 2).setText(".7")
    assert m.r1 == pytest.approx(0.7 / w.DfPxR)
    np.testing.assert_array_equal([m.p1, m.p2], [p1, p2])
    assert [t[2] for t in _texts(w.CDDTable)] == ["0.7", "0.7"]
    w.CDDTable.item(1, 0).setText("0.5")                        # and a position edit keeps the radius
    assert m.r1 == pytest.approx(0.7 / w.DfPxR) and not np.array_equal(m.p2, p2)
    np.testing.assert_array_equal(m.p1, p1)


def test_weight_slips(cust, qapp):
    w = cust
    m = _new(w, qapp, "CDNewCircle")
    w.CDT.item(0, _WEIGHT).setText("0.5")
    for text in (",7", "", "nan", "inf"):
        w.statusBar.clearMessage()
        w.CDT.item(0, _WEIGHT).setText(text)
        assert m.weight == 0.5 and w.CDT.item(0, _WEIGHT).text() == "0.5"
        assert w.statusBar.currentMessage().startswith("Not changed: ")


def test_a_diffraction_scale_of_zero_refuses_lengths(cust, qapp):
    w = cust
    m = _new(w, qapp, "CDNewCircle")
    geometry, scale = _geometry(m), w.mradPx.value()
    try:
        w.mradPx.setValue(0)
        qapp.processEvents()
        for col in (0, 2):
            w.CDDTable.item(0, col).setText("5")
            assert _geometry(m) == geometry and "scale is 0" in w.statusBar.currentMessage()
    finally:
        w.mradPx.setValue(scale)
        qapp.processEvents()


def test_the_message_goes_once_the_entry_is_right(cust, qapp):
    w = cust
    _new(w, qapp, "CDNewGrid")
    for item in (lambda: w.CDDTable.item(0, 2), lambda: w.CDT.item(0, _WEIGHT)):
        item().setText(",7")
        assert w.statusBar.currentMessage().startswith("Not changed: ")
        item().setText(".7")
        assert not w.statusBar.currentMessage()
