"""Tests for reverse complement, IUPAC-aware."""

import pytest

from core.sequence import Sequence
from dna.reverse_complement import complement, reverse_complement, reverse_complement_seq
from file_io.fasta import read_fasta


def test_complement_simple():
    assert complement("ATGC") == "TACG"


def test_reverse_complement_simple():
    assert reverse_complement("ATGC") == "GCAT"


def test_reverse_complement_is_self_consistent():
    original = "ATGCATGCAAA"
    revcomp = reverse_complement(original)
    assert reverse_complement(revcomp) == original


def test_complement_handles_ambiguous_bases():
    assert complement("ATGCN") == "TACGN"
    assert complement("RY") == "YR"


def test_complement_invalid_character_raises():
    with pytest.raises(ValueError):
        complement("ATGX")


def test_reverse_complement_seq_returns_sequence_object():
    seq = Sequence(id="test1", description="original", seq="ATGC")
    revcomp_seq = reverse_complement_seq(seq)
    assert revcomp_seq.id == "test1_revcomp"
    assert revcomp_seq.seq == "GCAT"
    assert "Reverse complement" in revcomp_seq.description


def test_real_insulin_reverse_complement_length_matches():
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    seq = seqs[0]
    revcomp_seq = reverse_complement_seq(seq)
    assert revcomp_seq.length == seq.length
    assert revcomp_seq.seq[-11:] == reverse_complement(seq.seq[:11])
