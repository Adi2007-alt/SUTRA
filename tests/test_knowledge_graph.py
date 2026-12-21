"""Tests for v0.17.0 M-PATHWAYS-KG (knowledge/ package + FastAPI endpoints)."""

from fastapi.testclient import TestClient

from api.main import app
from knowledge import (
    build_default_knowledge_graph,
    generate_biological_story,
    get_pathway,
    list_pathways,
)

client = TestClient(app)


def test_pathways_and_reactions_catalog():
    pws = list_pathways()
    ids = {p["id"] for p in pws}
    assert {"central_dogma", "dna_damage_response", "glycolysis", "insulin_synthesis_signaling"}.issubset(ids)
    for pid in ids:
        detail = get_pathway(pid)
        assert detail["evidence_type"] == "curated_educational"
        assert len(detail["reactions"]) >= 4
        for rxn in detail["reactions"]:
            assert {"id", "name", "enzyme", "substrates", "products", "cofactors", "compartment"}.issubset(rxn.keys())


def test_graph_integrity_trace_neighbors_and_session_ingestion():
    g = build_default_knowledge_graph(
        session_context={"sequence_id": "INS_USER_SAMPLE", "length_nt": 333, "protein_id": "INS_PROT", "protein_length_aa": 110}
    )
    assert g.validate_integrity() is True
    assert "session_dna:INS_USER_SAMPLE" in g.nodes
    assert "session_protein:INS_PROT" in g.nodes

    # BFS shortest path Trace from human organism to Zn2+ ion
    trace = g.trace_between("organism:human", "ligand:ZN")
    assert trace["found"] is True
    path_ids = [n["id"] for n in trace["path"]]
    assert path_ids[0] == "organism:human"
    assert path_ids[-1] == "ligand:ZN"

    # Neighborhood expansion
    nbr = g.neighbors("protein:P01308", depth=1)
    assert any(n["id"] == "structure:4INS" for n in nbr["nodes"])

    # Deterministic keyword search
    hits = g.search("DNA repair")
    assert len(hits) >= 1
    assert g.search("zzzyyyqqq_nonexistent") == []


def test_biological_story_grounded_and_honest_gaps():
    ins_story = generate_biological_story("insulin")
    assert ins_story["found"] is True
    assert ins_story["linked_stage_count"] >= 5

    empty_story = generate_biological_story("unicorns_and_dragons_xyz")
    assert empty_story["found"] is False
    assert len(empty_story["missing_links"]) == len(empty_story["stages"])
    assert all(s["status"] == "missing" for s in empty_story["stages"])


def test_knowledge_api_endpoints():
    assert client.get("/api/v1/knowledge/pathways").status_code == 200
    assert client.get("/api/v1/knowledge/pathways/glycolysis").status_code == 200
    assert client.get("/api/v1/knowledge/pathways/not_real").status_code == 404

    r_tr = client.post(
        "/api/v1/knowledge/graph/query",
        json={"action": "trace", "source_id": "organism:human", "target_id": "ligand:ZN"},
    )
    assert r_tr.status_code == 200
    assert r_tr.json()["found"] is True

    r_st = client.post("/api/v1/knowledge/story", json={"query": "insulin"})
    assert r_st.status_code == 200
    assert r_st.json()["found"] is True

    assert client.post("/api/v1/knowledge/story", json={"query": ""}).status_code == 400
    assert client.post("/api/v1/knowledge/graph/query", json={"action": "bogus"}).status_code == 400
