"""Validation for parsed FASTA data.

This sits on top of file_io.fasta.read_fasta — the parser handles
structural FASTA syntax, this module checks the *content* of the
resulting Sequence objects and reports problems clearly rather than
silently ignoring or crashing on them.
"""

from dataclasses import dataclass, field

from core.sequence import Sequence


@dataclass
class ValidationReport:
    """Holds warnings and errors found while validating a set of sequences.

    Warnings indicate issues worth knowing about but that don't prevent
    analysis (e.g. ambiguous bases present). Errors indicate problems
    serious enough that downstream analysis on the affected sequence(s)
    would be unreliable (e.g. an empty sequence, invalid characters).
    """

    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def has_errors(self) -> bool:
        return len(self.errors) > 0

    def has_warnings(self) -> bool:
        return len(self.warnings) > 0

    def summary(self) -> str:
        lines = []
        if self.errors:
            lines.append(f"{len(self.errors)} error(s):")
            lines.extend(f"  - {e}" for e in self.errors)
        if self.warnings:
            lines.append(f"{len(self.warnings)} warning(s):")
            lines.extend(f"  - {w}" for w in self.warnings)
        if not self.errors and not self.warnings:
            lines.append("No issues found.")
        return "\n".join(lines)


def validate_sequences(sequences: list[Sequence]) -> ValidationReport:
    """Validate a list of parsed Sequence objects.

    Checks performed:
        - empty sequences (error)
        - duplicate IDs (error)
        - invalid (non-IUPAC) characters (error)
        - ambiguous IUPAC bases present (warning, not an error)
        - sequence shorter than one codon, i.e. < 3 bases (warning)

    Args:
        sequences: List of Sequence objects, typically from read_fasta().

    Returns:
        A ValidationReport listing all warnings and errors found,
        across all sequences.
    """
    report = ValidationReport()
    seen_ids: dict[str, int] = {}

    for seq in sequences:
        seen_ids[seq.id] = seen_ids.get(seq.id, 0) + 1

        if seq.length == 0:
            report.errors.append(f"Sequence '{seq.id}' is empty.")
            continue

        invalid = seq.invalid_characters()
        if invalid:
            report.errors.append(
                f"Sequence '{seq.id}' contains invalid character(s): "
                f"{', '.join(sorted(invalid))}"
            )

        if seq.has_ambiguous_bases():
            report.warnings.append(
                f"Sequence '{seq.id}' contains "
                f"{seq.ambiguous_base_count()} ambiguous IUPAC base(s)."
            )

        if 0 < seq.length < 3:
            report.warnings.append(
                f"Sequence '{seq.id}' is shorter than one codon "
                f"({seq.length} base(s)) — no ORF or translation is possible."
            )

    duplicates = {seq_id for seq_id, count in seen_ids.items() if count > 1}
    for dup_id in sorted(duplicates):
        report.errors.append(f"Duplicate sequence ID found: '{dup_id}'")

    return report
