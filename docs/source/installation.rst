.. _installation:

Installation
============

Requirements
------------

Quant4D needs the packages below, but they are installed automatically along with
Quant4D, so there is nothing to install by hand.

- **Python** 3.10 or later
- **PyQt5** ≥ 5.15
- **NumPy** ≥ 1.24
- **Matplotlib** ≥ 3.7
- **SciPy** ≥ 1.10
- **scikit-image** ≥ 0.21
- **h5py** ≥ 3.8
- **Pillow** ≥ 9.5
- **psutil** ≥ 5.9
- **superqt** ≥ 0.4
- **QtAwesome** ≥ 1.3 (icons)

GPU acceleration additionally requires PyTorch ≥ 2.0 with CUDA support
(see :ref:`gpu-setup` below).

Create a conda environment
--------------------------

We recommend installing Quant4D into its own conda environment so that its
dependencies do not conflict with other packages.  Create and activate one
before installing::

    conda create -n quant4d python=3.11
    conda activate quant4d

From conda-forge
----------------

Install with::

    conda install -c conda-forge quant4d

This is the recommended route.  conda installs all dependencies, including
PyQt5.

From PyPI
---------

Run ``pip`` inside the activated environment::

    pip install quant4d

Do not mix the two in one environment: install Quant4D with conda **or** pip,
not both.

From source
-----------

Clone the repository and install in editable mode::

    git clone https://github.com/bryandesser/Quant4D.git
    cd Quant4D
    pip install -e .

This installs all core dependencies automatically.

.. _gpu-setup:

GPU setup
---------

If you installed from conda-forge, add PyTorch's CUDA build from conda-forge::

    conda install -c conda-forge pytorch-gpu

The rest of this section covers pip installs.

By default, Quant4D runs on the CPU.  It uses an NVIDIA GPU through PyTorch,
which needs PyTorch's CUDA build.

pip can't be told which PyTorch build a package needs, and the ``torch`` it
installs from PyPI is a CPU-only build on Windows and macOS (Linux's includes
CUDA).  So on Windows, ``pip install quant4d[gpu]`` (or ``.[dev]``) gives a
PyTorch that ignores the GPU.  Install the CUDA build **before** Quant4D, and
pip keeps it:

1. Check that your machine has an NVIDIA GPU and a current NVIDIA driver
   (the CUDA toolkit is not needed: PyTorch brings its own CUDA libraries).

2. Install PyTorch from its CUDA index.  For CUDA 13.0 (NVIDIA driver 580 or
   newer)::

       pip install torch --index-url https://download.pytorch.org/whl/cu130

   For an older driver, pick another CUDA version at
   https://pytorch.org/get-started/locally/.

3. Install Quant4D (``pip install quant4d``, or ``pip install -e .`` from
   source).

If a CPU-only PyTorch is already installed, replace it::

    pip uninstall torch
    pip install torch --index-url https://download.pytorch.org/whl/cu130

**With uv**, a checkout installs the CUDA build by itself: ``pyproject.toml``
points uv at PyTorch's CUDA 13.0 index on Windows and Linux (and at PyPI on
macOS)::

    # you may need to install uv first: pip install uv
    uv pip install -e ".[gpu]"      # or ".[dev]", or: uv sync --extra gpu

**Reminder at startup**: when Quant4D finds an NVIDIA GPU but PyTorch is missing
or is a CPU-only build, it shows these commands once (again only if a
different CPU-only version is installed later).  Set the environment variable
``QUANT4D_NO_GPU_HINT=1`` to turn the reminder off.

You can verify GPU availability from Python::

    import torch
    print(torch.cuda.is_available())          # True if a CUDA GPU is found
    print(torch.cuda.get_device_name(0))      # e.g. "NVIDIA GeForce RTX 3080"

**Memory**: the dataset is copied to the GPU once and kept there, as 32-bit
floats (fastest).  An 8- or 16-bit integer dataset (Medipix, many MRC and DM
files) too large for that is kept in its own type instead: a half or a quarter
of the memory, slower than 32-bit floats but still faster than the CPU.  The
Import window shows which applies.  A dataset that does not fit at all (it may
take up to 80% of the GPU's free memory) is processed on the CPU, without an
error.  In system memory, integer data also stay
integers: a 16-bit dataset needs half the memory of the same data as 32-bit
floats.

py4DSTEM
--------

Quant4D reads and writes py4DSTEM's EMD files without py4DSTEM.  Install it
for **File > Open with py4DSTEM Reader...** (legacy py4DSTEM files) and for
round trips from Python::

    pip install "quant4d[py4dstem]"

Developer extras
----------------

Install testing and documentation dependencies with::

    pip install -e ".[dev]"
