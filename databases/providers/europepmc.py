"""Europe PMC lightweight literature metadata adapter."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

EUROPEPMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest/"


def _fetch_europepmc(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    if is_accession:
        q_upper = query_or_accession.upper()
        if q_upper.startswith("PMC"):
            q = f"PMCID:{q_upper}"
        else:
            q = f"EXT_ID:{q_upper.replace('PMID:', '')}"
    else:
        q = query_or_accession

    data, url = fetch_json_bounded(
        f"{EUROPEPMC_BASE}search",
        params={"query": q, "format": "json", "pageSize": "10"},
        client=client,
        transport=transport,
        timeout=timeout,
    )
    results = (((data or {}).get("resultList") or {}).get("result")) or []
    articles = [
        {
            "pmid": r.get("pmid"),
            "pmcid": r.get("pmcid"),
            "doi": r.get("doi"),
            "title": r.get("title"),
            "author_string": r.get("authorString"),
            "journal": r.get("journalTitle"),
            "pub_year": r.get("pubYear"),
        }
        for r in results[:10]
        if isinstance(r, dict)
    ]
    title = articles[0]["title"] if (articles and articles[0].get("title")) else query_or_accession
    return {
        "provider": "europepmc",
        "accession": query_or_accession,
        "title": title,
        "data_type": "literature",
        "normalized": {
            "query": query_or_accession,
            "hit_count": (data or {}).get("hitCount", len(articles)),
            "articles": articles,
        },
        "raw": data if isinstance(data, dict) else {"data": data},
        "provenance": build_provider_provenance(
            provider_id="europepmc",
            provider_name="Europe PMC REST API",
            accession=query_or_accession,
            urls=[url],
            source_type="database_retrieved",
            facets=facets,
        ),
    }


EUROPEPMC_SPEC = ProviderSpec(
    provider_id="europepmc",
    display_name="Europe PMC",
    category="literature",
    description="Open biomedical literature metadata lookup by PMID, PMCID, or keyword.",
    base_url=EUROPEPMC_BASE,
    example_accessions=("PMID:2624387", "PMC123456", "human insulin"),
    accession_regex=r"^(?:PMID:[0-9]{1,10}|PMC[0-9]{1,10}|[0-9]{1,10})$",
    allow_search=True,
    default_source_type="database_retrieved",
    data_type_default="literature",
    data_facets=(
        DataFacet("metadata", "Article Metadata", "Title, authors, journal, year, DOI, PMID/PMCID.", default=True, format="json"),
        DataFacet("literature", "Citation Search", "Top matching articles (capped at 10).", default=False, format="json"),
    ),
    fetcher=_fetch_europepmc,
)
