## Copyright (C) 2026 by Higher Expectations for Racine County
"""Sphinx configuration for hercpysert documentation."""

# -- Project information -----------------------------------------------------

from hercpysert.__about__ import __version__ as release
project = "hercpysert"
copyright = "2026, Higher Expectations for Racine County"
author = "Ben Taft"

# -- General configuration ---------------------------------------------------

extensions = [
    "myst_parser",           # Markdown support (.md pages and Sphinx directives)
    "sphinx.ext.autodoc",    # Pulls API documentation from Python docstrings
    "sphinx.ext.napoleon",   # Parses NumPy-style docstring sections
    "sphinx.ext.viewcode",   # Adds [source] links next to documented objects
]

exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
templates_path = ["_templates"]

# -- MyST Markdown options ---------------------------------------------------

# Auto-generate anchor slugs for headings up to ### so internal links resolve
myst_heading_anchors = 3

# -- Napoleon (NumPy docstring) options --------------------------------------

napoleon_numpy_docstring = True
napoleon_google_docstring = False
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_use_ivar = True  # Render Attributes as variable lists to avoid dataclass collisions
napoleon_attr_annotations = True

# -- Autodoc & API display options -------------------------------------------

autodoc_default_options = {
    "members": True,
    "show-inheritance": True,
    "member-order": "bysource"
}

# Display short names (e.g., `Upsert`) rather than full module paths (`hercpysert.upsert.Upsert`)
autodoc_typehints_format = "short"  # Shorten `~hercpysert.foo.Bar` -> `Bar` in signatures
add_module_names = False
toc_object_entries_show_parents = "hide"

# -- HTML output options -----------------------------------------------------

html_theme = "furo"
language = "en"
html_static_path = ["_static"]
html_logo = "_static/transparent_logo_156px.png"
