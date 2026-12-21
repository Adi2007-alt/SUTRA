"""RCSB PDB experimental structure provider adapter with selectable facets."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    fetch_rcsb_entry,
    fetch_rcsb_structure,
    validate_pdb_id,
)
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance

RCSB_BASE = "https://data.rcsb.org/rest/v1/core/entry/"


def _fetch_rcsb(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    pid = validate_pdb_id(query_or_accession)
    urls: list[str] = []
    normalized: dict[str, Any] = {"pdb_id": pid}
    raw_payload: dict[str, Any] = {}
    title = pid

    if "metadata" in facets or (not {"structure_pdb", "structure_mmcif"} & set(facets)):
        entry = fetch_rcsb_entry(
            pid,
            include_structure=False,
            cache=cache,
            client=client,
            transport=transport,
            ttl_seconds=ttl_seconds,
            timeout=timeout,
        )
        urls.append(entry["provenance"]["url"])
        normalized.update(entry)
        normalized.pop("provenance", None)
        raw_payload["metadata"] = entry
        title = entry.get("title") or pid

    if "structure_pdb" in facets:
        s_pdb = fetch_rcsb_structure(
            pid,
            fmt="pdb",
            cache=cache,
            client=client,
            transport=transport,
            ttl_seconds=ttl_seconds,
            timeout=timeout,
        )
        urls.append(s_pdb["provenance"]["url"])
        normalized["structure"] = {
            "format": "pdb",
            "size_bytes": s_pdb["size_bytes"],
            "content": s_pdb["content"],
        }
        raw_payload["pdb"] = s_pdb["content"]

    if "structure_mmcif" in facets:
        s_cif = fetch_rcsb_structure(
            pid,
            fmt="mmcif",
            cache=cache,
            client=client,
            transport=transport,
            ttl_seconds=ttl_seconds,
            timeout=timeout,
        )
        urls.append(s_cif["provenance"]["url"])
        if "structure" not in normalized:
            normalized["structure"] = {
                "format": "mmcif",
                "size_bytes": s_cif["size_bytes"],
                "content": s_cif["content"],
            }
        normalized["structure_mmcif"] = {
            "format": "mmcif",
            "size_bytes": s_cif["size_bytes"],
            "content": s_cif["content"],
        }
        raw_payload["mmcif"] = s_cif["content"]

    return {
        "provider": "rcsb",
        "accession": pid,
        "title": title,
        "data_type": "structure",
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="rcsb",
            provider_name="RCSB PDB",
            accession=pid,
            urls=urls or [RCSB_BASE],
            source_type="experimental",
            facets=facets,
            notes="Experimental 3D structure record from RCSB PDB (X-ray, cryo-EM, or NMR).",
        ),
    }


RCSB_SPEC = ProviderSpec(
    provider_id="rcsb",
    display_name="RCSB PDB",
    category="structure",
    description="Experimental 3D biomolecular structure metadata and PDB/mmCIF coordinate files.",
    base_url=RCSB_BASE,
    example_accessions=("4INS", "1CRN", "1TRZ"),
    accession_regex=r"^[0-9][A-Za-z0-9]{3}$",
    default_source_type="experimental",
    data_type_default="structure",
    data_facets=(
        DataFacet("metadata", "Structure Metadata", "Title, experimental method, resolution, release date.", default=True, format="json"),
        DataFacet("structure_pdb", "PDB Coordinates", "Raw legacy PDB coordinate text.", default=False, format="pdb"),
        DataFacet("structure_mmcif", "mmCIF Coordinates", "Raw mmCIF coordinate text.", default=False, format="mmcif"),
    ),
    fetcher=_fetch_rcsb,
)
