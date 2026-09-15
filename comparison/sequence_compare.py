"""Basic two-sequence comparison.

This is explicitly a BASIC comparison -- position-by-position matching
on sequences of the same length (or the overlapping region, if lengths
differ) -- not a replacement for real alignment software such as
BLAST or Needleman-Wunsch, which handle insertions/deletions properly.
This limitation is documented here and must also appear in the final
report and README.

DOCUMENTED POLICY:
    - If sequences differ in length, comparison is performed only over
      the overlapping region (from position 1 to the shorter sequence's
      length). This does NOT account for insertions/deletions -- it is
      a naive positional comparison, not a true alignment.
    - Percent identity is calculated as matches / length_of_shorter_sequence.
"""

from dataclasses import dataclass


@dataclass
class ComparisonResult:
    """Result of comparing two sequences position by position.

    Attributes:
        length_a: Length of the first sequence.
        length_b: Length of the second sequence.
        compared_length: Length of the region actually compared
            (the shorter of the two).
        matches: Number of positions where both sequences agree.
        mismatches: Number of positions where they differ.
        percent_identity: matches / compared_length * 100.
    """

    length_a: int
    length_b: int
    compared_length: int
    matches: int
    mismatches: int
    percent_identity: float


def compare_sequences(seq_a: str, seq_b: str) -> ComparisonResult:
    """Perform a basic position-by-position comparison of two sequences.

    This is NOT a true alignment -- see module docstring for the
    documented limitation regarding sequences of differing length.

    Args:
        seq_a: First sequence (nucleotide or protein).
        seq_b: Second sequence (nucleotide or protein).

    Returns:
        A ComparisonResult with match/mismatch counts and percent identity.
    """
    seq_a = seq_a.upper()
    seq_b = seq_b.upper()
    compared_length = min(len(seq_a), len(seq_b))

    matches = sum(1 for i in range(compared_length) if seq_a[i] == seq_b[i])
    mismatches = compared_length - matches
    percent_identity = (matches / compared_length * 100) if compared_length > 0 else 0.0

    return ComparisonResult(
        length_a=len(seq_a),
        length_b=len(seq_b),
        compared_length=compared_length,
        matches=matches,
        mismatches=mismatches,
        percent_identity=percent_identity,
    )

def compare_sequences_positional(seq_a: str, seq_b: str) -> list[bool]:
    """Return a per-position match/mismatch list for the compared region.

    Uses the same comparison logic as compare_sequences() (case-insensitive,
    limited to the overlapping region for sequences of unequal length) --
    this function exists purely to expose per-position detail for
    visualization; it does not change or duplicate the comparison policy.

    Args:
        seq_a: First sequence (nucleotide or protein).
        seq_b: Second sequence (nucleotide or protein).

    Returns:
        A list of booleans, one per compared position (True = match,
        False = mismatch), length equal to min(len(seq_a), len(seq_b)).
    """
    seq_a = seq_a.upper()
    seq_b = seq_b.upper()
    compared_length = min(len(seq_a), len(seq_b))
    return [seq_a[i] == seq_b[i] for i in range(compared_length)]

