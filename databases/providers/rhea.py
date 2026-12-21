"""Rhea balanced biochemical reactions REST adapter."""

from __future__ import annotations

import csv
import io
from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS, _http_get_bounded
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance

RHEA_BASE = "https://www.rhea-db.org/rhea/"


def _parse_rhea_tsv(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    rows: list[dict[str, str]] = []
    for row in reader:
        cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        if cleaned:
            rows.append(cleaned)
        if len(rows) >= 25:
            break
    return rows


def _fetch_rhea(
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
        rhea_id = query_or_accession.upper().replace("RHEA:", "")
        search_q = f"rhea-id:{rhea_id}"
        acc_label = f"RHEA:{rhea_id}"
    else:
        search_q = query_or_accession
        acc_label = query_or_accession

    params = {
        "query": search_q,
        "columns": "rhea-id,equation,ec,chebi-id,uniprot",
        "format": "tsv",
        "limit": "15",
    }
    body, resolved_url = _http_get_bounded(
        RHEA_BASE, params=params, client=client, transport=transport, timeout=timeout
    )
    text = body.decode("utf-8", errors="replace").strip()
    reactions: list[dict[str, Any]] = []
    if "\t" in text and "\n" in text:
        reactions = _parse_rhea_tsv(text)
    elif text:
        # Graceful fallback if upstream returns non-TSV / plain text / JSON format
        reactions = [{"raw_text": text[:2000]}]

    title = acc_label
    if reactions and "Equation" in reactions[0]:
        title = reactions[0]["Equation"]
    elif reactions and "equation" in reactions[0]:
        title = reactions[0]["equation"]

    return {
        "provider": "rhea",
        "accession": acc_label,
        "title": title,
        "data_type": "reaction",
        "normalized": {
            "query": search_q,
            "count": len(reactions),
            "reactions": reactions,
        },
        "raw": {"tsv": text[:100_000]},
        "provenance": build_provider_provenance(
            provider_id="rhea",
            provider_name="Rhea Reaction Database",
            accession=acc_label,
            urls=[resolved_url],
            source_type="curated",
            facets=facets,
            notes="Curated balanced biochemical reactions from Rhea (CC-BY 4.0).",
        ),
    }


RHEA_SPEC = ProviderSpec(
    provider_id="rhea",
    display_name="Rhea",
    category="reaction",
    description="Expert-curated, mass- and charge-balanced biochemical reactions (Rhea ID or keyword search).",
    base_url=RHEA_BASE,
    example_accessions=("RHEA:10000", "10000", "hexokinase"),
    accession_regex=r"^(?:RHEA:)?[0-9]{4,7}$",
    allow_search=True,
    default_source_type="curated",
    data_type_default="reaction",
    data_facets=(
        DataFacet("reactions", "Balanced Reactions", "Reaction equation, EC numbers, ChEBI participants.", default=True, format="tsv"),
    ),
    fetcher=_fetch_rhea,
    notes="Uses Rhea public REST TSV endpoint (gracefully handles alternate response formats).",
)
