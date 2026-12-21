"""Tests for structure/bio_explain.py, POST /api/v1/structure/explain, and V11 UX contracts."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from structure.bio_explain import (
    AMINO_ACID_INFO,
    DEFAULT_DISCLAIMER,
    explain_structure_part,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_all_20_standard_amino_acids_covered():
    expected_20 = {
        "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
        "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
    }
    assert set(AMINO_ACID_INFO.keys()) == expected_20
    for code in sorted(expected_20):
        res = explain_structure_part(resname=code, chain="A", resseq=12, element="C", atom_name="CA")
        assert res["category"] == "AMINO ACID"
        assert res["evidence_type"] == "general_biochemistry"
        assert res["role"]
        assert any(w in res["what_if_removed"].lower() for w in ("typically", "may", "can"))
        assert res["disclaimer"] == DEFAULT_DISCLAIMER
        action_types = {a["action_type"] for a in res["suggested_actions"]}
        assert "send_to_mutation_lab" in action_types
        assert "inspect_protein" in action_types


def test_disulfide_bonded_cys_is_structure_derived():
    res = explain_structure_part(
        resname="CYS",
        chain="A",
        resseq=7,
        atom_name="SG",
        element="S",
        partner_disulfides=[
            {
                "chain_1": "A",
                "res_1": 7,
                "res_1_label": "7",
                "chain_2": "B",
                "res_2": 7,
                "res_2_label": "7",
                "distance_angstrom": 2.04,
                "source": "SSBOND_record",
            }
        ],
    )
    assert res["category"] == "DISULFIDE"
    assert res["evidence_type"] == "structure_derived"
    assert "B:7" in res["role"]
    assert "2.04" in res["role"]
    assert "SSBOND_record" in res["role"]
    assert "B:7" in res["what_if_removed"]
    assert any(b["type"] == "disulfide_bond" for b in res["coordination_or_bonds"])


@pytest.mark.parametrize("ion,keyword", [("ZN", "zinc"), ("MG", "magnesium")])
def test_ion_coordination_within_3_angstroms(ion, keyword):
    res = explain_structure_part(
        resname=ion,
        chain="A",
        resseq=101,
        element=ion,
        record_type="HETATM",
        x=0.0,
        y=0.0,
        z=0.0,
        nearby_atoms=[
            {"chain": "B", "resname": "HIS", "resseq": 10, "name": "NE2", "x": 2.1, "y": 0.0, "z": 0.0},
            {"chain": "A", "resname": "ASP", "resseq": 45, "name": "OD1", "x": 0.0, "y": 2.4, "z": 0.0},
            {"chain": "A", "resname": "LEU", "resseq": 88, "name": "CD1", "x": 8.0, "y": 0.0, "z": 0.0},
        ],
    )
    assert res["category"] == "ION / COFACTOR"
    assert res["evidence_type"] == "structure_derived"
    assert keyword in res["title"].lower()
    assert "HIS B:10" in res["role"]
    assert "ASP A:45" in res["role"]
    assert "LEU" not in res["role"]  # too far away (8.0 Å)
    assert any(a["action_type"] == "remove_ligand" for a in res["suggested_actions"])


@pytest.mark.parametrize(
    "resname,mol_type,expected_cat",
    [
        ("DA", "dna", "DNA BASE"),
        ("DT", "dna", "DNA BASE"),
        ("DG", "dna", "DNA BASE"),
        ("DC", "dna", "DNA BASE"),
        ("A", "rna", "RNA BASE"),
        ("U", "rna", "RNA BASE"),
        ("G", "rna", "RNA BASE"),
        ("C", "rna", "RNA BASE"),
    ],
)
def test_dna_and_rna_nucleotides(resname, mol_type, expected_cat):
    res = explain_structure_part(
        resname=resname,
        chain="C",
        resseq=5,
        atom_name="P",
        element="P",
        molecule_type=mol_type,
    )
    assert res["category"] == expected_cat
    assert "sugar-phosphate backbone" in res["role"].lower()
    assert any(a["action_type"] == "open_nucleic_sequence" for a in res["suggested_actions"])


def test_water_explanation():
    res = explain_structure_part(resname="HOH", chain="A", resseq=301, element="O", record_type="HETATM")
    assert res["category"] == "WATER"
    assert res["evidence_type"] == "general_biochemistry"
    assert any(a["action_type"] == "remove_waters" for a in res["suggested_actions"])
    assert "does not" in res["disclaimer"].lower() or "do not" in res["disclaimer"].lower()


def test_uniprot_curated_annotation_merge():
    res = explain_structure_part(
        resname="HIS",
        chain="A",
        resseq=64,
        atom_name="NE2",
        element="N",
        uniprot_accession="P01308",
        uniprot_features=[
            {"type": "Active site", "start": 64, "end": 64, "description": "Proton acceptor"},
            {"type": "Domain", "start": 50, "end": 90, "description": "Catalytic core"},
            {"type": "Region", "start": 10, "end": 20, "description": "Unrelated region"},
        ],
    )
    assert res["evidence_type"] == "curated_annotation"
    assert "curated_annotation" in res["evidence_sources"]
    assert "P01308" in res["role"]
    assert "Proton acceptor" in res["role"]
    assert "Catalytic core" in res["role"]
    assert "Unrelated region" not in res["role"]


def test_neighbor_gap_reported():
    res = explain_structure_part(
        resname="GLY",
        chain="A",
        resseq=22,
        neighbor_gap={"after_res_label": "22", "before_res_label": "28", "missing_estimate": 5},
    )
    assert res["evidence_type"] == "structure_derived"
    assert "gap" in res["role"].lower()
    assert "28" in res["role"]


def test_unknown_ligand_fallback():
    res = explain_structure_part(resname="XYZ", chain="A", resseq=500, record_type="HETATM")
    assert res["category"] == "LIGAND"
    assert res["evidence_type"] == "general_biochemistry"
    assert "XYZ" in res["title"]
    assert res["disclaimer"] == DEFAULT_DISCLAIMER
    assert any(a["action_type"] == "remove_ligand" for a in res["suggested_actions"])


def test_api_structure_explain_endpoint():
    resp = client.post(
        "/api/v1/structure/explain",
        json={
            "resname": "CYS",
            "chain": "A",
            "resseq": 19,
            "element": "S",
            "atom_name": "SG",
            "record_type": "ATOM",
            "partner_disulfides": [
                {
                    "chain_1": "A",
                    "res_1": 19,
                    "res_1_label": "19",
                    "chain_2": "B",
                    "res_2": 19,
                    "res_2_label": "19",
                    "distance_angstrom": 2.03,
                    "source": "geometry_inferred",
                }
            ],
            "uniprot_accession": "P01308",
            "uniprot_features": [
                {"type": "Disulfide bond", "start": 19, "end": 19, "description": "Interchain link"}
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    for key in (
        "title",
        "category",
        "role",
        "what_if_removed",
        "evidence_type",
        "coordination_or_bonds",
        "suggested_actions",
        "disclaimer",
    ):
        assert key in body
    assert body["category"] == "DISULFIDE"
    assert body["evidence_type"] == "curated_annotation"
    assert "structure_derived" in body["evidence_sources"]
    assert "B:19" in body["role"]
    assert "Interchain link" in body["role"]


def test_v11_frontend_ux_reset_contracts():
    html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    sw = (REPO_ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")

    # Databases tab strictly has the 4 boxes only, no 12-card grid or category filter pills
    assert 'id="dbBoxNcbi"' in html
    assert 'id="dbBoxUniprot"' in html
    assert 'id="dbBoxRcsb"' in html
    assert 'id="universalSearchBox"' in html
    assert "Biological Database Hub" not in html
    assert 'id="dbProviderGrid"' not in html
    assert 'id="dbCategoryFilters"' not in html

    # Structure 3D live PDB buttons fetch directly without "(in Databases tab)"
    assert "(in Databases tab)" not in html
    for pdb_id in ("4INS", "1BNA", "1EHZ", "1TUP"):
        assert f'data-pdb="{pdb_id}"' in html
    assert "struct-live-pdb-btn" in js
    assert "/api/v1/structure/explain" in js
    assert "structInspectorPanel" in html

    # History tab has destination dropdown + Open button
    assert "hist-dest-select" in js
    assert "Sequence Analysis (DNA)" in js
    assert "Central Dogma / RNA" in js
    assert "Data Library (Details / Export)" in js
    assert "Open ->" in js

    # Toast container & SW cache bump (v17 or newer)
    import re
    assert 'id="sutraToastContainer"' in html
    m = re.search(r"sutra-app-shell-v(\d+)", sw)
    assert m and int(m.group(1)) >= 17
