"""Tests for M-BIOLOGY-DEPTH: NCBI genetic codes (1, 2, 11) and API integration."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from mutation.pipeline import analyze_mutation
from protein.genetic_codes import (
    SUPPORTED_GENETIC_CODES,
    get_genetic_code,
    get_start_codons,
    get_stop_codons,
    list_genetic_codes,
    translate_codon_with_table,
    translate_dna_with_table,
)
from protein.translator import codon_table
from rna.pipeline import central_dogma_analysis
from rna.translation import translate_rna

client = TestClient(app)


def test_supported_tables_and_backward_compatibility():
    assert SUPPORTED_GENETIC_CODES == (1, 2, 11)
    tbl1 = get_genetic_code(1)
    assert tbl1.codon_map == codon_table()
    # Table 11 shares identical codon-to-AA mappings with Table 1
    assert get_genetic_code(11).codon_map == codon_table()
    assert "GTG" in get_start_codons(11)
    assert "TTG" in get_start_codons(11)
    assert "TGA" in get_stop_codons(11)
    assert "TGA" not in get_stop_codons(2)
    assert "AGA" in get_stop_codons(2)
    assert "AGG" in get_stop_codons(2)


def test_exact_codon_differences_table_2_vs_table_1():
    # TGA: Stop (1) vs Trp (2)
    assert translate_codon_with_table("TGA", 1) == "*"
    assert translate_codon_with_table("UGA", 2) == "W"
    # ATA: Ile (1) vs Met (2)
    assert translate_codon_with_table("ATA", 1) == "I"
    assert translate_codon_with_table("AUA", 2) == "M"
    # AGA / AGG: Arg (1) vs Stop (2)
    assert translate_codon_with_table("AGA", 1) == "R"
    assert translate_codon_with_table("AGA", 2) == "*"
    assert translate_codon_with_table("AGG", 1) == "R"
    assert translate_codon_with_table("AGG", 2) == "*"
    # Table 11 matches Standard on all four
    for c in ("TGA", "ATA", "AGA", "AGG"):
        assert translate_codon_with_table(c, 11) == translate_codon_with_table(c, 1)


def test_invalid_genetic_code_rejected():
    for bad in (0, 3, 99, True):
        with pytest.raises(ValueError, match="Unsupported genetic code"):
            get_genetic_code(bad)  # type: ignore[arg-type]


def test_rna_pipeline_table_2_reads_through_uga_as_trp():
    # ATG TGA ATA AGA -> Table 1 stops at TGA ("M"); Table 2 translates W, M, stops at AGA ("MWM")
    dna = "ATGTGAAATAGA"
    dna = "ATGTGAATAAGA"
    res1 = central_dogma_analysis(dna, genetic_code=1)
    res2 = central_dogma_analysis(dna, genetic_code=2)

    assert res1["protein_sequence"] == "M"
    assert res1["translation"]["stop_codon"] == "UGA"
    assert res1["provenance"]["genetic_code_id"] == 1

    assert res2["protein_sequence"] == "MWM"
    assert res2["translation"]["stop_codon"] == "AGA"
    assert res2["provenance"]["genetic_code_id"] == 2
    assert res2["codon_track"][1]["amino_acid_code"] == "W"
    assert res2["codon_track"][2]["amino_acid_code"] == "M"
    assert res2["codon_track"][3]["is_stop"] is True

    # translate_rna helper consistency
    assert translate_rna("AUGUGAAUAAGA", genetic_code=2)["protein_sequence"] == "MWM"


def test_mutation_lab_table_2_vs_table_1_consequence():
    # WT: ATG TGG TAA (Met-Trp-*); Mut: c.9G>A -> ATG TGA TAA
    # Under Table 1: TGG->TGA is nonsense (premature stop)!
    # Under Table 2: TGG->TGA is synonymous (both Trp)!
    dna_wt = "ATGTGGTAA"
    r1 = analyze_mutation(
        wt_sequence=dna_wt,
        mode="edit",
        edit_type="substitution",
        edit_position=6,
        alt_bases="A",
        genetic_code=1,
    )
    r2 = analyze_mutation(
        wt_sequence=dna_wt,
        mode="edit",
        edit_type="substitution",
        edit_position=6,
        alt_bases="A",
        genetic_code=2,
    )
    assert r1["consequence"] == "nonsense"
    assert r2["consequence"] == "synonymous"
    assert r2["provenance"]["genetic_code_id"] == 2

    # AGA mutation: ATG GGA TAA -> G->A at pos 4 gives ATG AGA TAA (Arg under 1, Stop under 2)
    r_aga_1 = analyze_mutation(
        wt_sequence="ATGGGATAA",
        mode="edit",
        edit_type="substitution",
        edit_position=4,
        alt_bases="A",
        genetic_code=1,
    )
    r_aga_2 = analyze_mutation(
        wt_sequence="ATGGGATAA",
        mode="edit",
        edit_type="substitution",
        edit_position=4,
        alt_bases="A",
        genetic_code=2,
    )
    assert r_aga_1["consequence"] == "missense"
    assert r_aga_2["consequence"] == "nonsense"


def test_api_genetic_codes_and_endpoints():
    list_resp = client.get("/api/v1/genetic-codes")
    assert list_resp.status_code == 200
    tables = list_resp.json()["tables"]
    assert [t["table_id"] for t in tables] == [1, 2, 11]
    t2 = next(t for t in tables if t["table_id"] == 2)
    assert len(t2["differences_from_standard"]) == 4

    # RNA endpoint with Table 2
    rna_resp = client.post("/api/v1/rna/transcribe", data={"sequence": "ATGTGAATAAGA", "genetic_code": "2"})
    assert rna_resp.status_code == 200
    assert rna_resp.json()["protein_sequence"] == "MWM"

    # Mutation endpoint with Table 2
    mut_resp = client.post(
        "/api/v1/mutation/analyze",
        data={
            "mode": "edit",
            "wt_sequence": "ATGTGGTAA",
            "edit_type": "substitution",
            "edit_position": "6",
            "alt_bases": "A",
            "genetic_code": "2",
        },
    )
    assert mut_resp.status_code == 200
    assert mut_resp.json()["consequence"] == "synonymous"

    # Protein auto-translate with Table 2
    prot_resp = client.post(
        "/api/v1/protein/analyze",
        data={"dna_sequence": "ATGTGAATAAGA", "genetic_code": "2"},
    )
    assert prot_resp.status_code == 200
    assert prot_resp.json()["sequence"] == "MWM"

    # Invalid table ID -> HTTP 400 across all three endpoints
    assert client.post("/api/v1/rna/transcribe", data={"sequence": "ATGAAA", "genetic_code": "99"}).status_code == 400
    assert client.post(
        "/api/v1/mutation/analyze",
        data={"mode": "edit", "wt_sequence": "ATGAAATAA", "edit_type": "substitution", "edit_position": "6", "alt_bases": "G", "genetic_code": "99"},
    ).status_code == 400
    assert client.post("/api/v1/protein/analyze", data={"dna_sequence": "ATGAAA", "genetic_code": "99"}).status_code == 400

    # Metadata helper coverage
    meta = list_genetic_codes()
    assert len(meta) == 3
    assert translate_dna_with_table("ATGTGAATAAGA", genetic_code=2) == "MWM"
