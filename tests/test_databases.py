"""Offline tests for M-DATABASES using httpx.MockTransport and temp SQLite cache."""

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.main import app
from databases.cache import DatabaseCache
from databases.clients import (
    DatabaseLookupError,
    DatabaseNotFoundError,
    DatabaseRateLimitError,
    DatabaseTimeoutError,
    DatabaseValidationError,
    fetch_ncbi_fasta,
    fetch_rcsb_entry,
    fetch_uniprot_entry,
    validate_ncbi_accession,
    validate_pdb_id,
    validate_uniprot_accession,
)

client = TestClient(app)


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def _make_sample_transport(calls: list[str] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        url = str(request.url)
        if "eutils.ncbi.nlm.nih.gov" in url:
            if "NOTFOUND_999999" in url:
                return httpx.Response(200, text="Error occurred: Nothing has been found")
            if "RATE_LIMIT" in url:
                return httpx.Response(429, text="Too Many Requests")
            return httpx.Response(
                200,
                text=">NM_000207.3 Homo sapiens insulin (INS), mRNA\nAGCCCTCCAGGACAGGCTGCATCAGAAGAGGCCATCAAGC\n",
            )
        if "rest.uniprot.org" in url:
            if "Q99999" in url:
                return httpx.Response(404, json={"messages": ["Not found"]})
            return httpx.Response(
                200,
                json={
                    "primaryAccession": "P01308",
                    "uniProtkbId": "INS_HUMAN",
                    "proteinDescription": {
                        "recommendedName": {"fullName": {"value": "Insulin"}}
                    },
                    "genes": [{"geneName": {"value": "INS"}}],
                    "organism": {"scientificName": "Homo sapiens"},
                    "sequence": {"value": "MALWMRLLPLLALLALWGPDPAAA", "length": 24},
                    "comments": [
                        {"commentType": "FUNCTION", "texts": [{"value": "Decreases blood glucose."}]}
                    ],
                    "features": [
                        {"type": "Signal", "location": {"start": {"value": 1}, "end": {"value": 24}}, "description": ""}
                    ],
                    "uniProtKBCrossReferences": [{"database": "PDB", "id": "4INS"}],
                },
            )
        if "data.rcsb.org" in url:
            return httpx.Response(
                200,
                json={
                    "struct": {"title": "Sample Insulin Structure"},
                    "exptl": [{"method": "X-RAY DIFFRACTION"}],
                    "rcsb_entry_info": {
                        "resolution_combined": [1.5],
                        "polymer_entity_count": 2,
                        "deposited_atom_count": 1000,
                    },
                    "rcsb_accession_info": {"initial_release_date": "1989-10-15T00:00:00Z"},
                    "struct_keywords": {"pdbx_keywords": "HORMONE"},
                },
            )
        if "files.rcsb.org" in url:
            return httpx.Response(
                200,
                text="HEADER    HORMONE                                 15-OCT-89   4INS\nATOM      1  CA  PHE A   1       0.000   0.000   0.000  1.00 10.00           C\nEND\n",
            )
        return httpx.Response(404)

    return _mock_transport(handler)


def test_accession_validation_prevents_ssrf_and_injection():
    assert validate_ncbi_accession("nm_000207.3") == "NM_000207.3"
    assert validate_uniprot_accession("p01308") == "P01308"
    assert validate_pdb_id("4ins") == "4INS"

    for bad in ("../../etc/passwd", "http://127.0.0.1/", "NM_000207.3&x=1", "NM_001;DROP"):
        with pytest.raises(DatabaseValidationError):
            validate_ncbi_accession(bad)
        with pytest.raises(DatabaseValidationError):
            validate_uniprot_accession(bad)
        with pytest.raises(DatabaseValidationError):
            validate_pdb_id(bad)


def test_sqlite_cache_hit_miss_ttl_expiry_and_clear(tmp_path):
    cache_file = tmp_path / "cache.sqlite3"
    cache = DatabaseCache(db_path=cache_file, default_ttl_seconds=60)
    assert cache.get("ncbi", "NM_000207.3") is None
    assert cache.stats()["exists"] is False

    cache.set("ncbi", "NM_000207.3", {"ok": True}, ttl_seconds=60)
    assert cache.get("ncbi", "NM_000207.3") == {"ok": True}
    stats = cache.stats()
    assert stats["active_entries"] == 1
    assert stats["by_provider"]["ncbi"] == 1

    # Short TTL expiry
    cache.set("uniprot", "P01308", {"expired": True}, ttl_seconds=1)
    time.sleep(1.05)
    assert cache.get("uniprot", "P01308") is None

    deleted = cache.clear()
    assert deleted == 1
    assert cache.stats()["active_entries"] == 0


def test_fetch_ncbi_fasta_with_cache(tmp_path):
    calls: list[str] = []
    cache = DatabaseCache(db_path=tmp_path / "ncbi.sqlite3")
    transport = _make_sample_transport(calls)

    first = fetch_ncbi_fasta("NM_000207.3", cache=cache, transport=transport)
    assert first["accession"] == "NM_000207.3"
    assert first["molecule_type"] == "nucleotide"
    assert first["provenance"]["source_type"] == "database_retrieved"
    assert first["provenance"]["cache_hit"] is False
    assert len(calls) == 1

    second = fetch_ncbi_fasta("NM_000207.3", cache=cache, transport=transport)
    assert second["provenance"]["cache_hit"] is True
    assert len(calls) == 1  # served from SQLite cache


def test_fetch_uniprot_and_rcsb(tmp_path):
    cache = DatabaseCache(db_path=tmp_path / "all.sqlite3")
    transport = _make_sample_transport()

    uni = fetch_uniprot_entry("P01308", cache=cache, transport=transport)
    assert uni["accession"] == "P01308"
    assert uni["gene_name"] == "INS"
    assert uni["organism"] == "Homo sapiens"
    assert uni["pdb_cross_refs"] == ["4INS"]
    assert uni["provenance"]["source_type"] == "database_retrieved"

    pdb = fetch_rcsb_entry("4INS", include_structure=True, cache=cache, transport=transport)
    assert pdb["pdb_id"] == "4INS"
    assert pdb["resolution_angstrom"] == 1.5
    assert "ATOM" in pdb["structure"]["content"]
    assert pdb["provenance"]["source_type"] == "database_retrieved"


def test_error_mapping_404_429_timeout():
    transport = _make_sample_transport()
    with pytest.raises(DatabaseNotFoundError):
        fetch_uniprot_entry("Q99999", transport=transport)

    def rate_limit_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down")

    with pytest.raises(DatabaseRateLimitError):
        fetch_uniprot_entry("P01308", transport=httpx.MockTransport(rate_limit_handler))

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(DatabaseTimeoutError):
        fetch_ncbi_fasta("NM_000207.3", transport=httpx.MockTransport(timeout_handler))

    def err_500_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="server error")

    with pytest.raises(DatabaseLookupError):
        fetch_rcsb_entry("4INS", transport=httpx.MockTransport(err_500_handler))


def test_api_db_endpoints_and_cache_controls(tmp_path, monkeypatch):
    cache_path = tmp_path / "api_db_cache.sqlite3"
    monkeypatch.setenv("SUTRA_DB_CACHE_PATH", str(cache_path))
    monkeypatch.setattr(api_main, "_get_db_transport", lambda: _make_sample_transport())

    # NCBI miss then hit
    r1 = client.get("/api/v1/db/ncbi/NM_000207.3")
    assert r1.status_code == 200
    assert r1.json()["provenance"]["cache_hit"] is False
    r2 = client.get("/api/v1/db/ncbi/NM_000207.3")
    assert r2.status_code == 200
    assert r2.json()["provenance"]["cache_hit"] is True

    # UniProt 200 & 404 & 400
    assert client.get("/api/v1/db/uniprot/P01308").status_code == 200
    assert client.get("/api/v1/db/uniprot/Q99999").status_code == 404
    assert client.get("/api/v1/db/uniprot/INVALID!!").status_code == 400

    # PDB metadata + structure
    rp = client.get("/api/v1/db/pdb/4INS?include_structure=true")
    assert rp.status_code == 200
    assert "structure" in rp.json()

    # Cache stats & clear
    stats = client.get("/api/v1/db/cache/stats").json()
    assert stats["active_entries"] >= 3
    cleared = client.delete("/api/v1/db/cache").json()
    assert cleared["status"] == "cleared"
    assert client.get("/api/v1/db/cache/stats").json()["active_entries"] == 0
