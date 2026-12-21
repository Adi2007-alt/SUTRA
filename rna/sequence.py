"""RNA sequence data model and validation for SUTRA.

Defines RNASequence and validation helpers independently of FastAPI,
UI, and the existing DNA Sequence class (core/sequence.py remains
untouched). Reuses core.sequence.IUPAC_AMBIGUOUS_CODES so ambiguity
definitions stay consistent across DNA and RNA modules.

DOCUMENTED CONVENTIONS:
    - Sequences are normalized to uppercase with whitespace stripped.
    - Valid unambiguous RNA bases are A, U, G, C.
    - Standard IUPAC ambiguity codes (N, R, Y, S, W, K, M, B, D, H, V)
      are accepted with warnings, not errors.
    - DNA thymine ('T') is flagged as an invalid RNA character.
"""

from dataclasses import dataclass, field
from typing import Optional

from core.sequence import IUPAC_AMBIGUOUS_CODES

RNA_UNAMBIGUOUS_BASES = frozenset("AUGC")
VALID_RNA_CHARACTERS = RNA_UNAMBIGUOUS_BASES | IUPAC_AMBIGUOUS_CODES


def normalize_rna_string(sequence: str) -> str:
    """Uppercase an RNA sequence string and remove whitespace."""
    return "".join(sequence.upper().split())


@dataclass
class RNASequence:
    """Represents a single RNA biological sequence with provenance metadata.

    Attributes:
        id: Stable identifier for this RNA sequence.
        description: Free-text description.
        seq: Normalized uppercase RNA sequence.
        source: Origin of the source sequence (e.g. filename, 'direct-input').
        provenance: Explicit provenance tag ('computed-by-SUTRA' by default).
        metadata: Extra structured key-value metadata.
    """

    id: str
    description: str
    seq: str
    source: Optional[str] = None
    provenance: str = "computed-by-SUTRA"
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.seq = normalize_rna_string(self.seq)

    @property
    def length(self) -> int:
        """Return the length of the RNA sequence in nucleotides."""
        return len(self.seq)

    def has_ambiguous_bases(self) -> bool:
        """Return True if the sequence contains any IUPAC ambiguity codes."""
        return any(base in IUPAC_AMBIGUOUS_CODES for base in self.seq)

    def ambiguous_base_count(self) -> int:
        """Return the number of IUPAC ambiguous bases in the sequence."""
        return sum(1 for base in self.seq if base in IUPAC_AMBIGUOUS_CODES)

    def invalid_characters(self) -> set[str]:
        """Return characters not recognized as valid IUPAC RNA bases."""
        return {base for base in self.seq if base not in VALID_RNA_CHARACTERS}

    def is_valid(self) -> bool:
        """Return True if non-empty and all characters are valid IUPAC RNA."""
        return self.length > 0 and len(self.invalid_characters()) == 0

    def __len__(self) -> int:
        return self.length

    def __repr__(self) -> str:
        preview = self.seq[:20] + ("..." if self.length > 20 else "")
        return f"RNASequence(id={self.id!r}, length={self.length}, seq={preview!r})"


def validate_rna_sequence(sequence: str) -> dict:
    """Validate a raw RNA sequence string (case-insensitive).

    Checks performed:
        - Empty sequence (error / is_valid=False)
        - Invalid non-IUPAC RNA characters, including DNA 'T' (error / is_valid=False)
        - IUPAC ambiguity codes (warning, remains valid)
        - Sequence shorter than one codon (< 3 nt) (warning, remains valid)

    Returns:
        A dict containing validation status, normalized sequence,
        counts, errors, and warnings.
    """
    normalized = normalize_rna_string(sequence)
    errors: list[str] = []
    warnings: list[str] = []

    if not normalized:
        errors.append("RNA sequence is empty.")
        return {
            "is_valid": False,
            "normalized_seq": "",
            "length": 0,
            "invalid_characters": [],
            "ambiguous_bases": [],
            "ambiguous_base_count": 0,
            "errors": errors,
            "warnings": warnings,
        }

    invalid_chars = sorted({b for b in normalized if b not in VALID_RNA_CHARACTERS})
    if invalid_chars:
        if "T" in invalid_chars:
            errors.append(
                f"Invalid RNA character(s): {', '.join(invalid_chars)}. "
                "RNA uses uracil ('U') rather than thymine ('T')."
            )
        else:
            errors.append(f"Invalid RNA character(s): {', '.join(invalid_chars)}.")

    ambiguous_chars = sorted({b for b in normalized if b in IUPAC_AMBIGUOUS_CODES})
    ambiguous_count = sum(1 for b in normalized if b in IUPAC_AMBIGUOUS_CODES)
    if ambiguous_count > 0:
        warnings.append(
            f"Contains {ambiguous_count} ambiguous IUPAC base(s) "
            f"({', '.join(ambiguous_chars)}). Ambiguous bases are excluded "
            "from GC%/AU% denominators and translate to 'X'."
        )

    if 0 < len(normalized) < 3:
        warnings.append(
            f"RNA sequence is shorter than one codon ({len(normalized)} nt) "
            "— no complete codon can be translated."
        )

    return {
        "is_valid": len(errors) == 0,
        "normalized_seq": normalized,
        "length": len(normalized),
        "invalid_characters": invalid_chars,
        "ambiguous_bases": ambiguous_chars,
        "ambiguous_base_count": ambiguous_count,
        "errors": errors,
        "warnings": warnings,
    }
