"""DNA edit application helpers for SUTRA Mutation Lab.

Applies explicit 1-based substitutions, insertions, or deletions to a
coding DNA sequence without modifying any existing engine modules.

DOCUMENTED EDIT CONVENTIONS:
    - All positions are 1-based relative to the 5'->3' coding DNA string
      passed into `apply_dna_edit`.
    - substitution: Replaces `len(alt_bases)` bases starting at `position`
      (if `ref_bases` is provided, verifies exact match against the wildtype
      slice before applying).
    - insertion: Inserts `alt_bases` immediately BEFORE 1-based `position`
      (valid range: 1 <= position <= len(seq) + 1). Passing len(seq) + 1
      appends at the 3' end.
    - deletion: Deletes `delete_length` bases starting at 1-based `position`
      (if `ref_bases` is provided, verifies exact match and uses its length).
"""

from dataclasses import dataclass
from typing import Optional

from core.sequence import VALID_DNA_CHARACTERS
from rna.transcription import normalize_dna_string

VALID_EDIT_TYPES = ("substitution", "insertion", "deletion")


@dataclass(frozen=True)
class EditSpec:
    """Normalized record of an applied DNA edit."""

    edit_type: str
    position: int
    ref_bases: str
    alt_bases: str
    delete_length: int
    end_position: int
    convention: str


def _validate_dna_bases(bases: str, field_name: str) -> str:
    cleaned = normalize_dna_string(bases)
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty.")
    invalid = sorted({b for b in cleaned if b not in VALID_DNA_CHARACTERS})
    if invalid:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid else ""
        raise ValueError(
            f"Invalid DNA character(s) in {field_name}: {', '.join(invalid)}.{hint}"
        )
    return cleaned


def apply_dna_edit(
    wt_dna: str,
    edit_type: str,
    position: int,
    alt_bases: Optional[str] = None,
    ref_bases: Optional[str] = None,
    delete_length: int = 1,
) -> tuple[str, EditSpec]:
    """Apply a single deterministic 1-based edit to a wildtype DNA string.

    Args:
        wt_dna: Wildtype DNA sequence (case-insensitive, whitespace ignored).
        edit_type: 'substitution', 'insertion', or 'deletion'.
        position: 1-based edit coordinate.
        alt_bases: Replacement bases (substitution) or inserted bases (insertion).
        ref_bases: Optional expected wildtype bases at `position` for verification.
        delete_length: Number of bases to delete when `ref_bases` is omitted.

    Returns:
        Tuple of `(mutant_dna, EditSpec)`.

    Raises:
        ValueError: On invalid edit type, out-of-bounds position, invalid bases,
            mismatched ref_bases, or an edit that leaves an empty sequence.
    """
    wt = _validate_dna_bases(wt_dna, "wt_dna")
    et = (edit_type or "").strip().lower()
    if et not in VALID_EDIT_TYPES:
        raise ValueError(
            f"Invalid edit_type '{edit_type}'. Expected one of: {', '.join(VALID_EDIT_TYPES)}."
        )

    if not isinstance(position, int) or isinstance(position, bool):
        raise ValueError(f"position must be an integer (1-based), got {position!r}.")

    wt_len = len(wt)

    if et == "substitution":
        if position < 1 or position > wt_len:
            raise ValueError(
                f"Substitution position ({position}) is out of bounds for sequence length {wt_len} (valid: 1..{wt_len})."
            )
        alt = _validate_dna_bases(alt_bases or "", "alt_bases")
        expected_ref = _validate_dna_bases(ref_bases, "ref_bases") if (ref_bases and ref_bases.strip()) else None
        replace_len = len(expected_ref) if expected_ref is not None else len(alt)
        end_pos = position + replace_len - 1
        if end_pos > wt_len:
            raise ValueError(
                f"Substitution span ({position}..{end_pos}) exceeds sequence length {wt_len}."
            )
        actual_ref = wt[position - 1:end_pos]
        if expected_ref is not None and actual_ref != expected_ref:
            raise ValueError(
                f"Reference base mismatch at position {position}..{end_pos}: "
                f"expected '{expected_ref}', found '{actual_ref}'."
            )
        mut = wt[:position - 1] + alt + wt[end_pos:]
        spec = EditSpec(
            edit_type="substitution",
            position=position,
            ref_bases=actual_ref,
            alt_bases=alt,
            delete_length=0,
            end_position=end_pos,
            convention="1-based inclusive replacement starting at position",
        )
        return mut, spec

    if et == "insertion":
        if position < 1 or position > wt_len + 1:
            raise ValueError(
                f"Insertion position ({position}) is out of bounds for sequence length {wt_len} "
                f"(valid: 1..{wt_len + 1}; inserts immediately before position)."
            )
        alt = _validate_dna_bases(alt_bases or "", "alt_bases")
        mut = wt[:position - 1] + alt + wt[position - 1:]
        spec = EditSpec(
            edit_type="insertion",
            position=position,
            ref_bases="",
            alt_bases=alt,
            delete_length=0,
            end_position=position,
            convention="1-based position; inserted immediately before position (len+1 appends at 3' end)",
        )
        return mut, spec

    # et == "deletion"
    if position < 1 or position > wt_len:
        raise ValueError(
            f"Deletion position ({position}) is out of bounds for sequence length {wt_len} (valid: 1..{wt_len})."
        )
    expected_ref = _validate_dna_bases(ref_bases, "ref_bases") if (ref_bases and ref_bases.strip()) else None
    if expected_ref is not None:
        del_len = len(expected_ref)
    else:
        if not isinstance(delete_length, int) or isinstance(delete_length, bool) or delete_length < 1:
            raise ValueError(f"delete_length must be a positive integer, got {delete_length!r}.")
        del_len = delete_length

    end_pos = position + del_len - 1
    if end_pos > wt_len:
        raise ValueError(
            f"Deletion span ({position}..{end_pos}) exceeds sequence length {wt_len}."
        )
    actual_ref = wt[position - 1:end_pos]
    if expected_ref is not None and actual_ref != expected_ref:
        raise ValueError(
            f"Reference base mismatch at deletion position {position}..{end_pos}: "
            f"expected '{expected_ref}', found '{actual_ref}'."
        )
    mut = wt[:position - 1] + wt[end_pos:]
    if not mut:
        raise ValueError("Deletion would produce an empty DNA sequence.")
    spec = EditSpec(
        edit_type="deletion",
        position=position,
        ref_bases=actual_ref,
        alt_bases="",
        delete_length=del_len,
        end_position=end_pos,
        convention="1-based inclusive deletion starting at position",
    )
    return mut, spec
