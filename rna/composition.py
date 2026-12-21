"""RNA nucleotide composition, GC%/AU% content, and basic statistics.

Follows the exact same documented denominator convention as
dna/composition.py:
    - GC% and AU% are computed as percentages of *unambiguous* RNA
      bases only (A, U, G, C).
    - IUPAC ambiguous bases (N, R, Y, etc.) are counted separately and
      excluded from percentage denominators.
    - Consequently, GC% + AU% == 100% only when there are no
      ambiguous bases in the sequence.
"""

from typing import Union

from core.sequence import IUPAC_AMBIGUOUS_CODES
from rna.sequence import RNASequence, RNA_UNAMBIGUOUS_BASES, normalize_rna_string


def _extract_seq_str(seq: Union[RNASequence, str]) -> str:
    if isinstance(seq, RNASequence):
        return seq.seq
    return normalize_rna_string(seq)


def rna_nucleotide_counts(seq: Union[RNASequence, str]) -> dict[str, int]:
    """Return a count of every character present in the RNA sequence."""
    s = _extract_seq_str(seq)
    counts: dict[str, int] = {}
    for base in s:
        counts[base] = counts.get(base, 0) + 1
    return counts


def rna_unambiguous_total(seq: Union[RNASequence, str]) -> int:
    """Return the count of unambiguous RNA bases (A, U, G, C)."""
    counts = rna_nucleotide_counts(seq)
    return sum(counts.get(b, 0) for b in RNA_UNAMBIGUOUS_BASES)


def rna_gc_content(seq: Union[RNASequence, str]) -> float:
    """Return RNA GC content as a percentage of unambiguous bases (A/U/G/C).

    Returns 0.0 if there are no unambiguous bases (avoids division by zero).
    """
    counts = rna_nucleotide_counts(seq)
    total = sum(counts.get(b, 0) for b in RNA_UNAMBIGUOUS_BASES)
    if total == 0:
        return 0.0
    gc = counts.get("G", 0) + counts.get("C", 0)
    return (gc / total) * 100.0


def rna_au_content(seq: Union[RNASequence, str]) -> float:
    """Return RNA AU content as a percentage of unambiguous bases (A/U/G/C).

    Returns 0.0 if there are no unambiguous bases (avoids division by zero).
    """
    counts = rna_nucleotide_counts(seq)
    total = sum(counts.get(b, 0) for b in RNA_UNAMBIGUOUS_BASES)
    if total == 0:
        return 0.0
    au = counts.get("A", 0) + counts.get("U", 0)
    return (au / total) * 100.0


def rna_gc_au_ratio(seq: Union[RNASequence, str]) -> float:
    """Return the ratio of GC content to AU content.

    Returns 0.0 if both GC and AU are zero (empty/all-ambiguous input),
    or float('inf') if GC > 0 and AU == 0.
    """
    gc = rna_gc_content(seq)
    au = rna_au_content(seq)
    if au == 0:
        return 0.0 if gc == 0 else float("inf")
    return gc / au


def rna_basic_stats(seq: Union[RNASequence, str]) -> dict:
    """Return comprehensive RNA composition and basic statistics."""
    s = _extract_seq_str(seq)
    counts = rna_nucleotide_counts(s)
    unambiguous_count = sum(counts.get(b, 0) for b in RNA_UNAMBIGUOUS_BASES)
    ambiguous_count = sum(counts.get(b, 0) for b in IUPAC_AMBIGUOUS_CODES)
    length = len(s)
    ambiguous_pct = (ambiguous_count / length * 100.0) if length > 0 else 0.0
    gc_pct = rna_gc_content(s)
    au_pct = rna_au_content(s)
    ratio = rna_gc_au_ratio(s)

    return {
        "length": length,
        "base_counts": counts,
        "standard_base_counts": {
            "A": counts.get("A", 0),
            "U": counts.get("U", 0),
            "G": counts.get("G", 0),
            "C": counts.get("C", 0),
        },
        "unambiguous_base_count": unambiguous_count,
        "ambiguous_base_count": ambiguous_count,
        "ambiguous_base_percent": ambiguous_pct,
        "gc_percent": gc_pct,
        "au_percent": au_pct,
        "gc_au_ratio": ratio,
    }
