"""PubChem PUG REST API adapter (properties, SMILES/InChI, formula, weight, SDF)."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS, _http_get_bounded
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

PUBCHEM_BASE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/"
_PROPS = "MolecularFormula,MolecularWeight,CanonicalSMILES,IsomericSMILES,InChI,InChIKey,IUPACName"


def _fetch_pubchem(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    id_seg = f"compound/cid/{query_or_accession}" if is_accession else f"compound/name/{quote(query_or_accession, safe='')}"
    urls: list[str] = []
    normalized: dict[str, Any] = {"query": query_or_accession}
    raw_payload: dict[str, Any] = {}
    title = query_or_accession

    if "chemical_properties" in facets or "metadata" in facets:
        data, url = fetch_json_bounded(
            f"{PUBCHEM_BASE}{id_seg}/property/{_PROPS}/JSON",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["properties"] = data
        props = ((data or {}).get("PropertyTable") or {}).get("Properties") or []
        if props and isinstance(props[0], dict):
            p0 = props[0]
            normalized.update({
                "cid": p0.get("CID"),
                "molecular_formula": p0.get("MolecularFormula"),
                "molecular_weight": p0.get("MolecularWeight"),
                "canonical_smiles": p0.get("CanonicalSMILES") or p0.get("ConnectivitySMILES"),
                "isomeric_smiles": p0.get("IsomericSMILES"),
                "inchi": p0.get("InChI"),
                "inchikey": p0.get("InChIKey"),
                "iupac_name": p0.get("IUPACName"),
            })
            title = p0.get("IUPACName") or f"PubChem CID {p0.get('CID')}"

    if "sdf" in facets:
        body, sdf_url = _http_get_bounded(
            f"{PUBCHEM_BASE}{id_seg}/SDF",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(sdf_url)
        sdf_text = body.decode("utf-8", errors="replace")
        raw_payload["sdf"] = sdf_text[:200_000]
        normalized["sdf_size_bytes"] = len(body)
        normalized["sdf_preview"] = sdf_text[:4000]

    acc_label = f"CID:{normalized['cid']}" if normalized.get("cid") else query_or_accession
    return {
        "provider": "pubchem",
        "accession": acc_label,
        "title": title,
        "data_type": "chemical",
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="pubchem",
            provider_name="PubChem PUG REST",
            accession=acc_label,
            urls=urls or [PUBCHEM_BASE],
            source_type="database_retrieved",
            facets=facets,
        ),
    }


PUBCHEM_SPEC = ProviderSpec(
    provider_id="pubchem",
    display_name="PubChem",
    category="chemical",
    description="Small-molecule chemical properties (SMILES, InChI, formula, molecular weight) and SDF coordinates.",
    base_url=PUBCHEM_BASE,
    example_accessions=("2244", "5793", "aspirin"),
    accession_regex=r"^[0-9]{1,12}$",
    allow_search=True,
    default_source_type="database_retrieved",
    data_type_default="chemical",
    data_facets=(
        DataFacet("chemical_properties", "Chemical Properties", "Formula, molecular weight, SMILES, InChI, IUPAC name.", default=True, format="json"),
        DataFacet("metadata", "Compound Summary", "CID and basic compound identifiers.", default=False, format="json"),
        DataFacet("sdf", "SDF Structure File", "2D/3D structure-data file (SDF).", default=False, format="sdf"),
    ),
    fetcher=_fetch_pubchem,
)
