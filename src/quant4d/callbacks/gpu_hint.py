"""A one-time notice when the PC has an NVIDIA GPU that Quant4D can't use, because PyTorch is missing
or is a CPU-only build.

pip can't be told which PyTorch build to install from a package's dependencies, and PyPI's torch is a
CPU-only build on Windows and macOS (Linux's includes CUDA), so ``pip install quant4d[gpu]`` on
Windows gives a PyTorch that ignores the GPU.  The notice gives the commands that install the CUDA
build.  It is shown once per PyTorch state (missing, or each CPU-only version), remembered in
Quant4D's settings; set ``QUANT4D_NO_GPU_HINT`` to never show it.
"""
from __future__ import annotations

import ctypes
import os
import sys

from PyQt5 import QtCore as qtc
from PyQt5 import QtGui as qtg
from PyQt5 import QtWidgets as qtw

__all__ = ["CUDA_INDEX", "nvidiaDriver", "torchState", "headless", "hintText", "maybeShow"]

CUDA_INDEX = "https://download.pytorch.org/whl/cu130"
SETTINGS_KEY = "gpuHint/shown"
_DRIVER_LIBS = {"win32": ("nvcuda.dll",), "linux": ("libcuda.so.1", "libcuda.so")}


def nvidiaDriver() -> bool:
    """Whether an NVIDIA driver (so an NVIDIA GPU) is installed: its CUDA driver library loads."""
    for name in _DRIVER_LIBS.get(sys.platform, ()):
        try:
            ctypes.CDLL(name)
            return True
        except OSError:
            continue
    return False


def torchState() -> tuple[str, str]:
    """``(state, version)``: state ``"gpu"`` (a CUDA or ROCm build), ``"cpu"`` (a CPU-only build) or
    ``"missing"``; version is PyTorch's (``""`` when missing)."""
    try:
        import torch
    except Exception:           # not installed, or broken
        return "missing", ""
    version = getattr(torch, "version", None)
    gpu = getattr(version, "cuda", None) or getattr(version, "hip", None)
    return ("gpu" if gpu else "cpu"), str(getattr(torch, "__version__", ""))


def headless() -> bool:
    """Whether Qt runs without a screen (the offscreen or minimal platform, e.g. tests and CI): no one
    to read the notice, and on Windows showing a message box there crashes (it asks the missing
    platform window for its system menu)."""
    return qtg.QGuiApplication.platformName() in ("offscreen", "minimal")


def hintText(state: str, version: str = "") -> tuple[str, str] | None:
    """``(text, commands)`` of the notice for PyTorch *state*, or None when there is nothing to say."""
    install = f"pip install torch --index-url {CUDA_INDEX}"
    if state == "cpu":
        text = (f"This PC has an NVIDIA GPU, but the installed PyTorch ({version}) is a CPU-only build, so "
                "Quant4D computes on the CPU.  (pip installs the CPU-only build on Windows.)  To use the "
                "GPU, reinstall PyTorch from its CUDA index, in Quant4D's environment, then restart Quant4D:")
        return text, f"pip uninstall torch\n{install}"
    if state == "missing":
        text = ("This PC has an NVIDIA GPU.  Quant4D can use it to speed up imports and CoM/DPC "
                "calculations once PyTorch with CUDA is installed, in Quant4D's environment:")
        return text, install
    return None


def maybeShow(parent: qtw.QWidget | None = None) -> qtw.QMessageBox | None:
    """Show the notice (not modal) if there is an NVIDIA GPU, PyTorch can't use it, and this state has
    not been shown before.  Returns the message box, or None."""
    if os.environ.get("QUANT4D_NO_GPU_HINT") or headless():
        return None
    state, version = torchState()
    hint = hintText(state, version)
    if hint is None or not nvidiaDriver():
        return None
    from ..gui import theme
    settings = theme.settings()
    seen = f"{state}:{version}"
    if str(settings.value(SETTINGS_KEY, "")) == seen:
        return None
    settings.setValue(SETTINGS_KEY, seen)
    text, commands = hint
    box = qtw.QMessageBox(qtw.QMessageBox.Icon.Information, "GPU acceleration", text,
                          qtw.QMessageBox.StandardButton.Ok, parent)
    box.setInformativeText(commands + "\n\nIf your NVIDIA driver is too old for CUDA 13, pick another CUDA "
                           "version at pytorch.org/get-started.  This notice won't be shown again.")
    box.setTextInteractionFlags(qtc.Qt.TextInteractionFlag.TextSelectableByMouse)
    box.setWindowModality(qtc.Qt.WindowModality.NonModal)
    box.setAttribute(qtc.Qt.WidgetAttribute.WA_DeleteOnClose)
    box.show()
    return box
