"""Comprehensive tests for v0.20.0 (M-SEQ-LAB-PHYLO)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app
from comparison.phylo import build_phylogenetic_tree
from dna.primers import analyze_primer_pair, design_primer_pairs
from dna.restriction import digest_dna, list_restriction_enzymes

client = TestClient(app)


def test_restriction_catalog_and_known_cuts():
    catalog = list_restriction_enzymes()
    names = {e["name"] for e in catalog}
    assert len(catalog) >= 24
    assert {"EcoRI", "BamHI", "HindIII", "SmaI", "NotI", "HinfI"}.issubset(names)

    # EcoRI: G^AATTC at pos 11 -> cut after G (offset 11 -> fragments 11 + 19 = 30)
    seq = "AAAAAAAAAA" + "GAATTC" + "CCCCCCCCCCCCCC"  # len 30
    lin = digest_dna(seq, enzymes=["EcoRI"], circular=False)
    assert lin["total_cuts"] == 1
    assert sum(lin["fragment_sizes_bp_desc"]) == 30
    assert lin["fragment_count"] == 2
    assert lin["cut_sites"][0]["overhang"] == "5' sticky"
    assert lin["gel_model_tag"] == "conceptual_gel_estimate"

    # Circular with 1 cut -> 1 fragment of full length
    circ = digest_dna(seq, enzymes=["EcoRI"], circular=True)
    assert circ["fragment_count"] == 1
    assert circ["fragment_sizes_bp_desc"] == [30]

    # Origin-spanning EcoRI in circular DNA: ends with GAA, starts with TTC
    wrap_seq = "TTC" + "AAAAAAAAAAAAAAAA" + "GAA"
    circ_wrap = digest_dna(wrap_seq, enzymes=["EcoRI"], circular=True)
    assert circ_wrap["total_cuts"] == 1
    assert circ_wrap["fragment_sizes_bp_desc"] == [len(wrap_seq)]

    # SmaI blunt cut CCC^GGG
    s_out = digest_dna("TTTTTCCCGGGAAAAA", enzymes=["SmaI"])
    assert s_out["cut_sites"][0]["overhang"] == "blunt"
    assert sorted(s_out["fragment_sizes_bp_desc"]) == [8, 8]

    # IUPAC HinfI GANTC matches GAATC and GAGTC
    h_out = digest_dna("AAAGAA" + "TCAAAG" + "AGTCAAA", enzymes=["HinfI"])
    assert h_out["total_cuts"] == 2


def test_primer_analyzer_and_designer():
    tpl = (
        "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGAC"
        "CCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTAC"
        "CTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGAC"
    )
    fwd = "ATGGCCCTGTGGATGCGCCT"  # 20 nt
    rev = "GTCCTCTGCCTCCCGGCGGG"  # revcomp of 3' end of tpl
    out = analyze_primer_pair(fwd, reverse_primer=rev, template=tpl, na_mm=50.0)
    assert out["provenance_tag"] == "heuristic"
    assert out["forward"]["length_nt"] == 20
    assert out["forward"]["gc_percent"] == pytest.approx(65.0)
    assert out["forward"]["tm_salt_adjusted_c"] > 50.0
    assert out["template_binding"]["amplicon_count"] == 1
    assert out["template_binding"]["amplicons"][0]["size_bp"] == len(tpl)

    # Hairpin detection on palindromic stem
    hp = analyze_primer_pair("ACGTGCAAAAGCACGT")
    assert hp["forward"]["hairpin_max_stem_bp"] >= 4

    # Designer returns valid ranked candidates
    designed = design_primer_pairs(tpl, primer_len=20, min_amplicon_bp=60, max_amplicon_bp=180, target_tm_c=60.0)
    assert designed["candidate_count"] >= 1
    assert designed["candidates"][0]["amplicon_size_bp"] >= 60


def test_phylogeny_upgma_nj_and_jc_saturation():
    seqs = [
        {"id": "Human_Demo", "sequence": "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGG"},
        {"id": "Mouse_Demo", "sequence": "ATGGCCCTGTGGATGCGCCTCCTCCCCCTGCTGGCGCTGCTGGCCCTCTGG"},
        {"id": "Dist_Synth", "sequence": "TTTAAGCGTTCAAGGATTACAGTAATGCGTTCAGCTTATCGATAGGCATAA"},
    ]
    upgma = build_phylogenetic_tree(seqs, method="upgma", distance_model="p_distance")
    assert upgma["provenance_tag"] == "lightweight_distance_tree"
    assert upgma["newick"].endswith(";")
    # Human and Mouse must be much closer than either to Dist_Synth
    d = upgma["distance_matrix"]
    assert d[0][1] < d[0][2] and d[0][1] < d[1][2]

    nj = build_phylogenetic_tree(seqs, method="nj", distance_model="p_distance")
    assert nj["method"] == "nj"
    assert nj["newick"].endswith(";")

    # Jukes-Cantor saturation guard (p >= 0.75)
    sat = build_phylogenetic_tree(
        [
            {"id": "A", "sequence": "AAAAAAAAAAAAAAAAAAAA"},
            {"id": "B", "sequence": "TTTTTTTTTTTTTTTTTTTT"},
        ],
        method="nj",
        distance_model="jukes_cantor",
    )
    assert sat["method"] == "upgma"  # fell back for n=2
    assert any("saturation" in w.lower() for w in sat["warnings"])


def test_v20_api_endpoints():
    r1 = client.get("/api/v1/dna/restriction/enzymes")
    assert r1.status_code == 200 and r1.json()["enzyme_count"] >= 24

    r2 = client.post("/api/v1/dna/restriction/digest", json={"sequence": "AAAGAATTCCCGGGAAA", "enzymes": ["EcoRI", "SmaI"]})
    assert r2.status_code == 200 and r2.json()["total_cuts"] == 2

    r3 = client.post("/api/v1/dna/primers/analyze", json={"forward": "ATGGCCCTGTGGATGCGCCT"})
    assert r3.status_code == 200 and r3.json()["forward"]["length_nt"] == 20

    r4 = client.post("/api/v1/dna/primers/design", json={"template": "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTAC"})
    assert r4.status_code == 200 and "candidates" in r4.json()

    r5 = client.post("/api/v1/compare/phylo", json={
        "sequences": [
            {"id": "S1", "sequence": "ATGGCCCTGTGGATGCGCCT"},
            {"id": "S2", "sequence": "ATGGCCCTATGGATGCGCCT"},
            {"id": "S3", "sequence": "TTTAGCGTTCAAGGATTACA"},
        ],
        "method": "upgma",
    })
    assert r5.status_code == 200 and r5.json()["newick"].endswith(";")
