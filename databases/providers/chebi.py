"""ChEBI 2.0 REST API adapter with OLS4 fallback (no retired SOAP services)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS, DatabaseError
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

CHEBI2_BASE = "https://www.ebi.ac.uk/chebi/backend/api/public/"
OLS4_BASE = "https://www.ebi.ac.uk/ols4/api/"


def _fetch_chebi(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    urls: list[str] = []
    normalized: dict[str, Any] = {}
    raw_payload: dict[str, Any] = {}
    title = query_or_accession
    used_fallback = False

    if is_accession:
        num_id = query_or_accession.upper().replace("CHEBI:", "")
        chebi_id = f"CHEBI:{num_id}"
        chebi2_error: Optional[str] = None
        try:
            data, url = fetch_json_bounded(
                f"{CHEBI2_BASE}compound/{num_id}/",
                client=client,
                transport=transport,
                timeout=timeout,
            )
            urls.append(url)
            raw_payload["chebi2"] = data
            if not isinstance(data, dict):
                raise DatabaseError(f"ChEBI 2.0 returned unexpected payload type ({type(data).__name__}).")
            chem_raw = data.get("chemical_data")
            chem_data = chem_raw if isinstance(chem_raw, dict) else (chem_raw[0] if isinstance(chem_raw, list) and chem_raw and isinstance(chem_raw[0], dict) else {})
            struct_raw = data.get("default_structure")
            struct_data = struct_raw if isinstance(struct_raw, dict) else {}
            display_name = data.get("name") or data.get("ascii_name") or data.get("label")
            normalized = {
                "chebi_id": data.get("chebi_accession") or data.get("chebi_id") or chebi_id,
                "name": display_name,
                "definition": data.get("definition"),
                "formula": chem_data.get("formula") or data.get("formula"),
                "mass": chem_data.get("mass") or data.get("mass"),
                "charge": chem_data.get("charge") or data.get("charge"),
                "smiles": struct_data.get("smiles") or data.get("smiles"),
                "inchi": struct_data.get("standard_inchi") or data.get("inchi"),
                "inchikey": struct_data.get("standard_inchi_key") or data.get("inchikey"),
                "source_api": "chebi_2_rest",
            }
            title = display_name or chebi_id
        except DatabaseError as exc:
            chebi2_error = str(exc)
            # Honest fallback to EMBL-EBI OLS4 ontology REST API (never SOAP)
            used_fallback = True
            ols_iri = f"http://purl.obolibrary.org/obo/CHEBI_{num_id}"
            data, url = fetch_json_bounded(
                f"{OLS4_BASE}ontologies/chebi/terms",
                params={"iri": ols_iri},
                client=client,
                transport=transport,
                timeout=timeout,
            )
            urls.append(url)
            raw_payload["ols4"] = data
            emb = data.get("_embedded") if isinstance(data, dict) else None
            terms = (emb.get("terms") if isinstance(emb, dict) else None) or []
            term = terms[0] if (terms and isinstance(terms[0], dict)) else {}
            desc_val = term.get("description")
            definition = desc_val[0] if isinstance(desc_val, list) and desc_val else (desc_val if isinstance(desc_val, str) else None)
            normalized = {
                "chebi_id": term.get("obo_id") or chebi_id,
                "name": term.get("label"),
                "definition": definition,
                "synonyms": term.get("synonyms") if isinstance(term.get("synonyms"), list) else [],
                "source_api": "ols4_fallback",
                "fallback_reason": chebi2_error,
            }
            title = term.get("label") or chebi_id
        acc_label = chebi_id
    else:
        data, url = fetch_json_bounded(
            f"{OLS4_BASE}search",
            params={"q": query_or_accession, "ontology": "chebi", "rows": "15"},
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["ols4_search"] = data
        resp_obj = data.get("response") if isinstance(data, dict) else None
        docs = (resp_obj.get("docs") if isinstance(resp_obj, dict) else None) or []
        results_list = []
        for d in docs[:15]:
            if isinstance(d, dict):
                dv = d.get("description")
                desc_str = dv[0] if isinstance(dv, list) and dv else (dv if isinstance(dv, str) else None)
                results_list.append({
                    "chebi_id": d.get("obo_id"),
                    "name": d.get("label"),
                    "description": desc_str,
                })
        normalized = {
            "query": query_or_accession,
            "count": len(results_list),
            "results": results_list,
            "source_api": "ols4_search",
        }
        acc_label = query_or_accession
        title = f"ChEBI search: {query_or_accession} ({len(results_list)} hit(s))"

    note = (
        "Retrieved via EMBL-EBI OLS4 fallback (ChEBI 2.0 REST unavailable)."
        if used_fallback
        else "Retrieved via ChEBI 2.0 REST API / OLS4 (retired SOAP services are NOT used)."
    )
    return {
        "provider": "chebi",
        "accession": acc_label,
        "title": title,
        "data_type": "chemical",
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="chebi",
            provider_name="ChEBI 2.0",
            accession=acc_label,
            urls=urls or [CHEBI2_BASE],
            source_type="curated",
            facets=facets,
            notes=note,
        ),
    }


CHEBI_SPEC = ProviderSpec(
    provider_id="chebi",
    display_name="ChEBI 2.0",
    category="chemical",
    description="Chemical Entities of Biological Interest via ChEBI 2.0 REST API with OLS4 fallback (no SOAP).",
    base_url=CHEBI2_BASE,
    example_accessions=("CHEBI:15377", "17234", "glucose"),
    accession_regex=r"^(?:CHEBI:)?[0-9]{1,8}$",
    allow_search=True,
    default_source_type="curated",
    data_type_default="chemical",
    data_facets=(
        DataFacet("metadata", "Entity Metadata", "ChEBI ID, name, definition, and synonyms.", default=True, format="json"),
        DataFacet("chemical_properties", "Formula & Identifiers", "Molecular formula, mass, charge, SMILES, InChI.", default=True, format="json"),
        DataFacet("annotations", "Ontology Annotations", "OLS4 ontology annotations when available.", default=False, format="json"),
    ),
    fetcher=_fetch_chebi,
    notes="Uses ChEBI 2.0 REST API with OLS4 REST fallback. Retired ChEBI SOAP services are never called.",
)
