# Quant4D
<img src="https://raw.githubusercontent.com/bryandesser/Quant4D/main/src/quant4d/gui/appicons/app.svg" alt="Quant4D app icon: a Q drawn as a diffraction disc, with 4D inside" width="112" align="right">

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24416072.svg)](https://doi.org/10.5281/zenodo.24416072)
[![Publish to PyPI](https://github.com/bryandesser/Quant4D/actions/workflows/publish.yml/badge.svg)](https://github.com/bryandesser/Quant4D/actions/workflows/publish.yml)
[![CI](https://github.com/bryandesser/Quant4D/actions/workflows/ci.yml/badge.svg)](https://github.com/bryandesser/Quant4D/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/bryandesser/Quant4D/graph/badge.svg)](https://codecov.io/gh/bryandesser/Quant4D)


A Python GUI application for quantitative 4D-STEM data visualisation and analysis, ported from the original MATLAB [Quant4D](https://github.com/bryandesser/Quant4D_matlab) application.

4D-STEM (four-dimensional scanning transmission electron microscopy) collects a full diffraction pattern at each probe position in a 2-D scan, producing a 4-D dataset. Quant4D provides interactive tools to load, preview, and analyse these datasets — including annular integration, centre-of-mass (CoM/DPC), integrated CoM (iCoM), differential CoM (dCoM), and vector-field overlays — with optional GPU acceleration via PyTorch.

---

## Features

- Interactive diffraction-pattern and real-space image display with live brightness / contrast / gamma controls
- Annular and virtual-aperture detector integration (BF, ADF, ABF)
- Centre-of-mass deflection maps (CoM X/Y, CoM magnitude and phase)
- Integrated and differential CoM (iCoM / dCoM / DPC) via Fourier methods
- Colour-wheel phase display for CoM direction
- Real-space ROI selection and masking
- Save images as float-32 TIFF or annotated PNG; export datasets as HDF5 or raw binary
- Optional GPU acceleration for large-dataset computation (requires a CUDA-capable GPU and PyTorch)
- Python 3.10+, PyQt5 GUI, matplotlib image display

---

## Requirements

| Requirement | Minimum version |
|-------------|----------------|
| Python      | 3.10            |
| PyQt5       | 5.15            |
| NumPy       | 1.24            |
| Matplotlib  | 3.7             |
| SciPy       | 1.10            |
| scikit-image | 0.21           |
| h5py        | 3.8             |
| Pillow      | 9.5             |
| psutil      | 5.9             |
| superqt     | 0.4             |
| QtAwesome   | 1.3             |

GPU acceleration additionally requires [PyTorch](https://pytorch.org/get-started/locally/) (≥ 2.0) with CUDA support.

---

## Installation

### 1. Create a conda environment

Create and activate a fresh environment first (Python 3.10–3.12 are supported):

```bash
conda create -n quant4d python=3.11
conda activate quant4d
```

### 2. Install Quant4D

#### From conda-forge (recommended)

```bash
conda install -c conda-forge quant4d
```

#### From PyPI

Run `pip` inside the activated environment:

```bash
pip install quant4d
```

#### From source (for development)

```bash
git clone https://github.com/bryandesser/Quant4D.git
cd Quant4D
pip install -e .
```

#### With GPU support

For a conda-forge install, add PyTorch's CUDA build from conda-forge:

```bash
conda install -c conda-forge pytorch-gpu
```

For a pip install:

PyPI's `torch` is a CPU-only build on Windows and macOS, and pip can't be told to fetch another, so install PyTorch's CUDA build **before** Quant4D (pip then keeps it). For CUDA 13.0 (NVIDIA driver 580 or newer):

```bash
pip install torch --index-url https://download.pytorch.org/whl/cu130
pip install quant4d            # or: pip install -e .
```

For an older driver, pick another CUDA version at https://pytorch.org/get-started/locally/. To replace a CPU-only PyTorch, run `pip uninstall torch` first.

With [uv](https://docs.astral.sh/uv/), a checkout gets the CUDA build by itself (`pyproject.toml` points uv at PyTorch's CUDA index on Windows and Linux):

```bash
# you may need to install uv first: pip install uv
uv pip install -e ".[gpu]"     # or ".[dev]"
```

If Quant4D finds an NVIDIA GPU but PyTorch is missing or CPU-only, it shows these commands once at startup (`QUANT4D_NO_GPU_HINT=1` turns this off).

---

## Quick start

After installation, launch the application with:

```bash
quant4d
```

or, equivalently:

```bash
python -m quant4d
```

Both commands accept `-h` or `--help` to list options and `--version` to print the installed
version. Use `--debug` to send startup diagnostics, Python crash tracebacks, and timings for
common UI operations and background calculations to standard error, and to show the **Debug** menu. Timing lines include the
operation name and thread. For example, run `quant4d --debug 2> quant4d-debug.log` to save them.

### Loading a dataset

1. Click **Import Data** (or press the import toolbar button) to open the import dialog.
2. Navigate to a `.dm4`, `.dm3`, `.raw`/`.mib`, or `.h5`/`.hdf5` file and select it.
3. Set the real-space frame dimensions (X × Y) and diffraction-pattern dimensions (Px × Py).
4. Click **Import** to load the data into memory.

### Analysing data

1. **Choose a detector mode** with the **Detector Mode** selector: alignment, annular integration, CoM/DPC, virtual aperture or custom masks.
2. **Adjust the detector** by dragging it on the diffraction pattern or by using the sliders and numerical inputs.
3. **View the real-space image**, which updates automatically as the detector changes.
4. **Inspect individual patterns** by placing a real-space ROI (point, ellipse, rectangle, etc.); the diffraction window shows the pattern for the selected positions.
5. **Save your results** from the **Save / Export** panel: images as TIFF/PNG, or the dataset as py4DSTEM-compatible EMD or HDF5.

To use Quant4D inside a py4DSTEM notebook (align and explore interactively, then continue processing in Python), see the [notebook guide](https://quant4d.readthedocs.io/en/latest/notebook.html). Complete example workflows, ready to run on simulated data, are in [`docs/source/examples`](docs/source/examples).

---

## Documentation

Full documentation is available at **https://quant4d.readthedocs.io**.

---

## GPU acceleration

When a CUDA-capable GPU is available and PyTorch is installed, Quant4D will automatically use it to accelerate matrix operations during data import and CoM calculations. The status bar shows which is in use (CPU, or the GPU's name).

To verify GPU detection:

```python
import torch
print(torch.cuda.is_available())
print(torch.cuda.get_device_name(0))
```

---

## Contributing

Bug reports and pull requests are welcome at https://github.com/bryandesser/Quant4D.  
Please open an issue before submitting a large pull request.

---

## Original MATLAB version

The original MATLAB application is available at https://github.com/bryandesser/Quant4D_matlab.

---

## Licence

This project is licenced under the **GNU General Public Licence v3.0**.  
See [LICENSE](LICENSE) for details.

© Monash Imaging Physics, Monash University
