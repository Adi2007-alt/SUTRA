"""Nucleotide composition and GC/AT content calculations.

Ambiguous IUPAC bases are excluded from percentage denominators by
default, since they don't represent a definite A/T/G/C call. This is
an explicit, documented assumption — see NOTES below.

NOTES (documented assumptions):
    - GC% and AT% are calculated as a percentage of *unambiguous*
      bases only (A, T, G, C). Ambiguous bases (N, R, Y, etc.) are
      counted separately and excluded from the denominator.
    - This means GC% + AT% will sum to 100% only when there are no
      ambiguous bases in the sequence.
"""

from core.sequence import Sequence

UNAMBIGUOUS_BASES = "ATGC"


def nucleotide_counts(seq: Sequence) -> dict[str, int]:
    """Return a count of every character present in the sequence.

    Includes all IUPAC bases actually present (A, T, G, C, and any
    ambiguity codes), not just the four standard bases.
    """
    counts: dict[str, int] = {}
    for base in seq.seq:
        counts[base] = counts.get(base, 0) + 1
    return counts


def unambiguous_base_total(seq: Sequence) -> int:
    """Return the count of bases that are unambiguously A, T, G, or C."""
    counts = nucleotide_counts(seq)
    return sum(counts.get(b, 0) for b in UNAMBIGUOUS_BASES)


def gc_content(seq: Sequence) -> float:
    """Return GC content as a percentage of unambiguous bases.

    Returns 0.0 if there are no unambiguous bases (avoids division by zero).
    """
    counts = nucleotide_counts(seq)
    total = unambiguous_base_total(seq)
    if total == 0:
        return 0.0
    gc = counts.get("G", 0) + counts.get("C", 0)
    return (gc / total) * 100


def at_content(seq: Sequence) -> float:
    """Return AT content as a percentage of unambiguous bases.

    Returns 0.0 if there are no unambiguous bases (avoids division by zero).
    """
    counts = nucleotide_counts(seq)
    total = unambiguous_base_total(seq)
    if total == 0:
        return 0.0
    at = counts.get("A", 0) + counts.get("T", 0)
    return (at / total) * 100


def gc_at_ratio(seq: Sequence) -> float:
    """Return the ratio of GC content to AT content.

    Returns float('inf') if AT content is zero (avoids division by zero),
    since a sequence with any GC and zero AT has an undefined-but-infinite ratio.
    """
    at = at_content(seq)
    if at == 0:
        return float("inf")
    return gc_content(seq) / at
