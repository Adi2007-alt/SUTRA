"""Unit and NCBI insulin known-answer tests for the mutation/ package."""

import pytest

from dna.reverse_complement import reverse_complement
from file_io.fasta import read_fasta
from mutation import analyze_mutation, apply_dna_edit


# =========================================================================
# 1. Edit Application Tests
# =========================================================================


def test_apply_dna_edit_substitution_insertion_deletion():
    mut_sub, spec_sub = apply_dna_edit("ATGGCC", "substitution", 5, alt_bases="A", ref_bases="C")
    assert mut_sub == "ATGGAC"
    assert spec_sub.ref_bases == "C"
    assert spec_sub.alt_bases == "A"

    mut_ins, spec_ins = apply_dna_edit("ATGGCC", "insertion", 4, alt_bases="TTT")
    assert mut_ins == "ATGTTTGCC"
    assert spec_ins.position == 4

    mut_ins_end, _ = apply_dna_edit("ATGGCC", "insertion", 7, alt_bases="TAG")
    assert mut_ins_end == "ATGGCCTAG"

    mut_del, spec_del = apply_dna_edit("ATGGCC", "deletion", 4, delete_length=3, ref_bases="GCC")
    assert mut_del == "ATG"
    assert spec_del.delete_length == 3


def test_apply_dna_edit_validation_errors():
    with pytest.raises(ValueError, match="Invalid edit_type"):
        apply_dna_edit("ATGGCC", "duplication", 1, alt_bases="A")
    with pytest.raises(ValueError, match="out of bounds"):
        apply_dna_edit("ATGGCC", "substitution", 7, alt_bases="A")
    with pytest.raises(ValueError, match="out of bounds"):
        apply_dna_edit("ATGGCC", "insertion", 8, alt_bases="A")
    with pytest.raises(ValueError, match="Reference base mismatch"):
        apply_dna_edit("ATGGCC", "substitution", 1, alt_bases="G", ref_bases="C")
    with pytest.raises(ValueError, match="empty"):
        apply_dna_edit("ATG", "deletion", 1, delete_length=3)
    with pytest.raises(ValueError, match="Invalid DNA character"):
        apply_dna_edit("ATGGCC", "substitution", 1, alt_bases="U")


# =========================================================================
# 2. All Molecular Consequence Classes
# =========================================================================


def test_consequence_no_change():
    res = analyze_mutation("ATGGCCCTATAG", mode="pair", mut_sequence="atggccctatag")
    assert res["consequence"] == "no_change"
    assert res["dna_notation"] == "c.="
    assert res["protein_notation"] == "p.="
    assert res["length_delta_nt"] == 0
    assert res["length_delta_aa"] == 0


def test_consequence_synonymous():
    # GGC (Gly) -> GGT (Gly) at codon 2
    res = analyze_mutation("ATGGGCCCTTAG", mode="edit", edit_type="substitution", edit_position=6, alt_bases="T")
    assert res["consequence"] == "synonymous"
    assert res["dna_notation"] == "c.6C>T"
    assert res["protein_notation"] == "p.Gly2="
    assert res["wildtype"]["protein"] == res["mutant"]["protein"]


def test_consequence_synonymous_stop():
    # TAA -> TAG (both Stop)
    res = analyze_mutation("ATGGGGTAA", mode="edit", edit_type="substitution", edit_position=9, alt_bases="G")
    assert res["consequence"] == "synonymous"
    assert res["protein_notation"] == "p.Ter3="


def test_consequence_missense_with_property_change():
    # GAA (Glu, acidic) -> AAA (Lys, basic) at codon 2
    res = analyze_mutation("ATGGAATAG", mode="edit", edit_type="substitution", edit_position=4, alt_bases="A")
    assert res["consequence"] == "missense"
    assert res["dna_notation"] == "c.4G>A"
    assert res["protein_notation"] == "p.Glu2Lys"
    prop = res["property_change"]
    assert prop is not None
    assert prop["changed"] is True
    assert prop["wt_simple_class"] == "acidic (-)"
    assert prop["mut_simple_class"] == "basic (+)"


def test_consequence_nonsense():
    # CAG (Gln) -> TAG (Stop) at codon 2
    res = analyze_mutation("ATGCAGGGGTAG", mode="edit", edit_type="substitution", edit_position=4, alt_bases="T")
    assert res["consequence"] == "nonsense"
    assert res["dna_notation"] == "c.4C>T"
    assert res["protein_notation"] == "p.Gln2*"
    assert res["flags"]["introduces_premature_stop"] is True
    assert res["length_delta_aa"] == -2


def test_consequence_start_loss():
    # ATG -> GTG at codon 1
    res = analyze_mutation("ATGGCCCTATAG", mode="edit", edit_type="substitution", edit_position=1, alt_bases="G")
    assert res["consequence"] == "start_loss"
    assert res["dna_notation"] == "c.1A>G"
    assert res["protein_notation"] == "p.Met1Val"
    assert res["flags"]["affects_start_codon"] is True


def test_consequence_stop_loss_readthrough():
    # TAG -> CAG at terminal codon 3, extending into downstream sense codon GGG
    res = analyze_mutation("ATGGCCTAGGGG", mode="edit", edit_type="substitution", edit_position=7, alt_bases="C")
    assert res["consequence"] == "stop_loss"
    assert res["dna_notation"] == "c.7T>C"
    assert res["protein_notation"] == "p.Ter3Gln"
    assert res["flags"]["affects_stop_codon"] is True
    assert res["mutant"]["protein"] == "MAQG"
    assert res["length_delta_aa"] == 2


def test_consequence_in_frame_insertion_and_deletion():
    # Insert GGC (Gly) before codon 2 (position 4)
    res_ins = analyze_mutation("ATGGCCTAG", mode="edit", edit_type="insertion", edit_position=4, alt_bases="GGC")
    assert res_ins["consequence"] == "in_frame_insertion"
    assert res_ins["dna_notation"] == "c.3_4insGGC"
    assert res_ins["protein_notation"] == "p.Met1_Ala2insGly"
    assert res_ins["mutant"]["protein"] == "MGA"
    assert res_ins["length_delta_nt"] == 3
    assert res_ins["length_delta_aa"] == 1

    # Delete GCC (Ala) at positions 4..6
    res_del = analyze_mutation("ATGGCCTTTTAA", mode="edit", edit_type="deletion", edit_position=4, delete_length=3)
    assert res_del["consequence"] == "in_frame_deletion"
    assert res_del["dna_notation"] == "c.4_6del"
    assert res_del["protein_notation"] == "p.Ala2del"
    assert res_del["mutant"]["protein"] == "MF"
    assert res_del["length_delta_nt"] == -3
    assert res_del["length_delta_aa"] == -1


def test_consequence_frameshift_insertion_and_deletion():
    # Insert 1 bp 'A' before position 4 -> ATG AGG GGA -> shifts frame
    res_fs_ins = analyze_mutation("ATGGGGGAGTAG", mode="edit", edit_type="insertion", edit_position=4, alt_bases="A")
    assert res_fs_ins["consequence"] == "frameshift"
    assert res_fs_ins["length_delta_nt"] == 1
    assert res_fs_ins["protein_notation"] == "p.Gly2fs"
    assert res_fs_ins["frameshift_info"] is not None

    # Delete 1 bp 'G' at position 4 -> creates stop codon early
    res_fs_del = analyze_mutation("ATGGCCTAG", mode="edit", edit_type="deletion", edit_position=4, delete_length=1)
    assert res_fs_del["consequence"] == "frameshift"
    assert res_fs_del["length_delta_nt"] == -1
    assert res_fs_del["protein_notation"] == "p.Ala2fs"


def test_consequence_ambiguous_iupac_base():
    res = analyze_mutation("ATGGCCTAG", mode="edit", edit_type="substitution", edit_position=6, alt_bases="N")
    assert res["consequence"] == "ambiguous_or_indeterminate"
    assert "Xaa" in res["protein_notation"]
    assert any("ambiguous" in w.lower() for w in res["warnings"])


def test_template_strand_and_lowercase():
    # coding WT = ATGGCCTAG; template (5'->3') = CTAGGCCAT
    wt_tpl = reverse_complement("ATGGCCTAG")
    mut_tpl = reverse_complement("ATGGACTAG")  # c.5C>A (Ala2Asp)
    res = analyze_mutation(wt_tpl, mode="pair", mut_sequence=mut_tpl.lower(), strand="template")
    assert res["consequence"] == "missense"
    assert res["dna_notation"] == "c.5C>A"
    assert res["protein_notation"] == "p.Ala2Asp"
    assert res["provenance"]["strand_policy"] == "template"


def test_invalid_inputs_raise_value_error():
    with pytest.raises(ValueError, match="Invalid mode"):
        analyze_mutation("ATGGCC", mode="unknown")
    with pytest.raises(ValueError, match="empty"):
        analyze_mutation("   ", mode="edit", edit_type="substitution", edit_position=1, alt_bases="A")
    with pytest.raises(ValueError, match="Invalid strand"):
        analyze_mutation("ATGGCC", mode="edit", strand="bad", edit_type="substitution", edit_position=1, alt_bases="A")
    with pytest.raises(ValueError, match="Reading frame"):
        analyze_mutation("ATGGCC", mode="edit", reading_frame=4, edit_type="substitution", edit_position=1, alt_bases="A")
    with pytest.raises(ValueError, match="exceeds wildtype"):
        analyze_mutation("ATGGCC", mode="edit", region_start=1, region_end=99, edit_type="substitution", edit_position=1, alt_bases="A")


# =========================================================================
# 3. Real Human Insulin (NM_000207.3 / NP_000198.1) Known-Answer Validation
# =========================================================================


def _load_human_insulin() -> str:
    return read_fasta("sample_data/insulin_NM_000207.fasta")[0].seq


EXPECTED_INS_PROTEIN = (
    "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
    "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
    "YQLENYCN"
)


def test_human_insulin_missense_c5_c_to_a():
    seq = _load_human_insulin()
    # Codon 2 GCC (Ala) -> GAC (Asp) at CDS pos 5
    res = analyze_mutation(
        seq,
        mode="edit",
        region_start=60,
        region_end=392,
        wt_sequence_id="NM_000207.3",
        source="insulin_NM_000207.fasta",
        edit_type="substitution",
        edit_position=5,
        ref_bases="C",
        alt_bases="A",
    )
    assert res["wildtype"]["protein"] == EXPECTED_INS_PROTEIN
    assert res["mutant"]["protein"] == "M" + "D" + EXPECTED_INS_PROTEIN[2:]
    assert res["consequence"] == "missense"
    assert res["dna_notation"] == "c.5C>A"
    assert res["protein_notation"] == "p.Ala2Asp"
    assert res["property_change"]["wt_simple_class"] == "nonpolar"
    assert res["property_change"]["mut_simple_class"] == "acidic (-)"
    assert res["provenance"]["origin_tag"] == "computed-by-SUTRA"
    assert "NOT a clinical variant classification" in res["provenance"]["disclaimer"]


def test_human_insulin_nonsense_q28_stop():
    seq = _load_human_insulin()
    # Codon 28 CAA (Gln) -> TAA (Stop) at CDS pos 82
    res = analyze_mutation(
        seq,
        mode="edit",
        region_start=60,
        region_end=392,
        wt_sequence_id="NM_000207.3",
        edit_type="substitution",
        edit_position=82,
        ref_bases="C",
        alt_bases="T",
    )
    assert res["consequence"] == "nonsense"
    assert res["dna_notation"] == "c.82C>T"
    assert res["protein_notation"] == "p.Gln28*"
    assert res["mutant"]["protein"] == EXPECTED_INS_PROTEIN[:27]
    assert res["mutant"]["protein_length_aa"] == 27
    assert res["length_delta_aa"] == 27 - 110


def test_human_insulin_in_frame_3bp_deletion():
    seq = _load_human_insulin()
    # Delete codon 2 GCC (CDS 4..6)
    res = analyze_mutation(
        seq,
        mode="edit",
        region_start=60,
        region_end=392,
        wt_sequence_id="NM_000207.3",
        edit_type="deletion",
        edit_position=4,
        ref_bases="GCC",
    )
    assert res["consequence"] == "in_frame_deletion"
    assert res["dna_notation"] == "c.4_6del"
    assert res["protein_notation"] == "p.Ala2del"
    assert res["mutant"]["protein"] == EXPECTED_INS_PROTEIN[0] + EXPECTED_INS_PROTEIN[2:]
    assert res["mutant"]["protein_length_aa"] == 109
    assert res["length_delta_aa"] == -1


def test_human_insulin_1bp_frameshift_insertion():
    seq = _load_human_insulin()
    # Insert 'A' before CDS pos 4 -> premature UGA stop at mutant codon 20
    res = analyze_mutation(
        seq,
        mode="edit",
        region_start=60,
        region_end=392,
        wt_sequence_id="NM_000207.3",
        edit_type="insertion",
        edit_position=4,
        alt_bases="A",
    )
    assert res["consequence"] == "frameshift"
    assert res["dna_notation"] == "c.3_4insA"
    assert res["protein_notation"] == "p.Ala2fs"
    assert res["mutant"]["protein"] == "MSPVDAPPAPAGAAGPLGT"
    assert res["mutant"]["protein_length_aa"] == 19
    assert res["length_delta_aa"] == 19 - 110
    assert res["frameshift_info"]["premature_stop_detected"] is True
    assert res["frameshift_info"]["mut_stop_codon"] == "UGA"
    assert res["frameshift_info"]["mut_stop_codon_index"] == 20
