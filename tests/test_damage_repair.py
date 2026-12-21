"""Tests for v0.14.0 M-DAMAGE-REPAIR pure-Python engine and FastAPI endpoints."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from damage import (
    DAMAGE_CATALOG,
    EVIDENCE_TYPE,
    REPAIR_CATALOG,
    run_damage_repair_pipeline,
    simulate_dna_damage,
    simulate_dna_repair,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)

INSULIN_CDS = (
    "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAG"
    "CCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTG"
    "CGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGACCTGCAGGTGGGG"
    "CAGGTGGAGCTGGGCGGGGGCCCTGGTGCAGGCAGCCTGCAGCCCTTGGCCCTGGAGGGGTCCC"
    "TGCAGAAGCGTGGCATTGTGGAACAATGCTGTACCAGCATCTGCTCCCTCTACCAGCTGGAGAA"
    "CTACTGCAACTAG"
)


@pytest.mark.parametrize("damage_type", list(DAMAGE_CATALOG.keys()))
def test_all_damage_types_run_and_tag_provenance(damage_type):
    seq = "ATGGCCAAAAAATTTTTTGGGGGGCCCCCCAACGCGTAGCTAGCTAG"
    res = simulate_dna_damage(seq, damage_type=damage_type, intensity="medium", seed=7)
    assert res["evidence_type"] == "educational_simulation"
    assert res["damage_info"]["id"] == damage_type
    assert len(res["input_sha256"]) == 64
    assert res["lesion_count"] >= 1
    assert "NOT real chemical" in res["disclaimer"]


def test_deterministic_seed_reproducibility():
    r1 = simulate_dna_damage(INSULIN_CDS, damage_type="oxidation", intensity="high", seed=1234)
    r2 = simulate_dna_damage(INSULIN_CDS, damage_type="oxidation", intensity="high", seed=1234)
    assert r1["damaged_sequence"] == r2["damaged_sequence"]
    assert r1["lesions"] == r2["lesions"]
    assert r1["input_sha256"] == r2["input_sha256"]


def test_lesion_site_validity():
    # UV dimer sites must be dipyrimidines
    uv = simulate_dna_damage("ATTTTTCCCTTTAAGG", damage_type="uv_pyrimidine_dimer", intensity="medium", seed=5)
    for les in uv["lesions"]:
        assert les["motif"] in ("TT", "TC", "CT", "CC")

    # Oxidation must target G -> T
    ox = simulate_dna_damage("AAAGGGAAATTTCCC", damage_type="oxidation", intensity="low", seed=1)
    assert ox["lesions"][0]["ref_base"] == "G"
    assert ox["lesions"][0]["alt_base"] == "T"

    # Alkylation must target G -> A
    alk = simulate_dna_damage("AAAGGGAAATTTCCC", damage_type="alkylation", intensity="low", seed=1)
    assert alk["lesions"][0]["ref_base"] == "G"
    assert alk["lesions"][0]["alt_base"] == "A"

    # Deamination must target C -> T or A -> G
    deam = simulate_dna_damage("AAACCCGGGACGTTT", damage_type="deamination", intensity="medium", seed=3)
    for les in deam["lesions"]:
        assert (les["ref_base"], les["alt_base"]) in (("C", "T"), ("A", "G"))

    # Slippage must target homopolymer >=3
    slip = simulate_dna_damage("ATGAAAAAGTCCTAG", damage_type="replication_slippage_indel", intensity="low", seed=2)
    assert slip["lesions"][0]["motif"].startswith("AAA")
    assert slip["lesions"][0]["edit_kind"] in ("insertion", "deletion")


@pytest.mark.parametrize(
    "damage_type,pathway,expected_fidelity",
    [
        ("oxidation", "BER", "restored"),
        ("uv_pyrimidine_dimer", "NER", "restored"),
        ("replication_mismatch", "MMR", "restored"),
        ("dsb", "HR", "restored"),
        ("dsb", "NHEJ", "error_introduced"),
        ("uv_pyrimidine_dimer", "MMR", "unresolved"),
    ],
)
def test_repair_pathways_and_hr_vs_nhej_contrast(damage_type, pathway, expected_fidelity):
    dmg = simulate_dna_damage(INSULIN_CDS, damage_type=damage_type, intensity="low", seed=9)
    rep = simulate_dna_repair(
        dmg["original_sequence"],
        dmg["damaged_sequence"],
        dmg["lesions"],
        pathway=pathway,
        seed=9,
    )
    assert rep["evidence_type"] == EVIDENCE_TYPE
    assert rep["pathway"] == pathway
    assert rep["fidelity_status"] == expected_fidelity
    assert len(rep["timeline"]) == 5
    if expected_fidelity == "restored":
        assert rep["repaired_sequence"] == dmg["original_sequence"]
    if pathway == "NHEJ":
        assert rep["repaired_sequence"] != dmg["original_sequence"]


def test_full_insulin_cds_pipeline():
    res = run_damage_repair_pipeline(
        INSULIN_CDS,
        damage_type="oxidation",
        intensity="medium",
        seed=42,
        repair_pathway="BER",
        genetic_code=1,
    )
    assert res["evidence_type"] == "educational_simulation"
    assert res["damage"]["lesion_count"] == 2
    assert res["unrepaired_consequence"]["changed"] is True
    assert res["repair"]["fidelity_status"] == "restored"
    assert res["final_consequence"]["changed"] is False
    assert "does NOT prove disease causation" in res["context_note"] or "living cells" in res["context_note"]


def test_damage_repair_api_endpoints_and_errors():
    cat = client.get("/api/v1/damage/catalog")
    assert cat.status_code == 200
    cdata = cat.json()
    assert cdata["evidence_type"] == "educational_simulation"
    assert len(cdata["damage_types"]) == len(DAMAGE_CATALOG)
    assert len(cdata["repair_pathways"]) == len(REPAIR_CATALOG)

    sim = client.post(
        "/api/v1/damage/simulate",
        json={"sequence": f">INS_CDS\n{INSULIN_CDS}", "damage_type": "dsb", "intensity": "low", "seed": 11},
    )
    assert sim.status_code == 200
    sdata = sim.json()
    assert sdata["sequence_id"] == "INS_CDS"
    assert sdata["damage"]["lesion_count"] == 1

    rep_hr = client.post(
        "/api/v1/damage/repair",
        json={
            "original_sequence": sdata["damage"]["original_sequence"],
            "damaged_sequence": sdata["damage"]["damaged_sequence"],
            "lesions": sdata["damage"]["lesions"],
            "pathway": "HR",
            "seed": 11,
        },
    )
    assert rep_hr.status_code == 200
    assert rep_hr.json()["repair"]["fidelity_status"] == "restored"

    rep_nhej = client.post(
        "/api/v1/damage/repair",
        json={
            "original_sequence": sdata["damage"]["original_sequence"],
            "damaged_sequence": sdata["damage"]["damaged_sequence"],
            "lesions": sdata["damage"]["lesions"],
            "pathway": "NHEJ",
            "seed": 11,
        },
    )
    assert rep_nhej.status_code == 200
    assert rep_nhej.json()["repair"]["fidelity_status"] == "error_introduced"

    # Error handling: RNA 'U' in DNA input, unknown damage type, out-of-range position
    bad_rna = client.post("/api/v1/damage/simulate", json={"sequence": "AUGGCC"})
    assert bad_rna.status_code == 400
    bad_type = client.post("/api/v1/damage/simulate", json={"sequence": "ATGGCC", "damage_type": "cosmic_magic"})
    assert bad_type.status_code == 400
    bad_pos = client.post("/api/v1/damage/simulate", json={"sequence": "ATGGCC", "positions": [999]})
    assert bad_pos.status_code == 400
    bad_pw = client.post(
        "/api/v1/damage/repair",
        json={"original_sequence": "ATGGCC", "damaged_sequence": "ATGGCC", "lesions": [], "pathway": "MAGIC"},
    )
    assert bad_pw.status_code == 400
