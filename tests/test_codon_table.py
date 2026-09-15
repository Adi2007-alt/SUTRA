"""Tests for protein/codon_table.py: 64-codon and 20-amino-acid biological reference data."""

import pytest
from Bio.Data.CodonTable import standard_dna_table

from protein.codon_table import (
    get_all_codons,
    get_codon_info,
    get_all_amino_acids,
    get_amino_acid_info,
    get_genetic_code_grid,
)


def test_total_codon_count_is_64():
    codons = get_all_codons()
    assert len(codons) == 64
    # All DNA codons must be unique 3-base combinations of A, T, G, C
    dna_codons = {c["dna_codon"] for c in codons}
    assert len(dna_codons) == 64
    for codon in dna_codons:
        assert len(codon) == 3
        assert set(codon).issubset({"A", "T", "G", "C"})


def test_stop_codons():
    codons = get_all_codons()
    stop_codons = [c for c in codons if c["is_stop"]]
    assert len(stop_codons) == 3
    stop_triplets = {c["dna_codon"]: c["stop_name"] for c in stop_codons}
    assert stop_triplets == {
        "TAA": "Ochre",
        "TAG": "Amber",
        "TGA": "Opal",
    }
    for c in stop_codons:
        assert c["amino_acid_code"] == "*"
        assert c["amino_acid_name"] == "Stop"
        assert c["degeneracy"] == 3
        assert set(c["synonymous_codons"]) == {"TAA", "TAG", "TGA"}


def test_start_codon_atg():
    atg = get_codon_info("ATG")
    assert atg is not None
    assert atg["is_start"] is True
    assert atg["is_stop"] is False
    assert atg["amino_acid_code"] == "M"
    assert atg["amino_acid_name"] == "Methionine"
    assert atg["amino_acid_code3"] == "Met"
    assert atg["rna_codon"] == "AUG"
    assert atg["degeneracy"] == 1
    assert atg["synonymous_codons"] == ("ATG",)

    # Non-start codons must have is_start == False
    non_starts = [c for c in get_all_codons() if c["dna_codon"] != "ATG"]
    assert all(c["is_start"] is False for c in non_starts)


def test_amino_acids_count_and_degeneracy():
    amino_acids = get_all_amino_acids()
    assert len(amino_acids) == 20

    # Ensure 1-letter codes are unique
    codes1 = {aa["code_1"] for aa in amino_acids}
    assert len(codes1) == 20

    # Degeneracy sum of all 20 standard amino acids must equal 61 sense codons
    total_sense_codons = sum(aa["degeneracy"] for aa in amino_acids)
    assert total_sense_codons == 61

    # Verify all assigned codons are unique across all amino acids
    all_assigned_codons = [codon for aa in amino_acids for codon in aa["codons"]]
    assert len(all_assigned_codons) == 61
    assert len(set(all_assigned_codons)) == 61


def test_amino_acid_degeneracy_values():
    # 6-fold degenerate amino acids: Leu, Ser, Arg
    six_fold = {aa["code_1"] for aa in get_all_amino_acids() if aa["degeneracy"] == 6}
    assert six_fold == {"L", "S", "R"}

    # 4-fold degenerate amino acids: Ala, Gly, Pro, Thr, Val
    four_fold = {aa["code_1"] for aa in get_all_amino_acids() if aa["degeneracy"] == 4}
    assert four_fold == {"A", "G", "P", "T", "V"}

    # 3-fold degenerate amino acid: Ile
    three_fold = {aa["code_1"] for aa in get_all_amino_acids() if aa["degeneracy"] == 3}
    assert three_fold == {"I"}

    # 2-fold degenerate amino acids: Phe, Tyr, Cys, His, Gln, Asn, Lys, Asp, Glu
    two_fold = {aa["code_1"] for aa in get_all_amino_acids() if aa["degeneracy"] == 2}
    assert two_fold == {"F", "Y", "C", "H", "Q", "N", "K", "D", "E"}

    # 1-fold (unique) degenerate amino acids: Met, Trp
    one_fold = {aa["code_1"] for aa in get_all_amino_acids() if aa["degeneracy"] == 1}
    assert one_fold == {"M", "W"}


def test_cross_validation_with_biopython_standard_genetic_code():
    """Verify 100% agreement with BioPython standard_dna_table."""
    # Biopython standard_dna_table contains mapping for 61 sense codons
    for dna_codon, expected_aa in standard_dna_table.forward_table.items():
        info = get_codon_info(dna_codon)
        assert info is not None
        assert info["amino_acid_code"] == expected_aa

    # Biopython stop codons
    for stop_codon in standard_dna_table.stop_codons:
        info = get_codon_info(stop_codon)
        assert info is not None
        assert info["is_stop"] is True
        assert info["amino_acid_code"] == "*"


def test_codon_info_lookup_variations():
    # Lowercase DNA
    assert get_codon_info("atg")["amino_acid_code"] == "M"
    # RNA notation
    assert get_codon_info("AUG")["amino_acid_code"] == "M"
    assert get_codon_info("aug")["amino_acid_code"] == "M"
    assert get_codon_info("UAA")["is_stop"] is True

    # Invalid inputs
    assert get_codon_info("") is None
    assert get_codon_info("AT") is None
    assert get_codon_info("ATGC") is None
    assert get_codon_info("NNN") is None
    assert get_codon_info("XYZ") is None


def test_amino_acid_info_lookup():
    # By 1-letter code
    by_1 = get_amino_acid_info("M")
    assert by_1 is not None
    assert by_1["name"] == "Methionine"

    # By 3-letter code
    by_3 = get_amino_acid_info("Met")
    assert by_3 is not None
    assert by_3["code_1"] == "M"

    # By full name
    by_name = get_amino_acid_info("Methionine")
    assert by_name is not None
    assert by_name["code_1"] == "M"

    # Case-insensitive
    assert get_amino_acid_info("met")["name"] == "Methionine"
    assert get_amino_acid_info("methionine")["name"] == "Methionine"

    # Invalid lookups
    assert get_amino_acid_info("XYZ") is None
    assert get_amino_acid_info("Stop") is None
    assert get_amino_acid_info("") is None


def test_genetic_code_grid():
    grid = get_genetic_code_grid()
    # 4 rows x 4 columns = 16 cells
    assert len(grid) == 16
    total_codons = 0
    for cell in grid:
        assert cell["base_1"] in ("T", "C", "A", "G")
        assert cell["base_2"] in ("T", "C", "A", "G")
        assert len(cell["codons"]) == 4
        total_codons += len(cell["codons"])

    assert total_codons == 64
