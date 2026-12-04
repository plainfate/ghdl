"""ghdl — parallel, resumable downloader for GitHub repository trees."""

from .paths import human_bytes  # noqa: F401  (re-exported for convenience)

__version__ = "1.2.0"
__all__ = ["__version__", "human_bytes"]
