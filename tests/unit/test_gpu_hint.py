"""The one-time notice for an NVIDIA GPU that PyTorch can't use (missing or CPU-only build)."""
import sys
import types

import pytest

from quant4d.callbacks import gpu_hint


@pytest.fixture()
def fresh(monkeypatch, tmp_path):
    """A GPU, no saved state, and message boxes recorded instead of shown: showing one on the offscreen
    platform crashes on Windows (which is also why maybeShow skips headless platforms)."""
    from PyQt5 import QtCore as qtc
    from PyQt5 import QtWidgets as qtw
    qtc.QSettings.setPath(qtc.QSettings.Format.IniFormat, qtc.QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.delenv("QUANT4D_NO_GPU_HINT", raising=False)
    monkeypatch.setattr(gpu_hint, "nvidiaDriver", lambda: True)
    monkeypatch.setattr(gpu_hint, "headless", lambda: False)
    monkeypatch.shown = []
    monkeypatch.setattr(qtw.QMessageBox, "show", lambda self: monkeypatch.shown.append(self))
    yield monkeypatch


def _torch(monkeypatch, cuda=None, hip=None, version="2.11.0+cpu"):
    fake = types.ModuleType("torch")
    fake.__version__ = version
    fake.version = types.SimpleNamespace(cuda=cuda, hip=hip)
    monkeypatch.setitem(sys.modules, "torch", fake)


def test_torch_state(monkeypatch):
    _torch(monkeypatch)
    assert gpu_hint.torchState() == ("cpu", "2.11.0+cpu")
    _torch(monkeypatch, cuda="13.0", version="2.11.0+cu130")
    assert gpu_hint.torchState() == ("gpu", "2.11.0+cu130")
    _torch(monkeypatch, hip="6.3", version="2.11.0+rocm6.3")
    assert gpu_hint.torchState()[0] == "gpu"
    monkeypatch.setitem(sys.modules, "torch", None)          # import fails
    assert gpu_hint.torchState() == ("missing", "")


def test_hint_text():
    assert gpu_hint.hintText("gpu") is None
    text, commands = gpu_hint.hintText("cpu", "2.11.0+cpu")
    assert "CPU-only" in text and "2.11.0+cpu" in text
    assert commands.splitlines() == ["pip uninstall torch", f"pip install torch --index-url {gpu_hint.CUDA_INDEX}"]
    text, commands = gpu_hint.hintText("missing")
    assert commands == f"pip install torch --index-url {gpu_hint.CUDA_INDEX}"


def test_shown_once_per_state(qapp, fresh):
    _torch(fresh)
    box = gpu_hint.maybeShow()
    assert box is not None and fresh.shown == [box] and not box.isModal()
    assert gpu_hint.CUDA_INDEX in box.informativeText()
    box.deleteLater()
    assert gpu_hint.maybeShow() is None                    # same CPU build: not again
    _torch(fresh, version="2.12.0+cpu")
    box = gpu_hint.maybeShow()                             # another CPU build: again
    assert box is not None and len(fresh.shown) == 2
    box.deleteLater()


def test_not_shown(qapp, fresh):
    _torch(fresh, cuda="13.0", version="2.11.0+cu130")
    assert gpu_hint.maybeShow() is None                    # CUDA build
    _torch(fresh)
    fresh.setattr(gpu_hint, "nvidiaDriver", lambda: False)
    assert gpu_hint.maybeShow() is None                    # no NVIDIA GPU
    fresh.setattr(gpu_hint, "nvidiaDriver", lambda: True)
    fresh.setattr(gpu_hint, "headless", lambda: True)
    assert gpu_hint.maybeShow() is None                    # no screen (offscreen platform)
    fresh.setattr(gpu_hint, "headless", lambda: False)
    fresh.setenv("QUANT4D_NO_GPU_HINT", "1")
    assert gpu_hint.maybeShow() is None                    # turned off
    assert fresh.shown == []


def test_headless_on_offscreen(qapp):
    from PyQt5 import QtGui as qtg
    assert gpu_hint.headless() == (qtg.QGuiApplication.platformName() in ("offscreen", "minimal"))


def test_driver_probe_never_raises():
    assert isinstance(gpu_hint.nvidiaDriver(), bool)
