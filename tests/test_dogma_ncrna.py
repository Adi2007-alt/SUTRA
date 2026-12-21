"""Tests for v0.15.0 M-DOGMASIM-NCRNA (replication, splicing, ncRNA)."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from dna.replication import simulate_dna_replication
from rna.ncrna import analyze_ncrna, list_ncrna_catalog, lookup_trna_anticodon
from rna.splicing import analyze_splicing

client = TestClient(app)


def test_replication_strands_okazaki_and_deterministic_errors():
    seq = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGG"
    r0 = simulate_dna_replication(seq, error_rate=0.0, okazaki_size=20, seed=42)
    assert r0["evidence_type"] == "educational_simulation"
    assert r0["leading_daughter_5to3"] == seq
    assert r0["error_count"] == 0
    assert r0["okazaki_fragment_count"] == 3
    covered = sum(f["length"] for f in r0["okazaki_fragments"])
    assert covered == len(seq)

    # Base-pair complementarity check between top 5'->3' and aligned bottom 3'->5'
    pairs = {"A": "T", "T": "A", "G": "C", "C": "G"}
    for t, b in zip(r0["parent_top_5to3"], r0["parent_bottom_3to5"]):
        assert pairs[t] == b

    # Deterministic error injection
    e1 = simulate_dna_replication(seq, error_rate=0.1, okazaki_size=20, seed=7)
    e2 = simulate_dna_replication(seq, error_rate=0.1, okazaki_size=20, seed=7)
    assert e1["errors"] == e2["errors"]
    assert e1["error_count"] >= 1
    assert e1["mmr_handoff"]["recommended_pathway"] == "MMR"
    assert len(e1["timeline"]) == 5


def test_splicing_canonical_motifs_polya_isoforms_and_variant_warning():
    prem = "ATGGCCCTGTGG" + "GTAAGTCCAAACTGGCCAG" + "GCCCCTGCTGGC" + "GTGAGTAAATCCCAG" + "GCTGCTGGCCCTTAG" + "AATAAA"
    sp = analyze_splicing(
        prem,
        exons=[[1, 12], [32, 43], [59, 79]],
        skip_exon_index=2,
        variant_position=13,
        genetic_code=1,
    )
    assert sp["evidence_type"] == "heuristic_motif_scan"
    assert "NOT a spliceosome" in sp["disclaimer"]
    assert all(i["is_canonical_gt_ag"] for i in sp["introns"])
    assert any(p["motif"] == "AATAAA" for p in sp["poly_a_signals"])
    assert sp["isoform_b"] is not None
    assert sp["isoform_diff"]["mrna_length_delta_nt"] == -12
    assert sp["isoform_diff"]["protein_length_delta_aa"] == -4
    assert "GT donor" in sp["splice_variant_warning"]

    # Auto GT..AG scan path
    auto = analyze_splicing(prem)
    assert auto["exon_source"] == "heuristic_motif_scan"
    assert len(auto["exons"]) >= 2


def test_ncrna_hairpin_wobble_and_anticodon_across_codes():
    # Include a canonical stem + G-U wobble stem
    rna_seq = "GGGGCCAAAUUUUGGCCCCGGGUAAACUUUGGGCCC"
    res = analyze_ncrna(rna_seq, anticodon="CAU", genetic_code=1, min_stem=4)
    assert res["evidence_type"] == "heuristic_hairpin_scan"
    assert "not thermodynamic MFE" in res["disclaimer"]
    assert res["hairpin_count"] >= 1
    assert any(h["dot_bracket"].startswith("(") for h in res["hairpin_candidates"])
    assert res["trna_anticodon_lookup"]["matched_mrna_codon_5to3"] == "AUG"
    assert res["trna_anticodon_lookup"]["amino_acid"] == "M"

    # Cross genetic code test: UCA (anticodon UGA -> UCA? Wait: 5'-UGA-3' revcomp = 5'-UCA-3')
    # Better: UGA stop in Table 1 is Trp (W) in Table 2 (Vertebrate Mito)!
    # Anticodon for 5'-UGA-3' is 5'-UCA-3'
    t1 = lookup_trna_anticodon("UCA", genetic_code=1)
    t2 = lookup_trna_anticodon("UCA", genetic_code=2)
    assert t1["matched_mrna_codon_5to3"] == "UGA"
    assert t1["amino_acid"] == "*"
    assert t2["amino_acid"] == "W"

    # Wobble G-U detection check: 5'-GGGGG-AAAA-CCUCC-3' pairs G-C, G-C, G-U (wobble), G-C, G-C
    wob = analyze_ncrna("GGGGGAAAACCUCC", min_stem=4)
    assert any(h["wobble_gu_pairs"] >= 1 for h in wob["hairpin_candidates"])
    assert len(list_ncrna_catalog()) == 7


def test_dogma_ncrna_api_endpoints():
    r_rep = client.post(
        "/api/v1/dna/replicate",
        json={"sequence": "ATGGCCCTGTGGATGCGCCTCCTG", "error_rate": 0.05, "seed": 3, "okazaki_size": 10},
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["okazaki_fragment_count"] == 3

    r_sp = client.post(
        "/api/v1/rna/splice",
        json={"sequence": "ATGGCCCTGTGG" + "GTAAGTCCAAACTGGCCAG" + "GCCCCTGCTGGC" + "AATAAA"},
    )
    assert r_sp.status_code == 200
    assert "poly_a_signals" in r_sp.json()

    r_cat = client.get("/api/v1/rna/ncrna/catalog")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["items"]) == 7

    r_nc = client.post(
        "/api/v1/rna/ncrna/analyze",
        json={"sequence": "GGGGCCAAAUUUUGGCCCC", "anticodon": "CAU", "genetic_code": 1},
    )
    assert r_nc.status_code == 200
    assert r_nc.json()["trna_anticodon_lookup"]["amino_acid"] == "M"

    # Error handling
    assert client.post("/api/v1/dna/replicate", json={"sequence": "ATG", "error_rate": 0.9}).status_code == 400
    assert client.post("/api/v1/rna/ncrna/analyze", json={"sequence": "12345"}).status_code == 400
