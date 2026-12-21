"""SUTRA version information, used for reproducibility logging in reports."""

import platform

SUTRA_VERSION = "0.17.0"


def get_environment_info() -> dict:
    """Return version metadata for reproducibility logging."""
    return {
        "sutra_version": SUTRA_VERSION,
        "python_version": platform.python_version(),
    }
