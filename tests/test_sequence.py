"""Tests for the Sequence data model."""

from core.sequence import Sequence


def test_sequence_basic_attributes():
    seq = Sequence(id="test1", description="a test sequence", seq="ATGC")
    assert seq.id == "test1"
    assert seq.description == "a test sequence"
    assert seq.seq == "ATGC"
    assert seq.length == 4
    assert len(seq) == 4


def test_sequence_uppercases_input():
    seq = Sequence(id="test2", description="lowercase input", seq="atgc")
    assert seq.seq == "ATGC"


def test_sequence_strips_whitespace_and_newlines():
    seq = Sequence(id="test3", description="messy input", seq="AT\nGC ")
    assert seq.seq == "ATGC"


def test_has_ambiguous_bases_true():
    seq = Sequence(id="test4", description="ambiguous", seq="ATGN")
    assert seq.has_ambiguous_bases() is True
    assert seq.ambiguous_base_count() == 1


def test_has_ambiguous_bases_false():
    seq = Sequence(id="test5", description="clean", seq="ATGC")
    assert seq.has_ambiguous_bases() is False
    assert seq.ambiguous_base_count() == 0


def test_invalid_characters_detected():
    seq = Sequence(id="test6", description="invalid", seq="ATGX")
    assert seq.invalid_characters() == {"X"}
    assert seq.is_valid() is False


def test_valid_sequence_is_valid():
    seq = Sequence(id="test7", description="valid with ambiguity", seq="ATGCNRY")
    assert seq.is_valid() is True
