"""Unit and NCBI reference-sequence validation tests for the rna/ package."""

import math
import pytest

from core.sequence import Sequence
from dna.composition import gc_content
from dna.reverse_complement import reverse_complement
from file_io.fasta import read_fasta
from rna import (
    RNASequence,
    align_central_dogma_codons,
    central_dogma_analysis,
    rna_au_content,
    rna_basic_stats,
    rna_gc_au_ratio,
    rna_gc_content,
    rna_nucleotide_counts,
    rna_unambiguous_total,
    transcribe_dna_sequence,
    transcribe_dna_to_rna,
    translate_rna,
    translate_rna_codon,
    validate_rna_sequence,
)


# =========================================================================
# 1. DNA -> RNA Transcription Tests
# =========================================================================


def test_transcribe_coding_strand_basic():
    assert transcribe_dna_to_rna("ATGCCCTAA", strand="coding") == "AUGCCCUAA"


def test_transcribe_template_strand_reverse_complement_then_t_to_u():
    # Standard FASTA 5'->3' template "CAT":
    # reverse complement -> "ATG" (5'->3' coding) -> "AUG" (5'->3' mRNA)
    assert transcribe_dna_to_rna("CAT", strand="template") == "AUG"
    # Longer example: coding = ATGCCCTAA, template (5'->3') = TTAGGGCAT
    assert transcribe_dna_to_rna("TTAGGGCAT", strand="template") == "AUGCCCUAA"


def test_transcribe_lowercase_and_whitespace_normalization():
    assert transcribe_dna_to_rna("  atg ccc\ntaa ", strand="coding") == "AUGCCCUAA"
    assert transcribe_dna_to_rna("tta ggg\ncat", strand="template") == "AUGCCCUAA"


def test_transcribe_preserves_iupac_ambiguity_codes():
    # Coding strand: direct T->U, ambiguity unchanged
    assert transcribe_dna_to_rna("ATGNRYWS", strand="coding") == "AUGNRYWS"
    # Template strand: reverse complement (R<->Y, W<->W, S<->S, N<->N), then T->U
    # rev("ATGNRYWS") = SWYRNGTA -> comp = SWRYNCAT -> T->U = SWRYNCAU
    assert transcribe_dna_to_rna("ATGNRYWS", strand="template") == "SWRYNCAU"


def test_transcribe_empty_string_returns_empty():
    assert transcribe_dna_to_rna("", strand="coding") == ""
    assert transcribe_dna_to_rna("   ", strand="template") == ""


def test_transcribe_invalid_strand_raises():
    with pytest.raises(ValueError, match="Invalid strand"):
        transcribe_dna_to_rna("ATGC", strand="antisense")


def test_transcribe_invalid_characters_raise():
    with pytest.raises(ValueError, match="Invalid DNA character"):
        transcribe_dna_to_rna("AUGC", strand="coding")  # U is invalid in DNA input
    with pytest.raises(ValueError, match="Invalid DNA character"):
        transcribe_dna_to_rna("ATG123", strand="coding")


def test_transcribe_dna_sequence_object_sets_provenance():
    dna = Sequence(id="SEQ1", description="demo", seq="atgttt", source="unit-test")
    mrna = transcribe_dna_sequence(dna, strand="coding")
    assert isinstance(mrna, RNASequence)
    assert mrna.id == "SEQ1_mrna"
    assert mrna.seq == "AUGUUU"
    assert mrna.source == "unit-test"
    assert mrna.provenance == "computed-by-SUTRA"
    assert mrna.metadata["strand_policy"] == "coding"
    assert mrna.metadata["orientation"] == "5'->3'"


# =========================================================================
# 2. RNA Validation Tests
# =========================================================================


def test_validate_rna_valid_case_insensitive():
    res = validate_rna_sequence("aug ccu\naag")
    assert res["is_valid"] is True
    assert res["normalized_seq"] == "AUGCCUAAG"
    assert res["length"] == 9
    assert res["invalid_characters"] == []
    assert res["ambiguous_base_count"] == 0
    assert res["warnings"] == []


def test_validate_rna_iupac_ambiguous_passes_with_warning():
    res = validate_rna_sequence("AUGNRY")
    assert res["is_valid"] is True
    assert res["ambiguous_bases"] == ["N", "R", "Y"]
    assert res["ambiguous_base_count"] == 3
    assert any("ambiguous" in w.lower() for w in res["warnings"])


def test_validate_rna_rejects_dna_thymine_and_invalid_chars():
    res_t = validate_rna_sequence("AUGT")
    assert res_t["is_valid"] is False
    assert "T" in res_t["invalid_characters"]
    assert any("uracil" in e.lower() for e in res_t["errors"])

    res_x = validate_rna_sequence("AUG$1")
    assert res_x["is_valid"] is False
    assert res_x["invalid_characters"] == ["$", "1"]


def test_validate_rna_empty_and_short_sequences():
    res_empty = validate_rna_sequence("   ")
    assert res_empty["is_valid"] is False
    assert res_empty["length"] == 0

    res_short = validate_rna_sequence("AU")
    assert res_short["is_valid"] is True
    assert any("shorter than one codon" in w.lower() for w in res_short["warnings"])


def test_rna_sequence_dataclass_helpers():
    r = RNASequence(id="r1", description="test", seq="augnn")
    assert r.seq == "AUGNN"
    assert len(r) == 5
    assert r.has_ambiguous_bases() is True
    assert r.ambiguous_base_count() == 2
    assert r.is_valid() is True
    assert "r1" in repr(r)


# =========================================================================
# 3. RNA Composition & Statistics Tests
# =========================================================================


def test_rna_composition_standard_sequence():
    # AUGC -> 1 each -> GC=50%, AU=50%, ratio=1.0
    assert rna_nucleotide_counts("augc") == {"A": 1, "U": 1, "G": 1, "C": 1}
    assert rna_unambiguous_total("augc") == 4
    assert rna_gc_content("augc") == pytest.approx(50.0)
    assert rna_au_content("augc") == pytest.approx(50.0)
    assert rna_gc_au_ratio("augc") == pytest.approx(1.0)


def test_rna_composition_excludes_ambiguous_from_denominator():
    # GCNN -> unambiguous total = 2 (G, C) -> GC=100%, AU=0%, ambiguous=2
    stats = rna_basic_stats("GCNN")
    assert stats["length"] == 4
    assert stats["unambiguous_base_count"] == 2
    assert stats["ambiguous_base_count"] == 2
    assert stats["ambiguous_base_percent"] == pytest.approx(50.0)
    assert stats["gc_percent"] == pytest.approx(100.0)
    assert stats["au_percent"] == pytest.approx(0.0)
    assert math.isinf(stats["gc_au_ratio"])


def test_rna_composition_empty_and_all_ambiguous_no_div_zero():
    assert rna_gc_content("") == 0.0
    assert rna_au_content("") == 0.0
    assert rna_gc_au_ratio("") == 0.0
    assert rna_gc_content("NNNN") == 0.0
    assert rna_au_content("NNNN") == 0.0
    assert rna_gc_au_ratio("NNNN") == 0.0


# =========================================================================
# 4. RNA Translation & Codon Alignment Tests
# =========================================================================


def test_translate_rna_codon_standard_stop_ambiguous_and_errors():
    assert translate_rna_codon("AUG") == "M"
    assert translate_rna_codon("uuu") == "F"
    assert translate_rna_codon("UAA") == "*"
    assert translate_rna_codon("UAG") == "*"
    assert translate_rna_codon("UGA") == "*"
    assert translate_rna_codon("AUN") == "X"
    assert translate_rna_codon("NNN") == "X"

    with pytest.raises(ValueError, match="exactly 3"):
        translate_rna_codon("AU")
    with pytest.raises(ValueError, match="Use 'U' instead of 'T'"):
        translate_rna_codon("ATG")


def test_translate_rna_stop_and_partial_codon_policies():
    # AUG (M) CCC (P) UAG (stop) GGG (G) + AU (partial 2 nt)
    seq = "AUGCCCUAGGGGAU"

    res_default = translate_rna(seq, reading_frame=1, include_stop=False, stop_at_first_stop=True)
    assert res_default["protein_sequence"] == "MP"
    assert res_default["amino_acid_length"] == 2
    assert res_default["terminated_at_stop"] is True
    assert res_default["stop_codon"] == "UAG"
    assert res_default["stop_codon_index"] == 3
    assert res_default["partial_codon"] == "AU"
    assert res_default["partial_codon_length"] == 2

    res_incl_stop = translate_rna(seq, reading_frame=1, include_stop=True, stop_at_first_stop=True)
    assert res_incl_stop["protein_sequence"] == "MP*"
    assert res_incl_stop["amino_acid_length"] == 2

    res_full = translate_rna(seq, reading_frame=1, include_stop=False, stop_at_first_stop=False)
    assert res_full["protein_sequence"] == "MP*G"
    assert res_full["amino_acid_length"] == 3
    assert res_full["complete_codons_translated"] == 4


def test_translate_rna_reading_frames_and_invalid_frame():
    # Frame 1: AAU GGC (N G), Frame 2: AUG GCA (M A), Frame 3: UGG CA (W, partial CA)
    seq = "AAUGGCA"
    assert translate_rna(seq, reading_frame=1)["protein_sequence"] == "NG"
    assert translate_rna(seq, reading_frame=2)["protein_sequence"] == "MA"
    res3 = translate_rna(seq, reading_frame=3)
    assert res3["protein_sequence"] == "W"
    assert res3["leading_skipped_bases"] == "AA"
    assert res3["partial_codon"] == "CA"

    with pytest.raises(ValueError, match="Reading frame"):
        translate_rna("AUG", reading_frame=4)


def test_align_central_dogma_codons():
    records = align_central_dogma_codons("ATGGCCNNNTAGGGG", "AUGGCCNNNUAGGGG", reading_frame=1)
    assert len(records) == 5
    assert records[0]["dna_codon"] == "ATG"
    assert records[0]["rna_codon"] == "AUG"
    assert records[0]["amino_acid_code"] == "M"
    assert records[0]["is_start"] is True
    assert records[0]["nt_start"] == 1 and records[0]["nt_end"] == 3

    assert records[2]["is_ambiguous"] is True
    assert records[2]["amino_acid_code"] == "X"

    assert records[3]["is_stop"] is True
    assert records[3]["stop_name"] == "Amber"
    assert records[3]["beyond_stop"] is False

    assert records[4]["beyond_stop"] is True


# =========================================================================
# 5. Known-Answer Validation on Real NCBI Insulin FASTA Files
# =========================================================================


def test_human_insulin_nm_000207_full_and_cds_known_answer():
    """Validated against NCBI GenBank record NM_000207.3 / NP_000198.1."""
    expected_protein = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
        "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
        "YQLENYCN"
    )
    assert len(expected_protein) == 110

    seq = read_fasta("sample_data/insulin_NM_000207.fasta")[0]
    assert seq.id == "NM_000207.3"
    assert seq.length == 465

    # Full mRNA transcription (coding strand)
    full_res = central_dogma_analysis(seq.seq, strand="coding", sequence_id=seq.id, source="insulin_NM_000207.fasta")
    assert len(full_res["mrna_sequence"]) == 465
    assert "T" not in full_res["mrna_sequence"]
    assert full_res["mrna_sequence"].count("U") == seq.seq.count("T")
    assert full_res["rna_stats"]["gc_percent"] == pytest.approx(gc_content(seq), abs=1e-6)
    assert full_res["rna_stats"]["gc_percent"] + full_res["rna_stats"]["au_percent"] == pytest.approx(100.0)

    # Template-strand round-trip produces identical mRNA
    template_dna = reverse_complement(seq.seq)
    tpl_res = central_dogma_analysis(template_dna, strand="template", sequence_id=f"{seq.id}_tpl")
    assert tpl_res["mrna_sequence"] == full_res["mrna_sequence"]
    assert tpl_res["coding_dna_sequence"] == seq.seq

    # Exact CDS slice 60..392 (1-based inclusive, 333 nt = 110 aa + UAG stop)
    cds_res = central_dogma_analysis(
        seq.seq,
        strand="coding",
        sequence_id=seq.id,
        source="insulin_NM_000207.fasta",
        reading_frame=1,
        region_start=60,
        region_end=392,
    )
    assert cds_res["region"]["applied"] is True
    assert cds_res["region"]["length"] == 333
    assert cds_res["protein_sequence"] == expected_protein
    assert cds_res["translation"]["amino_acid_length"] == 110
    assert cds_res["translation"]["terminated_at_stop"] is True
    assert cds_res["translation"]["stop_codon"] == "UAG"
    assert cds_res["translation"]["partial_codon"] == ""
    assert len(cds_res["codon_track"]) == 111
    assert cds_res["codon_track"][0]["rna_codon"] == "AUG"
    assert cds_res["codon_track"][-1]["rna_codon"] == "UAG"

    # Provenance contract
    prov = cds_res["provenance"]
    assert prov["origin_tag"] == "computed-by-SUTRA"
    assert prov["source"] == "insulin_NM_000207.fasta"
    assert prov["strand_policy"] == "coding"
    assert "NCBI Translation Table 1" in prov["genetic_code"]
    assert len(prov["assumptions"]) >= 5
    assert "splicing" in prov["limitations"].lower()


def test_mouse_insulin_nm_008387_cds_known_answer():
    """Validated against NCBI GenBank record NM_008387.5 / NP_032413.1."""
    expected_protein = (
        "MALWMRFLPLLALLFLWESHPTQAFVKQHLCGSHLVEALYLVCG"
        "ERGFFYTPMSRREVEDPQVAQLELGGGPGAGDLQTLALEVAQQKRGIVDQCCTSICSL"
        "YQLENYCN"
    )
    assert len(expected_protein) == 110

    seq = read_fasta("sample_data/mouse_insulin_NM_008387.fasta")[0]
    assert seq.id == "NM_008387.5"
    assert seq.length == 485

    cds_res = central_dogma_analysis(
        seq.seq,
        strand="coding",
        sequence_id=seq.id,
        source="mouse_insulin_NM_008387.fasta",
        region_start=92,
        region_end=424,
    )
    assert cds_res["region"]["length"] == 333
    assert cds_res["protein_sequence"] == expected_protein
    assert cds_res["translation"]["stop_codon"] == "UAG"
    assert cds_res["translation"]["partial_codon"] == ""

    # Template round-trip on the mouse CDS slice itself
    mouse_cds_template = reverse_complement(cds_res["coding_dna_sequence"])
    tpl_cds_res = central_dogma_analysis(mouse_cds_template, strand="template", sequence_id=seq.id)
    assert tpl_cds_res["mrna_sequence"] == cds_res["mrna_sequence"]
    assert tpl_cds_res["protein_sequence"] == expected_protein


def test_central_dogma_region_validation_errors():
    with pytest.raises(ValueError, match="empty"):
        central_dogma_analysis("   ")
    with pytest.raises(ValueError, match=">= 1"):
        central_dogma_analysis("ATGCCC", region_start=0, region_end=6)
    with pytest.raises(ValueError, match="must be <="):
        central_dogma_analysis("ATGCCC", region_start=5, region_end=2)
    with pytest.raises(ValueError, match="exceeds sequence length"):
        central_dogma_analysis("ATGCCC", region_start=1, region_end=20)
