"""Basic sequence statistics, including a simple melting temperature estimate.

NOTES (documented assumptions):
    - The Tm estimate here uses the Wallace rule (Tm = 4*(G+C) + 2*(A+T)),
      which is only a rough approximation intended for short sequences
      (rule of thumb: under ~20 bases). For longer sequences it becomes
      increasingly inaccurate and should not be relied on for real
      experimental primer design — more sophisticated nearest-neighbor
      methods exist for that and are out of scope here.
"""

from core.sequence import Sequence
from dna.composition import nucleotide_counts


def basic_stats(seq: Sequence) -> dict:
    """Return a summary dict of basic sequence statistics.

    Includes length, per-base counts, and the count/percentage of
    ambiguous IUPAC bases present.
    """
    counts = nucleotide_counts(seq)
    ambiguous_count = seq.ambiguous_base_count()
    ambiguous_pct = (ambiguous_count / seq.length * 100) if seq.length > 0 else 0.0

    return {
        "length": seq.length,
        "base_counts": counts,
        "ambiguous_base_count": ambiguous_count,
        "ambiguous_base_percent": ambiguous_pct,
    }


def melting_temp_estimate(seq: Sequence) -> float:
    """Estimate melting temperature (Tm) in Celsius using the Wallace rule.

    Tm = 4*(G+C) + 2*(A+T)

    This is a rough estimate intended for short sequences (see module
    docstring). Ambiguous bases are not counted in either term.

    Returns 0.0 for an empty sequence.
    """
    counts = nucleotide_counts(seq)
    gc = counts.get("G", 0) + counts.get("C", 0)
    at = counts.get("A", 0) + counts.get("T", 0)
    return 4 * gc + 2 * at
