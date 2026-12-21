"""Concurrent Universal Biological Database Search Engine for SŪTRA.

Pure-Python module (zero FastAPI / Starlette / UI dependency) with injectable
``httpx.BaseTransport`` for 100% offline deterministic testing.

Features:
  - Strict anti-SSRF / injection guard before any network call.
  - Automatic query classification (accession/ID patterns vs free-text names).
  - Lightweight name/keyword search across 11 public providers; AlphaFold is
    honestly reported as ID-only ("use UniProt name hit to jump here").
  - Concurrent execution with ``ThreadPoolExecutor(max_workers=8)`` and strict
    per-provider timeouts so one slow/failing site never blocks others.
  - Score-ranked unified hits preserving exact provenance tags
    (``experimental``, ``predicted``, ``curated``, ``database_retrieved``).
  - Smart cross-provider suggestion helper for legacy 400 validation errors.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import quote

import httpx

from databases.cache import DatabaseCache
from databases.clients import (
    DatabaseError,
    DatabaseLookupError,
    DatabaseNotFoundError,
    DatabaseRateLimitError,
    DatabaseTimeoutError,
    DatabaseValidationError,
    _http_get_bounded,
)
from databases.providers.rhea import _extract_rhea_equation, _extract_rhea_id, _parse_rhea_tsv
from databases.registry import SAFE_SEARCH_RE, fetch_json_bounded, get_provider_catalog, list_providers

DEFAULT_MAX_RESULTS_PER_PROVIDER = 5
DEFAULT_SEARCH_TIMEOUT_SECONDS = 6.0
DEFAULT_MAX_WORKERS = 8

_FORBIDDEN_TOKENS = ("://", "..", "/", "\\", "?", "&", "#", "@", "\x00", "\r", "\n", ";", "<", ">", "`")

# Accession / ID pattern matchers (checked in specificity order)
_PATTERNS: list[tuple[str, str, re.Pattern[str], tuple[str, ...]]] = [
    ("reactome", "Reactome Pathway/Reaction ID", re.compile(r"^R-[A-Z]{3}-[0-9]{3,10}(?:\.[0-9]+)?$", re.I), ("reactome",)),
    ("rhea", "Rhea Reaction ID", re.compile(r"^RHEA:[0-9]{4,7}$", re.I), ("rhea",)),
    ("chebi", "ChEBI Compound ID", re.compile(r"^CHEBI:[0-9]{1,8}$", re.I), ("chebi",)),
    ("interpro", "InterPro Domain/Family ID", re.compile(r"^IPR[0-9]{6}$", re.I), ("interpro",)),
    ("ensembl", "Ensembl Gene/Transcript/Protein ID", re.compile(r"^ENS[A-Z]{0,4}[GTPE][0-9]{11}(?:\.[0-9]+)?$", re.I), ("ensembl",)),
    ("pmcid", "Europe PMC PMCID", re.compile(r"^PMC[0-9]{1,10}$", re.I), ("europepmc",)),
    ("pmid", "PubMed / Europe PMC PMID", re.compile(r"^PMID:[0-9]{1,10}$", re.I), ("europepmc",)),
    ("refseq", "NCBI RefSeq Accession", re.compile(r"^(?:NM|NP|NC|XM|XP|NR|XR|WP|YP|AP|ZP|NG|NT|NW|AC|NZ)_[0-9]{4,12}(?:\.[0-9]+)?$", re.I), ("ncbi",)),
    ("numeric_id", "Numeric ID (PubChem CID / ChEBI / Rhea / PMID)", re.compile(r"^[0-9]{1,12}$"), ("pubchem", "chebi", "rhea", "europepmc")),
    ("pdb", "RCSB PDB 4-char Structure ID", re.compile(r"^[0-9][A-Za-z0-9]{3}$"), ("rcsb",)),
    ("uniprot", "UniProtKB Accession", re.compile(r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[0-9]+)?$", re.I), ("uniprot", "alphafold")),
    ("ena_genbank", "ENA / GenBank Nucleotide Accession", re.compile(r"^[A-Za-z]{1,6}[0-9]{5,12}(?:\.[0-9]+)?$"), ("ena", "ncbi")),
]

# Explicit capability manifest (used by reports, UI, and engine)
PROVIDER_SEARCH_CAPABILITIES: dict[str, dict[str, Any]] = {
    "ncbi": {"supports_id": True, "supports_name": True, "source_type": "database_retrieved", "note": "RefSeq/GenBank ID fetch + esearch/esummary keyword lookup."},
    "uniprot": {"supports_id": True, "supports_name": True, "source_type": "curated", "note": "UniProtKB accession fetch + REST search by protein/gene name."},
    "rcsb": {"supports_id": True, "supports_name": True, "source_type": "experimental", "note": "PDB 4-char ID fetch + RCSB Search API v2 full-text query."},
    "ena": {"supports_id": True, "supports_name": True, "source_type": "database_retrieved", "note": "ENA accession fetch + Portal API description search."},
    "alphafold": {"supports_id": True, "supports_name": False, "source_type": "predicted", "note": "ID lookup only (UniProt accession) — use a UniProt name hit to jump here."},
    "ensembl": {"supports_id": True, "supports_name": True, "source_type": "database_retrieved", "note": "Ensembl ID lookup + human gene symbol xref lookup."},
    "reactome": {"supports_id": True, "supports_name": True, "source_type": "curated", "note": "Reactome stable ID lookup + ContentService keyword search."},
    "rhea": {"supports_id": True, "supports_name": True, "source_type": "curated", "note": "Rhea ID lookup + balanced reaction TSV keyword search."},
    "chebi": {"supports_id": True, "supports_name": True, "source_type": "curated", "note": "ChEBI 2.0 REST ID lookup (OLS4 fallback) + OLS4 name search."},
    "pubchem": {"supports_id": True, "supports_name": True, "source_type": "database_retrieved", "note": "PubChem CID lookup + compound name PUG REST lookup."},
    "interpro": {"supports_id": True, "supports_name": True, "source_type": "curated", "note": "InterPro IPR ID lookup + entry search endpoint."},
    "europepmc": {"supports_id": True, "supports_name": True, "source_type": "database_retrieved", "note": "PMID/PMCID lookup + open biomedical literature keyword search."},
}


def validate_universal_query(raw_query: str) -> str:
    """Reject empty, oversized, or SSRF/injection-like universal search queries."""
    q = (raw_query or "").strip()
    if not q:
        raise DatabaseValidationError("Search query cannot be empty.")
    if len(q) > 120:
        raise DatabaseValidationError("Search query is too long (maximum 120 characters).")
    if any(tok in q for tok in _FORBIDDEN_TOKENS):
        raise DatabaseValidationError(
            f"Rejected unsafe characters in search query '{raw_query}'. "
            "URLs, path traversal, quotes, and shell delimiters are not allowed."
        )
    # Allow single accession chars (including colon for RHEA:/CHEBI:/PMID:) or safe search text
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9 _.,():+-]{0,119}$", q):
        raise DatabaseValidationError(
            f"Invalid characters in search query '{raw_query}'. "
            "Use letters, numbers, spaces, hyphens, dots, colons, or underscores."
        )
    return q


def classify_query(raw_query: str) -> dict[str, Any]:
    """Classify a query into accession/ID pattern vs free-text name/keyword."""
    q = validate_universal_query(raw_query)
    # Check 4-char PDB case-sensitively for mixed alphanumeric, also allow lowercase 4-char e.g. '4ins'
    for kind, label, regex, providers in _PATTERNS:
        if kind == "pdb":
            if re.match(r"^[0-9][A-Za-z0-9]{3}$", q):
                return {
                    "query": q,
                    "normalized_query": q.upper(),
                    "mode": "id",
                    "detected_type": kind,
                    "detected_label": label,
                    "matched_providers": list(providers),
                }
            continue
        if regex.match(q):
            # Disambiguate pure-word collisions: e.g., short gene names won't hit regexes above
            return {
                "query": q,
                "normalized_query": q.upper() if kind != "numeric_id" else q,
                "mode": "id",
                "detected_type": kind,
                "detected_label": label,
                "matched_providers": list(providers),
            }
    return {
        "query": q,
        "normalized_query": q,
        "mode": "name",
        "detected_type": "keyword",
        "detected_label": "Free-text name / gene / compound / pathway keyword",
        "matched_providers": [],
    }


def suggest_provider_for_invalid_query(current_provider: str, raw_query: str) -> Optional[dict[str, Any]]:
    """Return a structured cross-provider suggestion when an ID belongs elsewhere."""
    try:
        info = classify_query(raw_query)
    except DatabaseValidationError:
        return None
    cur = (current_provider or "").strip().lower()
    if info["mode"] == "id":
        other_providers = [p for p in info["matched_providers"] if p != cur]
        if other_providers:
            names = {
                "ncbi": "NCBI",
                "uniprot": "UniProt",
                "rcsb": "RCSB PDB",
                "ena": "ENA",
                "alphafold": "AlphaFold DB",
                "ensembl": "Ensembl",
                "reactome": "Reactome",
                "rhea": "Rhea",
                "chebi": "ChEBI 2.0",
                "pubchem": "PubChem",
                "interpro": "InterPro",
                "europepmc": "Europe PMC",
            }
            primary = names.get(other_providers[0], other_providers[0])
            return {
                "detected_type": info["detected_type"],
                "detected_label": info["detected_label"],
                "suggested_providers": other_providers,
                "message": f"Looks like a {info['detected_label']} — try Universal Search or {primary}.",
                "query": info["query"],
            }
    else:
        return {
            "detected_type": "keyword",
            "detected_label": info["detected_label"],
            "suggested_providers": ["universal"],
            "message": f"'{info['query']}' looks like a name or keyword — try Universal Search to query all providers at once.",
            "query": info["query"],
        }
    return None


def _score_hit(
    query: str,
    accession: str,
    title: str,
    mode: str,
    symbol: str = "",
    exact_id_match: bool = False,
) -> int:
    q_low = query.strip().lower()
    acc_low = (accession or "").strip().lower()
    title_low = (title or "").strip().lower()
    sym_low = (symbol or "").strip().lower()

    if exact_id_match or (q_low and acc_low == q_low):
        return 100
    if q_low and (acc_low.endswith(f":{q_low}") or acc_low.split(".")[0] == q_low):
        return 98
    if q_low and sym_low and sym_low == q_low:
        return 95
    if q_low and title_low == q_low:
        return 92
    if q_low and (title_low.startswith(q_low) or (sym_low and sym_low.startswith(q_low))):
        return 85
    if q_low and re.search(rf"\b{re.escape(q_low)}\b", title_low):
        return 78
    if q_low and q_low in title_low:
        return 65
    if q_low and q_low in acc_low:
        return 60
    if mode == "id":
        return 90
    return 45


def _make_hit(
    *,
    provider_id: str,
    provider_name: str,
    accession: str,
    title: str,
    data_type: str,
    source_type: str,
    score: int,
    subtitle: str = "",
    url: str = "",
    facets: Optional[list[str]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    hit: dict[str, Any] = {
        "provider": provider_id,
        "provider_name": provider_name,
        "accession": accession,
        "title": title or accession,
        "subtitle": subtitle,
        "data_type": data_type,
        "source_type": source_type,
        "provenance_tag": source_type,
        "score": int(score),
        "url": url,
        "recommended_facets": list(facets or []),
    }
    if extra:
        hit["extra"] = extra
    return hit


def _provider_id_lookup(
    provider_id: str,
    query: str,
    classification: dict[str, Any],
    max_results: int,
    timeout: float,
    transport: Optional[httpx.BaseTransport],
    cache: Optional[DatabaseCache],
) -> tuple[list[dict[str, Any]], str]:
    from databases.registry import fetch_from_provider

    # For providers where the accession is guaranteed valid
    res = fetch_from_provider(
        provider_id=provider_id,
        query_or_accession=classification["normalized_query"],
        facets=None,
        cache=cache,
        transport=transport,
        timeout=timeout,
    )
    prov = res.get("provenance") or {}
    source_type = str(prov.get("source_type") or PROVIDER_SEARCH_CAPABILITIES[provider_id]["source_type"])
    acc = str(res.get("accession") or classification["normalized_query"])
    title = str(res.get("title") or acc)
    norm = res.get("normalized") or {}
    subtitle_parts: list[str] = []
    for k in ("organism", "species_name", "species", "experimental_method", "molecular_formula", "biotype", "type"):
        if norm.get(k):
            subtitle_parts.append(str(norm[k]))
    if norm.get("resolution") is not None:
        subtitle_parts.append(f"{norm['resolution']} Å")
    if norm.get("global_plddt") is not None:
        subtitle_parts.append(f"pLDDT {norm['global_plddt']}")
    if norm.get("length"):
        subtitle_parts.append(f"len {norm['length']}")
    # Handle multi-hit responses on ID lookup (e.g., Rhea/EuropePMC)
    hits: list[dict[str, Any]] = []
    if provider_id == "rhea" and isinstance(norm.get("reactions"), list):
        if not norm["reactions"]:
            return [], "No matching Rhea reaction found."
        row0 = norm["reactions"][0]
        rid = _extract_rhea_id(row0) or acc
        eq = _extract_rhea_equation(row0) or title
        hits.append(_make_hit(
            provider_id="rhea",
            provider_name="Rhea",
            accession=rid,
            title=eq,
            data_type="reaction",
            source_type=source_type,
            score=100,
            subtitle="Balanced biochemical reaction",
            url=str(prov.get("url") or ""),
            facets=["reactions"],
        ))
        return hits[:max_results], f"Exact match in Rhea ({rid})."
    if provider_id == "europepmc" and isinstance(norm.get("articles"), list):
        if not norm["articles"]:
            return [], "No matching article found in Europe PMC."
        for idx, art in enumerate(norm["articles"][:max_results]):
            aid = f"PMID:{art['pmid']}" if art.get("pmid") else (art.get("pmcid") or acc)
            sub = " · ".join(p for p in [art.get("journal"), str(art.get("pub_year") or "")] if p)
            hits.append(_make_hit(
                provider_id="europepmc",
                provider_name="Europe PMC",
                accession=aid,
                title=art.get("title") or aid,
                data_type="literature",
                source_type=source_type,
                score=100 if idx == 0 else 80,
                subtitle=sub,
                url=str(prov.get("url") or ""),
                facets=["metadata"],
            ))
        return hits, f"Found {len(hits)} article(s)."

    rec_facets = {
        "rcsb": ["metadata", "structure_pdb"],
        "alphafold": ["metadata", "structure_pdb"],
        "ncbi": ["sequence"],
        "uniprot": ["metadata", "sequence", "features", "xrefs"],
        "ena": ["sequence"],
        "ensembl": ["metadata"],
        "reactome": ["pathways"],
        "chebi": ["metadata", "chemical_properties"],
        "pubchem": ["chemical_properties"],
        "interpro": ["metadata"],
    }.get(provider_id, [])

    hits.append(_make_hit(
        provider_id=provider_id,
        provider_name=str(res.get("display_name") or provider_id.upper()),
        accession=acc,
        title=title,
        data_type=str(res.get("data_type") or "other"),
        source_type=source_type,
        score=_score_hit(query, acc, title, mode="id", exact_id_match=True),
        subtitle=" · ".join(subtitle_parts[:3]),
        url=str(prov.get("url") or ""),
        facets=rec_facets,
        extra={"cache_hit": bool(prov.get("cache_hit", False))},
    ))
    return hits[:max_results], f"Exact ID match ({acc})."


# ---------------------------------------------------------------------------
# Lightweight per-provider name/keyword search adapters
# ---------------------------------------------------------------------------


def _search_ncbi_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    es, url = fetch_json_bounded(
        f"{base}esearch.fcgi",
        params={"db": "nuccore", "term": query, "retmode": "json", "retmax": str(max_results)},
        transport=transport,
        timeout=timeout,
    )
    idlist = ((es or {}).get("esearchresult") or {}).get("idlist") or []
    if not idlist:
        return [], "No matching NCBI nuccore records."
    summary_data, _ = fetch_json_bounded(
        f"{base}esummary.fcgi",
        params={"db": "nuccore", "id": ",".join(str(x) for x in idlist[:max_results]), "retmode": "json"},
        transport=transport,
        timeout=timeout,
    )
    result_map = (summary_data or {}).get("result") or {}
    hits: list[dict[str, Any]] = []
    for uid in idlist[:max_results]:
        item = result_map.get(str(uid))
        if not isinstance(item, dict):
            continue
        acc = str(item.get("accessionversion") or item.get("caption") or uid)
        title = str(item.get("title") or acc)
        organism = str(item.get("organism") or "")
        slen = item.get("slen")
        sub = " · ".join(p for p in [organism, f"{slen} bp" if slen else ""] if p)
        hits.append(_make_hit(
            provider_id="ncbi",
            provider_name="NCBI E-utilities",
            accession=acc,
            title=title,
            data_type="dna",
            source_type="database_retrieved",
            score=_score_hit(query, acc, title, mode="name"),
            subtitle=sub,
            url=url,
            facets=["sequence"],
        ))
    return hits, f"Found {len(hits)} NCBI nucleotide record(s)."


def _search_uniprot_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://rest.uniprot.org/uniprotkb/search",
        params={"query": query, "size": str(max_results), "format": "json"},
        transport=transport,
        timeout=timeout,
    )
    results = (data or {}).get("results") or []
    hits: list[dict[str, Any]] = []
    for entry in results[:max_results]:
        if not isinstance(entry, dict):
            continue
        acc = str(entry.get("primaryAccession") or "")
        if not acc:
            continue
        pd = entry.get("proteinDescription") or {}
        rec = pd.get("recommendedName") or {}
        pname = (rec.get("fullName") or {}).get("value") or entry.get("uniProtkbId") or acc
        genes = entry.get("genes") or []
        gene_sym = ((genes[0].get("geneName") or {}).get("value") if genes and isinstance(genes[0], dict) else "") or ""
        org = (entry.get("organism") or {}).get("scientificName") or ""
        seq_len = (entry.get("sequence") or {}).get("length")
        sub = " · ".join(p for p in [gene_sym, org, f"{seq_len} aa" if seq_len else ""] if p)
        hits.append(_make_hit(
            provider_id="uniprot",
            provider_name="UniProtKB",
            accession=acc,
            title=pname,
            data_type="protein",
            source_type="curated",
            score=_score_hit(query, acc, pname, mode="name", symbol=gene_sym),
            subtitle=sub,
            url=url,
            facets=["metadata", "sequence", "features", "xrefs"],
            extra={"gene": gene_sym, "can_jump_alphafold": True},
        ))
    return hits, f"Found {len(hits)} UniProtKB hit(s)." if hits else "No matching UniProtKB entries."


def _search_rcsb_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    payload = {
        "query": {
            "type": "terminal",
            "service": "full_text",
            "parameters": {"value": query},
        },
        "return_type": "entry",
        "request_options": {"paginate": {"start": 0, "rows": max_results}},
    }
    data, url = fetch_json_bounded(
        "https://search.rcsb.org/rcsbsearch/v2/query",
        params={"json": json.dumps(payload, separators=(",", ":"))},
        transport=transport,
        timeout=timeout,
    )
    results = (data or {}).get("result_set") or []
    hits: list[dict[str, Any]] = []
    for idx, item in enumerate(results[:max_results]):
        if not isinstance(item, dict):
            continue
        pid = str(item.get("identifier") or "").upper()
        if not pid:
            continue
        raw_score = item.get("score")
        score = 88 - min(idx * 3, 18)
        if isinstance(raw_score, (int, float)) and raw_score >= 1.0:
            score = max(score, 85)
        hits.append(_make_hit(
            provider_id="rcsb",
            provider_name="RCSB PDB",
            accession=pid,
            title=f"PDB {pid} (matches '{query}')",
            data_type="structure",
            source_type="experimental",
            score=score,
            subtitle="Experimental 3D structure (RCSB full-text search)",
            url=url,
            facets=["metadata", "structure_pdb"],
        ))
    return hits, f"Found {len(hits)} experimental PDB structure(s)." if hits else "No matching RCSB PDB entries."


def _search_ensembl_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    # Ensembl xref/symbol endpoint works best with single gene-symbol tokens
    sym = query.strip().split()[0] if query.strip() else ""
    if not sym:
        return [], "Empty query for Ensembl."
    data, url = fetch_json_bounded(
        f"https://rest.ensembl.org/xrefs/symbol/homo_sapiens/{quote(sym, safe='')}",
        headers={"Accept": "application/json"},
        transport=transport,
        timeout=timeout,
    )
    items = data if isinstance(data, list) else []
    hits: list[dict[str, Any]] = []
    for item in items[:max_results]:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("id") or "").upper()
        etype = str(item.get("type") or "gene")
        if not eid:
            continue
        hits.append(_make_hit(
            provider_id="ensembl",
            provider_name="Ensembl",
            accession=eid,
            title=f"{sym.upper()} ({etype})",
            data_type="protein" if eid.startswith("ENSP") else "dna",
            source_type="database_retrieved",
            score=_score_hit(query, eid, f"{sym} {etype}", mode="name", symbol=sym),
            subtitle=f"Homo sapiens · {etype}",
            url=url,
            facets=["metadata"],
        ))
    return hits, f"Found {len(hits)} Ensembl human symbol match(es)." if hits else f"No human Ensembl symbol match for '{sym}'."


def _search_reactome_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://reactome.org/ContentService/search/query",
        params={"query": query, "cluster": "true"},
        transport=transport,
        timeout=timeout,
    )
    hits: list[dict[str, Any]] = []
    for group in (data or {}).get("results") or []:
        if not isinstance(group, dict):
            continue
        tname = str(group.get("typeName") or "Pathway")
        for entry in group.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            sid = str(entry.get("stId") or "")
            raw_name = str(entry.get("name") or sid)
            clean_name = re.sub(r"<[^>]+>", "", raw_name)
            species = entry.get("species")
            sp_str = ", ".join(species) if isinstance(species, list) else str(species or "")
            dtype = "reaction" if "reaction" in tname.lower() else "pathway"
            hits.append(_make_hit(
                provider_id="reactome",
                provider_name="Reactome",
                accession=sid,
                title=clean_name,
                data_type=dtype,
                source_type="curated",
                score=_score_hit(query, sid, clean_name, mode="name"),
                subtitle=" · ".join(p for p in [tname, sp_str] if p),
                url=url,
                facets=["pathways"],
            ))
            if len(hits) >= max_results:
                break
        if len(hits) >= max_results:
            break
    return hits, f"Found {len(hits)} Reactome pathway/reaction hit(s)." if hits else "No matching Reactome entries."


def _search_chebi_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://www.ebi.ac.uk/ols4/api/search",
        params={"q": query, "ontology": "chebi", "rows": str(max_results)},
        transport=transport,
        timeout=timeout,
    )
    resp = (data or {}).get("response") if isinstance(data, dict) else {}
    docs = (resp.get("docs") if isinstance(resp, dict) else None) or []
    hits: list[dict[str, Any]] = []
    for d in docs[:max_results]:
        if not isinstance(d, dict):
            continue
        cid = str(d.get("obo_id") or "")
        label = str(d.get("label") or cid)
        desc_v = d.get("description")
        desc = desc_v[0] if isinstance(desc_v, list) and desc_v else ""
        hits.append(_make_hit(
            provider_id="chebi",
            provider_name="ChEBI 2.0",
            accession=cid,
            title=label,
            data_type="chemical",
            source_type="curated",
            score=_score_hit(query, cid, label, mode="name"),
            subtitle=str(desc)[:140] if desc else "ChEBI ontology entry (OLS4 search)",
            url=url,
            facets=["metadata", "chemical_properties"],
        ))
    return hits, f"Found {len(hits)} ChEBI compound(s) via OLS4." if hits else "No matching ChEBI entries."


def _search_pubchem_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    props = "MolecularFormula,MolecularWeight,IUPACName"
    data, url = fetch_json_bounded(
        f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{quote(query, safe='')}/property/{props}/JSON",
        transport=transport,
        timeout=timeout,
    )
    rows = ((data or {}).get("PropertyTable") or {}).get("Properties") or []
    hits: list[dict[str, Any]] = []
    for row in rows[:max_results]:
        if not isinstance(row, dict):
            continue
        cid = row.get("CID")
        acc = str(cid) if cid is not None else query
        iupac = str(row.get("IUPACName") or f"PubChem CID {acc}")
        sub = " · ".join(p for p in [row.get("MolecularFormula"), f"MW {row['MolecularWeight']}" if row.get("MolecularWeight") else ""] if p)
        hits.append(_make_hit(
            provider_id="pubchem",
            provider_name="PubChem",
            accession=acc,
            title=f"{query.title()} — {iupac}" if iupac and query.lower() not in iupac.lower() else iupac,
            data_type="chemical",
            source_type="database_retrieved",
            score=max(_score_hit(query, acc, iupac, mode="name"), 86),
            subtitle=sub,
            url=url,
            facets=["chemical_properties", "sdf"],
        ))
    return hits, f"Found {len(hits)} PubChem compound(s)." if hits else "No matching PubChem compound."


def _search_ena_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://www.ebi.ac.uk/ena/portal/api/search",
        params={
            "result": "sequence",
            "query": f'description="{query}"',
            "fields": "accession,description,scientific_name,base_count",
            "format": "json",
            "limit": str(max_results),
        },
        transport=transport,
        timeout=timeout,
    )
    rows = data if isinstance(data, list) else []
    hits: list[dict[str, Any]] = []
    for row in rows[:max_results]:
        if not isinstance(row, dict):
            continue
        acc = str(row.get("accession") or "")
        desc = str(row.get("description") or acc)
        org = str(row.get("scientific_name") or "")
        bc = row.get("base_count")
        sub = " · ".join(p for p in [org, f"{bc} bp" if bc else ""] if p)
        hits.append(_make_hit(
            provider_id="ena",
            provider_name="ENA",
            accession=acc,
            title=desc,
            data_type="dna",
            source_type="database_retrieved",
            score=_score_hit(query, acc, desc, mode="name"),
            subtitle=sub,
            url=url,
            facets=["sequence"],
        ))
    return hits, f"Found {len(hits)} ENA sequence(s)." if hits else "No matching ENA sequences."


def _search_europepmc_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        params={"query": query, "format": "json", "pageSize": str(max_results)},
        transport=transport,
        timeout=timeout,
    )
    results = (((data or {}).get("resultList") or {}).get("result")) or []
    hits: list[dict[str, Any]] = []
    for r in results[:max_results]:
        if not isinstance(r, dict):
            continue
        aid = f"PMID:{r['pmid']}" if r.get("pmid") else (r.get("pmcid") or r.get("id") or query)
        title = str(r.get("title") or aid)
        sub = " · ".join(p for p in [r.get("journalTitle"), str(r.get("pubYear") or ""), r.get("authorString", "")[:40]] if p)
        hits.append(_make_hit(
            provider_id="europepmc",
            provider_name="Europe PMC",
            accession=str(aid),
            title=title,
            data_type="literature",
            source_type="database_retrieved",
            score=_score_hit(query, str(aid), title, mode="name"),
            subtitle=sub,
            url=url,
            facets=["metadata"],
        ))
    return hits, f"Found {len(hits)} Europe PMC article(s)." if hits else "No matching Europe PMC literature."


def _search_interpro_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    data, url = fetch_json_bounded(
        "https://www.ebi.ac.uk/interpro/api/entry/interpro/",
        params={"search": query, "page_size": str(max_results)},
        transport=transport,
        timeout=timeout,
    )
    results = (data or {}).get("results") if isinstance(data, dict) else []
    hits: list[dict[str, Any]] = []
    for item in (results or [])[:max_results]:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        acc = str(meta.get("accession") or "")
        name = str(meta.get("name") or acc)
        etype = str(meta.get("type") or "")
        if not acc:
            continue
        hits.append(_make_hit(
            provider_id="interpro",
            provider_name="InterPro",
            accession=acc,
            title=name,
            data_type="protein",
            source_type="curated",
            score=_score_hit(query, acc, name, mode="name"),
            subtitle=f"InterPro {etype}" if etype else "Protein family/domain",
            url=url,
            facets=["metadata"],
        ))
    return hits, f"Found {len(hits)} InterPro domain/family hit(s)." if hits else "No matching InterPro entries."


def _search_rhea_name(query: str, max_results: int, timeout: float, transport: Optional[httpx.BaseTransport]) -> tuple[list[dict[str, Any]], str]:
    body, url = _http_get_bounded(
        "https://www.rhea-db.org/rhea/",
        params={
            "query": query,
            "columns": "rhea-id,equation,ec,chebi-id",
            "format": "tsv",
            "limit": str(max_results),
        },
        transport=transport,
        timeout=timeout,
    )
    text = body.decode("utf-8", errors="replace").strip()
    if text.lstrip().lower().startswith(("<!doctype html", "<html")):
        raise DatabaseLookupError("Rhea returned HTML instead of TSV reaction results.")
    rows: list[dict[str, Any]] = []
    if "\t" in text:
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) >= 2:
            rows = _parse_rhea_tsv("\n".join(lines))
    hits: list[dict[str, Any]] = []
    for row in rows[:max_results]:
        rid = _extract_rhea_id(row) or query
        eq = _extract_rhea_equation(row) or rid
        hits.append(_make_hit(
            provider_id="rhea",
            provider_name="Rhea",
            accession=rid,
            title=eq,
            data_type="reaction",
            source_type="curated",
            score=_score_hit(query, rid, eq, mode="name"),
            subtitle="Balanced biochemical reaction",
            url=url,
            facets=["reactions"],
        ))
    return hits, f"Found {len(hits)} Rhea reaction(s)." if hits else "No matching Rhea reactions."


_NAME_SEARCHERS: dict[str, Callable[[str, int, float, Optional[httpx.BaseTransport]], tuple[list[dict[str, Any]], str]]] = {
    "ncbi": _search_ncbi_name,
    "uniprot": _search_uniprot_name,
    "rcsb": _search_rcsb_name,
    "ena": _search_ena_name,
    "ensembl": _search_ensembl_name,
    "reactome": _search_reactome_name,
    "rhea": _search_rhea_name,
    "chebi": _search_chebi_name,
    "pubchem": _search_pubchem_name,
    "interpro": _search_interpro_name,
    "europepmc": _search_europepmc_name,
}


def _execute_single_provider(
    provider_id: str,
    classification: dict[str, Any],
    max_results: int,
    timeout: float,
    transport: Optional[httpx.BaseTransport],
    cache: Optional[DatabaseCache],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    cap = PROVIDER_SEARCH_CAPABILITIES.get(provider_id, {})
    supports_name = bool(cap.get("supports_name", False))
    mode = classification["mode"]
    query = classification["query"]

    def _status(state: str, message: str, count: int = 0) -> dict[str, Any]:
        return {
            "provider": provider_id,
            "status": state,
            "hit_count": count,
            "latency_ms": round((time.monotonic() - t0) * 1000, 1),
            "supports_name_search": supports_name,
            "source_type": cap.get("source_type", "database_retrieved"),
            "message": message,
        }

    # ID-mode routing: only query compatible providers
    if mode == "id":
        matched = classification["matched_providers"]
        if provider_id not in matched:
            return [], _status(
                "skipped_incompatible_id",
                f"Skipped: query looks like {classification['detected_label']}.",
            )
        try:
            hits, msg = _provider_id_lookup(
                provider_id, query, classification, max_results, timeout, transport, cache
            )
            return hits, _status("ok" if hits else "no_match", msg, len(hits))
        except DatabaseNotFoundError as exc:
            return [], _status("no_match", str(exc) or "Record not found.")
        except DatabaseTimeoutError as exc:
            return [], _status("timeout", str(exc) or f"Timed out after {timeout:.1f}s.")
        except DatabaseRateLimitError as exc:
            return [], _status("error", str(exc) or "Upstream rate limit (HTTP 429).")
        except DatabaseError as exc:
            return [], _status("error", str(exc))
        except Exception as exc:  # pragma: no cover - defensive guard
            return [], _status("error", f"Unexpected error: {exc}")

    # Name/keyword-mode routing
    if not supports_name:
        return [], _status(
            "skipped_incompatible_id",
            "ID lookup only — use UniProt name hit to jump here.",
        )

    searcher = _NAME_SEARCHERS.get(provider_id)
    if searcher is None:
        return [], _status("skipped_incompatible_id", "Name search not configured for this provider.")

    try:
        hits, msg = searcher(query, max_results, timeout, transport)
        return hits[:max_results], _status("ok" if hits else "no_match", msg, len(hits))
    except DatabaseNotFoundError:
        return [], _status("no_match", f"No matches for '{query}'.")
    except DatabaseTimeoutError as exc:
        return [], _status("timeout", str(exc) or f"Timed out after {timeout:.1f}s.")
    except DatabaseRateLimitError as exc:
        return [], _status("error", str(exc) or "Upstream rate limit (HTTP 429).")
    except DatabaseError as exc:
        return [], _status("error", str(exc))
    except Exception as exc:  # pragma: no cover - defensive guard
        return [], _status("error", f"Unexpected error: {exc}")


def universal_search(
    query: str,
    target: str = "all",
    max_results_per_provider: int = DEFAULT_MAX_RESULTS_PER_PROVIDER,
    timeout_seconds: float = DEFAULT_SEARCH_TIMEOUT_SECONDS,
    transport: Optional[httpx.BaseTransport] = None,
    cache: Optional[DatabaseCache] = None,
) -> dict[str, Any]:
    """Run concurrent ID or free-text name search across one or all providers."""
    t_start = time.monotonic()
    classification = classify_query(query)
    max_results = max(1, min(int(max_results_per_provider or 5), 20))
    timeout = max(0.2, min(float(timeout_seconds or 6.0), 30.0))

    # Resolve target providers using live registry order
    all_specs = list_providers()
    all_ids = [s["provider_id"] for s in all_specs]
    target_norm = (target or "all").strip().lower()
    if target_norm == "all":
        selected_ids = all_ids
    elif target_norm in all_ids:
        selected_ids = [target_norm]
    else:
        raise DatabaseValidationError(
            f"Unknown search target '{target}'. Use 'all' or one of: {', '.join(all_ids)}."
        )

    all_hits: list[dict[str, Any]] = []
    status_by_id: dict[str, dict[str, Any]] = {}

    executor = ThreadPoolExecutor(max_workers=min(DEFAULT_MAX_WORKERS, max(1, len(selected_ids))))
    future_map: dict[Future[tuple[list[dict[str, Any]], dict[str, Any]]], str] = {}
    try:
        for pid in selected_ids:
            fut = executor.submit(
                _execute_single_provider,
                pid,
                classification,
                max_results,
                timeout,
                transport,
                cache,
            )
            future_map[fut] = pid

        deadline = time.monotonic() + timeout + 0.75
        pending = set(future_map.keys())
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            done, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            for fut in done:
                pid = future_map[fut]
                try:
                    hits, st = fut.result(timeout=0)
                    all_hits.extend(hits)
                    status_by_id[pid] = st
                except Exception as exc:
                    status_by_id[pid] = {
                        "provider": pid,
                        "status": "error",
                        "hit_count": 0,
                        "latency_ms": round((time.monotonic() - t_start) * 1000, 1),
                        "supports_name_search": bool(PROVIDER_SEARCH_CAPABILITIES.get(pid, {}).get("supports_name", False)),
                        "source_type": PROVIDER_SEARCH_CAPABILITIES.get(pid, {}).get("source_type", "database_retrieved"),
                        "message": f"Worker error: {exc}",
                    }
        for fut in pending:
            pid = future_map[fut]
            fut.cancel()
            status_by_id[pid] = {
                "provider": pid,
                "status": "timeout",
                "hit_count": 0,
                "latency_ms": round(timeout * 1000, 1),
                "supports_name_search": bool(PROVIDER_SEARCH_CAPABILITIES.get(pid, {}).get("supports_name", False)),
                "source_type": PROVIDER_SEARCH_CAPABILITIES.get(pid, {}).get("source_type", "database_retrieved"),
                "message": f"Timed out after {timeout:.1f}s.",
            }
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    # Preserve deterministic provider order in status list
    provider_statuses = [status_by_id[pid] for pid in selected_ids if pid in status_by_id]

    # Rank hits: highest score first, then provider order, then accession
    provider_rank = {pid: idx for idx, pid in enumerate(all_ids)}
    all_hits.sort(key=lambda h: (-h["score"], provider_rank.get(h["provider"], 99), h["accession"]))

    ok_count = sum(1 for s in provider_statuses if s["status"] == "ok")
    timeout_count = sum(1 for s in provider_statuses if s["status"] == "timeout")
    error_count = sum(1 for s in provider_statuses if s["status"] == "error")

    return {
        "query": classification["query"],
        "target": target_norm,
        "mode": classification["mode"],
        "detected_type": classification["detected_type"],
        "detected_label": classification["detected_label"],
        "total_results": len(all_hits),
        "results": all_hits,
        "provider_statuses": provider_statuses,
        "summary": {
            "providers_queried": len(provider_statuses),
            "providers_ok": ok_count,
            "providers_timeout": timeout_count,
            "providers_error": error_count,
            "total_latency_ms": round((time.monotonic() - t_start) * 1000, 1),
        },
        "capabilities": PROVIDER_SEARCH_CAPABILITIES,
        "searched_at_utc": datetime.now(timezone.utc).isoformat(),
    }
