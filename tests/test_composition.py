"""Tests for nucleotide composition and GC/AT calculations."""

import pytest

from core.sequence import Sequence
from dna.composition import (
    nucleotide_counts,
    unambiguous_base_total,
    gc_content,
    at_content,
    gc_at_ratio,
)
from file_io.fasta import read_fasta


def test_nucleotide_counts_simple():
    seq = Sequence(id="s1", description="", seq="AATTGGCC")
    counts = nucleotide_counts(seq)
    assert counts == {"A": 2, "T": 2, "G": 2, "C": 2}


def test_nucleotide_counts_includes_ambiguous():
    seq = Sequence(id="s1", description="", seq="ATGCN")
    counts = nucleotide_counts(seq)
    assert counts["N"] == 1


def test_gc_content_simple_case():
    seq = Sequence(id="s1", description="", seq="GGCC")
    assert gc_content(seq) == 100.0


def test_at_content_simple_case():
    seq = Sequence(id="s1", description="", seq="AATT")
    assert at_content(seq) == 100.0


def test_gc_and_at_sum_to_100_with_no_ambiguous_bases():
    seq = Sequence(id="s1", description="", seq="ATGCATGC")
    assert round(gc_content(seq) + at_content(seq), 5) == 100.0


def test_ambiguous_bases_excluded_from_denominator():
    # 4 unambiguous bases (2 GC, 2 AT) + 2 N's, which must be excluded
    seq = Sequence(id="s1", description="", seq="GCATNN")
    assert gc_content(seq) == 50.0
    assert at_content(seq) == 50.0


def test_empty_sequence_returns_zero_not_error():
    seq = Sequence(id="s1", description="", seq="")
    assert gc_content(seq) == 0.0
    assert at_content(seq) == 0.0


def test_all_ambiguous_sequence_returns_zero():
    seq = Sequence(id="s1", description="", seq="NNNN")
    assert gc_content(seq) == 0.0
    assert at_content(seq) == 0.0


def test_gc_at_ratio_simple():
    seq = Sequence(id="s1", description="", seq="GCGCAT")  # 4 GC, 2 AT
    assert round(gc_at_ratio(seq), 4) == round((4 / 6 * 100) / (2 / 6 * 100), 4)


def test_gc_at_ratio_handles_zero_at():
    seq = Sequence(id="s1", description="", seq="GGCC")
    assert gc_at_ratio(seq) == float("inf")


def test_real_insulin_gc_content():
    """Verified independently: A=91 T=77 G=141 C=156, total=465, GC%=63.8710"""
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    seq = seqs[0]
    counts = nucleotide_counts(seq)
    assert counts == {"A": 91, "T": 77, "G": 141, "C": 156}
    assert unambiguous_base_total(seq) == 465
    assert round(gc_content(seq), 4) == 63.8710
