# Configuration file for the Sphinx documentation builder.
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import os
import re
import sys
from datetime import datetime
import sphinx_rtd_theme

# Make the package importable from the repo root (for autodoc).
# conf.py lives in docs/source/, so go up two levels.
sys.path.insert(0, os.path.abspath("../.."))
sys.path.insert(0, os.path.abspath("../../src"))   # the quant4d package (src layout)

# -- Project information -----------------------------------------------------
project = "Quant4D"
copyright = f"{datetime.today().year}, Bryan D Esser"
author = "Bryan D Esser"


def _version() -> str:
    """The version in pyproject.toml (the checkout being documented), else the installed package's."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "pyproject.toml"), encoding="utf-8") as f:
            match = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.MULTILINE)
        if match:
            return match.group(1)
    except OSError:
        pass
    try:
        from importlib.metadata import version
        return version("quant4d")
    except Exception:
        return "unknown"


release = _version()                  # e.g. 0.3.0 (never edited here: pyproject.toml is the one place)
version = ".".join(release.split(".")[:2])

# -- General configuration ---------------------------------------------------
extensions = [
    "sphinx_rtd_theme",
    "sphinx.ext.intersphinx",
    "sphinx.ext.duration",
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.imgmath",
    "sphinx.ext.githubpages",
    "sphinx_autodoc_typehints",
    "myst_nb",                      # .md pages and the example notebooks (includes myst_parser)
    "sphinx_design",
]

napoleon_numpy_docstring = True
napoleon_google_docstring = True
napoleon_use_param = True
napoleon_preprocess_types = True

autodoc_default_options = {
    "members": True,
    "member-order": "bysource",
    "special-members": "__init__",
}
autodoc_typehints = "description"

todo_include_todos = True

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

# Allow both .rst and .md source files
source_suffix = {
    ".rst": "restructuredtext",
    ".md": "myst-nb",
    ".ipynb": "myst-nb",
}

# The example notebooks are stored with their output: they open Quant4D's windows, and CI runs them.
nb_execution_mode = "off"

# -- Options for HTML output -------------------------------------------------
html_theme = "sphinx_rtd_theme"

this_dir = os.path.dirname(__file__)
html_static_path = [os.path.abspath(os.path.join(this_dir, "..", "_static"))]

# the app icon (the package's own SVG master and Windows icon, so there is one copy of each)
_icons = os.path.join("..", "..", "src", "quant4d", "gui", "appicons")
html_logo = os.path.join(_icons, "app.svg")
html_favicon = os.path.join(_icons, "quant4d.ico")

html_baseurl = "https://quant4d.readthedocs.io/en/latest"

html_context = {
    "display_github": True,
    "github_user": "bryandesser",
    "github_repo": "Quant4D",
    "github_version": "main",
    "conf_py_path": "/docs/source/",
    "edit_on_github_text": "View on GitHub",
}

# -- Intersphinx mapping -----------------------------------------------------
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "numpy": ("https://numpy.org/doc/stable", None),
    "matplotlib": ("https://matplotlib.org/stable", None),
    "scipy": ("https://docs.scipy.org/doc/scipy", None),
}
