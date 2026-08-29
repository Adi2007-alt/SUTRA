"""Tests for basic statistics and melting temperature estimate."""

from core.sequence import Sequence
from dna.statistics import basic_stats, melting_temp_estimate
from file_io.fasta import read_fasta


def test_basic_stats_simple():
    seq = Sequence(id="s1", description="", seq="ATGC")
    stats = basic_stats(seq)
    assert stats["length"] == 4
    assert stats["base_counts"] == {"A": 1, "T": 1, "G": 1, "C": 1}
    assert stats["ambiguous_base_count"] == 0
    assert stats["ambiguous_base_percent"] == 0.0


def test_basic_stats_with_ambiguous_bases():
    seq = Sequence(id="s1", description="", seq="ATGCNN")
    stats = basic_stats(seq)
    assert stats["ambiguous_base_count"] == 2
    assert round(stats["ambiguous_base_percent"], 4) == round(2 / 6 * 100, 4)


def test_basic_stats_empty_sequence():
    seq = Sequence(id="s1", description="", seq="")
    stats = basic_stats(seq)
    assert stats["length"] == 0
    assert stats["ambiguous_base_percent"] == 0.0


def test_melting_temp_wallace_rule():
    seq = Sequence(id="s1", description="", seq="GCAT")
    assert melting_temp_estimate(seq) == 12


def test_melting_temp_empty_sequence():
    seq = Sequence(id="s1", description="", seq="")
    assert melting_temp_estimate(seq) == 0.0


def test_real_insulin_basic_stats():
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    seq = seqs[0]
    stats = basic_stats(seq)
    assert stats["length"] == 465
    assert stats["base_counts"] == {"A": 91, "T": 77, "G": 141, "C": 156}
    assert stats["ambiguous_base_count"] == 0
