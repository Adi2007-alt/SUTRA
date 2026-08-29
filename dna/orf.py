"""Open Reading Frame (ORF) detection, six-frame.

DOCUMENTED POLICIES (explicit, not accidental):
    - Start-codon policy: ATG only. No alternative start codons are
      considered in this version.
    - Stop codons: TAA, TAG, TGA (standard genetic code).
    - Partial codons: when scanning a frame, any leftover 1-2 bases
      at the end of the sequence that don't form a complete codon
      are simply not read — they cannot be part of a start or stop
      codon and are excluded from ORF scanning entirely.
    - Frame labeling: +1, +2, +3 for the forward strand (this module),
      -1, -2, -3 for the reverse strand (see six_frame_orfs, added later).
    - Coordinates: 1-based, inclusive, relative to the ORIGINAL input
      sequence orientation (not the frame-shifted substring).
    - An ORF's length includes the stop codon.
    - Nested/overlapping ORFs are all reported (e.g. an ATG inside
      another ORF's reading frame that also reaches a stop codon
      produces its own separate, shorter ORF entry).
"""

from dataclasses import dataclass

START_CODONS = frozenset({"ATG"})
STOP_CODONS = frozenset({"TAA", "TAG", "TGA"})


@dataclass
class ORF:
    """A single detected open reading frame.

    Attributes:
        frame: +1, +2, or +3 (forward strand in this module).
        strand: '+' for forward strand.
        start: 1-based start coordinate (position of the 'A' in ATG),
            relative to the original input sequence.
        end: 1-based end coordinate (last base of the stop codon),
            relative to the original input sequence.
        length: Length in nucleotides, including the stop codon.
        nt_sequence: The nucleotide sequence of the ORF, start to stop.
    """

    frame: int
    strand: str
    start: int
    end: int
    length: int
    nt_sequence: str


def find_orfs_in_forward_frame(sequence: str, frame: int, min_length: int = 1) -> list[ORF]:
    """Find all ORFs in a single forward reading frame.

    Args:
        sequence: The full, original nucleotide sequence (uppercase).
        frame: Which forward frame to scan: 1, 2, or 3.
        min_length: Minimum ORF length (including stop codon) to report.

    Returns:
        A list of ORF objects found in this frame, in order of
        appearance (by start position).

    Raises:
        ValueError: If frame is not 1, 2, or 3.
    """
    if frame not in (1, 2, 3):
        raise ValueError(f"Forward frame must be 1, 2, or 3, got {frame}")

    offset = frame - 1
    codons = [sequence[i:i + 3] for i in range(offset, len(sequence) - 2, 3)]

    orfs: list[ORF] = []
    i = 0
    while i < len(codons):
        if codons[i] in START_CODONS:
            start_codon_index = i
            j = i
            found_stop = False
            while j < len(codons):
                if codons[j] in STOP_CODONS:
                    found_stop = True
                    break
                j += 1
            if found_stop:
                start_nt_pos = offset + start_codon_index * 3  # 0-based
                end_nt_pos = offset + j * 3 + 2  # 0-based, last base of stop codon
                length = end_nt_pos - start_nt_pos + 1
                if length >= min_length:
                    orfs.append(
                        ORF(
                            frame=frame,
                            strand="+",
                            start=start_nt_pos + 1,  # convert to 1-based
                            end=end_nt_pos + 1,
                            length=length,
                            nt_sequence=sequence[start_nt_pos:end_nt_pos + 1],
                        )
                    )
        i += 1

    return orfs
