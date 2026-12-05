"""Single source of truth for the version number.

Kept in its own tiny module on purpose: ``ghdl/__init__.py`` is not always
executed.  When a checkout directory happens to be named ``ghdl`` and the
current working directory is its parent, Python resolves ``ghdl`` as a
*namespace* package spanning both directories — ``__init__.py`` is skipped, but
submodules such as this one are still importable.  Importing the version from
here keeps ``python -m ghdl`` working in that situation.
"""

__version__ = "1.5.0"
