"""Tests for M-HISTORY-LIBRARY: persistent Fetch History and Unified Data Library."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from databases.store import DataStore, DatasetTooLargeError, MAX_DATASET_BYTES, classify_uploaded_file

client = TestClient(api_main.app)


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "sutra_test_store.sqlite3"
    monkeypatch.setenv("SUTRA_DB_CACHE_PATH", str(db_file))
    return db_file


def test_classify_uploaded_file_variants():
    assert classify_uploaded_file("insulin.fasta", ">INS\nATGGCCCTGTGGATGCGC\n")[0] == "dna"
    assert classify_uploaded_file("insulin.fa", ">INS_mRNA\nAUGGCCCUGUGGAUGCGC\n")[0] == "rna"
    assert classify_uploaded_file("prot.faa", ">P01308\nMALWMRLLPLLALLALWGPDPAAA\n")[0] == "protein"
    assert classify_uploaded_file("seq.gb", "LOCUS NM_000207 400 bp mRNA\nFEATURES\n//\n")[0] == "dna"
    assert classify_uploaded_file("model.pdb", "HEADER TEST\nATOM 1 CA ALA A 1 0 0 0\nEND\n")[0] == "structure"
    assert classify_uploaded_file("model.cif", "data_TEST\n_atom_site.id 1\n")[0] == "structure"
    assert classify_uploaded_file("aspirin.sdf", "2244\n  Mrv\n$$$$\n")[0] == "chemical"
    assert classify_uploaded_file("pathway.json", json.dumps({"stId": "R-HSA-74751", "name": "Insulin"}))[0] == "pathway"
    assert classify_uploaded_file("variants.csv", "rsid,gene,consequence\nrs1,INS,missense\n")[0] == "variant"
    assert classify_uploaded_file("notes.txt", "plain lab notes\n")[0] == "other"


def test_db_fetch_auto_records_history_and_library(isolated_db, monkeypatch):
    def handler(req: httpx.Request) -> httpx.Response:
        if "efetch.fcgi" in str(req.url):
            return httpx.Response(200, text=">NM_000207.3 Homo sapiens insulin\nATGGCCCTGTGG\n")
        return httpx.Response(404)

    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(handler))

    # Successful fetch -> recorded in history AND saved to library
    r1 = client.post("/api/v1/db/fetch", json={
        "provider": "ncbi",
        "query_or_accession": "NM_000207.3",
        "facets": ["sequence"],
        "save_to_library": True,
    })
    assert r1.status_code == 200
    ds_id = r1.json()["dataset_id"]
    assert ds_id

    # Fetch with save_to_library=False -> history recorded, no new library entry
    r2 = client.post("/api/v1/db/fetch", json={
        "provider": "ncbi",
        "query_or_accession": "NM_000207.3",
        "facets": ["sequence"],
        "save_to_library": False,
    })
    assert r2.status_code == 200
    assert "dataset_id" not in r2.json()

    # Error fetch -> recorded in history with status=error
    r_err = client.post("/api/v1/db/fetch", json={
        "provider": "uniprot",
        "query_or_accession": "P99999",
    })
    assert r_err.status_code == 404

    # History list + filters + pagination
    h_all = client.get("/api/v1/history").json()
    assert h_all["total"] == 3
    h_err = client.get("/api/v1/history", params={"status": "error"}).json()
    assert h_err["total"] == 1
    assert h_err["items"][0]["provider"] == "uniprot"
    h_ncbi = client.get("/api/v1/history", params={"provider": "ncbi", "limit": 1, "offset": 0}).json()
    assert h_ncbi["total"] == 2
    assert len(h_ncbi["items"]) == 1
    h_search = client.get("/api/v1/history", params={"search": "insulin"}).json()
    assert h_search["total"] == 2

    # Delete single history entry
    del_id = h_err["items"][0]["id"]
    assert client.delete(f"/api/v1/history/{del_id}").status_code == 200
    assert client.delete(f"/api/v1/history/{del_id}").status_code == 404
    assert client.get("/api/v1/history").json()["total"] == 2

    # Clear all history
    clr = client.delete("/api/v1/history")
    assert clr.status_code == 200
    assert clr.json()["deleted_entries"] == 2
    assert client.get("/api/v1/history").json()["total"] == 0

    # Library has exactly 1 dataset from r1
    lib = client.get("/api/v1/library").json()
    assert lib["total"] == 1
    assert lib["items"][0]["id"] == ds_id
    assert lib["items"][0]["data_type"] == "dna"
    assert lib["items"][0]["source"] == "database_retrieved"


def test_bulk_import_sha256_filters_delete_and_zip_export(isolated_db):
    dna_txt = ">SEQ1\nATGGCCCTGTGG\n"
    rna_txt = ">RNA1\nAUGGCCCUGUGG\n"
    pdb_txt = "HEADER TEST\nATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 10.00           C\nEND\n"
    sdf_txt = "2244\n  Mrv\n$$$$\n"
    pathway_txt = json.dumps({"stId": "R-HSA-74751", "displayName": "Insulin Signaling"})

    files = [
        ("files", ("gene.fasta", io.BytesIO(dna_txt.encode("utf-8")), "text/plain")),
        ("files", ("mrna.fa", io.BytesIO(rna_txt.encode("utf-8")), "text/plain")),
        ("files", ("insulin.pdb", io.BytesIO(pdb_txt.encode("utf-8")), "text/plain")),
        ("files", ("aspirin.sdf", io.BytesIO(sdf_txt.encode("utf-8")), "text/plain")),
        ("files", ("reactome.json", io.BytesIO(pathway_txt.encode("utf-8")), "application/json")),
    ]
    resp = client.post("/api/v1/library/import", files=files, data={"tags": "sprint09,insulin"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["imported_count"] == 5

    by_label = {item["label"]: item for item in body["items"]}
    assert by_label["gene.fasta"]["data_type"] == "dna"
    assert by_label["mrna.fa"]["data_type"] == "rna"
    assert by_label["insulin.pdb"]["data_type"] == "structure"
    assert by_label["aspirin.sdf"]["data_type"] == "chemical"
    assert by_label["reactome.json"]["data_type"] == "pathway"
    assert by_label["gene.fasta"]["sha256"] == hashlib.sha256(dna_txt.encode("utf-8")).hexdigest()

    # Filter by data_type and tag
    assert client.get("/api/v1/library", params={"data_type": "structure"}).json()["total"] == 1
    assert client.get("/api/v1/library", params={"tag": "sprint09"}).json()["total"] == 5
    assert client.get("/api/v1/library", params={"search": "aspirin"}).json()["total"] == 1

    # Single dataset fetch
    dna_id = by_label["gene.fasta"]["id"]
    detail = client.get(f"/api/v1/library/{dna_id}")
    assert detail.status_code == 200
    assert detail.json()["content_text"] == dna_txt

    # Bulk ZIP export + SHA-256 verification
    export_ids = [by_label["gene.fasta"]["id"], by_label["insulin.pdb"]["id"]]
    zresp = client.post("/api/v1/library/export-zip", json={"dataset_ids": export_ids})
    assert zresp.status_code == 200
    assert zresp.headers["content-type"] == "application/zip"

    with zipfile.ZipFile(io.BytesIO(zresp.content), "r") as zf:
        names = zf.namelist()
        assert "MANIFEST.json" in names
        manifest = json.loads(zf.read("MANIFEST.json").decode("utf-8"))
        assert manifest["dataset_count"] == 2
        for entry in manifest["entries"]:
            payload = zf.read(entry["archive_path"])
            assert hashlib.sha256(payload).hexdigest() == entry["sha256"]

    # Delete dataset
    assert client.delete(f"/api/v1/library/{dna_id}").status_code == 200
    assert client.get(f"/api/v1/library/{dna_id}").status_code == 404
    assert client.delete(f"/api/v1/library/{dna_id}").status_code == 404


def test_oversized_dataset_rejected_with_413(isolated_db, monkeypatch):
    # Direct store limit check
    store = DataStore(db_path=isolated_db)
    with pytest.raises(DatasetTooLargeError):
        store.save_dataset("huge", "A" * (MAX_DATASET_BYTES + 1))

    # API HTTP 413 check (temporarily lower MAX_UPLOAD_BYTES to test quickly)
    monkeypatch.setattr(api_main, "MAX_UPLOAD_BYTES", 1024)
    resp = client.post(
        "/api/v1/library/import",
        files=[("files", ("big.fasta", io.BytesIO(b">" + b"A" * 2048), "text/plain"))],
    )
    assert resp.status_code == 413


def test_legacy_ncbi_endpoint_records_history(isolated_db, monkeypatch):
    monkeypatch.setattr(
        api_main,
        "_get_db_transport",
        lambda: httpx.MockTransport(lambda r: httpx.Response(200, text=">NM_000207.3 Insulin\nATGGCC\n")),
    )
    r = client.get("/api/v1/db/ncbi/NM_000207.3")
    assert r.status_code == 200
    hist = client.get("/api/v1/history").json()
    assert hist["total"] == 1
    assert hist["items"][0]["provider"] == "ncbi"
    assert hist["items"][0]["status"] == "ok"
