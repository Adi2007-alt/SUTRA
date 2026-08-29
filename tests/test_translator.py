"""Tests for DNA -> protein translation."""

import pytest

from protein.translator import translate_codon, translate, codon_table
from dna.orf import six_frame_orfs
from file_io.fasta import read_fasta


def test_translate_codon_simple():
    assert translate_codon("ATG") == "M"
    assert translate_codon("TTT") == "F"
    assert translate_codon("GGG") == "G"


def test_translate_codon_stop_codons():
    assert translate_codon("TAA") == "*"
    assert translate_codon("TAG") == "*"
    assert translate_codon("TGA") == "*"


def test_translate_codon_ambiguous_base_returns_x():
    assert translate_codon("ATN") == "X"
    assert translate_codon("NNN") == "X"


def test_translate_codon_wrong_length_raises():
    with pytest.raises(ValueError):
        translate_codon("AT")
    with pytest.raises(ValueError):
        translate_codon("ATGC")


def test_translate_simple_sequence():
    # ATG (M) CCC (P) TAA (stop, excluded by default)
    assert translate("ATGCCCTAA") == "MP"


def test_translate_include_stop():
    assert translate("ATGCCCTAA", include_stop=True) == "MP*"


def test_translate_stops_at_first_stop_codon():
    # A stop codon mid-sequence should halt translation, ignoring what follows
    assert translate("ATGTAAATGCCC") == "M"


def test_translate_partial_codon_excluded():
    # 8 bases: ATG CCC + 2 leftover bases, which must be dropped
    assert translate("ATGCCCAT") == "MP"


def test_codon_table_has_64_entries():
    table = codon_table()
    assert len(table) == 64


def test_real_insulin_translation_matches_ncbi_exactly():
    """Ground truth from NCBI GenBank record NM_000207.3:
    /translation="MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG
    ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL
    YQLENYCN" (110 amino acids)
    """
    expected_protein = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
        "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
        "YQLENYCN"
    )
    assert len(expected_protein) == 110

    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    sequence = seqs[0].seq

    orfs = six_frame_orfs(sequence, min_length=1)
    cds_orf = next(orf for orf in orfs if orf.frame == 3 and orf.start == 60 and orf.end == 392)

    translated = translate(cds_orf.nt_sequence)
    assert translated == expected_protein
