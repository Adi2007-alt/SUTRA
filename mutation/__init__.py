"""SUTRA Mutation Lab scientific engine package.

Independent of FastAPI and the frontend UI.
"""

from mutation.edits import EditSpec, VALID_EDIT_TYPES, apply_dna_edit
from mutation.consequence import (
    CONSEQUENCE_LABELS,
    build_property_change,
    classify_consequence,
    format_dna_notation,
)
from mutation.pipeline import (
    MAX_COMPARISON_CODONS,
    MUTATION_ASSUMPTIONS,
    MUTATION_DISCLAIMER,
    VALID_MODES,
    analyze_mutation,
)

__all__ = [
    "EditSpec",
    "VALID_EDIT_TYPES",
    "apply_dna_edit",
    "CONSEQUENCE_LABELS",
    "build_property_change",
    "classify_consequence",
    "format_dna_notation",
    "MAX_COMPARISON_CODONS",
    "MUTATION_ASSUMPTIONS",
    "MUTATION_DISCLAIMER",
    "VALID_MODES",
    "analyze_mutation",
]
