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
