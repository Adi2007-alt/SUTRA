"""Codon usage frequency analysis.

Counts codon occurrences in a coding sequence and reports both raw
counts and percentages, along with the amino acid each codon encodes.

DOCUMENTED POLICY:
    - Input is assumed to already be an in-frame coding sequence
      (e.g. an ORF's nt_sequence), not an arbitrary raw sequence.
    - Codons containing any ambiguous IUPAC base are counted under a
      separate 'ambiguous' bucket rather than silently dropped or
      guessed, and are excluded from percentage calculations.
    - Trailing partial codons (1-2 leftover bases) are excluded,
      consistent with the partial-codon policy used elsewhere.
"""

from protein.translator import translate_codon, STANDARD_BASES


def codon_counts(sequence: str) -> dict[str, int]:
    """Count occurrences of each codon in a coding sequence.

    Ambiguous codons (containing any non-ATGC base) are counted
    together under the key 'AMBIGUOUS' rather than individually.
    """
    sequence = sequence.upper()
    counts: dict[str, int] = {}
    for i in range(0, len(sequence) - 2, 3):
        codon = sequence[i:i + 3]
        if all(base in STANDARD_BASES for base in codon):
            counts[codon] = counts.get(codon, 0) + 1
        else:
            counts["AMBIGUOUS"] = counts.get("AMBIGUOUS", 0) + 1
    return counts


def codon_usage_table(sequence: str) -> list[dict]:
    """Return codon usage as a list of records, one per codon type observed.

    Each record contains: codon, amino_acid, count, percent (percentage
    of total unambiguous codons). Ambiguous codons are excluded from
    this table's percentage denominator but reported as a separate
    summary field is left to the caller via codon_counts() directly.

    Returns records sorted by count, descending, then codon alphabetically
    for deterministic ordering when counts tie.
    """
    counts = codon_counts(sequence)
    unambiguous_total = sum(v for k, v in counts.items() if k != "AMBIGUOUS")

    records = []
    for codon, count in counts.items():
        if codon == "AMBIGUOUS":
            continue
        percent = (count / unambiguous_total * 100) if unambiguous_total > 0 else 0.0
        records.append({
            "codon": codon,
            "amino_acid": translate_codon(codon),
            "count": count,
            "percent": percent,
        })

    records.sort(key=lambda r: (-r["count"], r["codon"]))
    return records
