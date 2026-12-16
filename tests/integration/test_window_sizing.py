"""Default window widths follow the contents at the running font (callbacks.main_layout.compactWindows)."""
from PyQt5 import QtWidgets as qtw

from quant4d.callbacks.main_layout import mainWidth


class TestMainWindow:
    def test_default_width_is_the_contents_minimum(self, app):
        assert app.width() == mainWidth(app)

    def test_toolbar_has_room_for_the_mode_selector(self, app):
        app.DetrModeAction.setVisible(True)
        assert app.toolBar.sizeHint().width() <= app.width()

    def test_real_space_row_fits_in_the_default_width(self, app):
        panel = app.RealSpacePanelGrid.parentWidget()
        assert panel.minimumSizeHint().width() <= app.width()

    def test_mode_selector_is_right_aligned_after_a_gap(self, app):
        tb = app.toolBar
        app.DetrModeAction.setVisible(True)
        app.show()
        qtw.QApplication.processEvents()
        actions = tb.actions()
        assert actions[-1] is app.DetrModeAction and actions[-2] is app.DetrModeSpacerAction
        combo = app.DetrMode.geometry()
        prefs = tb.widgetForAction(app.ShowSettingsWdw).geometry()
        assert combo.left() - prefs.right() >= 8                 # a gap between the last button and the selector
        assert tb.width() - combo.right() <= 12                  # and the selector at the right edge


class TestSettingsWindow:
    def test_width_is_the_tabs_minimum(self, app):
        sw = app.SettingsWindow
        assert sw.width() == sw.SettingsTabGroup.minimumSizeHint().width()
        assert sw.minimumWidth() == sw.width()

    def test_image_window_buttons_share_one_width(self, app):
        sw = app.SettingsWindow
        buttons = sw.ShowImageWindowsBox.findChildren(qtw.QPushButton)
        widths = {b.minimumWidth() for b in buttons}
        assert len(widths) == 1
        assert widths.pop() >= sw.ShowColorWheelWdw_2.sizeHint().width()     # "Wheel": icon and text, not clipped

    def test_windows_tab_is_set_by_the_button_grid(self, app):
        sw = app.SettingsWindow
        grid = sw.ShowImageWindowsBox.minimumSizeHint().width()
        assert sw.BandpassFilterBox.minimumSizeHint().width() <= grid
        assert sw.WindowResizeBox.minimumSizeHint().width() <= grid


class TestImportWindow:
    def test_long_gpu_name_does_not_widen_the_window(self, app):
        iw = app.ImportWindow
        before = iw.minimumSizeHint().width()
        iw.ImpGPU.addItem("NVIDIA RTX PRO 1000 Blackwell Generation Laptop GPU", 0)
        assert iw.minimumSizeHint().width() == before
        assert iw.ImpGPU.sizeHint().width() == iw.ImpGPU.minimumSizeHint().width()

    def test_gpu_list_shows_the_whole_name(self, app):
        combo = app.ImportWindow.ImpGPU
        name = "NVIDIA RTX PRO 1000 Blackwell Generation Laptop GPU"
        combo.addItem(name, 0)
        assert combo.view().minimumWidth() >= combo.fontMetrics().horizontalAdvance(name)

    def test_default_width_is_the_contents_minimum(self, app):
        iw = app.ImportWindow
        assert iw.width() == iw.minimumSizeHint().width()


class TestExportWindow:
    def test_default_width_is_the_contents_minimum(self, app):
        sw = app.SaveWindow
        assert sw.width() == sw.minimumSizeHint().width()


class TestToolbarIcons:
    """The image windows' toolbar icons fill their buttons at any display scale (they once shrank to a
    corner of the button when the display scale was not 100 %)."""

    @staticmethod
    def _filled(ratio: float) -> float:
        from PyQt5 import QtCore as qtc
        from PyQt5 import QtGui as qtg
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        from quant4d.callbacks.guiClass import NavigationToolbar
        tb = NavigationToolbar(FigureCanvasQTAgg(Figure()), qtw.QWidget())
        size = int(round(36 * ratio))
        pm = qtg.QPixmap(size, size)
        pm.fill(qtc.Qt.GlobalColor.black)                    # an icon that fills its whole square
        pm.setDevicePixelRatio(ratio)
        action = next(a for a in tb.actions() if not a.icon().isNull())
        action.setIcon(qtg.QIcon(pm))
        tb._tintIcons()
        out = action.icon().pixmap(qtc.QSize(tb.ICON, tb.ICON)).toImage()
        opaque = [(x, y) for x in range(out.width()) for y in range(out.height()) if qtg.qAlpha(out.pixel(x, y)) > 40]
        xs, ys = zip(*opaque)
        return (max(xs) - min(xs) + 1) / out.width() * (max(ys) - min(ys) + 1) / out.height()

    def test_icons_fill_their_square_at_100_percent(self, app):
        assert self._filled(1.0) > 0.7

    def test_icons_fill_their_square_at_150_percent(self, app):
        assert self._filled(1.5) > 0.7

    def test_icons_fill_their_square_at_200_percent(self, app):
        assert self._filled(2.0) > 0.7


class TestHistogramLogButton:
    def test_stays_inside_the_histogram_at_any_width(self, app):
        sw = app.SettingsWindow
        sw.show()
        for width in (sw.width(), sw.width() + 60):
            sw.resize(width, sw.height())
            qtw.QApplication.processEvents()
            axes, button = sw.HistAxes.geometry(), sw.HistLog.geometry()
            assert button.right() <= sw.HistAxes.width() and button.left() >= 0
            assert sw.HistAxes.width() - button.right() <= 12          # in the top-right corner


class TestImportPathField:
    def test_editable_before_any_file_is_chosen(self, app):
        field = app.ImportWindow.ImpFilePath
        assert field.isEnabled() and not field.isReadOnly()
        assert field.text() == ""
        assert field.placeholderText() == "/path/to/dataset"
