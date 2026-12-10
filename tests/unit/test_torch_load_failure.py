"""PyTorch installed but unloadable (Windows: WinError 1114, a DLL that will not initialise) must mean
"no GPU acceleration", not a crash at startup."""
import subprocess
import sys
import textwrap
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[2] / "src")

BROKEN_TORCH = textwrap.dedent("""
    import sys
    class Finder:
        @staticmethod
        def find_spec(name, path=None, target=None):
            if name == "torch":
                raise OSError("[WinError 1114] A dynamic link library (DLL) initialization routine failed.")
    sys.meta_path.insert(0, Finder)
    sys.path.insert(0, %r)
""" % SRC)


def run(code: str) -> str:
    out = subprocess.run([sys.executable, "-c", BROKEN_TORCH + textwrap.dedent(code)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip()


def test_compute_backend_falls_back_to_cpu():
    assert run("""
        from quant4d.callbacks.compute import backend
        print(backend._TORCH_AVAILABLE)
    """) == "False"


def test_gpu_hint_reports_missing():
    assert run("""
        from quant4d.callbacks.gpu_hint import torchState
        print(torchState())
    """) == "('missing', '')"
