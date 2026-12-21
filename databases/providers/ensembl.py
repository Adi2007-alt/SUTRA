"""Ensembl REST API adapter (lookup, sequence, xrefs, variation)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS, _http_get_bounded
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

ENSEMBL_BASE = "https://rest.ensembl.org/"


def _fetch_ensembl(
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
    headers = {"Accept": "application/json"}
    urls: list[str] = []
    normalized: dict[str, Any] = {"accession": acc}
    raw_payload: dict[str, Any] = {}
    title = acc

    if "metadata" in facets:
        data, url = fetch_json_bounded(
            f"{ENSEMBL_BASE}lookup/id/{acc}",
            params={"expand": "1"},
            headers=headers,
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["lookup"] = data
        if isinstance(data, dict):
            normalized.update({
                "id": data.get("id") or acc,
                "display_name": data.get("display_name"),
                "description": data.get("description"),
                "biotype": data.get("biotype"),
                "species": data.get("species"),
                "assembly_name": data.get("assembly_name"),
                "seq_region_name": data.get("seq_region_name"),
                "start": data.get("start"),
                "end": data.get("end"),
                "strand": data.get("strand"),
            })
            title = data.get("display_name") or data.get("description") or acc

    if "sequence" in facets:
        seq_data, url = fetch_json_bounded(
            f"{ENSEMBL_BASE}sequence/id/{acc}",
            headers=headers,
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["sequence"] = seq_data
        if isinstance(seq_data, dict):
            seq_str = (seq_data.get("seq") or "").upper()
            normalized["sequence"] = seq_str
            normalized["length"] = len(seq_str)
            normalized["molecule"] = seq_data.get("molecule")

    if "xrefs" in facets:
        xrefs, url = fetch_json_bounded(
            f"{ENSEMBL_BASE}xrefs/id/{acc}",
            headers=headers,
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["xrefs"] = xrefs
        if isinstance(xrefs, list):
            normalized["xrefs"] = [
                {
                    "dbname": x.get("dbname"),
                    "primary_id": x.get("primary_id"),
                    "display_id": x.get("display_id"),
                }
                for x in xrefs[:30]
                if isinstance(x, dict)
            ]

    if "variation" in facets:
        # Overlap variation works on gene/transcript IDs
        vars_data, url = fetch_json_bounded(
            f"{ENSEMBL_BASE}overlap/id/{acc}",
            params={"feature": "variation"},
            headers=headers,
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        raw_payload["variation"] = vars_data[:50] if isinstance(vars_data, list) else vars_data
        if isinstance(vars_data, list):
            normalized["variations"] = [
                {
                    "id": v.get("id"),
                    "consequence_type": v.get("consequence_type"),
                    "clinical_significance": v.get("clinical_significance"),
                    "start": v.get("start"),
                    "end": v.get("end"),
                }
                for v in vars_data[:30]
                if isinstance(v, dict)
            ]

    mol = (normalized.get("molecule") or "").lower()
    data_type = "protein" if (mol == "protein" or acc.startswith("ENSP")) else "dna"
    return {
        "provider": "ensembl",
        "accession": acc,
        "title": title,
        "data_type": data_type,
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="ensembl",
            provider_name="Ensembl REST API",
            accession=acc,
            urls=urls or [ENSEMBL_BASE],
            source_type="database_retrieved",
            facets=facets,
        ),
    }


ENSEMBL_SPEC = ProviderSpec(
    provider_id="ensembl",
    display_name="Ensembl",
    category="genome",
    description="Gene, transcript, and protein lookup, sequences, external xrefs, and overlapping variation.",
    base_url=ENSEMBL_BASE,
    example_accessions=("ENSG00000254647", "ENST00000381330", "ENSP00000370731"),
    accession_regex=r"^ENS[A-Z]{0,4}[GTPE][0-9]{11}(?:\.[0-9]+)?$",
    default_source_type="database_retrieved",
    data_type_default="dna",
    data_facets=(
        DataFacet("metadata", "Gene/Transcript Lookup", "Symbol, biotype, coordinates, assembly, and species.", default=True, format="json"),
        DataFacet("sequence", "Sequence", "Genomic/cDNA/protein sequence.", default=False, format="json"),
        DataFacet("xrefs", "Cross-References", "External database xrefs (HGNC, UniProt, RefSeq).", default=False, format="json"),
        DataFacet("variation", "Overlapping Variations", "Variant IDs and consequence types (capped at 30).", default=False, format="json"),
    ),
    fetcher=_fetch_ensembl,
)
