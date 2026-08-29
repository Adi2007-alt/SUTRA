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


def find_orfs_in_reverse_frame(sequence: str, frame: int, min_length: int = 1) -> list[ORF]:
    """Find all ORFs in a single reverse reading frame.

    Scans the reverse complement of the input sequence, then converts
    coordinates back to the ORIGINAL sequence's orientation, so start/end
    always refer to positions on the original (forward) strand as given.

    Args:
        sequence: The full, original nucleotide sequence (uppercase),
            in its original forward orientation.
        frame: Which reverse frame to scan: 1, 2, or 3 (reported as
            -1, -2, -3 in the returned ORF objects).
        min_length: Minimum ORF length (including stop codon) to report.

    Returns:
        A list of ORF objects, with strand='-' and frame=-1/-2/-3,
        coordinates relative to the original input sequence.

    Raises:
        ValueError: If frame is not 1, 2, or 3.
    """
    if frame not in (1, 2, 3):
        raise ValueError(f"Reverse frame must be 1, 2, or 3, got {frame}")

    from dna.reverse_complement import reverse_complement

    revcomp = reverse_complement(sequence)
    seq_length = len(sequence)

    forward_orfs_on_revcomp = find_orfs_in_forward_frame(revcomp, frame=frame, min_length=min_length)

    reverse_orfs: list[ORF] = []
    for orf in forward_orfs_on_revcomp:
        # orf.start / orf.end are 1-based positions on the revcomp string.
        # Convert back to 1-based positions on the ORIGINAL sequence.
        original_start = seq_length - orf.end + 1
        original_end = seq_length - orf.start + 1
        reverse_orfs.append(
            ORF(
                frame=-frame,
                strand="-",
                start=original_start,
                end=original_end,
                length=orf.length,
                nt_sequence=orf.nt_sequence,
            )
        )

    return reverse_orfs


def six_frame_orfs(sequence: str, min_length: int = 1) -> list[ORF]:
    """Find all ORFs across all six reading frames (+1/+2/+3/-1/-2/-3).

    Args:
        sequence: The full nucleotide sequence (uppercase), forward orientation.
        min_length: Minimum ORF length (including stop codon) to report,
            applied identically across all six frames.

    Returns:
        A list of all ORFs found across all six frames, in a fixed,
        deterministic order: +1, +2, +3, -1, -2, -3, and within each
        frame, in order of appearance (by start position).
    """
    orfs: list[ORF] = []
    for frame in (1, 2, 3):
        orfs.extend(find_orfs_in_forward_frame(sequence, frame=frame, min_length=min_length))
    for frame in (1, 2, 3):
        orfs.extend(find_orfs_in_reverse_frame(sequence, frame=frame, min_length=min_length))
    return orfs


def longest_orf(orfs: list[ORF]) -> ORF | None:
    """Return the longest ORF from a list, or None if the list is empty.

    If multiple ORFs share the maximum length, the first one encountered
    (in the input list's order) is returned, for deterministic behavior.
    """
    if not orfs:
        return None
    return max(orfs, key=lambda orf: orf.length)


def rank_orfs_by_length(orfs: list[ORF], descending: bool = True) -> list[ORF]:
    """Return a new list of ORFs sorted by length.

    Ties are broken by frame, then by start position, so the ordering
    is fully deterministic regardless of input order.
    """
    return sorted(
        orfs,
        key=lambda orf: (orf.length, -orf.frame, -orf.start),
        reverse=descending,
    )
