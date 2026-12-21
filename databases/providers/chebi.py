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
        try:
            data, url = fetch_json_bounded(
                f"{CHEBI2_BASE}compound/{num_id}/",
                client=client,
                transport=transport,
                timeout=timeout,
            )
            urls.append(url)
            raw_payload["chebi2"] = data
            if isinstance(data, dict):
                chem_data = data.get("chemical_data") or {}
                struct_data = data.get("default_structure") or {}
                normalized = {
                    "chebi_id": data.get("chebi_accession") or chebi_id,
                    "name": data.get("name"),
                    "definition": data.get("definition"),
                    "formula": chem_data.get("formula") or data.get("formula"),
                    "mass": chem_data.get("mass") or data.get("mass"),
                    "charge": chem_data.get("charge") or data.get("charge"),
                    "smiles": struct_data.get("smiles") or data.get("smiles"),
                    "inchi": struct_data.get("standard_inchi") or data.get("inchi"),
                    "inchikey": struct_data.get("standard_inchi_key") or data.get("inchikey"),
                    "source_api": "chebi_2_rest",
                }
                title = data.get("name") or chebi_id
        except DatabaseError:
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
            terms = ((data or {}).get("_embedded") or {}).get("terms") or []
            term = terms[0] if terms else {}
            normalized = {
                "chebi_id": term.get("obo_id") or chebi_id,
                "name": term.get("label"),
                "definition": (term.get("description") or [None])[0] if isinstance(term.get("description"), list) else None,
                "synonyms": term.get("synonyms") or [],
                "source_api": "ols4_fallback",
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
        docs = ((data or {}).get("response") or {}).get("docs") or []
        normalized = {
            "query": query_or_accession,
            "count": len(docs),
            "results": [
                {
                    "chebi_id": d.get("obo_id"),
                    "name": d.get("label"),
                    "description": (d.get("description") or [None])[0] if isinstance(d.get("description"), list) else None,
                }
                for d in docs[:15]
                if isinstance(d, dict)
            ],
            "source_api": "ols4_search",
        }
        acc_label = query_or_accession
        title = f"ChEBI search: {query_or_accession} ({len(docs)} hit(s))"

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
