"""DNA -> RNA transcription with explicit strand selection.

Reuses core.sequence.VALID_DNA_CHARACTERS and
dna.reverse_complement.reverse_complement without modifying them.

DOCUMENTED STRAND CONVENTIONS:
    - strand="coding" (default):
        Input DNA is the 5'->3' coding (sense / non-template) strand.
        Transcription replaces T -> U directly to yield 5'->3' mRNA.
    - strand="template":
        Input DNA is the template (antisense) strand provided in
        standard FASTA 5'->3' orientation. Transcription computes the
        IUPAC-aware reverse complement (yielding the 5'->3' coding
        equivalent) and then replaces T -> U to yield 5'->3' mRNA.
"""

from core.sequence import Sequence, VALID_DNA_CHARACTERS
from dna.reverse_complement import reverse_complement
from rna.sequence import RNASequence

VALID_STRANDS = ("coding", "template")


def normalize_dna_string(dna_seq: str) -> str:
    """Uppercase a DNA sequence string and remove whitespace."""
    return "".join(dna_seq.upper().split())


def transcribe_dna_to_rna(dna_seq: str, strand: str = "coding") -> str:
    """Transcribe a DNA string into 5'->3' RNA using an explicit strand policy.

    Args:
        dna_seq: Input DNA sequence (case-insensitive, whitespace ignored).
        strand: Either "coding" (5'->3' T->U) or "template"
            (standard FASTA 5'->3' input -> reverse complement -> T->U).

    Returns:
        Uppercase 5'->3' RNA sequence string.

    Raises:
        ValueError: If strand is not 'coding' or 'template', or if the
            input contains characters outside IUPAC DNA (including 'U').
    """
    strand_normalized = strand.strip().lower()
    if strand_normalized not in VALID_STRANDS:
        raise ValueError(
            f"Invalid strand '{strand}'. Expected one of: {', '.join(VALID_STRANDS)}."
        )

    cleaned = normalize_dna_string(dna_seq)
    if not cleaned:
        return ""

    invalid = sorted({base for base in cleaned if base not in VALID_DNA_CHARACTERS})
    if invalid:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid else ""
        raise ValueError(
            f"Invalid DNA character(s) for transcription: {', '.join(invalid)}.{hint}"
        )

    coding_dna = cleaned if strand_normalized == "coding" else reverse_complement(cleaned)
    return coding_dna.replace("T", "U")


def derive_coding_dna(dna_seq: str, strand: str = "coding") -> str:
    """Return the 5'->3' coding-strand DNA equivalent for the given input.

    Raises:
        ValueError: If strand or characters are invalid.
    """
    strand_normalized = strand.strip().lower()
    if strand_normalized not in VALID_STRANDS:
        raise ValueError(
            f"Invalid strand '{strand}'. Expected one of: {', '.join(VALID_STRANDS)}."
        )

    cleaned = normalize_dna_string(dna_seq)
    if not cleaned:
        return ""

    invalid = sorted({base for base in cleaned if base not in VALID_DNA_CHARACTERS})
    if invalid:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid else ""
        raise ValueError(
            f"Invalid DNA character(s) for transcription: {', '.join(invalid)}.{hint}"
        )

    return cleaned if strand_normalized == "coding" else reverse_complement(cleaned)


def transcribe_dna_sequence(seq: Sequence, strand: str = "coding") -> RNASequence:
    """Transcribe a core Sequence object into an RNASequence with provenance."""
    strand_normalized = strand.strip().lower()
    rna_str = transcribe_dna_to_rna(seq.seq, strand=strand_normalized)

    if strand_normalized == "coding":
        strand_note = "coding strand (5'->3', T->U)"
    else:
        strand_note = "template strand (standard FASTA 5'->3', reverse complement then T->U)"

    return RNASequence(
        id=f"{seq.id}_mrna",
        description=f"Transcribed mRNA (5'->3') from {seq.id} [{strand_note}]",
        seq=rna_str,
        source=seq.source,
        provenance="computed-by-SUTRA",
        metadata={
            "parent_sequence_id": seq.id,
            "strand_policy": strand_normalized,
            "orientation": "5'->3'",
        },
    )
