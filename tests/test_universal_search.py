"""Offline deterministic tests for M-UNIVERSAL-SEARCH engine and API routes."""

from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from databases.cache import DatabaseCache
from databases.clients import DatabaseValidationError
from databases.providers.chebi import CHEBI_SPEC
from databases.providers.rhea import RHEA_SPEC
from databases.registry import fetch_from_provider
from databases.store import DataStore
from databases.universal_search import (
    classify_query,
    suggest_provider_for_invalid_query,
    universal_search,
)

client = TestClient(api_main.app)


def _mock_universal_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    host = request.url.host

    # NCBI E-utilities
    if "eutils.ncbi.nlm.nih.gov" in host:
        if "efetch.fcgi" in url:
            return httpx.Response(200, text=">NM_000207.3 Homo sapiens insulin\nATGGCCCTGTGGATGCGC\n")
        if "esearch.fcgi" in url:
            return httpx.Response(200, json={"esearchresult": {"idlist": ["1001"], "count": "1"}})
        if "esummary.fcgi" in url:
            return httpx.Response(
                200,
                json={
                    "result": {
                        "1001": {
                            "accessionversion": "NM_000207.3",
                            "title": "Homo sapiens insulin (INS), mRNA",
                            "organism": "Homo sapiens",
                            "slen": 465,
                        }
                    }
                },
            )

    # UniProtKB
    if "rest.uniprot.org" in host:
        if "/uniprotkb/search" in url:
            q = request.url.params.get("query", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "primaryAccession": "P01308",
                            "uniProtkbId": "INS_HUMAN",
                            "proteinDescription": {"recommendedName": {"fullName": {"value": "Insulin"}}},
                            "genes": [{"geneName": {"value": "INS"}}],
                            "organism": {"scientificName": "Homo sapiens"},
                            "sequence": {"length": 110},
                        },
                        {
                            "primaryAccession": "P06213",
                            "uniProtkbId": "INSR_HUMAN",
                            "proteinDescription": {"recommendedName": {"fullName": {"value": f"{q} receptor precursor"}}},
                            "genes": [{"geneName": {"value": "INSR"}}],
                            "organism": {"scientificName": "Homo sapiens"},
                            "sequence": {"length": 1382},
                        },
                    ]
                },
            )
        if "/uniprotkb/P13073" in url:
            return httpx.Response(
                200,
                json={
                    "primaryAccession": "P13073",
                    "uniProtkbId": "COX41_HUMAN",
                    "proteinDescription": {"recommendedName": {"fullName": {"value": "Cytochrome c oxidase subunit 4 isoform 1"}}},
                    "genes": [{"geneName": {"value": "COX4I1"}}],
                    "organism": {"scientificName": "Homo sapiens"},
                    "sequence": {"value": "MLATRVFSLVGK", "length": 12},
                    "features": [],
                    "uniProtKBCrossReferences": [],
                },
            )

    # AlphaFold DB
    if "alphafold.ebi.ac.uk" in host:
        acc = request.url.path.rstrip("/").split("/")[-1]
        return httpx.Response(
            200,
            json=[
                {
                    "uniprotAccession": acc,
                    "entryId": f"AF-{acc}-F1",
                    "uniprotDescription": "Cytochrome c oxidase subunit 4 isoform 1",
                    "organismScientificName": "Homo sapiens",
                    "globalMetricValue": 88.4,
                    "latestVersion": 4,
                    "pdbUrl": f"https://alphafold.ebi.ac.uk/files/AF-{acc}-F1-model_v4.pdb",
                    "cifUrl": f"https://alphafold.ebi.ac.uk/files/AF-{acc}-F1-model_v4.cif",
                }
            ],
        )

    # RCSB PDB
    if "data.rcsb.org" in host:
        pid = request.url.path.rstrip("/").split("/")[-1].upper()
        return httpx.Response(
            200,
            json={
                "struct": {"title": f"Experimental crystal structure {pid}"},
                "exptl": [{"method": "X-RAY DIFFRACTION"}],
                "rcsb_entry_info": {"resolution_combined": [1.5]},
                "rcsb_accession_info": {"initial_release_date": "1989-10-15T00:00:00Z"},
            },
        )
    if "search.rcsb.org" in host:
        return httpx.Response(200, json={"result_set": [{"identifier": "4INS", "score": 1.0}]})

    # ENA
    if "www.ebi.ac.uk" in host and "/ena/portal/api/search" in url:
        return httpx.Response(
            200,
            json=[{"accession": "V00565", "description": "Human insulin gene", "scientific_name": "Homo sapiens", "base_count": "1789"}],
        )

    # Ensembl
    if "rest.ensembl.org" in host and "/xrefs/symbol/" in url:
        return httpx.Response(200, json=[{"id": "ENSG00000254647", "type": "gene"}])

    # Reactome
    if "reactome.org" in host:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "typeName": "Pathway",
                        "entries": [
                            {"stId": "R-HSA-74751", "name": "<b>Insulin</b> receptor signalling cascade", "species": ["Homo sapiens"]}
                        ],
                    }
                ]
            },
        )

    # Rhea
    if "rhea-db.org" in host:
        tsv = "Rhea ID\tEquation\tEC number\tChEBI identifier\nRHEA:10000\tATP + D-glucose = ADP + D-glucose 6-phosphate + H+\t2.7.1.1\tCHEBI:15422\n"
        return httpx.Response(200, text=tsv)

    # ChEBI / OLS4
    if "www.ebi.ac.uk" in host and "/ols4/api/search" in url:
        return httpx.Response(
            200,
            json={
                "response": {
                    "docs": [
                        {"obo_id": "CHEBI:15365", "label": "aspirin", "description": ["An NSAID analgesic compound."]}
                    ]
                }
            },
        )

    # PubChem
    if "pubchem.ncbi.nlm.nih.gov" in host:
        return httpx.Response(
            200,
            json={
                "PropertyTable": {
                    "Properties": [
                        {
                            "CID": 2244,
                            "MolecularFormula": "C9H8O4",
                            "MolecularWeight": "180.16",
                            "IUPACName": "2-acetyloxybenzoic acid",
                        }
                    ]
                }
            },
        )

    # InterPro
    if "www.ebi.ac.uk" in host and "/interpro/api/entry/interpro/" in url:
        return httpx.Response(
            200,
            json={
                "results": [
                    {"metadata": {"accession": "IPR004825", "name": "Insulin-like superfamily", "type": "homologous_superfamily"}}
                ]
            },
        )

    # Europe PMC
    if "www.ebi.ac.uk" in host and "/europepmc/" in url:
        return httpx.Response(
            200,
            json={
                "hitCount": 1,
                "resultList": {
                    "result": [
                        {
                            "pmid": "2624387",
                            "title": "Human insulin structure and function",
                            "journalTitle": "Nature",
                            "pubYear": "1989",
                            "authorString": "Baker EN et al.",
                        }
                    ]
                },
            },
        )

    return httpx.Response(404, json={"error": f"unmocked URL {url}"})


def test_classify_query_patterns():
    assert classify_query("NM_000207.3")["detected_type"] == "refseq"
    assert classify_query("NP_000198.1")["matched_providers"] == ["ncbi"]
    assert classify_query("P13073")["detected_type"] == "uniprot"
    assert "alphafold" in classify_query("P13073")["matched_providers"]
    assert classify_query("4INS")["detected_type"] == "pdb"
    assert classify_query("ENSG00000254647")["detected_type"] == "ensembl"
    assert classify_query("RHEA:10000")["detected_type"] == "rhea"
    assert classify_query("CHEBI:15377")["detected_type"] == "chebi"
    assert classify_query("R-HSA-74751")["detected_type"] == "reactome"
    assert classify_query("2244")["detected_type"] == "numeric_id"
    assert classify_query("IPR004825")["detected_type"] == "interpro"
    assert classify_query("insulin")["mode"] == "name"
    assert classify_query("aspirin")["mode"] == "name"


@pytest.mark.parametrize(
    "bad_query",
    [
        "",
        "   ",
        "http://169.254.169.254/latest/meta-data",
        "../../etc/passwd",
        "insulin; rm -rf /",
        "foo?bar=1",
        "bad<script>",
    ],
)
def test_universal_search_rejects_ssrf_and_injection(bad_query):
    with pytest.raises(DatabaseValidationError):
        universal_search(bad_query, transport=httpx.MockTransport(_mock_universal_handler))


def test_exact_id_routing_uniprot_and_alphafold():
    res = universal_search("P13073", transport=httpx.MockTransport(_mock_universal_handler))
    assert res["mode"] == "id"
    assert res["detected_type"] == "uniprot"
    providers_hit = {r["provider"] for r in res["results"]}
    assert providers_hit == {"uniprot", "alphafold"}
    assert all(r["score"] == 100 for r in res["results"])
    tags = {r["provider"]: r["source_type"] for r in res["results"]}
    assert tags["uniprot"] == "curated"
    assert tags["alphafold"] == "predicted"
    skipped = [s for s in res["provider_statuses"] if s["provider"] == "rcsb"]
    assert skipped and skipped[0]["status"] == "skipped_incompatible_id"


def test_exact_id_routing_pdb_and_refseq():
    tr = httpx.MockTransport(_mock_universal_handler)
    r_pdb = universal_search("4INS", transport=tr)
    assert [r["provider"] for r in r_pdb["results"]] == ["rcsb"]
    assert r_pdb["results"][0]["source_type"] == "experimental"
    assert r_pdb["results"][0]["score"] == 100

    r_ncbi = universal_search("NM_000207.3", transport=tr)
    assert [r["provider"] for r in r_ncbi["results"]] == ["ncbi"]
    assert r_ncbi["results"][0]["source_type"] == "database_retrieved"
    assert r_ncbi["results"][0]["score"] == 100


def test_name_search_insulin_and_ranking():
    res = universal_search("insulin", transport=httpx.MockTransport(_mock_universal_handler))
    assert res["mode"] == "name"
    assert res["total_results"] >= 8
    providers = {r["provider"] for r in res["results"]}
    assert {"ncbi", "uniprot", "rcsb", "ena", "ensembl", "reactome", "rhea", "chebi", "pubchem", "interpro", "europepmc"}.issubset(providers)
    # AlphaFold must honestly report ID lookup only
    af_status = next(s for s in res["provider_statuses"] if s["provider"] == "alphafold")
    assert af_status["status"] == "skipped_incompatible_id"
    assert "ID lookup only" in af_status["message"]
    # Ranking is non-increasing
    scores = [r["score"] for r in res["results"]]
    assert scores == sorted(scores, reverse=True)
    # Exact title match "Insulin" should beat partial "insulin receptor precursor"
    uni_hits = [r for r in res["results"] if r["provider"] == "uniprot"]
    assert uni_hits[0]["accession"] == "P01308"
    assert uni_hits[0]["score"] > uni_hits[1]["score"]


def test_single_provider_mode_vs_all():
    res = universal_search("aspirin", target="pubchem", transport=httpx.MockTransport(_mock_universal_handler))
    assert res["target"] == "pubchem"
    assert len(res["provider_statuses"]) == 1
    assert res["provider_statuses"][0]["provider"] == "pubchem"
    assert res["results"][0]["accession"] == "2244"


def test_one_provider_timeout_or_error_does_not_block_others():
    def flaky_handler(request: httpx.Request) -> httpx.Response:
        if "reactome.org" in request.url.host:
            raise httpx.ReadTimeout("simulated slow Reactome")
        if "rhea-db.org" in request.url.host:
            return httpx.Response(500, text="upstream boom")
        return _mock_universal_handler(request)

    res = universal_search("aspirin", timeout_seconds=1.5, transport=httpx.MockTransport(flaky_handler))
    statuses = {s["provider"]: s for s in res["provider_statuses"]}
    assert statuses["reactome"]["status"] == "timeout"
    assert statuses["rhea"]["status"] == "error"
    assert statuses["pubchem"]["status"] == "ok"
    assert statuses["chebi"]["status"] == "ok"
    assert res["total_results"] >= 2


def test_rhea_html_and_header_only_tsv_degrade_cleanly():
    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<!DOCTYPE html><html><body>503 Maintenance</body></html>")

    with pytest.raises(Exception) as exc_info:
        fetch_from_provider("rhea", "RHEA:10000", transport=httpx.MockTransport(html_handler))
    assert "HTML page" in str(exc_info.value)

    def empty_tsv_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="Rhea ID\tEquation\tEC number\n")

    empty_res = fetch_from_provider("rhea", "RHEA:99999", transport=httpx.MockTransport(empty_tsv_handler))
    assert empty_res["normalized"]["count"] == 0
    assert empty_res["normalized"]["reactions"] == []


def test_chebi_malformed_payload_falls_back_to_ols4():
    def fallback_handler(request: httpx.Request) -> httpx.Response:
        if "chebi/backend/api/public" in str(request.url):
            # Non-dict JSON payload triggers fallback cleanly
            return httpx.Response(200, json=["unexpected", "list"])
        return httpx.Response(
            200,
            json={
                "_embedded": {
                    "terms": [
                        {"obo_id": "CHEBI:15377", "label": "water", "description": ["H2O"], "synonyms": ["oxidane"]}
                    ]
                }
            },
        )

    res = fetch_from_provider("chebi", "CHEBI:15377", transport=httpx.MockTransport(fallback_handler))
    assert res["normalized"]["source_api"] == "ols4_fallback"
    assert res["normalized"]["name"] == "water"
    assert "fallback_reason" in res["normalized"]


def test_api_universal_search_logs_history_and_smart_400_suggestions(monkeypatch, tmp_path):
    cache_path = tmp_path / "test_uni.sqlite"
    store = DataStore(cache_path)
    cache = DatabaseCache(cache_path)
    monkeypatch.setattr("databases.store.get_default_store", lambda: store)
    monkeypatch.setattr("databases.cache.get_default_cache", lambda: cache)
    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(_mock_universal_handler))

    # Universal search endpoint
    resp = client.post("/api/v1/db/universal-search", json={"query": "P13073", "target": "all"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "id"
    assert {r["provider"] for r in body["results"]} == {"uniprot", "alphafold"}

    # Auto-logged to fetch_history
    hist = store.list_history()
    assert hist["total"] >= 1
    assert hist["items"][0]["provider"] == "universal:all"
    assert hist["items"][0]["accession_or_query"] == "P13073"

    # Legacy 400 smart suggestions
    r_pdb = client.get("/api/v1/db/pdb/P13073")
    assert r_pdb.status_code == 400
    d_pdb = r_pdb.json()
    assert isinstance(d_pdb["detail"], str)
    assert "UniProt" in d_pdb["suggestion"]
    assert "uniprot" in d_pdb["suggestion_meta"]["suggested_providers"]

    r_ncbi = client.get("/api/v1/db/ncbi/4INS")
    assert r_ncbi.status_code == 400
    assert "RCSB PDB" in r_ncbi.json()["suggestion"]

    r_fetch = client.post("/api/v1/db/fetch", json={"provider": "rcsb", "query_or_accession": "insulin"})
    assert r_fetch.status_code == 400
    assert "Universal Search" in r_fetch.json()["suggestion"]

    # Helper sanity check
    sug = suggest_provider_for_invalid_query("rcsb", "NM_000207.3")
    assert sug is not None and "ncbi" in sug["suggested_providers"]
