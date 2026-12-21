"""AlphaFold Protein Structure Database adapter (explicitly tagged 'predicted')."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    DatabaseNotFoundError,
    _http_get_bounded,
    validate_uniprot_accession,
)
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

ALPHAFOLD_BASE = "https://alphafold.ebi.ac.uk/api/prediction/"


def _fetch_alphafold(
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
    data, meta_url = fetch_json_bounded(
        f"{ALPHAFOLD_BASE}{acc}",
        client=client,
        transport=transport,
        timeout=timeout,
    )
    entries = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    if not entries:
        raise DatabaseNotFoundError(f"No AlphaFold prediction found for UniProt accession '{acc}'.")

    pred = entries[0]
    urls: list[str] = [meta_url]
    pdb_url = pred.get("pdbUrl")
    cif_url = pred.get("cifUrl")
    global_plddt = pred.get("globalMetricValue")

    normalized: dict[str, Any] = {
        "uniprot_accession": pred.get("uniprotAccession") or acc,
        "entry_id": pred.get("entryId"),
        "gene": pred.get("gene"),
        "organism": pred.get("organismScientificName"),
        "description": pred.get("uniprotDescription"),
        "model_version": pred.get("latestVersion"),
        "global_plddt": global_plddt,
        "confidence_note": "AlphaFold structure is computationally PREDICTED (not experimental).",
        "pdb_url": pdb_url,
        "cif_url": cif_url,
        "pae_image_url": pred.get("paeImageUrl"),
    }
    raw_payload: dict[str, Any] = {"prediction_metadata": pred}

    if "structure_pdb" in facets and pdb_url:
        body, resolved_pdb = _http_get_bounded(
            pdb_url, client=client, transport=transport, timeout=timeout
        )
        urls.append(resolved_pdb)
        pdb_text = body.decode("utf-8", errors="replace")
        normalized["structure"] = {
            "format": "pdb",
            "size_bytes": len(body),
            "content": pdb_text,
        }
        raw_payload["pdb"] = pdb_text

    if "structure_mmcif" in facets and cif_url:
        body, resolved_cif = _http_get_bounded(
            cif_url, client=client, transport=transport, timeout=timeout
        )
        urls.append(resolved_cif)
        cif_text = body.decode("utf-8", errors="replace")
        if "structure" not in normalized:
            normalized["structure"] = {
                "format": "mmcif",
                "size_bytes": len(body),
                "content": cif_text,
            }
        normalized["structure_mmcif"] = {
            "format": "mmcif",
            "size_bytes": len(body),
            "content": cif_text,
        }
        raw_payload["mmcif"] = cif_text

    title = pred.get("uniprotDescription") or pred.get("entryId") or f"AlphaFold {acc}"
    return {
        "provider": "alphafold",
        "accession": acc,
        "title": f"{title} (Predicted)",
        "data_type": "structure",
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="alphafold",
            provider_name="AlphaFold Protein Structure DB",
            accession=acc,
            urls=urls,
            source_type="predicted",
            facets=facets,
            notes=(
                "Computationally PREDICTED protein structure from AlphaFold DB "
                "(DeepMind/EMBL-EBI). Check pLDDT confidence scores; NOT an experimental PDB structure."
            ),
        ),
    }


ALPHAFOLD_SPEC = ProviderSpec(
    provider_id="alphafold",
    display_name="AlphaFold DB",
    category="structure",
    description="Predicted 3D protein structures with pLDDT confidence metadata (tagged PREDICTED, not experimental).",
    base_url=ALPHAFOLD_BASE,
    example_accessions=("P01308", "P04637"),
    accession_regex=r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[0-9]+)?$",
    default_source_type="predicted",
    data_type_default="structure",
    data_facets=(
        DataFacet("metadata", "pLDDT & Model Metadata", "Global pLDDT score, version, PDB/mmCIF URLs.", default=True, format="json"),
        DataFacet("structure_pdb", "Predicted PDB File", "Download predicted PDB coordinates.", default=False, format="pdb"),
        DataFacet("structure_mmcif", "Predicted mmCIF File", "Download predicted mmCIF coordinates.", default=False, format="mmcif"),
    ),
    fetcher=_fetch_alphafold,
    notes="All records are explicitly tagged source_type='predicted'.",
)
