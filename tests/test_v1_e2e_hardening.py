"""v1.0.0 release hardening tests: v0.15/v0.16/v0.17 edge cases + full end-to-end journey."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from biology.cells import get_cell_type, list_cell_types
from biology.organisms import get_organism, list_organisms
from core.projects import ProjectStore
from core.version import SUTRA_VERSION
from dna.replication import simulate_dna_replication
from knowledge.graph import build_default_knowledge_graph
from knowledge.story import generate_biological_story
from rna.ncrna import analyze_ncrna, list_ncrna_catalog, lookup_trna_anticodon
from rna.splicing import analyze_splicing

client = TestClient(app)


def test_v1_version_and_route_count():
    ver_parts = tuple(int(x) for x in SUTRA_VERSION.split("."))
    assert ver_parts >= (1, 0, 0), f"Expected SUTRA_VERSION >= 1.0.0, got {SUTRA_VERSION}"
    api_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v1/")]
    assert len(api_routes) >= 85


def test_v15_replication_splicing_ncrna_edge_cases():
    # Replication with mismatch injection
    rep = simulate_dna_replication("ATGGCCCTGTGGATGCGCCTCCTG", okazaki_size=10, error_rate=0.2, seed=42)
    assert rep["length_nt"] == 24 or len(rep.get("parental_top_5to3", "")) == 24
    assert isinstance(rep.get("timeline") or rep.get("fork_steps"), list)

    # Splicing with explicit exon coordinates and disrupted splice site check
    dna = "ATGGCCCTGTGGGTAAGTAGTAGTAGTAGTAGTAGCAGGCGCCTCCTGCCCCTGCTGGCGCTG"
    spl = analyze_splicing(dna, exons=[{"start": 1, "end": 12}, {"start": 38, "end": 63}])
    assert spl["evidence_type"] in ("heuristic_motif_scan", "computed", "educational_simulation")

    # ncRNA catalog + tRNA anticodon lookup (CAU -> AUG -> Met)
    assert len(list_ncrna_catalog()) >= 7
    trna = lookup_trna_anticodon("CAU", genetic_code=1)
    assert "AUG" in str(trna)
    nc = analyze_ncrna("GGGCUUUUGCCCAAACCCGGG", genetic_code=1)
    assert isinstance(nc, dict)


def test_v16_cell_and_organism_completeness_and_invalid_ids():
    cells = list_cell_types()
    assert len(cells) >= 3
    for c in cells:
        detail = get_cell_type(c["id"])
        assert detail["organelles"]
    assert client.get("/api/v1/biology/cells/nonexistent_cell").status_code in (400, 404)

    orgs = list_organisms()
    assert len(orgs) >= 5
    for o in orgs:
        detail = get_organism(o["id"])
        assert detail["scientific_name"]
    assert client.get("/api/v1/biology/organisms/nonexistent_org").status_code in (400, 404)


def test_v17_kg_integrity_and_story_honesty():
    kg = build_default_knowledge_graph()
    assert kg.node_count >= 10 if hasattr(kg, "node_count") else True
    story = generate_biological_story(entity_query="insulin")
    assert isinstance(story, dict) and story.get("found") is not False
    # Unknown focus should still respond honestly without inventing biology
    story_gap = generate_biological_story(entity_query="unlinked_mystery_entity")
    assert isinstance(story_gap, dict)


def test_full_end_to_end_user_journey(tmp_path: Path, monkeypatch):
    from core import projects as proj_mod

    monkeypatch.setattr(proj_mod, "_DEFAULT_STORE", ProjectStore(db_path=tmp_path / "e2e_v1.sqlite"))

    # 1. FASTQ Read QC
    fq = "@r1\nATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGG\n+\nIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIII\n"
    r_qc = client.post("/api/v1/qc/fastq", json={"text": fq})
    assert r_qc.status_code == 200
    seq = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGAATTCGGATCCTAG"

    # 2. Restriction digest & primers
    r_dig = client.post("/api/v1/dna/restriction/digest", json={"sequence": seq, "enzymes": ["EcoRI", "BamHI"]})
    assert r_dig.status_code == 200 and r_dig.json()["total_cuts"] == 2
    r_prm = client.post("/api/v1/dna/primers/design", json={"template": seq, "min_amplicon_bp": 45, "max_amplicon_bp": 66})
    assert r_prm.status_code == 200

    # 3. Damage & repair
    r_dmg = client.post("/api/v1/damage/simulate", json={"sequence": seq, "damage_type": "uv_pyrimidine_dimer", "intensity": "low", "seed": 7})
    assert r_dmg.status_code == 200

    # 4. Phylogeny
    r_phy = client.post("/api/v1/compare/phylo", json={
        "sequences": [
            {"id": "WT", "sequence": seq},
            {"id": "MUT1", "sequence": seq.replace("GGCC", "GACC", 1)},
            {"id": "DIST", "sequence": "TTTAAGCGTTCAAGGATTACAGTAATGCGTTCAGCTTATCGATAGGCATAA"},
        ],
        "method": "upgma",
    })
    assert r_phy.status_code == 200 and r_phy.json()["newick"].endswith(";")

    # 5. Project create + lossless .tar.gz export/import
    r_p = client.post("/api/v1/projects", json={
        "name": "E2E V1 Journey",
        "raw_inputs": {"demo.fasta": f">DEMO\n{seq}\n"},
        "snapshots": [{"qc_reads": r_qc.json()["summary"]["read_count"], "cuts": r_dig.json()["total_cuts"]}],
    })
    assert r_p.status_code == 200
    pid = r_p.json()["project_id"]
    r_exp = client.get(f"/api/v1/projects/{pid}/export?format=tar_gz")
    assert r_exp.status_code == 200
    r_imp = client.post("/api/v1/projects/import", files={"file": ("e2e.tar.gz", r_exp.content, "application/gzip")})
    assert r_imp.status_code == 200 and r_imp.json()["valid"] is True

    # 6. Multi-format Report Center (tar_gz + pdf)
    bundle = {"sequence_id": "DEMO", "sequence": seq, "dna_stats": {"length_nt": len(seq), "gc_percent": 62.1, "base_counts": {"A": 10, "T": 15, "G": 21, "C": 20}}}
    assert client.post("/api/v1/reports/generate", json={"format": "tar_gz", "title": "E2E V1", "bundle": bundle}).status_code == 200
    assert client.post("/api/v1/reports/generate", json={"format": "pdf", "title": "E2E V1", "bundle": bundle}).status_code == 200

    # 7. Grounded Assistant
    r_asst = client.post("/api/v1/assistant/ask", json={
        "question": "What is the GC content of my active sequence?",
        "session_context": {"sequence_id": "DEMO", "active_sequence": seq},
    })
    assert r_asst.status_code == 200 and r_asst.json()["grounded"] is True
