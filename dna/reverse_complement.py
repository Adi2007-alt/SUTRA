"""Reverse complement calculation, IUPAC-aware.

Handles standard bases (A, T, G, C) and all standard IUPAC ambiguity
codes, so sequences containing them don't crash or silently drop
characters.
"""

from core.sequence import Sequence

_COMPLEMENT_MAP = {
    "A": "T", "T": "A", "G": "C", "C": "G",
    "N": "N",
    "R": "Y", "Y": "R",
    "S": "S", "W": "W",
    "K": "M", "M": "K",
    "B": "V", "V": "B",
    "D": "H", "H": "D",
}


def complement(sequence: str) -> str:
    """Return the complement of a DNA sequence string, IUPAC-aware.

    Raises:
        ValueError: If the sequence contains a character with no
            defined complement mapping.
    """
    try:
        return "".join(_COMPLEMENT_MAP[base] for base in sequence.upper())
    except KeyError as exc:
        bad_char = exc.args[0]
        raise ValueError(
            f"Cannot complement unrecognized character: '{bad_char}'"
        ) from exc


def reverse_complement(sequence: str) -> str:
    """Return the reverse complement of a DNA sequence string."""
    return complement(sequence)[::-1]


def reverse_complement_seq(seq: Sequence) -> Sequence:
    """Return a new Sequence object holding the reverse complement.

    The returned Sequence's id is suffixed with '_revcomp' and its
    description notes that it is a derived sequence.
    """
    return Sequence(
        id=f"{seq.id}_revcomp",
        description=f"Reverse complement of {seq.id}",
        seq=reverse_complement(seq.seq),
        source=seq.source,
    )
