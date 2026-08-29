"""Tests for ORF detection."""

from dna.orf import find_orfs_in_forward_frame
from file_io.fasta import read_fasta


def test_simple_orf_forward_frame_1():
    # ATG CCC TAA = positions 1-9, length 9
    sequence = "ATGCCCTAA"
    orfs = find_orfs_in_forward_frame(sequence, frame=1)
    assert len(orfs) == 1
    orf = orfs[0]
    assert orf.start == 1
    assert orf.end == 9
    assert orf.length == 9
    assert orf.nt_sequence == "ATGCCCTAA"


def test_no_orf_when_no_stop_codon():
    sequence = "ATGCCCGGG"  # no stop codon in frame
    orfs = find_orfs_in_forward_frame(sequence, frame=1)
    assert orfs == []


def test_no_orf_when_no_start_codon():
    sequence = "CCCGGGTAA"  # stop codon present, but no ATG
    orfs = find_orfs_in_forward_frame(sequence, frame=1)
    assert orfs == []


def test_min_length_filter():
    sequence = "ATGCCCTAA"  # length 9
    orfs = find_orfs_in_forward_frame(sequence, frame=1, min_length=10)
    assert orfs == []


def test_frame_offset_shifts_reading():
    # Insert 1 base at the start so the real ORF is only visible in frame 2
    sequence = "T" + "ATGCCCTAA"
    orfs_frame1 = find_orfs_in_forward_frame(sequence, frame=1)
    orfs_frame2 = find_orfs_in_forward_frame(sequence, frame=2)
    assert orfs_frame1 == []
    assert len(orfs_frame2) == 1
    assert orfs_frame2[0].start == 2  # 1-based position of the ATG


def test_invalid_frame_raises():
    import pytest
    with pytest.raises(ValueError):
        find_orfs_in_forward_frame("ATGCCCTAA", frame=4)


def test_real_insulin_cds_found_in_correct_frame():
    """Known answer: NCBI annotates CDS as 60..392 (1-based) on the + strand.
    (60 - 1) % 3 == 2, so this ORF should appear in frame +3.
    """
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    sequence = seqs[0].seq

    orfs_frame3 = find_orfs_in_forward_frame(sequence, frame=3, min_length=1)
    matching = [orf for orf in orfs_frame3 if orf.start == 60]
    assert len(matching) == 1
    orf = matching[0]
    assert orf.end == 392
    assert orf.length == 333
    assert orf.nt_sequence.startswith("ATG")
    assert orf.nt_sequence[-3:] in {"TAA", "TAG", "TGA"}


from dna.orf import find_orfs_in_reverse_frame
from dna.reverse_complement import reverse_complement


def test_reverse_orf_simple_case():
    # Forward sequence whose reverse complement contains "ATGCCCTAA"
    revcomp_target = "ATGCCCTAA"
    sequence = reverse_complement(revcomp_target)  # reverse-complementing gives us the forward strand

    orfs = find_orfs_in_reverse_frame(sequence, frame=1)
    assert len(orfs) == 1
    orf = orfs[0]
    assert orf.strand == "-"
    assert orf.frame == -1
    assert orf.length == 9
    assert orf.nt_sequence == "ATGCCCTAA"


def test_reverse_orf_coordinates_are_on_original_sequence():
    # 9-base revcomp target embedded with padding, to check coordinate mapping.
    # Padding with 2 extra bases at the front shifts the ATG into frame 3
    # (0-based index 2), not frame 1 -- verified by direct string search below.
    revcomp_target = "ATGCCCTAA"
    padded_revcomp = "GG" + revcomp_target  # length 11, ATG at 0-based index 2 -> frame 3
    assert padded_revcomp.find("ATG") == 2
    sequence = reverse_complement(padded_revcomp)  # original forward sequence, length 11

    orfs = find_orfs_in_reverse_frame(sequence, frame=3)
    assert len(orfs) == 1
    orf = orfs[0]
    # ORF occupies 1-based positions 3-11 on padded_revcomp (length 9).
    # Mapped back to the original (length 11): start = 11-11+1=1, end = 11-3+1=9.
    assert orf.start == 1
    assert orf.end == 9
    assert sequence[orf.start - 1:orf.end] == reverse_complement(revcomp_target)


def test_reverse_frame_no_orf():
    sequence = "AAACCCGGG"  # no ATG...stop pattern on either strand in this frame
    orfs = find_orfs_in_reverse_frame(sequence, frame=1)
    assert orfs == []


def test_invalid_reverse_frame_raises():
    import pytest
    with pytest.raises(ValueError):
        find_orfs_in_reverse_frame("ATGCCCTAA", frame=0)


from dna.orf import six_frame_orfs, longest_orf, rank_orfs_by_length


def test_six_frame_orfs_combines_all_frames():
    sequence = "ATGCCCTAA"
    orfs = six_frame_orfs(sequence, min_length=1)
    frames_found = {orf.frame for orf in orfs}
    # At minimum, the forward ATG...TAA in frame +1 should be present.
    assert 1 in frames_found


def test_six_frame_orfs_deterministic_order():
    sequence = "ATGCCCTAAATGGGGTAA"
    orfs_run1 = six_frame_orfs(sequence, min_length=1)
    orfs_run2 = six_frame_orfs(sequence, min_length=1)
    assert [
        (o.frame, o.start, o.end) for o in orfs_run1
    ] == [
        (o.frame, o.start, o.end) for o in orfs_run2
    ]


def test_longest_orf_empty_list():
    assert longest_orf([]) is None


def test_longest_orf_picks_correct_one():
    sequence = "ATGTAA" + "GGATGCCCCCCTAA"  # second ORF is longer, different frame
    orfs = six_frame_orfs(sequence, min_length=1)
    result = longest_orf(orfs)
    assert result is not None
    assert result.length == max(o.length for o in orfs)


def test_rank_orfs_by_length_descending():
    sequence = "ATGTAA" + "GGATGCCCCCCTAA"
    orfs = six_frame_orfs(sequence, min_length=1)
    ranked = rank_orfs_by_length(orfs)
    lengths = [orf.length for orf in ranked]
    assert lengths == sorted(lengths, reverse=True)


def test_real_insulin_orf_found_via_six_frame_scan():
    """The final, critical check: scanning ALL SIX frames together on the
    real insulin sequence must still correctly find the known CDS
    (60-392, length 333, frame +3) -- not just when frame 3 is scanned
    in isolation as in the earlier test.
    """
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    sequence = seqs[0].seq

    all_orfs = six_frame_orfs(sequence, min_length=1)
    matching = [orf for orf in all_orfs if orf.frame == 3 and orf.start == 60 and orf.end == 392]
    assert len(matching) == 1
    assert matching[0].length == 333

    # And it should be a strong candidate for "longest ORF" in this short mRNA
    longest = longest_orf(all_orfs)
    assert longest.start == 60
    assert longest.end == 392
