import sys
import os

os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"


def main():
    """Entry point for the ``quant4d`` console script."""
    import PyQt5.QtWidgets as qtw
    from .gui import theme, window_icons
    from .callbacks.guiClass import MainWindow

    theme.enable_high_dpi()
    window_icons.setAppId()             # Windows: Quant4D's own taskbar button and icon, not Python's
    app = qtw.QApplication(sys.argv)
    app.setWindowIcon(window_icons.icon())
    theme.apply(app)
    Quant4D_MainWindow = MainWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
