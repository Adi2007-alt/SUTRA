"""FASTA file parsing for SUTRA.

Reads FASTA files into a list of core.sequence.Sequence objects.
Handles multi-line sequences and multiple sequences per file.
Does not perform validation beyond basic structural parsing —
see io/validation.py for content validation (duplicate IDs,
invalid characters, empty sequences, etc.).
"""

from pathlib import Path
from typing import Union

from core.sequence import Sequence


class FastaParseError(Exception):
    """Raised when a file cannot be parsed as FASTA at all."""


def read_fasta(filepath: Union[str, Path]) -> list[Sequence]:
    """Parse a FASTA file into a list of Sequence objects.

    Supports multi-line sequences and multiple records per file.
    Each record's header (after '>') is split into an ID (first
    whitespace-delimited token) and a description (the remainder).

    Args:
        filepath: Path to the FASTA file.

    Returns:
        A list of Sequence objects, one per FASTA record, in file order.

    Raises:
        FastaParseError: If the file is empty or contains no valid
            FASTA records (e.g. no line starts with '>').
        FileNotFoundError: If the file does not exist.
    """
    filepath = Path(filepath)
    if not filepath.exists():
        raise FileNotFoundError(f"FASTA file not found: {filepath}")

    try:
        raw_bytes = filepath.read_bytes()
    except OSError as exc:
        raise FastaParseError(f"Unable to read file {filepath}: {exc}") from exc

    if b"\x00" in raw_bytes:
        raise FastaParseError(f"File contains null bytes and is not valid FASTA text: {filepath}")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FastaParseError(f"File is not valid UTF-8 text: {filepath} ({exc.reason})") from exc

    if not text.strip():
        raise FastaParseError(f"File is empty: {filepath}")

    sequences: list[Sequence] = []
    current_id = None
    current_description = ""
    current_seq_lines: list[str] = []

    def _flush_current_record() -> None:
        if current_id is not None:
            sequences.append(
                Sequence(
                    id=current_id,
                    description=current_description,
                    seq="".join(current_seq_lines),
                    source=str(filepath),
                )
            )

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(">"):
            _flush_current_record()
            header = line[1:].strip()
            parts = header.split(None, 1)
            current_id = parts[0] if parts else ""
            current_description = parts[1] if len(parts) > 1 else ""
            current_seq_lines = []
        else:
            if current_id is None:
                raise FastaParseError(
                    f"Sequence data found before any header line in {filepath}"
                )
            current_seq_lines.append(line)

    _flush_current_record()

    if not sequences:
        raise FastaParseError(
            f"No valid FASTA records found (no '>' header lines) in {filepath}"
        )

    return sequences
