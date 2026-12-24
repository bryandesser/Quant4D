import argparse
import faulthandler
import os
import sys
from contextlib import nullcontext

from . import __version__
from ._debug import debug_logging


def main(argv: list[str] | None = None):
    """Entry point for the ``quant4d`` console script."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["batch"]:                 # quant4d batch SESSION FILE... --out DIR
        from .callbacks.batch import cli
        sys.exit(cli(argv[1:]))
    parser = argparse.ArgumentParser(
        prog="quant4d",
        description="Launch Quant4D for quantitative 4D-STEM data visualisation and analysis. "
                    "'quant4d batch --help': run a saved analysis over many datasets.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--debug", action="store_true",
                        help="show startup diagnostics, operation timings and crash tracebacks on stderr")
    args = parser.parse_args(argv)

    if args.debug:
        faulthandler.enable()
        print(f"Quant4D {__version__} | Python {sys.version.split()[0]} | {sys.platform}",
              file=sys.stderr, flush=True)

    with debug_logging() if args.debug else nullcontext():
        sys.exit(_launch(args.debug))


def _launch(debug: bool) -> int:
    os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
    # PyTorch first: on Windows, loading PyQt5 before torch can make torch's c10.dll fail to initialise
    # (WinError 1114).  torch is optional, so a missing or broken one only means no GPU acceleration.
    try:
        import torch
    except (ImportError, OSError) as exc:
        if debug:
            print(f"PyTorch unavailable ({exc})", file=sys.stderr, flush=True)
    else:
        if debug:
            print(f"PyTorch {torch.__version__} | CUDA build {torch.version.cuda or 'none'}",
                  file=sys.stderr, flush=True)
    import PyQt5.QtWidgets as qtw
    from PyQt5.QtCore import qVersion

    if debug:
        print(f"Qt {qVersion()}", file=sys.stderr, flush=True)

    from . import _excepthook
    from .gui import theme, window_icons
    from .callbacks.guiClass import MainWindow

    theme.enable_high_dpi()
    window_icons.setAppId()             # Windows: Quant4D's own taskbar button and icon, not Python's
    app = qtw.QApplication(sys.argv[:1])
    app.setWindowIcon(window_icons.icon())
    theme.apply(app)
    Quant4D_MainWindow = MainWindow(debug=debug)
    if debug:
        devices = ", ".join(Quant4D_MainWindow.C.GPUname) or "none"
        print(f"Detected CUDA devices: {devices}", file=sys.stderr, flush=True)
    restore = _excepthook.install(replace=True)     # an error in a slot is reported instead of ending the program
    try:
        return app.exec()
    finally:
        restore()


if __name__ == "__main__":
    main()
