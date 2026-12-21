"""End-to-end smoke test traversing the complete SŪTRA v0.8 multi-module pipeline."""

import httpx
from fastapi.testclient import TestClient

import api.main as api_main
from api.main import app
from core.version import SUTRA_VERSION
from file_io.fasta import read_fasta

client = TestClient(app)


def test_full_insulin_e2e_pipeline_and_static_shell(tmp_path, monkeypatch):
    # 1. Real human & mouse insulin FASTA
    human = read_fasta("sample_data/insulin_NM_000207.fasta")[0]
    mouse = read_fasta("sample_data/mouse_insulin_NM_008387.fasta")[0]

    # 2. DNA analyze + detail
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        r_ana = client.post("/api/v1/analyze", files={"file": ("human.fasta", f, "text/plain")})
    assert r_ana.status_code == 200
    assert r_ana.json()["results"][0]["sequence_id"] == "NM_000207.3"

    # 3. RNA transcription (human insulin CDS 60..392)
    r_rna = client.post(
        "/api/v1/rna/transcribe",
        data={
            "sequence": human.seq,
            "sequence_id": human.id,
            "strand": "coding",
            "region_start": "60",
            "region_end": "392",
            "genetic_code": "1",
        },
    )
    assert r_rna.status_code == 200
    preproinsulin_aa = r_rna.json()["protein_sequence"]
    assert len(preproinsulin_aa) == 110
    assert preproinsulin_aa.startswith("MALWMRLLPLLALLALWGPDPAAA")

    # 4. Mutation Lab: missense and frameshift on CDS
    cds = human.seq[59:392]
    r_miss = client.post(
        "/api/v1/mutation/analyze",
        data={
            "mode": "edit",
            "wt_sequence": cds,
            "edit_type": "substitution",
            "edit_position": "73",  # TTT (Phe) -> TAT (Tyr)
            "alt_bases": "A",
            "ref_bases": "T",
        },
    )
    assert r_miss.status_code == 200
    assert r_miss.json()["consequence"] in ("missense", "nonsense", "synonymous")

    r_fs = client.post(
        "/api/v1/mutation/analyze",
        data={
            "mode": "edit",
            "wt_sequence": cds,
            "edit_type": "deletion",
            "edit_position": "10",
            "delete_length": "1",
        },
    )
    assert r_fs.status_code == 200
    assert r_fs.json()["consequence"] == "frameshift"

    # 5. Protein Explorer physicochemical analysis
    r_prot = client.post(
        "/api/v1/protein/analyze",
        data={"sequence": preproinsulin_aa, "sequence_id": "HUMAN_INS"},
    )
    assert r_prot.status_code == 200
    assert r_prot.json()["length"] == 110
    assert 11.0 < r_prot.json()["molecular_weight"]["average_kda"] < 13.0

    # 6. Global alignment: Human vs Mouse insulin mRNA
    r_aln = client.post(
        "/api/v1/align",
        data={
            "sequence_a": human.seq,
            "sequence_b": mouse.seq,
            "sequence_id_a": human.id,
            "sequence_id_b": mouse.id,
            "mode": "global",
        },
    )
    assert r_aln.status_code == 200
    assert r_aln.json()["percent_identity_aligned"] > 65.0

    # 7. Structure PDB parse & sequence-to-structure mapping with signal peptide offset
    r_samp = client.get("/api/v1/structure/sample")
    assert r_samp.status_code == 200
    pdb_text = r_samp.json()["content"]
    r_parse = client.post("/api/v1/structure/parse", data={"content": pdb_text})
    assert r_parse.status_code == 200
    assert r_parse.json()["pdb_id"] == "SYNT"

    r_map = client.post(
        "/api/v1/structure/map-sequence",
        data={
            "protein_sequence": "MALWMRLLPLLALLALWGPDPAAAFVCQHLGS",
            "chain_id": "A",
            "content": pdb_text,
        },
    )
    assert r_map.status_code == 200
    assert r_map.json()["n_terminal_offset"] == 24

    # 8. Mocked database lookup + cache
    monkeypatch.setenv("SUTRA_DB_CACHE_PATH", str(tmp_path / "smoke_cache.sqlite3"))

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=f">{human.id} insulin\n{human.seq}\n")

    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(handler))
    r_db = client.get("/api/v1/db/ncbi/NM_000207.3")
    assert r_db.status_code == 200
    assert r_db.json()["provenance"]["source_type"] == "database_retrieved"

    # 9. Genetic code catalog endpoint
    r_gc = client.get("/api/v1/genetic-codes")
    assert r_gc.status_code == 200
    assert [t["table_id"] for t in r_gc.json()["tables"]] == [1, 2, 11]

    # 10. Export envelope check
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        detail = client.post("/api/v1/analyze/detail", files={"file": ("human.fasta", f, "text/plain")}).json()
    r_exp = client.post("/api/v1/export/analysis/json", json=detail)
    assert r_exp.status_code == 200
    assert r_exp.json()["sutra_version"] == SUTRA_VERSION

    # 11. Static frontend shell serving
    for asset in ("/", "/app.js", "/manifest.json", "/sw.js", "/icon.svg", "/codon_data.json"):
        res = client.get(asset)
        assert res.status_code == 200, f"Static asset failed: {asset}"
