"""Reactome ContentService REST API adapter (pathways & reactions)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

REACTOME_BASE = "https://reactome.org/ContentService/"


def _fetch_reactome(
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
    normalized: dict[str, Any] = {"query": query_or_accession}
    raw_payload: dict[str, Any] = {}
    title = query_or_accession
    data_type = "pathway"

    if is_accession:
        acc = query_or_accession.upper()
        data, url = fetch_json_bounded(
            f"{REACTOME_BASE}data/query/{acc}",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["entry"] = data
        if isinstance(data, dict):
            normalized.update({
                "st_id": data.get("stId") or acc,
                "name": data.get("displayName"),
                "schema_class": data.get("schemaClass"),
                "species_name": data.get("speciesName"),
                "summary": (
                    (data.get("summation") or [{}])[0].get("text")
                    if isinstance(data.get("summation"), list) and data.get("summation")
                    else None
                ),
            })
            title = data.get("displayName") or acc
            if "reaction" in (data.get("schemaClass") or "").lower():
                data_type = "reaction"

        if "reactions" in facets:
            events, ev_url = fetch_json_bounded(
                f"{REACTOME_BASE}data/pathway/{acc}/containedEvents",
                client=client,
                transport=transport,
                timeout=timeout,
            )
            urls.append(ev_url)
            raw_payload["contained_events"] = events
            if isinstance(events, list):
                normalized["contained_events"] = [
                    {
                        "st_id": ev.get("stId"),
                        "name": ev.get("displayName"),
                        "schema_class": ev.get("schemaClass"),
                    }
                    for ev in events[:40]
                    if isinstance(ev, dict)
                ]
    else:
        data, url = fetch_json_bounded(
            f"{REACTOME_BASE}search/query",
            params={"query": query_or_accession, "cluster": "true"},
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["search"] = data
        hits: list[dict[str, Any]] = []
        if isinstance(data, dict):
            for group in data.get("results") or []:
                for entry in (group.get("entries") or [])[:15]:
                    if isinstance(entry, dict):
                        hits.append({
                            "st_id": entry.get("stId"),
                            "name": entry.get("name"),
                            "type": group.get("typeName"),
                            "species": entry.get("species"),
                        })
        normalized["results"] = hits[:25]
        title = f"Reactome search: {query_or_accession} ({len(hits)} hit(s))"

    return {
        "provider": "reactome",
        "accession": query_or_accession.upper() if is_accession else query_or_accession,
        "title": title,
        "data_type": data_type,
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="reactome",
            provider_name="Reactome ContentService",
            accession=query_or_accession,
            urls=urls or [REACTOME_BASE],
            source_type="curated",
            facets=facets,
            notes="Curated biological pathways and reactions from Reactome (openly licensed CC-BY).",
        ),
    }


REACTOME_SPEC = ProviderSpec(
    provider_id="reactome",
    display_name="Reactome",
    category="pathway",
    description="Curated human and model-organism biological pathways, contained events, and keyword search.",
    base_url=REACTOME_BASE,
    example_accessions=("R-HSA-74751", "R-HSA-1640170", "insulin signaling"),
    accession_regex=r"^R-[A-Z]{3}-[0-9]{3,10}(?:\.[0-9]+)?$",
    allow_search=True,
    default_source_type="curated",
    data_type_default="pathway",
    data_facets=(
        DataFacet("pathways", "Pathway / Entry Detail", "Curated pathway summary, species, and class.", default=True, format="json"),
        DataFacet("reactions", "Contained Reactions / Events", "Sub-pathways and reaction events contained in a pathway.", default=False, format="json"),
    ),
    fetcher=_fetch_reactome,
)
