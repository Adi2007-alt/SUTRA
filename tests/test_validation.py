"""Tests for sequence validation."""

from core.sequence import Sequence
from file_io.validation import validate_sequences


def test_valid_sequences_no_issues():
    seqs = [Sequence(id="s1", description="", seq="ATGCATGC")]
    report = validate_sequences(seqs)
    assert not report.has_errors()
    assert not report.has_warnings()


def test_empty_sequence_is_error():
    seqs = [Sequence(id="s1", description="", seq="")]
    report = validate_sequences(seqs)
    assert report.has_errors()
    assert "empty" in report.errors[0].lower()


def test_duplicate_ids_is_error():
    seqs = [
        Sequence(id="dup", description="", seq="ATGC"),
        Sequence(id="dup", description="", seq="TTTT"),
    ]
    report = validate_sequences(seqs)
    assert report.has_errors()
    assert any("duplicate" in e.lower() for e in report.errors)


def test_invalid_characters_is_error():
    seqs = [Sequence(id="s1", description="", seq="ATGCXYZ")]
    report = validate_sequences(seqs)
    assert report.has_errors()
    assert any("invalid" in e.lower() for e in report.errors)


def test_ambiguous_bases_is_warning_not_error():
    seqs = [Sequence(id="s1", description="", seq="ATGCNRY")]
    report = validate_sequences(seqs)
    assert not report.has_errors()
    assert report.has_warnings()


def test_all_n_sequence_is_warning_ambiguous():
    seqs = [Sequence(id="s1", description="", seq="NNNNNNNN")]
    report = validate_sequences(seqs)
    assert not report.has_errors()
    assert any("ambiguous" in w.lower() for w in report.warnings)


def test_sequence_shorter_than_codon_is_warning():
    seqs = [Sequence(id="s1", description="", seq="AT")]
    report = validate_sequences(seqs)
    assert not report.has_errors()
    assert any("shorter than one codon" in w for w in report.warnings)


def test_mixed_case_is_valid_after_normalization():
    seqs = [Sequence(id="s1", description="", seq="AtGcAtGc")]
    report = validate_sequences(seqs)
    assert not report.has_errors()
    assert not report.has_warnings()


def test_real_insulin_sequence_has_no_issues():
    from file_io.fasta import read_fasta
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    report = validate_sequences(seqs)
    assert not report.has_errors()
