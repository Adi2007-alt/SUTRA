"""Tests for v1.1.0: DNA Motif Lab, Protein Heuristic Motifs/TM, and 3D Ligand Contacts."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from api.main import app
from dna.motifs import get_dna_motif_presets, scan_cpg_islands, scan_dna_motifs, scan_tandem_repeats
from protein.motifs import get_protein_motif_presets, scan_protein_motifs
from structure.contacts import compute_structure_contacts

client = TestClient(app)


def test_dna_motif_iupac_and_both_strands_known_answer():
    # Forward TATAWAW at 1..7 ("TATAAAA"), reverse complement of "TATAAAA" is "TTTTATA" at 15..21
    seq = "TATAAAAGGGGGGGTTTTATA"
    res = scan_dna_motifs(seq, preset_ids=["tata_box"], include_reverse_strand=True, include_cpg=False, include_repeats=False)
    assert res["evidence_type"] == "curated_educational"
    fwd = [h for h in res["hits"] if h["strand"] == "+"]
    rev = [h for h in res["hits"] if h["strand"] == "-"]
    assert any(h["start"] == 1 and h["end"] == 7 and h["matched_sequence"] == "TATAAAA" for h in fwd)
    assert any(h["start"] == 15 and h["end"] == 21 for h in rev)


def test_dna_motif_redos_guard_rejects_nested_and_unbounded():
    for bad in ("(A+)+", "(AC*)*", "A{5,}", "A{1,999}", "(?=ATG)ATG", r"(A)\1"):
        with pytest.raises(ValueError):
            scan_dna_motifs("ACGTACGTACGT", pattern=bad, mode="regex", include_cpg=False, include_repeats=False)

    # Valid bounded regex works cleanly
    ok = scan_dna_motifs("ATGAAAGGGTAG", pattern=r"ATG[ACGT]{3,9}TAG", mode="regex", include_cpg=False, include_repeats=False)
    assert ok["hit_count"] == 1
    assert ok["hits"][0]["start"] == 1
    assert ok["hits"][0]["end"] == 12


def test_dna_cpg_island_and_tandem_repeats():
    # Pure CG dinucleotide repeat of length 220 -> GC 100%, Obs/Exp ~ 2.0
    cpg_seq = "CG" * 110
    islands = scan_cpg_islands(cpg_seq, window_size=200)
    assert len(islands) == 1
    assert islands[0]["method"] == "gardiner_garden_style_heuristic"
    assert islands[0]["gc_percent"] == 100.0
    assert islands[0]["obs_exp_cpg"] >= 0.6

    rep_seq = "TTTTTT" + "ATG" * 4 + "CCCC" + "CACA" * 3
    reps = scan_tandem_repeats(rep_seq, min_homopolymer=5, min_repeat_units=3)
    types = {r["type"] for r in reps}
    assert "homopolymer" in types
    assert "str_3mer" in types
    assert "str_2mer" in types


def test_protein_motifs_prosite_and_tm_window():
    # Contains: signal/TM stretch (22 x L/I/V), N-glyc (NATA), RGD, P-loop (AGAAAGKT), C2H2 ZF
    tm = "LILILVLILILVLILILVLILI"
    seq = tm + "NATA" + "RGD" + "AGAAAGKT" + "CAACKKLFQQQQQQQQHTTTTH"
    res = scan_protein_motifs(seq)
    assert "heuristic_pattern_match" in res["evidence_type"]
    assert res["tm_method"] == "heuristic_window_not_TMHMM"
    hit_ids = {h["preset_id"] for h in res["hits"]}
    assert {"n_glycosylation", "rgd", "p_loop", "zinc_finger_c2h2"}.issubset(hit_ids)
    assert len(res["putative_tm_windows"]) >= 1
    assert res["signal_region_hint"]["detected"] is True
    assert res["signal_region_hint"]["evidence_type"] == "heuristic_signal_hint_not_SignalP"


def test_structure_contacts_exact_euclidean_and_cutoff_guard():
    # Minimal PDB with ZN at origin (0,0,0), HIS NE2 at (3,0,0) [dist 3.000], ALA CB at (0,4,0) [dist 4.000], GLY CA at (10,0,0) [outside]
    pdb = "\n".join([
        "ATOM      1  NE2 HIS A  10       3.000   0.000   0.000  1.00 10.00           N",
        "ATOM      2  CB  ALA A  11       0.000   4.000   0.000  1.00 10.00           C",
        "ATOM      3  CA  GLY B  20      10.000   0.000   0.000  1.00 10.00           C",
        "ATOM      4  H   GLY A  10       0.500   0.000   0.000  1.00 10.00           H",
        "HETATM    5 ZN    ZN Z   1       0.000   0.000   0.000  1.00 10.00          ZN",
        "END",
    ])
    res = compute_structure_contacts(pdb, target_resname="ZN", target_chain="Z", target_resseq=1, cutoff_angstrom=4.5)
    assert res["evidence_type"] == "geometric_contact_estimate"
    # Hydrogen excluded, GLY at 10 Å excluded
    assert res["contacting_residue_count"] == 2
    dists = {r["resname"]: r["min_distance_angstrom"] for r in res["contacting_residues"]}
    assert math.isclose(dists["HIS"], 3.0, abs_tol=1e-3)
    assert math.isclose(dists["ALA"], 4.0, abs_tol=1e-3)
    assert res["distance_stats"]["min"] == 3.0
    assert res["distance_stats"]["max"] == 4.0

    # Invalid cutoff raises ValueError
    with pytest.raises(ValueError):
        compute_structure_contacts(pdb, target_resname="ZN", cutoff_angstrom=0.5)
    with pytest.raises(ValueError):
        compute_structure_contacts(pdb, target_resname="ZN", cutoff_angstrom=12.0)


def test_v110_api_endpoints_and_cache_headers():
    # Cached immutable preset catalogs
    for ep in ("/api/v1/dna/motifs/presets", "/api/v1/protein/motifs/presets"):
        r = client.get(ep)
        assert r.status_code == 200
        assert "max-age=3600" in r.headers.get("cache-control", "")
        assert r.json()["preset_count"] >= 5

    r_dna = client.post(
        "/api/v1/dna/motifs/scan",
        json={"sequence": "TATAAAACCATGGGAATAAA", "preset_ids": ["tata_box", "kozak", "poly_a_canonical"]},
    )
    assert r_dna.status_code == 200
    assert r_dna.json()["hit_count"] >= 3

    # ReDoS guard over HTTP returns 400
    r_bad = client.post(
        "/api/v1/dna/motifs/scan",
        json={"sequence": "ACGTACGT", "pattern": "(A+)+", "mode": "regex"},
    )
    assert r_bad.status_code == 400

    r_prot = client.post(
        "/api/v1/protein/motifs/scan",
        json={"sequence": "M" + "L" * 20 + "RGDSK"},
    )
    assert r_prot.status_code == 200
    assert any(h["preset_id"] == "rgd" for h in r_prot.json()["hits"])

    # Invalid contact cutoff -> HTTP 400
    pdb = (
        "ATOM      1  NE2 HIS A  10       3.000   0.000   0.000  1.00 10.00           N\n"
        "HETATM    2 ZN    ZN Z   1       0.000   0.000   0.000  1.00 10.00          ZN\n"
    )
    r_c_bad = client.post(
        "/api/v1/structure/contacts",
        json={"structure_text": pdb, "target_resname": "ZN", "cutoff_angstrom": 9.9},
    )
    assert r_c_bad.status_code == 400

    r_c_ok = client.post(
        "/api/v1/structure/contacts",
        json={"structure_text": pdb, "target_resname": "ZN", "cutoff_angstrom": 4.0},
    )
    assert r_c_ok.status_code == 200
    assert r_c_ok.json()["contacting_residue_count"] == 1
