"""Tests for v0.16.0 M-CELL-ORGANISM (biology/ package + FastAPI endpoints)."""

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from biology import get_cell_type, get_organism, list_cell_types, list_organisms

REPO_ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_all_three_cell_types_and_organelle_schema():
    cells = list_cell_types()
    ids = {c["id"] for c in cells}
    assert ids == {"prokaryote", "animal", "plant"}

    required = {"id", "name", "role", "processes", "genetic_code_note", "linked_modules", "disruption_note", "svg_pos", "evidence_type"}
    for cid in ("prokaryote", "animal", "plant"):
        detail = get_cell_type(cid)
        assert detail["evidence_type"] == "curated_educational"
        assert len(detail["organelles"]) >= 7
        for org in detail["organelles"]:
            assert required.issubset(org.keys())
            assert org["evidence_type"] == "curated_educational"

    # Genetic code consistency checks
    prok = {o["id"]: o for o in get_cell_type("prokaryote")["organelles"]}
    anim = {o["id"]: o for o in get_cell_type("animal")["organelles"]}
    plant = {o["id"]: o for o in get_cell_type("plant")["organelles"]}
    assert prok["nucleoid"]["genetic_code_table"] == 11
    assert anim["nucleus"]["genetic_code_table"] == 1
    assert anim["mitochondrion"]["genetic_code_table"] == 2
    assert plant["chloroplast"]["genetic_code_table"] == 11


def test_organisms_and_verified_sample_links():
    orgs = list_organisms()
    ids = {o["id"] for o in orgs}
    assert {"ecoli", "yeast", "arabidopsis", "mouse", "human"}.issubset(ids)
    for org in orgs:
        assert org["default_genetic_code"] in (1, 11)
        for link in org["sample_links"]:
            if link["kind"] == "bundled_file":
                assert link["bundled"] is True
                assert (REPO_ROOT / link["path"]).is_file(), f"Missing bundled sample: {link['path']}"
            else:
                assert link["bundled"] is False


def test_biology_api_endpoints():
    assert client.get("/api/v1/biology/cells").status_code == 200
    r_anim = client.get("/api/v1/biology/cells/animal")
    assert r_anim.status_code == 200
    assert any(o["id"] == "mitochondrion" for o in r_anim.json()["organelles"])
    assert client.get("/api/v1/biology/cells/alien").status_code == 404

    r_orgs = client.get("/api/v1/biology/organisms")
    assert r_orgs.status_code == 200
    assert len(r_orgs.json()["items"]) == 5

    r_h = client.get("/api/v1/biology/organisms/human")
    assert r_h.status_code == 200
    assert r_h.json()["default_genetic_code"] == 1
    assert client.get("/api/v1/biology/organisms/unknown").status_code == 404
