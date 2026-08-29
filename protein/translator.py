"""DNA -> protein translation using the standard genetic code.

The codon table is implemented directly here (not imported from
Biopython) for transparency and learning, per project policy.
Biopython may be used separately to cross-check results, but is not
a dependency of this module's actual logic.

DOCUMENTED POLICIES:
    - Only the standard genetic code (NCBI translation table 1) is
      supported in this version.
    - Stop codons translate to '*' and translation stops there (the
      stop codon itself is not included in the output protein string).
    - A codon containing any ambiguous IUPAC base translates to 'X'
      (unknown amino acid), rather than guessing or raising an error.
    - Partial codons (1-2 leftover bases at the end of input) are not
      translated and are silently excluded from the output -- this
      mirrors the same partial-codon policy used in ORF detection.
"""

# Standard genetic code (NCBI translation table 1), built explicitly.
_CODON_TABLE = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V",
    "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E",
    "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}

STANDARD_BASES = frozenset("ATGC")


def codon_table() -> dict[str, str]:
    """Return a copy of the standard genetic code lookup table."""
    return dict(_CODON_TABLE)


def translate_codon(codon: str) -> str:
    """Translate a single 3-base codon to its one-letter amino acid code.

    Returns '*' for stop codons, 'X' for codons containing any
    ambiguous IUPAC base.

    Raises:
        ValueError: If codon is not exactly 3 characters long.
    """
    if len(codon) != 3:
        raise ValueError(f"Codon must be exactly 3 bases, got '{codon}' ({len(codon)} bases)")

    codon = codon.upper()
    if not all(base in STANDARD_BASES for base in codon):
        return "X"

    return _CODON_TABLE[codon]


def translate(sequence: str, include_stop: bool = False) -> str:
    """Translate a nucleotide sequence to protein, starting at position 0.

    This does not search for a start codon -- it assumes the input
    sequence already begins at the intended reading frame position
    (e.g. the nt_sequence of an already-detected ORF).

    Args:
        sequence: Nucleotide sequence to translate (uppercase).
        include_stop: If True, include the trailing '*' for a stop
            codon in the output. If False (default), the stop codon
            is translated internally but excluded from the returned
            string, matching how a protein sequence is conventionally
            reported (without the stop symbol).

    Returns:
        The translated protein sequence as a string of one-letter
        amino acid codes. Any trailing 1-2 leftover bases that don't
        form a complete codon are excluded (documented partial-codon
        policy).
    """
    sequence = sequence.upper()
    codons = [sequence[i:i + 3] for i in range(0, len(sequence) - 2, 3)]

    protein_chars: list[str] = []
    for codon in codons:
        amino_acid = translate_codon(codon)
        if amino_acid == "*":
            if include_stop:
                protein_chars.append(amino_acid)
            break
        protein_chars.append(amino_acid)

    return "".join(protein_chars)
