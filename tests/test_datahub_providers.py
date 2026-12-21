"""Offline mocked tests for M-DATAHUB-PROVIDERS registry, facets, SSRF guards, and API."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from databases.cache import DatabaseCache
from databases.clients import DatabaseValidationError
from databases.registry import (
    VALID_SOURCE_TYPES,
    EXCLUDED_PROVIDERS,
    fetch_from_provider,
    get_provider,
    get_provider_catalog,
    list_providers,
)

client = TestClient(api_main.app)


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_registry_catalog_metadata_and_kegg_excluded():
    catalog = get_provider_catalog()
    providers = catalog["providers"]
    pids = {p["provider_id"] for p in providers}
    expected = {
        "ncbi", "uniprot", "rcsb", "ena", "alphafold",
        "ensembl", "reactome", "rhea", "chebi", "pubchem",
        "interpro", "europepmc",
    }
    assert expected.issubset(pids)
    assert "kegg" not in pids
    assert any(e["provider_id"] == "kegg" and e["status"] == "not_enabled" for e in EXCLUDED_PROVIDERS)

    for p in providers:
        assert p["display_name"]
        assert p["category"]
        assert len(p["example_accessions"]) >= 1
        assert p["accession_regex"]
        assert len(p["data_facets"]) >= 1
        assert p["default_source_type"] in VALID_SOURCE_TYPES

    # Verify honest provenance defaults
    assert get_provider("alphafold").default_source_type == "predicted"
    assert get_provider("rcsb").default_source_type == "experimental"
    assert get_provider("uniprot").default_source_type == "curated"
    assert get_provider("ncbi").default_source_type == "database_retrieved"


@pytest.mark.parametrize("bad_input", [
    "http://169.254.169.254/latest/meta-data",
    "https://evil.example/foo",
    "../../etc/passwd",
    "P01308?format=json&evil=1",
    "4INS#frag",
    "NM_000207.3\nX-Injected: 1",
    "R-HSA-74751/../admin",
    "",
])
def test_ssrf_and_injection_rejected_across_providers(bad_input):
    for p in list_providers():
        spec = get_provider(p["provider_id"])
        with pytest.raises(DatabaseValidationError):
            spec.validate_query(bad_input)


def test_invalid_facet_rejected():
    spec = get_provider("uniprot")
    with pytest.raises(DatabaseValidationError, match="Unsupported facet"):
        spec.resolve_facets(["nonexistent_facet"])


def test_ncbi_facets_genbank_and_clinvar():
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "rettype=fasta" in url:
            return httpx.Response(200, text=">NM_000207.3 Homo sapiens insulin (INS), mRNA\nATGGCCCTGTGG\n")
        if "rettype=gb" in url:
            gb = (
                "LOCUS       NM_000207\n"
                "FEATURES             Location/Qualifiers\n"
                "     CDS             60..392\n"
                '                     /gene="INS"\n'
                '                     /product="insulin preproprotein"\n'
                "ORIGIN\n//\n"
            )
            return httpx.Response(200, text=gb)
        if "esearch.fcgi" in url:
            return httpx.Response(200, json={"esearchresult": {"count": "12", "idlist": ["101", "102"]}})
        return httpx.Response(404)

    res = fetch_from_provider(
        "ncbi",
        "NM_000207.3",
        facets=["sequence", "genbank", "clinvar"],
        transport=_mock_transport(handler),
    )
    assert res["provenance"]["source_type"] == "database_retrieved"
    assert res["normalized"]["sequence"] == "ATGGCCCTGTGG"
    assert res["normalized"]["features"][0]["type"] == "CDS"
    assert res["normalized"]["clinvar_summary"]["total_hits"] == 12


def test_uniprot_facets_disulfides_and_features():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "primaryAccession": "P01308",
            "uniProtkbId": "INS_HUMAN",
            "proteinDescription": {"recommendedName": {"fullName": {"value": "Insulin"}}},
            "genes": [{"geneName": {"value": "INS"}}],
            "organism": {"scientificName": "Homo sapiens"},
            "sequence": {"value": "MALWMRLL", "length": 8},
            "features": [
                {"type": "Signal", "location": {"start": {"value": 1}, "end": {"value": 24}}, "description": "Signal"},
                {"type": "Disulfide bond", "location": {"start": {"value": 30}, "end": {"value": 35}}, "description": ""},
            ],
            "uniProtKBCrossReferences": [{"database": "PDB", "id": "4INS"}],
        })

    res = fetch_from_provider(
        "uniprot",
        "P01308",
        facets=["metadata", "sequence", "features", "disulfides", "xrefs"],
        transport=_mock_transport(handler),
    )
    assert res["provenance"]["source_type"] == "curated"
    assert len(res["normalized"]["disulfide_bonds"]) == 1
    assert res["normalized"]["pdb_cross_refs"] == ["4INS"]


def test_rcsb_experimental_and_alphafold_predicted_provenance():
    def rcsb_handler(req: httpx.Request) -> httpx.Response:
        if "core/entry" in str(req.url):
            return httpx.Response(200, json={
                "struct": {"title": "Porcine Insulin"},
                "exptl": [{"method": "X-RAY DIFFRACTION"}],
                "rcsb_entry_info": {"resolution_combined": [1.5]},
            })
        if str(req.url).endswith(".pdb"):
            return httpx.Response(200, text="HEADER 4INS\nATOM 1 CA ALA A 1 0 0 0\nEND\n")
        if str(req.url).endswith(".cif"):
            return httpx.Response(200, text="data_4INS\n_entry.id 4INS\n")
        return httpx.Response(404)

    rcsb = fetch_from_provider(
        "rcsb", "4INS", facets=["metadata", "structure_pdb", "structure_mmcif"], transport=_mock_transport(rcsb_handler)
    )
    assert rcsb["provenance"]["source_type"] == "experimental"
    assert "structure_mmcif" in rcsb["normalized"]

    def af_handler(req: httpx.Request) -> httpx.Response:
        if "api/prediction" in str(req.url):
            return httpx.Response(200, json=[{
                "uniprotAccession": "P01308",
                "entryId": "AF-P01308-F1",
                "uniprotDescription": "Insulin",
                "globalMetricValue": 84.5,
                "latestVersion": 4,
                "pdbUrl": "https://alphafold.ebi.ac.uk/files/AF-P01308-F1-model_v4.pdb",
                "cifUrl": "https://alphafold.ebi.ac.uk/files/AF-P01308-F1-model_v4.cif",
            }])
        return httpx.Response(200, text="HEADER ALPHAFOLD\nEND\n")

    af = fetch_from_provider(
        "alphafold", "P01308", facets=["metadata", "structure_pdb"], transport=_mock_transport(af_handler)
    )
    assert af["provenance"]["source_type"] == "predicted"
    assert af["normalized"]["global_plddt"] == 84.5
    assert af["normalized"]["structure"]["format"] == "pdb"


def test_ena_ensembl_reactome_rhea_chebi_pubchem_interpro_europepmc():
    def ena_h(req: httpx.Request) -> httpx.Response:
        if "/fasta/" in str(req.url):
            return httpx.Response(200, text=">ENA|V00565 Human insulin gene\nATGCGT\n")
        if "/embl/" in str(req.url):
            return httpx.Response(200, text="ID   V00565; SV 1;\n//\n")
        return httpx.Response(200, text="<ROOT><entry/></ROOT>")

    ena = fetch_from_provider("ena", "V00565", facets=["sequence", "embl", "metadata"], transport=_mock_transport(ena_h))
    assert ena["normalized"]["sequence"] == "ATGCGT"
    assert "embl" in ena["raw"]
    assert ena["normalized"]["xml_size_bytes"] > 0

    def ens_h(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "/lookup/id/" in u:
            return httpx.Response(200, json={"id": "ENSG00000254647", "display_name": "INS", "biotype": "protein_coding"})
        if "/sequence/id/" in u:
            return httpx.Response(200, json={"seq": "atgc", "molecule": "dna"})
        if "/xrefs/id/" in u:
            return httpx.Response(200, json=[{"dbname": "HGNC", "primary_id": "HGNC:6081", "display_id": "INS"}])
        return httpx.Response(200, json=[{"id": "rs123", "consequence_type": "missense_variant"}])

    ens = fetch_from_provider(
        "ensembl", "ENSG00000254647", facets=["metadata", "sequence", "xrefs", "variation"], transport=_mock_transport(ens_h)
    )
    assert ens["normalized"]["display_name"] == "INS"
    assert ens["normalized"]["sequence"] == "ATGC"
    assert ens["normalized"]["variations"][0]["id"] == "rs123"

    def react_h(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "containedEvents" in u:
            return httpx.Response(200, json=[{"stId": "R-HSA-74752", "displayName": "Insulin binding", "schemaClass": "Reaction"}])
        if "search/query" in u:
            return httpx.Response(200, json={"results": [{"typeName": "Pathway", "entries": [{"stId": "R-HSA-74751", "name": "Insulin signaling"}]}]})
        return httpx.Response(200, json={"stId": "R-HSA-74751", "displayName": "Signaling by Insulin receptor", "schemaClass": "Pathway", "speciesName": "Homo sapiens"})

    react = fetch_from_provider("reactome", "R-HSA-74751", facets=["pathways", "reactions"], transport=_mock_transport(react_h))
    assert react["provenance"]["source_type"] == "curated"
    assert react["normalized"]["contained_events"][0]["st_id"] == "R-HSA-74752"
    react_search = fetch_from_provider("reactome", "insulin signaling", facets=["pathways"], transport=_mock_transport(react_h))
    assert react_search["normalized"]["results"][0]["st_id"] == "R-HSA-74751"

    def rhea_h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="Rhea ID\tEquation\tEC number\nRHEA:10000\tA + B = C\t1.1.1.1\n")

    rhea = fetch_from_provider("rhea", "RHEA:10000", facets=["reactions"], transport=_mock_transport(rhea_h))
    assert rhea["normalized"]["count"] == 1
    assert rhea["normalized"]["reactions"][0]["Equation"] == "A + B = C"

    # Graceful fallback for non-TSV Rhea response
    rhea_alt = fetch_from_provider("rhea", "10000", transport=_mock_transport(lambda r: httpx.Response(200, text="OK plain format")))
    assert rhea_alt["normalized"]["reactions"][0]["raw_text"] == "OK plain format"

    # ChEBI 2.0 primary success
    chebi_ok = fetch_from_provider(
        "chebi",
        "CHEBI:15377",
        transport=_mock_transport(lambda r: httpx.Response(200, json={
            "chebi_accession": "CHEBI:15377",
            "name": "water",
            "chemical_data": {"formula": "H2O", "mass": "18.015"},
        })),
    )
    assert chebi_ok["normalized"]["source_api"] == "chebi_2_rest"
    assert chebi_ok["normalized"]["formula"] == "H2O"

    # ChEBI 2.0 failure -> OLS4 REST fallback (never SOAP)
    def chebi_fallback_h(req: httpx.Request) -> httpx.Response:
        if "chebi/backend" in str(req.url):
            return httpx.Response(503)
        return httpx.Response(200, json={"_embedded": {"terms": [{"obo_id": "CHEBI:15377", "label": "water"}]}})

    chebi_fb = fetch_from_provider("chebi", "15377", transport=_mock_transport(chebi_fallback_h))
    assert chebi_fb["normalized"]["source_api"] == "ols4_fallback"
    assert chebi_fb["normalized"]["name"] == "water"

    # PubChem properties + SDF
    def pubchem_h(req: httpx.Request) -> httpx.Response:
        if str(req.url).endswith("/SDF"):
            return httpx.Response(200, text="2244\n  Mrv\n$$$$\n")
        return httpx.Response(200, json={
            "PropertyTable": {"Properties": [{
                "CID": 2244, "MolecularFormula": "C9H8O4", "MolecularWeight": "180.16",
                "CanonicalSMILES": "CC(=O)OC1=CC=CC=C1C(=O)O", "IUPACName": "2-acetyloxybenzoic acid",
            }]}
        })

    pc = fetch_from_provider("pubchem", "aspirin", facets=["chemical_properties", "sdf"], transport=_mock_transport(pubchem_h))
    assert pc["normalized"]["cid"] == 2244
    assert pc["normalized"]["molecular_formula"] == "C9H8O4"
    assert pc["normalized"]["sdf_size_bytes"] > 0

    # InterPro & Europe PMC
    ipr = fetch_from_provider(
        "interpro",
        "IPR004825",
        transport=_mock_transport(lambda r: httpx.Response(200, json={"metadata": {"accession": "IPR004825", "name": {"name": "Insulin"}, "type": "family"}})),
    )
    assert ipr["normalized"]["name"] == "Insulin"

    epmc = fetch_from_provider(
        "europepmc",
        "PMID:2624387",
        transport=_mock_transport(lambda r: httpx.Response(200, json={"hitCount": 1, "resultList": {"result": [{"pmid": "2624387", "title": "Insulin study", "pubYear": "1989"}]}})),
    )
    assert epmc["normalized"]["articles"][0]["pmid"] == "2624387"


def test_api_providers_and_fetch_endpoints(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SUTRA_DB_CACHE_PATH", str(tmp_path / "hub_test.sqlite3"))

    p_resp = client.get("/api/v1/db/providers")
    assert p_resp.status_code == 200
    pdata = p_resp.json()
    assert pdata["total_enabled"] >= 10
    assert any(p["provider_id"] == "alphafold" for p in pdata["providers"])

    call_count = {"n": 0}
    def fake_handler(req: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        return httpx.Response(200, json=[{"uniprotAccession": "P01308", "entryId": "AF-P01308-F1", "globalMetricValue": 91.2}])

    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(fake_handler))

    # First fetch (cache miss)
    r1 = client.post("/api/v1/db/fetch", json={
        "provider": "alphafold",
        "query_or_accession": "P01308",
        "facets": ["metadata"],
        "force_refresh": False,
    })
    assert r1.status_code == 200
    assert r1.json()["provenance"]["source_type"] == "predicted"
    assert r1.json()["provenance"]["cache_hit"] is False
    assert call_count["n"] == 1

    # Second fetch (cache hit)
    r2 = client.post("/api/v1/db/fetch", json={
        "provider": "alphafold",
        "query_or_accession": "P01308",
        "facets": ["metadata"],
    })
    assert r2.status_code == 200
    assert r2.json()["provenance"]["cache_hit"] is True
    assert call_count["n"] == 1

    # Force refresh bypasses cache
    r3 = client.post("/api/v1/db/fetch", json={
        "provider": "alphafold",
        "query_or_accession": "P01308",
        "facets": ["metadata"],
        "force_refresh": True,
    })
    assert r3.status_code == 200
    assert r3.json()["provenance"]["cache_hit"] is False
    assert call_count["n"] == 2

    # Bad accession -> 400
    assert client.post("/api/v1/db/fetch", json={"provider": "rcsb", "query_or_accession": "../../bad"}).status_code == 400

    # 404 / 429 / 504 status mapping
    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(lambda r: httpx.Response(404)))
    assert client.post("/api/v1/db/fetch", json={"provider": "uniprot", "query_or_accession": "P99999"}).status_code == 404

    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(lambda r: httpx.Response(429)))
    assert client.post("/api/v1/db/fetch", json={"provider": "uniprot", "query_or_accession": "P99998"}).status_code == 429

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(api_main, "_get_db_transport", lambda: httpx.MockTransport(timeout_handler))
    assert client.post("/api/v1/db/fetch", json={"provider": "uniprot", "query_or_accession": "P99997"}).status_code == 504
