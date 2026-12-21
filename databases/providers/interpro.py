"""InterPro lightweight metadata REST adapter."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

INTERPRO_BASE = "https://www.ebi.ac.uk/interpro/api/entry/interpro/"


def _fetch_interpro(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    acc = query_or_accession.upper()
    data, url = fetch_json_bounded(
        f"{INTERPRO_BASE}{acc}",
        client=client,
        transport=transport,
        timeout=timeout,
    )
    meta = (data or {}).get("metadata") if isinstance(data, dict) else {}
    name_obj = (meta or {}).get("name") or {}
    name = name_obj.get("name") if isinstance(name_obj, dict) else name_obj
    desc_list = (meta or {}).get("description") or []
    desc_text = desc_list[0].get("text") if (desc_list and isinstance(desc_list[0], dict)) else None
    normalized = {
        "accession": (meta or {}).get("accession") or acc,
        "name": name or acc,
        "type": (meta or {}).get("type"),
        "description": desc_text,
        "go_terms": (meta or {}).get("go_terms") or [],
        "member_databases": (meta or {}).get("member_databases") or {},
    }
    return {
        "provider": "interpro",
        "accession": acc,
        "title": name or acc,
        "data_type": "protein",
        "normalized": normalized,
        "raw": data if isinstance(data, dict) else {"data": data},
        "provenance": build_provider_provenance(
            provider_id="interpro",
            provider_name="InterPro REST API",
            accession=acc,
            urls=[url],
            source_type="curated",
            facets=facets,
        ),
    }


INTERPRO_SPEC = ProviderSpec(
    provider_id="interpro",
    display_name="InterPro",
    category="protein",
    description="Protein family, domain, and GO term metadata from EMBL-EBI InterPro.",
    base_url=INTERPRO_BASE,
    example_accessions=("IPR004825", "IPR011615"),
    accession_regex=r"^IPR[0-9]{6}$",
    default_source_type="curated",
    data_type_default="protein",
    data_facets=(
        DataFacet("metadata", "Entry Metadata", "Name, entry type, description, member databases.", default=True, format="json"),
        DataFacet("annotations", "GO Annotations", "Associated Gene Ontology terms.", default=False, format="json"),
    ),
    fetcher=_fetch_interpro,
)
