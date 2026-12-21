"""Unit and biological validation tests for protein.chemistry and protein.properties."""

import pytest

from file_io.fasta import read_fasta
from protein.chemistry import (
    AMINO_ACID_CHEMISTRY,
    SIDE_CHAIN_CLASSES,
    WATER_AVERAGE_MASS,
    get_residue_chemistry,
    get_residue_display_info,
)
from protein.properties import (
    analyze_protein_properties,
    calculate_extinction_coefficient,
    calculate_hydropathy_profile,
    calculate_isoelectric_point,
    calculate_molecular_weight,
    net_charge_at_ph,
    validate_protein_sequence,
)
from protein.translator import translate


class TestChemistryReference:
    def test_twenty_standard_amino_acids_present(self):
        assert len(AMINO_ACID_CHEMISTRY) == 20
        for code, aa in AMINO_ACID_CHEMISTRY.items():
            assert len(code) == 1
            assert aa.code_1 == code
            assert len(aa.code_3) == 3
            assert aa.name
            assert aa.formula_free.startswith("C")
            assert aa.formula_residue.startswith("C")
            assert aa.avg_residue_mass > 50.0
            assert aa.monoisotopic_residue_mass > 50.0
            assert aa.side_chain_class in SIDE_CHAIN_CLASSES
            assert -4.6 <= aa.hydropathy <= 4.6

    def test_lookup_helpers(self):
        assert get_residue_chemistry("w").code_3 == "Trp"
        assert get_residue_chemistry("Z") is None
        assert get_residue_display_info("X")["code_3"] == "Xaa"
        assert get_residue_display_info("b")["side_chain_class"] == "ambiguous"
        assert get_residue_display_info("?") is None


class TestValidation:
    def test_lowercase_and_whitespace_and_trailing_stop(self):
        res = validate_protein_sequence("  malw*\n")
        assert res["sequence"] == "MALW"
        assert res["length"] == 4
        assert res["stop_stripped"] is True
        assert res["has_ambiguous"] is False

    def test_ambiguous_allowed_by_default(self):
        res = validate_protein_sequence("ACXBGZ"[:3] + "BZUO")
        assert res["has_ambiguous"] is True
        assert res["ambiguous_counts"]["X"] == 1
        assert res["ambiguous_counts"]["B"] == 1
        assert res["ambiguous_counts"]["Z"] == 1
        assert res["ambiguous_counts"]["U"] == 1
        assert res["ambiguous_counts"]["O"] == 1

    def test_ambiguous_disallowed_raises(self):
        with pytest.raises(ValueError, match="Invalid protein character"):
            validate_protein_sequence("ACXD", allow_ambiguous=False)

    def test_invalid_characters_and_empty_raise(self):
        with pytest.raises(ValueError, match="empty"):
            validate_protein_sequence("   ")
        with pytest.raises(ValueError, match="empty"):
            validate_protein_sequence("*")
        with pytest.raises(ValueError, match="Internal"):
            validate_protein_sequence("AC*DE")
        with pytest.raises(ValueError, match="Invalid protein character"):
            validate_protein_sequence("AC12DE")


class TestCalculations:
    def test_molecular_weight_single_residue_and_water_loss(self):
        # Single glycine residue + terminal H2O == free glycine (~75.067 Da)
        mw_g = calculate_molecular_weight("G")
        expected_g = AMINO_ACID_CHEMISTRY["G"].avg_residue_mass + WATER_AVERAGE_MASS
        assert mw_g["average_da"] == pytest.approx(expected_g, abs=0.01)

        # Dipeptide GG loses 1 water molecule relative to 2 free glycines
        mw_gg = calculate_molecular_weight("GG")
        expected_gg = 2 * AMINO_ACID_CHEMISTRY["G"].avg_residue_mass + WATER_AVERAGE_MASS
        assert mw_gg["average_da"] == pytest.approx(expected_gg, abs=0.01)

    def test_molecular_weight_excludes_unknown_x(self):
        mw_clean = calculate_molecular_weight("ACDE")
        mw_with_x = calculate_molecular_weight("ACXXDE")
        assert mw_with_x["average_da"] == mw_clean["average_da"]
        assert mw_with_x["excluded_unknown_count"] == 2
        assert mw_with_x["included_residue_count"] == 4

    def test_acidic_vs_basic_peptide_pi_and_charge(self):
        pi_acidic = calculate_isoelectric_point("DDDDDDDD")
        pi_basic = calculate_isoelectric_point("RRRRRRRR")
        assert pi_acidic < 4.0
        assert pi_basic > 11.0
        assert net_charge_at_ph("DDDDDDDD", 7.4) < -7.0
        assert net_charge_at_ph("RRRRRRRR", 7.4) > 7.0

    def test_short_sequence_hydropathy_window(self):
        hydro = calculate_hydropathy_profile("AIL", window_size=9)
        assert hydro["window_requested"] == 9
        assert hydro["window_effective"] == 3
        assert len(hydro["profile"]) == 1
        expected = (1.8 + 4.5 + 3.8) / 3.0
        assert hydro["gravy"] == pytest.approx(expected, abs=1e-4)

    def test_extinction_coefficient_pace(self):
        # 2 W, 3 Y, 5 C -> max 2 disulfide bonds
        ext = calculate_extinction_coefficient("WWYYYCCCCC", 1500.0)
        assert ext["reduced_m_inv_cm_inv"] == 2 * 5500 + 3 * 1490
        assert ext["oxidized_m_inv_cm_inv"] == 2 * 5500 + 3 * 1490 + 2 * 125
        assert ext["max_disulfide_bonds"] == 2

    def test_invalid_parameters_raise(self):
        with pytest.raises(ValueError, match="window_size"):
            analyze_protein_properties("ACDE", window_size=0)
        with pytest.raises(ValueError, match="ph"):
            analyze_protein_properties("ACDE", ph=15.0)


class TestHumanPreproinsulinValidation:
    def test_human_preproinsulin_np_000198(self):
        human_mrna = read_fasta("sample_data/insulin_NM_000207.fasta")[0]
        cds = human_mrna.seq[59:392]  # 1-based 60..392 inclusive
        protein = translate(cds)

        res = analyze_protein_properties(
            protein,
            sequence_id="NP_000198.1",
            source="sample_data/insulin_NM_000207.fasta CDS 60..392",
            window_size=9,
            ph=7.4,
        )

        # Exact biological ground truth for human preproinsulin
        assert res["length"] == 110
        assert res["standard_residue_count"] == 110
        assert res["aa_counts"]["C"] == 6
        assert res["extinction_coefficient"]["max_disulfide_bonds"] == 3

        # Expected MW ~ 11.98 kDa
        assert 11.95 <= res["molecular_weight"]["average_kda"] <= 12.01
        assert 11950 <= res["molecular_weight"]["average_da"] <= 12010

        # Deterministic pI and GRAVY
        assert res["isoelectric_point"] == pytest.approx(5.007, abs=0.05)
        assert res["gravy"] == pytest.approx(0.1927, abs=0.005)
        assert res["aromaticity"] == pytest.approx(9 / 110, abs=0.001)
        assert res["extinction_coefficient"]["reduced_m_inv_cm_inv"] == 16960
        assert res["extinction_coefficient"]["oxidized_m_inv_cm_inv"] == 17335

        # Class breakdown sums to exact sequence length
        assert sum(item["count"] for item in res["class_breakdown"]) == 110
        # Hydropathy profile length for 110 aa, window=9 -> 102 points
        assert len(res["hydropathy"]["profile"]) == 102
        # Provenance metadata populated
        assert "assumptions" in res["provenance"]
        assert len(res["provenance"]["assumptions"]) >= 5
