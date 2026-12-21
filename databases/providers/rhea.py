"""Rhea balanced biochemical reactions REST adapter."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import DEFAULT_TIMEOUT_SECONDS, DatabaseLookupError, _http_get_bounded
from databases.registry import DataFacet, ProviderSpec, build_provider_provenance

RHEA_BASE = "https://www.rhea-db.org/rhea/"


def _parse_rhea_tsv(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    if not reader.fieldnames:
        return []
    rows: list[dict[str, str]] = []
    for row in reader:
        cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k and k.strip()}
        if cleaned and any(cleaned.values()):
            rows.append(cleaned)
        if len(rows) >= 25:
            break
    return rows


def _extract_rhea_equation(row: dict[str, Any]) -> str:
    for key in ("Equation", "equation", "REACTION_EQUATION", "reactionEquation"):
        val = row.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for k, v in row.items():
        if "equation" in str(k).lower() and isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _extract_rhea_id(row: dict[str, Any]) -> str:
    for key in ("Reaction identifier", "Rhea ID", "rhea-id", "id", "rheaId"):
        val = row.get(key)
        if val is not None and str(val).strip():
            s = str(val).strip()
            return s if s.upper().startswith("RHEA:") else f"RHEA:{s}"
    for k, v in row.items():
        if "rhea" in str(k).lower() or str(k).lower() == "id":
            if v is not None and str(v).strip():
                s = str(v).strip()
                return s if s.upper().startswith("RHEA:") else f"RHEA:{s}"
    return ""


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
    parse_warning: Optional[str] = None

    if text.lstrip().lower().startswith(("<!doctype html", "<html")):
        raise DatabaseLookupError(
            "Rhea returned an HTML page instead of TSV reaction data; upstream endpoint may be temporarily unavailable."
        )

    if text.startswith(("{", "[")):
        try:
            parsed_json = json.loads(text)
            items = parsed_json if isinstance(parsed_json, list) else (parsed_json.get("results") or [parsed_json])
            reactions = [it for it in items[:25] if isinstance(it, dict)]
        except ValueError:
            parse_warning = "Upstream returned malformed JSON; showing raw snippet."
            reactions = [{"raw_text": text[:2000]}]
    elif "\t" in text:
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) >= 2:
            reactions = _parse_rhea_tsv("\n".join(lines))
        else:
            # Header-only TSV means zero matching reactions
            reactions = []
    elif text:
        # Graceful fallback if upstream returns plain text format
        reactions = [{"raw_text": text[:2000]}]

    title = acc_label
    if reactions:
        eq = _extract_rhea_equation(reactions[0])
        if eq:
            title = eq

    normalized: dict[str, Any] = {
        "query": search_q,
        "count": len(reactions),
        "reactions": reactions,
    }
    if parse_warning:
        normalized["warning"] = parse_warning

    return {
        "provider": "rhea",
        "accession": acc_label,
        "title": title,
        "data_type": "reaction",
        "normalized": normalized,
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
