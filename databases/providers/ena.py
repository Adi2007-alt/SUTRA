"""ENA (European Nucleotide Archive) Browser API adapter."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    _http_get_bounded,
    _parse_single_fasta,
)
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance

ENA_BASE = "https://www.ebi.ac.uk/ena/browser/api/"


def _fetch_ena(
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
    urls: list[str] = []
    normalized: dict[str, Any] = {"accession": acc}
    raw_payload: dict[str, Any] = {}
    title = acc

    if "sequence" in facets:
        body, url = _http_get_bounded(
            f"{ENA_BASE}fasta/{acc}",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        fasta_text = body.decode("utf-8", errors="replace").strip()
        rec_id, desc, seq = _parse_single_fasta(fasta_text, fallback_id=acc)
        normalized.update({
            "record_id": rec_id,
            "description": desc,
            "sequence": seq,
            "length": len(seq),
            "fasta_text": fasta_text,
        })
        title = desc or acc
        raw_payload["fasta"] = fasta_text

    if "embl" in facets:
        body, url = _http_get_bounded(
            f"{ENA_BASE}embl/{acc}",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        embl_text = body.decode("utf-8", errors="replace")
        raw_payload["embl"] = embl_text[:200_000]
        normalized["embl_preview"] = embl_text[:4000]

    if "metadata" in facets:
        body, url = _http_get_bounded(
            f"{ENA_BASE}xml/{acc}",
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(url)
        xml_text = body.decode("utf-8", errors="replace")
        raw_payload["xml"] = xml_text[:200_000]
        normalized["xml_size_bytes"] = len(body)

    return {
        "provider": "ena",
        "accession": acc,
        "title": title,
        "data_type": "dna",
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="ena",
            provider_name="ENA (European Nucleotide Archive)",
            accession=acc,
            urls=urls or [ENA_BASE],
            source_type="database_retrieved",
            facets=facets,
        ),
    }


ENA_SPEC = ProviderSpec(
    provider_id="ena",
    display_name="ENA",
    category="sequence",
    description="European Nucleotide Archive FASTA sequences, EMBL flat files, and XML metadata.",
    base_url=ENA_BASE,
    example_accessions=("V00565", "AH002844.2"),
    accession_regex=r"^[A-Za-z]{1,6}[0-9]{5,12}(?:\.[0-9]+)?$",
    default_source_type="database_retrieved",
    data_type_default="dna",
    data_facets=(
        DataFacet("sequence", "FASTA Sequence", "Nucleotide sequence in FASTA format.", default=True, format="fasta"),
        DataFacet("embl", "EMBL Flat File", "Annotated EMBL sequence flat file.", default=False, format="embl"),
        DataFacet("metadata", "XML Metadata", "Full ENA XML record metadata.", default=False, format="xml"),
    ),
    fetcher=_fetch_ena,
)
