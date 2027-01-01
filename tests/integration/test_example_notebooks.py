"""The example notebooks (docs/source/examples) run from top to bottom and get the right answers.

Needs nbclient and ipykernel (and py4DSTEM for two of them); CI runs this in a job of its own."""
import importlib.util
import os
from pathlib import Path

import pytest

nbformat = pytest.importorskip("nbformat")
nbclient = pytest.importorskip("nbclient")
pytest.importorskip("ipykernel")

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "source" / "examples"

# What each notebook must have found, checked in its own kernel after the last cell
CHECKS = {
    "01_quant4d_atomic_resolution": """
        assert q4d.correlation(phase, truth) > 0.95 and 0.8 < slope < 1.1
        assert all(row["status"] == "ok" for row in log)
        assert all(abs(float(r["beam_x"]) - true_x - m[0]) < 0.3 for r, m in zip(log, moves))
        assert q4d.correlation(results[0], truth) > 0.95""",
    "02_py4dstem_strain": """
        assert abs(across[layer].mean() - scan.truth["exx"][layer].mean()) < 5e-4
        assert abs(along[layer].mean()) < 5e-4
        assert np.allclose(again.tree("strain_across_layer").data, across)""",
    "03_custom_detectors_ordering": """
        assert abs(np.hypot(*a) - scan.truth["g_px"]) < 0.1
        assert np.mean(ordered == true) > 0.95""",
    "04_magnetic_dpc": """
        assert abs(np.polyfit(true.ravel(), results["CoM"].ravel(), 1)[0] - 1) < 0.05
        assert q4d.correlation(phase, true_phase) > 0.95""",
    "05_ptychography_handoff": """
        assert abs(direction - 348) < 1
        assert errors["in-focus rotation"] < errors["wrong by 180°"]
        assert q4d.correlation(phase[inner], gaussian_filter(truth, 1.5)[inner]) > 0.85""",
}


def test_every_notebook_is_checked():
    assert {p.stem for p in EXAMPLES.glob("*.ipynb")} == set(CHECKS)


@pytest.mark.slow
@pytest.mark.parametrize("name", sorted(CHECKS))
def test_notebook(name):
    import textwrap
    nb = nbformat.read(EXAMPLES / f"{name}.ipynb", as_version=4)
    if "import py4DSTEM" in "".join(c.source for c in nb.cells) and importlib.util.find_spec("py4DSTEM") is None:
        pytest.skip("py4DSTEM not installed")
    nb.cells.append(nbformat.v4.new_code_cell(textwrap.dedent(CHECKS[name]).strip()))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QUANT4D_NO_GPU_HINT": "1"}
    client = nbclient.NotebookClient(nb, timeout=300, kernel_name="python3", resources={"metadata": {"path": str(EXAMPLES)}})
    client.execute(env=env)
