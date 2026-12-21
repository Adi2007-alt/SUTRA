"""UniProtKB REST API provider adapter with selectable facets."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    fetch_uniprot_entry,
    validate_uniprot_accession,
)
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance

UNIPROT_BASE = "https://rest.uniprot.org/uniprotkb/"


def _fetch_uniprot(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    acc = validate_uniprot_accession(query_or_accession)
    entry = fetch_uniprot_entry(
        acc,
        cache=cache,
        client=client,
        transport=transport,
        ttl_seconds=ttl_seconds,
        timeout=timeout,
    )
    normalized: dict[str, Any] = {
        "accession": entry["accession"],
        "uniprot_id": entry.get("uniprot_id"),
        "protein_name": entry.get("protein_name"),
        "gene_name": entry.get("gene_name"),
        "organism": entry.get("organism"),
    }
    if "metadata" in facets or "annotations" in facets:
        normalized["function_summary"] = entry.get("function_summary")
    if "sequence" in facets:
        normalized["sequence"] = entry.get("sequence")
        normalized["length"] = entry.get("length")
    if "features" in facets:
        normalized["features"] = entry.get("features") or []
    if "disulfides" in facets:
        normalized["disulfide_bonds"] = [
            f for f in (entry.get("features") or []) if f.get("type") == "Disulfide bond"
        ]
    if "xrefs" in facets:
        normalized["pdb_cross_refs"] = entry.get("pdb_cross_refs") or []

    return {
        "provider": "uniprot",
        "accession": entry["accession"],
        "title": entry.get("protein_name") or acc,
        "data_type": "protein",
        "normalized": normalized,
        "raw": entry,
        "provenance": build_provider_provenance(
            provider_id="uniprot",
            provider_name="UniProtKB REST API",
            accession=entry["accession"],
            urls=[entry["provenance"]["url"]],
            source_type="curated",
            facets=facets,
            cache_hit=entry["provenance"].get("cache_hit", False),
            notes="Retrieved from UniProtKB REST API (Swiss-Prot/TrEMBL). Verify reviewed status per entry.",
        ),
    }


UNIPROT_SPEC = ProviderSpec(
    provider_id="uniprot",
    display_name="UniProtKB",
    category="protein",
    description="Curated protein sequences, domains, active sites, disulfide annotations, and PDB cross-references.",
    base_url=UNIPROT_BASE,
    example_accessions=("P01308", "P04637", "P69905"),
    accession_regex=r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[0-9]+)?$",
    default_source_type="curated",
    data_type_default="protein",
    data_facets=(
        DataFacet("metadata", "Metadata & Function", "Protein name, gene, organism, and function summary.", default=True, format="json"),
        DataFacet("sequence", "Protein Sequence", "Canonical amino acid sequence and length.", default=True, format="json"),
        DataFacet("features", "Domains & Active Sites", "Signal peptides, chains, domains, active/binding sites.", default=True, format="json"),
        DataFacet("disulfides", "Disulfide Bonds", "Annotated disulfide bond positions.", default=False, format="json"),
        DataFacet("xrefs", "Cross-References (PDB)", "Linked experimental PDB structure IDs.", default=True, format="json"),
    ),
    fetcher=_fetch_uniprot,
)
