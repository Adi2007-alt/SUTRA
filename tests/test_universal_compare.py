"""Tests for the unified Universal Compare engine and API endpoints (M-UNIVERSAL-COMPARE)."""

import hashlib
import math
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api.main import app
from comparison.universal import MAX_UNIVERSAL_INPUT_BYTES, compare_universal
from databases.store import DataStore

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_data"
client = TestClient(app)


def _transform_pdb_coords(raw_pdb: str, rot_matrix: np.ndarray, translation: np.ndarray) -> str:
    out = []
    for ln in raw_pdb.splitlines():
        if ln.startswith(("ATOM  ", "HETATM")) and len(ln) >= 54:
            xyz = np.array([float(ln[30:38]), float(ln[38:46]), float(ln[46:54])], dtype=np.float64)
            new_xyz = xyz @ rot_matrix.T + translation
            out.append(f"{ln[:30]}{new_xyz[0]:8.3f}{new_xyz[1]:8.3f}{new_xyz[2]:8.3f}{ln[54:]}")
        else:
            out.append(ln)
    return "\n".join(out) + "\n"


def _assert_envelope(res: dict, expected_type: str):
    assert res["schema_version"] == 1
    assert res["entity_type"] == expected_type
    assert "method" in res and res["method"]
    assert "inputs" in res and "a" in res["inputs"] and "b" in res["inputs"]
    for side in ("a", "b"):
        assert len(res["inputs"][side]["sha256"]) == 64
        assert "id" in res["inputs"][side]
        assert "length_or_size" in res["inputs"][side]
    assert "summary_deltas" in res
    assert "shared" in res
    assert "differences" in res
    assert "alignment_or_mapping" in res
    assert isinstance(res["assumptions"], list) and len(res["assumptions"]) > 0
    assert isinstance(res["limitations"], str) and res["limitations"]
    assert res["provenance"]["source_type"] == "computed"
    assert res["provenance"]["sutra_version"]
    assert res["provenance"]["computed_at_utc"]


def test_dna_human_vs_mouse_insulin():
    human = (SAMPLE_DIR / "insulin_NM_000207.fasta").read_text(encoding="utf-8")
    mouse = (SAMPLE_DIR / "mouse_insulin_NM_008387.fasta").read_text(encoding="utf-8")
    res = compare_universal("dna", human, mouse, id_a="HUMAN", id_b="MOUSE", parameters={"mode": "global"})
    _assert_envelope(res, "dna")
    sd = res["summary_deltas"]
    assert sd["length_a"] > 0 and sd["length_b"] > 0
    assert sd["length_delta"] == sd["length_b"] - sd["length_a"]
    assert abs(sd["gc_percent_delta"] - round(sd["gc_percent_b"] - sd["gc_percent_a"], 2)) < 0.02
    assert sd["percent_identity"] > 50.0


def test_dna_positional_mode():
    res = compare_universal("dna", "ATGCGT", "ATGGGA", parameters={"mode": "positional"})
    _assert_envelope(res, "dna")
    assert res["method"] == "positional_overlap"
    assert res["shared"]["matches"] == 4
    assert res["differences"]["mismatches"] == 2


def test_rna_and_dna_to_rna_conversion_logged():
    res = compare_universal("rna", "AUGGCUGAA", "ATGGCTGAA", parameters={"allow_dna_to_rna": True})
    _assert_envelope(res, "rna")
    assert res["summary_deltas"]["percent_identity"] == 100.0
    assert any("converted" in note.lower() for note in res["summary_deltas"]["t_to_u_conversions"])
    assert any("T" in a and "U" in a for a in res["assumptions"])

    with pytest.raises(ValueError, match="invalid RNA"):
        compare_universal("rna", "AUGGCU", "ATGGCT", parameters={"allow_dna_to_rna": False})


def test_protein_insulin_wt_vs_missense():
    wt = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT"
        "RREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN"
    )
    # Replace hydrophobic F48 with polar S, and replace acidic E with basic K to shift pI/charge/GRAVY
    e_idx = wt.index("E", 50)
    mut = wt[:47] + "S" + wt[48:e_idx] + "K" + wt[e_idx + 1:]
    res = compare_universal("protein", wt, mut, id_a="WT", id_b="F48S_EK", parameters={"ph": 7.4})
    _assert_envelope(res, "protein")
    sd = res["summary_deltas"]
    assert sd["length_a"] == sd["length_b"] == len(wt)
    assert sd["mw_da_delta"] != 0.0
    assert sd["pi_delta"] > 0.0
    assert sd["net_charge_ph_delta"] > 1.0
    assert sd["gravy_delta"] != 0.0
    assert res["differences"]["total_substitutions"] == 2
    assert res["differences"]["class_changed_substitutions"] >= 1


def test_molecule_sdf_vs_sdf_and_no_fake_tanimoto():
    aspirin = client.get("/api/v1/compare/samples/molecule").json()
    res = compare_universal("molecule", aspirin["a"]["content"], aspirin["b"]["content"], id_a="ASP", id_b="SAL")
    _assert_envelope(res, "molecule")
    sd = res["summary_deltas"]
    assert sd["atom_count_a"] == 13
    assert sd["atom_count_b"] == 10
    assert sd["atom_count_delta"] == -3
    assert sd["bond_count_a"] == 13
    assert sd["bond_count_b"] == 10
    assert sd["approx_mw_delta"] < 0
    # Must NEVER fabricate Tanimoto similarity
    assert sd["tanimoto_similarity"] is None
    assert "not computed" in sd["tanimoto_note"].lower()


def test_molecule_json_metadata_compare():
    a = '{"accession":"CID2244","normalized":{"title":"Aspirin","molecular_formula":"C9H8O4","molecular_weight":180.16}}'
    b = '{"accession":"CID338","normalized":{"title":"Salicylic acid","molecular_formula":"C7H6O3","molecular_weight":138.12}}'
    res = compare_universal("molecule", a, b)
    _assert_envelope(res, "molecule")
    assert res["summary_deltas"]["formulas_equal"] is False
    assert res["summary_deltas"]["approx_mw_delta"] == pytest.approx(-42.04, abs=0.01)


def test_structure_identical_and_rigid_transform_kabsch_rmsd_zero():
    base_pdb = (SAMPLE_DIR / "sample_insulin_b_chain_mini.pdb").read_text(encoding="utf-8")
    res_same = compare_universal("structure", base_pdb, base_pdb, id_a="REF", id_b="REF_COPY")
    _assert_envelope(res_same, "structure")
    assert res_same["summary_deltas"]["ca_rmsd_angstrom"] == pytest.approx(0.0, abs=1e-4)
    assert res_same["summary_deltas"]["superposed_atom_count"] >= 3

    # Rotate 45 deg around Z and translate by (12, -7, 4)
    theta = math.radians(45.0)
    rot = np.array([
        [math.cos(theta), -math.sin(theta), 0.0],
        [math.sin(theta), math.cos(theta), 0.0],
        [0.0, 0.0, 1.0],
    ])
    trans = np.array([12.0, -7.0, 4.0])
    moved_pdb = _transform_pdb_coords(base_pdb, rot, trans)
    res_rot = compare_universal("structure", base_pdb, moved_pdb, id_a="REF", id_b="ROTATED")
    assert res_rot["summary_deltas"]["ca_rmsd_angstrom"] == pytest.approx(0.0, abs=1e-2)
    assert res_rot["summary_deltas"]["superposed_atom_count"] == res_same["summary_deltas"]["superposed_atom_count"]


def test_structure_perturbed_positive_rmsd_and_ligand_diff():
    samples = client.get("/api/v1/compare/samples/structure").json()
    raw_a = samples["a"]["content"]
    raw_b = samples["b"]["content"]
    # Also remove ZN ligand from B and check ligand diff
    raw_b_no_zn = "\n".join(ln for ln in raw_b.splitlines() if " ZN " not in ln) + "\n"
    res = compare_universal("structure", raw_a, raw_b_no_zn)
    _assert_envelope(res, "structure")
    if res["summary_deltas"]["superposed_atom_count"] >= 3:
        assert res["summary_deltas"]["ca_rmsd_angstrom"] > 0.0
    if "ZN" in (res["differences"]["unique_ligands_a"] + res["shared"]["ligands_and_ions"]):
        assert "ZN" in res["differences"]["unique_ligands_a"]


def test_structure_fewer_than_three_ca_graceful_note():
    tiny_pdb = (
        "HEADER    TINY TWO CA TEST\n"
        "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 10.00           C\n"
        "ATOM      2  CA  GLY A   2       3.800   0.000   0.000  1.00 10.00           C\n"
        "END\n"
    )
    res = compare_universal("structure", tiny_pdb, tiny_pdb)
    _assert_envelope(res, "structure")
    assert res["summary_deltas"]["ca_rmsd_angstrom"] is None
    assert res["summary_deltas"]["superposed_atom_count"] == 2
    assert "minimum 3" in res["summary_deltas"]["rmsd_note"].lower()


def test_api_samples_and_universal_compare_endpoints(tmp_path, monkeypatch):
    for et in ("dna", "rna", "protein", "molecule", "structure"):
        sr = client.get(f"/api/v1/compare/samples/{et}")
        assert sr.status_code == 200
        body = sr.json()
        assert body["entity_type"] == et
        assert body["a"]["content"] and body["b"]["content"]

    assert client.get("/api/v1/compare/samples/invalid").status_code == 400

    # JSON POST
    jr = client.post(
        "/api/v1/compare/universal",
        json={"entity_type": "dna", "input_a": "ATGCGC", "input_b": "ATGCGT", "id_a": "S1", "id_b": "S2"},
    )
    assert jr.status_code == 200
    jdata = jr.json()
    assert jdata["inputs"]["a"]["sha256"] == hashlib.sha256(b"ATGCGC").hexdigest()

    # Invalid entity type & empty input
    assert client.post("/api/v1/compare/universal", json={"entity_type": "bogus", "input_a": "A", "input_b": "A"}).status_code == 400
    assert client.post("/api/v1/compare/universal", json={"entity_type": "dna", "input_a": "", "input_b": "ATG"}).status_code == 400

    # Library ID lookup using isolated temp SQLite store
    tmp_db = tmp_path / "test_uc.sqlite3"
    test_store = DataStore(db_path=tmp_db)
    ds_a = test_store.save_dataset(label="Ref DNA", content_text=">A\nATGCGAATGC\n", data_type="dna", source="upload")
    ds_b = test_store.save_dataset(label="Var DNA", content_text=">B\nATGCCAATGC\n", data_type="dna", source="upload")
    monkeypatch.setattr("databases.store.get_default_store", lambda: test_store)
    lr = client.post(
        "/api/v1/compare/universal",
        json={"entity_type": "dna", "library_id_a": ds_a["id"], "library_id_b": ds_b["id"]},
    )
    assert lr.status_code == 200
    assert lr.json()["differences"]["mismatches"] == 1


def test_oversized_input_guard():
    huge = "A" * (MAX_UNIVERSAL_INPUT_BYTES + 10)
    with pytest.raises(ValueError, match="exceeds maximum allowed size"):
        compare_universal("dna", huge, "ATGC")
