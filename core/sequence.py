"""Core Sequence data model for SUTRA.

This module defines the Sequence class, the foundational data structure
used throughout SUTRA. Every raw sequence read from a file is wrapped in
a Sequence object rather than passed around as a plain string, so that
biological metadata (ID, description, source) travels with the data and
future modules (proteins, structures, etc.) can follow the same pattern.
"""

from dataclasses import dataclass, field
from typing import Optional

IUPAC_AMBIGUOUS_CODES = set("NRYSWKMBDHV")
VALID_DNA_CHARACTERS = set("ATGC") | IUPAC_AMBIGUOUS_CODES


@dataclass
class Sequence:
    """Represents a single biological sequence with identifying metadata.

    Attributes:
        id: Stable identifier for this sequence (e.g. from the FASTA header).
        description: Free-text description (e.g. rest of the FASTA header line).
        seq: The sequence itself, stored uppercase.
        source: Where this sequence came from (e.g. a filename or accession).
        metadata: Extra key-value information not covered by the fields above.
    """

    id: str
    description: str
    seq: str
    source: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.seq = self.seq.upper().replace(" ", "").replace("\n", "")

    @property
    def length(self) -> int:
        """Return the length of the sequence in bases."""
        return len(self.seq)

    def has_ambiguous_bases(self) -> bool:
        """Return True if the sequence contains any IUPAC ambiguity codes."""
        return any(base in IUPAC_AMBIGUOUS_CODES for base in self.seq)

    def ambiguous_base_count(self) -> int:
        """Return the number of IUPAC ambiguous bases in the sequence."""
        return sum(1 for base in self.seq if base in IUPAC_AMBIGUOUS_CODES)

    def invalid_characters(self) -> set:
        """Return the set of characters not recognized as valid IUPAC DNA bases."""
        return {base for base in self.seq if base not in VALID_DNA_CHARACTERS}

    def is_valid(self) -> bool:
        """Return True if the sequence contains only valid IUPAC DNA characters."""
        return len(self.invalid_characters()) == 0

    def __len__(self) -> int:
        return self.length

    def __repr__(self) -> str:
        preview = self.seq[:20] + ("..." if self.length > 20 else "")
        return f"Sequence(id={self.id!r}, length={self.length}, seq={preview!r})"
