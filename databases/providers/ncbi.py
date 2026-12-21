"""NCBI E-utilities provider adapter with selectable facets (sequence, genbank, clinvar)."""

from __future__ import annotations

import re
from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    DatabaseNotFoundError,
    _NCBI_PROTEIN_PREFIXES,
    _http_get_bounded,
    fetch_ncbi_fasta,
    validate_ncbi_accession,
)
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance, fetch_json_bounded

NCBI_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def _parse_genbank_cds(text: str) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None
    in_features = False
    for line in text.splitlines():
        if line.startswith("FEATURES"):
            in_features = True
            continue
        if in_features and (line.startswith("ORIGIN") or line.startswith("//")):
            break
        if not in_features:
            continue
        m = re.match(r"^\s{5}(CDS|gene|mRNA|exon|mat_peptide|sig_peptide)\s+(.+)$", line)
        if m:
            if current:
                features.append(current)
            current = {"type": m.group(1), "location": m.group(2).strip(), "qualifiers": {}}
        elif current and line.startswith("                     /"):
            qm = re.match(r"^\s+/([A-Za-z0-9_]+)=(?:\"?([^\"]+)\"?)", line)
            if qm:
                current["qualifiers"][qm.group(1)] = qm.group(2).strip()
        if len(features) >= 40:
            break
    if current and len(features) < 40:
        features.append(current)
    return features


def _fetch_ncbi(
    query_or_accession: str,
    is_accession: bool,
    facets: list[str],
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    cache: Optional[DatabaseCache] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    acc = validate_ncbi_accession(query_or_accession)
    resolved_db = "protein" if acc.startswith(_NCBI_PROTEIN_PREFIXES) else "nuccore"
    urls: list[str] = []
    normalized: dict[str, Any] = {
        "accession": acc,
        "database": resolved_db,
        "molecule_type": "protein" if resolved_db == "protein" else "nucleotide",
    }
    raw_payload: dict[str, Any] = {}
    title = acc

    if "sequence" in facets or "metadata" in facets:
        fasta_rec = fetch_ncbi_fasta(
            acc,
            db=resolved_db,
            cache=cache,
            client=client,
            transport=transport,
            ttl_seconds=ttl_seconds,
            timeout=timeout,
        )
        urls.append(fasta_rec["provenance"]["url"])
        normalized.update({
            "record_id": fasta_rec["record_id"],
            "description": fasta_rec["description"],
            "sequence": fasta_rec["sequence"],
            "length": fasta_rec["length"],
            "fasta_text": fasta_rec["fasta_text"],
        })
        title = fasta_rec["description"] or acc
        raw_payload["fasta"] = fasta_rec["fasta_text"]

    if "genbank" in facets:
        body, gb_url = _http_get_bounded(
            f"{NCBI_BASE}efetch.fcgi",
            params={"db": resolved_db, "id": acc, "rettype": "gb", "retmode": "text"},
            client=client,
            transport=transport,
            timeout=timeout,
        )
        gb_text = body.decode("utf-8", errors="replace")
        urls.append(gb_url)
        raw_payload["genbank"] = gb_text[:200_000]
        normalized["features"] = _parse_genbank_cds(gb_text)

    if "clinvar" in facets:
        # Lightweight ClinVar esearch summary for accession/gene token
        search_term = normalized.get("gene_symbol") or acc.split(".")[0]
        data, cv_url = fetch_json_bounded(
            f"{NCBI_BASE}esearch.fcgi",
            params={"db": "clinvar", "term": search_term, "retmode": "json", "retmax": "10"},
            client=client,
            transport=transport,
            timeout=timeout,
        )
        urls.append(cv_url)
        es = (data or {}).get("esearchresult") or {}
        idlist = es.get("idlist") or []
        normalized["clinvar_summary"] = {
            "query": search_term,
            "total_hits": int(es.get("count", 0)) if str(es.get("count", "")).isdigit() else 0,
            "variation_ids": idlist[:10],
        }
        raw_payload["clinvar"] = data

    data_type = "protein" if resolved_db == "protein" else "dna"
    return {
        "provider": "ncbi",
        "accession": acc,
        "title": title,
        "data_type": data_type,
        "normalized": normalized,
        "raw": raw_payload,
        "provenance": build_provider_provenance(
            provider_id="ncbi",
            provider_name="NCBI E-utilities",
            accession=acc,
            urls=urls or [NCBI_BASE],
            source_type="database_retrieved",
            facets=facets,
        ),
    }


NCBI_SPEC = ProviderSpec(
    provider_id="ncbi",
    display_name="NCBI E-utilities",
    category="sequence",
    description="RefSeq and GenBank nucleotide/protein sequences, CDS features, and ClinVar variant summaries.",
    base_url=NCBI_BASE,
    example_accessions=("NM_000207.3", "NP_000198.1"),
    accession_regex=r"^[A-Za-z]{1,4}_?[0-9]{4,12}(?:\.[0-9]+)?$",
    default_source_type="database_retrieved",
    data_type_default="dna",
    data_facets=(
        DataFacet("sequence", "FASTA Sequence", "Normalized sequence, header, and length.", default=True, format="fasta"),
        DataFacet("genbank", "GenBank / CDS Features", "GenBank flat file and parsed CDS/gene/exon features.", default=False, format="genbank"),
        DataFacet("clinvar", "ClinVar Summary", "Lightweight ClinVar variation ID count matching accession.", default=False, format="json"),
    ),
    fetcher=_fetch_ncbi,
    notes="Free public NCBI E-utilities REST API (rate-limited; no API key required for light use).",
)
