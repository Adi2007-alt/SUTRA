"""Pure-Python exploratory statistics and omics package for SŪTRA.

Uses stdlib + numpy/pandas only (zero FastAPI/Starlette/Uvicorn/SciPy imports).
All p-value approximations without SciPy are explicitly documented.
"""

from stats.engine import (
    chi_square_contingency,
    compare_two_groups,
    correlation_matrix,
    describe_values,
    simple_linear_regression,
)
from stats.omics import (
    EXPLORATORY_DISCLAIMER,
    benjamini_hochberg_fdr,
    explore_expression_matrix,
)

__all__ = [
    "EXPLORATORY_DISCLAIMER",
    "benjamini_hochberg_fdr",
    "chi_square_contingency",
    "compare_two_groups",
    "correlation_matrix",
    "describe_values",
    "explore_expression_matrix",
    "simple_linear_regression",
]
