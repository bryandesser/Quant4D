# Contributing to Quant4D

Thanks for helping to improve Quant4D. Bug reports, feature requests, documentation fixes and code are all welcome. By taking part you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

This is the Python version. The MATLAB version lives at [Quant4D_matlab](https://github.com/bryandesser/Quant4D_matlab).

## Reporting bugs and requesting features

Search the [existing issues](https://github.com/bryandesser/Quant4D/issues) first, then open a new one using the matching template.

- Do not attach unpublished or confidential data. A description of the file (format, data type, scan and detector dimensions) or a small synthetic example is usually enough.
- Report security problems privately, as described in the [security policy](SECURITY.md).

Please open an issue before starting a large change, so that the approach can be agreed first.

## Development setup

Fork the repository, then:

```bash
git clone https://github.com/<your-username>/Quant4D.git
cd Quant4D
conda create -n quant4d-dev python=3.11
conda activate quant4d-dev
pip install -e ".[dev]"
pip install pytest-mock tifffile
```

With pip on Windows, the `dev` extra installs a CPU-only PyTorch. That is fine unless you are working on GPU code; see the [README](README.md) for the CUDA build.

## Making a change

1. Branch from `main`, for example `fix/com-rotation` or `feature/new-reader`.
2. Keep each pull request to one fix or feature.
3. Add or update tests.
4. Add a line under **Unreleased** in `docs/source/changelog.rst` for any change a user would notice.
5. Update the documentation in `docs/source/` if behaviour or the interface changed.

Short commit subjects with a prefix are preferred, for example `fix:`, `feat(ui):`, `docs:` or `ci:`.

## Checks to run

These match what CI runs:

```bash
flake8 . --count --statistics
pip install pyright==1.1.414
pyright
pytest -m "not gpu"
```

If you have a CUDA GPU and changed compute code:

```bash
python -m pytest tests/unit/test_compute_torch.py tests/unit/test_beam.py tests/integration/test_gpu.py -v
```

GPU tests run in CI only after a merge to `main`, so say in your pull request whether you ran them.

To build the documentation:

```bash
pip install -e ".[docs]"
sphinx-build -b html docs/source docs/build/html
```

## Conventions

- Python 3.10 is the oldest supported version.
- Lines are at most 150 characters.
- Coordinates shown in the interface are 0-based.
- PyTorch is optional. Everything must still work without it, on the CPU.
- Test with synthetic data that is non-square in both scan and detector space, so that swapped x and y axes fail a test.
- Tests must not need a display, a GPU (unless marked `gpu`) or real experimental data.

## Parity with the MATLAB version

The two versions are intended to give the same scientific results. If your change alters a numerical result or a workflow, say so in the pull request, so that it can be tracked in [Quant4D_matlab](https://github.com/bryandesser/Quant4D_matlab) too. You are not expected to change both.

## Licence

Quant4D is licensed under [GPL-3.0-or-later](LICENSE). Contributions are accepted under the same licence. Only submit code that you have the right to release this way, and credit the source of any adapted code.
