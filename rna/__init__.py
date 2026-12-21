"""SUTRA RNA & Central Dogma scientific engine package.

Completely independent of FastAPI and the frontend UI.
"""

from rna.sequence import (
    RNASequence,
    RNA_UNAMBIGUOUS_BASES,
    VALID_RNA_CHARACTERS,
    normalize_rna_string,
    validate_rna_sequence,
)
from rna.transcription import (
    VALID_STRANDS,
    derive_coding_dna,
    transcribe_dna_sequence,
    transcribe_dna_to_rna,
)
from rna.composition import (
    rna_au_content,
    rna_basic_stats,
    rna_gc_au_ratio,
    rna_gc_content,
    rna_nucleotide_counts,
    rna_unambiguous_total,
)
from rna.translation import (
    GENETIC_CODE_LABEL,
    align_central_dogma_codons,
    translate_rna,
    translate_rna_codon,
)
from rna.pipeline import (
    CENTRAL_DOGMA_ASSUMPTIONS,
    CENTRAL_DOGMA_LIMITATIONS,
    MAX_CODON_TRACK_CODONS,
    central_dogma_analysis,
)

__all__ = [
    "RNASequence",
    "RNA_UNAMBIGUOUS_BASES",
    "VALID_RNA_CHARACTERS",
    "normalize_rna_string",
    "validate_rna_sequence",
    "VALID_STRANDS",
    "derive_coding_dna",
    "transcribe_dna_sequence",
    "transcribe_dna_to_rna",
    "rna_nucleotide_counts",
    "rna_unambiguous_total",
    "rna_gc_content",
    "rna_au_content",
    "rna_gc_au_ratio",
    "rna_basic_stats",
    "GENETIC_CODE_LABEL",
    "align_central_dogma_codons",
    "translate_rna",
    "translate_rna_codon",
    "CENTRAL_DOGMA_ASSUMPTIONS",
    "CENTRAL_DOGMA_LIMITATIONS",
    "MAX_CODON_TRACK_CODONS",
    "central_dogma_analysis",
]
