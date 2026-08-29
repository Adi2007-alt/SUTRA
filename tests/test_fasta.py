"""Tests for FASTA parsing."""

import pytest

from file_io.fasta import read_fasta, FastaParseError


def test_read_real_insulin_fasta():
    sequences = read_fasta("sample_data/insulin_NM_000207.fasta")
    assert len(sequences) == 1
    seq = sequences[0]
    assert seq.id == "NM_000207.3"
    assert "insulin" in seq.description.lower()
    assert seq.length == 465
    assert seq.seq.startswith("AGCCCTCCAGG")
    assert seq.seq.endswith("AACCAGC")


def test_multiline_and_multiple_sequences(tmp_path):
    fasta_content = (
        ">seq1 first sequence\n"
        "ATGC\n"
        "GGGG\n"
        ">seq2 second sequence\n"
        "TTTT\n"
    )
    fasta_file = tmp_path / "multi.fasta"
    fasta_file.write_text(fasta_content)

    sequences = read_fasta(fasta_file)
    assert len(sequences) == 2
    assert sequences[0].id == "seq1"
    assert sequences[0].seq == "ATGCGGGG"
    assert sequences[1].id == "seq2"
    assert sequences[1].seq == "TTTT"


def test_lowercase_and_ambiguous_bases(tmp_path):
    fasta_file = tmp_path / "ambiguous.fasta"
    fasta_file.write_text(">seq1\natgcNRYatgc\n")

    sequences = read_fasta(fasta_file)
    assert sequences[0].seq == "ATGCNRYATGC"


def test_empty_file_raises(tmp_path):
    fasta_file = tmp_path / "empty.fasta"
    fasta_file.write_text("")

    with pytest.raises(FastaParseError):
        read_fasta(fasta_file)


def test_no_header_raises(tmp_path):
    fasta_file = tmp_path / "no_header.fasta"
    fasta_file.write_text("ATGCATGC\n")

    with pytest.raises(FastaParseError):
        read_fasta(fasta_file)


def test_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        read_fasta("sample_data/does_not_exist.fasta")


def test_header_with_no_description(tmp_path):
    fasta_file = tmp_path / "no_desc.fasta"
    fasta_file.write_text(">justanid\nATGC\n")

    sequences = read_fasta(fasta_file)
    assert sequences[0].id == "justanid"
    assert sequences[0].description == ""
