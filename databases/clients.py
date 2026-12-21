"""HTTP clients for NCBI E-utilities, UniProt REST, and RCSB PDB.

Security & reliability guarantees:
  - Strict regex accession validation prevents SSRF and path injection.
  - Strict request timeout (default 10s) and max response byte cap (10 MB).
  - Clean typed exceptions (never silent failures or fabricated fallbacks).
  - Mandatory provenance wrapper tagging every record as ``"database_retrieved"``.
  - Injectable ``httpx.BaseTransport`` / ``httpx.Client`` for 100% offline tests.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from core.version import SUTRA_VERSION
from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB
USER_AGENT = f"SUTRA/{SUTRA_VERSION} (computational-biology-dashboard)"

_NCBI_RE = re.compile(r"^[A-Za-z]{1,4}_?[0-9]{4,12}(?:\.[0-9]+)?$")
_UNIPROT_RE = re.compile(
    r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[0-9]+)?$"
)
_PDB_RE = re.compile(r"^[0-9][A-Za-z0-9]{3}$")

_NCBI_PROTEIN_PREFIXES = ("NP_", "XP_", "YP_", "WP_", "AP_", "ZP_")


class DatabaseError(Exception):
    """Base exception for external biological database integration."""


class DatabaseValidationError(DatabaseError):
    """Raised when an accession or parameter fails strict format validation."""


class DatabaseNotFoundError(DatabaseError):
    """Raised when an upstream database reports the accession does not exist."""


class DatabaseRateLimitError(DatabaseError):
    """Raised when an upstream database responds with HTTP 429."""


class DatabaseTimeoutError(DatabaseError):
    """Raised when an upstream database request times out."""


class DatabaseLookupError(DatabaseError):
    """Raised on upstream HTTP/network/parse errors."""


def validate_ncbi_accession(accession: str) -> str:
    acc = (accession or "").strip().upper()
    if not _NCBI_RE.match(acc):
        raise DatabaseValidationError(
            f"Invalid NCBI accession '{accession}'. Expected format like 'NM_000207.3' or 'NP_000198.1'."
        )
    return acc


def validate_uniprot_accession(accession: str) -> str:
    acc = (accession or "").strip().upper()
    if not _UNIPROT_RE.match(acc):
        raise DatabaseValidationError(
            f"Invalid UniProt accession '{accession}'. Expected format like 'P01308'."
        )
    return acc


def validate_pdb_id(pdb_id: str) -> str:
    pid = (pdb_id or "").strip().upper()
    if not _PDB_RE.match(pid):
        raise DatabaseValidationError(
            f"Invalid RCSB PDB ID '{pdb_id}'. Expected 4-character alphanumeric ID starting with a digit (e.g. '4INS')."
        )
    return pid


def _build_provenance(
    provider: str,
    accession: str,
    url: str,
    cache_hit: bool,
    retrieved_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "source_type": "database_retrieved",
        "origin_tag": "database_retrieved",
        "provider": provider,
        "accession": accession,
        "url": url,
        "retrieved_at_utc": retrieved_at_utc or datetime.now(timezone.utc).isoformat(),
        "cache_hit": cache_hit,
        "notes": (
            f"Retrieved from authoritative external database ({provider}). "
            "Distinct from SUTRA 'computed' and 'predicted' results."
        ),
    }


def _http_get_bounded(
    url: str,
    params: Optional[dict[str, str]] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[bytes, str]:
    """Perform a bounded HTTP GET returning (body_bytes, resolved_url)."""
    owns_client = client is None
    active_client = client or httpx.Client(
        transport=transport,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
    try:
        try:
            with active_client.stream("GET", url, params=params) as resp:
                resolved_url = str(resp.request.url)
                if resp.status_code == 404:
                    raise DatabaseNotFoundError(f"Entry not found at {resolved_url} (HTTP 404).")
                if resp.status_code == 429:
                    raise DatabaseRateLimitError(
                        f"Upstream rate limit exceeded at {resolved_url} (HTTP 429). Retry later."
                    )
                if resp.status_code >= 400:
                    raise DatabaseLookupError(
                        f"Upstream database returned HTTP {resp.status_code} for {resolved_url}."
                    )
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise DatabaseLookupError(
                            f"Upstream response exceeded size cap ({max_bytes / (1024 * 1024):.1f} MB)."
                        )
                    chunks.append(chunk)
                return b"".join(chunks), resolved_url
        except httpx.TimeoutException as exc:
            raise DatabaseTimeoutError(
                f"Request to external database timed out after {timeout:.1f}s."
            ) from exc
        except httpx.RequestError as exc:
            raise DatabaseLookupError(
                f"Could not reach external database (offline or network error): {exc}"
            ) from exc
    finally:
        if owns_client:
            active_client.close()


def _parse_single_fasta(text: str, fallback_id: str) -> tuple[str, str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or not lines[0].startswith(">"):
        raise DatabaseLookupError(f"NCBI response for '{fallback_id}' did not contain valid FASTA data.")
    header = lines[0][1:].strip()
    parts = header.split(None, 1)
    rec_id = parts[0] if parts else fallback_id
    desc = parts[1] if len(parts) > 1 else ""
    seq = "".join(ln for ln in lines[1:] if not ln.startswith(">")).upper()
    if not seq:
        raise DatabaseLookupError(f"NCBI FASTA record for '{fallback_id}' contained an empty sequence.")
    return rec_id, desc, seq


def fetch_ncbi_fasta(
    accession: str,
    db: Optional[str] = None,
    cache: Optional[DatabaseCache] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Fetch a nucleotide or protein FASTA entry from NCBI E-utilities."""
    acc = validate_ncbi_accession(accession)
    if db is None or not db.strip():
        resolved_db = "protein" if acc.startswith(_NCBI_PROTEIN_PREFIXES) else "nuccore"
    else:
        resolved_db = db.strip().lower()
        if resolved_db not in ("nuccore", "nucleotide", "protein"):
            raise DatabaseValidationError(
                f"Invalid NCBI db '{db}'. Expected 'nuccore' or 'protein'."
            )
        if resolved_db == "nucleotide":
            resolved_db = "nuccore"

    cache_key = f"{resolved_db}:{acc}"
    if cache is not None:
        cached = cache.get("ncbi", cache_key)
        if cached is not None:
            out = copy.deepcopy(cached)
            out["provenance"]["cache_hit"] = True
            return out

    base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
    body, resolved_url = _http_get_bounded(
        base_url,
        params={"db": resolved_db, "id": acc, "rettype": "fasta", "retmode": "text"},
        client=client,
        transport=transport,
        timeout=timeout,
    )
    text = body.decode("utf-8", errors="replace").strip()
    if not text or "nothing has been found" in text.lower() or "error" == text.lower()[:5]:
        raise DatabaseNotFoundError(f"NCBI accession '{acc}' not found in database '{resolved_db}'.")

    rec_id, description, sequence = _parse_single_fasta(text, fallback_id=acc)
    mol_type = "protein" if resolved_db == "protein" else "nucleotide"
    record = {
        "accession": acc,
        "database": resolved_db,
        "molecule_type": mol_type,
        "record_id": rec_id,
        "description": description,
        "sequence": sequence,
        "length": len(sequence),
        "fasta_text": f">{acc} {description}\n{sequence}\n" if description else f">{acc}\n{sequence}\n",
        "provenance": _build_provenance(
            provider="NCBI E-utilities",
            accession=acc,
            url=resolved_url,
            cache_hit=False,
        ),
    }
    if cache is not None:
        cache.set("ncbi", cache_key, record, ttl_seconds=ttl_seconds)
    return record


def fetch_uniprot_entry(
    accession: str,
    cache: Optional[DatabaseCache] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Fetch a protein summary entry from the UniProt REST API."""
    acc = validate_uniprot_accession(accession)
    if cache is not None:
        cached = cache.get("uniprot", acc)
        if cached is not None:
            out = copy.deepcopy(cached)
            out["provenance"]["cache_hit"] = True
            return out

    url = f"https://rest.uniprot.org/uniprotkb/{acc}.json"
    body, resolved_url = _http_get_bounded(url, client=client, transport=transport, timeout=timeout)
    import json

    try:
        raw = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatabaseLookupError(f"Invalid JSON received from UniProt for '{acc}': {exc}") from exc

    prot_desc = raw.get("proteinDescription") or {}
    rec_name = ((prot_desc.get("recommendedName") or {}).get("fullName") or {}).get("value")
    if not rec_name:
        sub_names = prot_desc.get("submissionNames") or []
        if sub_names:
            rec_name = (sub_names[0].get("fullName") or {}).get("value")

    genes = raw.get("genes") or []
    gene_name = None
    if genes:
        gene_name = (genes[0].get("geneName") or {}).get("value")

    organism = (raw.get("organism") or {}).get("scientificName")
    seq_obj = raw.get("sequence") or {}
    seq_str = (seq_obj.get("value") or "").upper()
    seq_len = seq_obj.get("length", len(seq_str))

    function_summary = None
    for comment in raw.get("comments") or []:
        if comment.get("commentType") == "FUNCTION":
            texts = comment.get("texts") or []
            if texts:
                function_summary = texts[0].get("value")
                break

    interesting_types = {
        "Signal", "Chain", "Peptide", "Domain", "Region", "Disulfide bond", "Active site", "Binding site"
    }
    features: list[dict[str, Any]] = []
    for feat in raw.get("features") or []:
        ftype = feat.get("type", "")
        if ftype not in interesting_types:
            continue
        loc = feat.get("location") or {}
        start = (loc.get("start") or {}).get("value")
        end = (loc.get("end") or {}).get("value")
        features.append({
            "type": ftype,
            "start": start,
            "end": end,
            "description": feat.get("description") or "",
        })
        if len(features) >= 40:
            break

    pdb_xrefs = [
        xref.get("id")
        for xref in (raw.get("uniProtKBCrossReferences") or [])
        if xref.get("database") == "PDB" and xref.get("id")
    ][:20]

    record = {
        "accession": raw.get("primaryAccession", acc),
        "uniprot_id": raw.get("uniProtkbId"),
        "protein_name": rec_name or acc,
        "gene_name": gene_name,
        "organism": organism,
        "sequence": seq_str,
        "length": seq_len,
        "function_summary": function_summary,
        "features": features,
        "pdb_cross_refs": pdb_xrefs,
        "provenance": _build_provenance(
            provider="UniProtKB REST API",
            accession=acc,
            url=resolved_url,
            cache_hit=False,
        ),
    }
    if cache is not None:
        cache.set("uniprot", acc, record, ttl_seconds=ttl_seconds)
    return record


def fetch_rcsb_structure(
    pdb_id: str,
    fmt: str = "pdb",
    cache: Optional[DatabaseCache] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Fetch raw PDB or mmCIF coordinate text from RCSB PDB."""
    pid = validate_pdb_id(pdb_id)
    norm_fmt = (fmt or "pdb").strip().lower()
    if norm_fmt not in ("pdb", "cif", "mmcif"):
        raise DatabaseValidationError(f"Invalid structure format '{fmt}'. Expected 'pdb' or 'mmcif'.")
    ext = "cif" if norm_fmt in ("cif", "mmcif") else "pdb"
    canonical_fmt = "mmcif" if ext == "cif" else "pdb"

    cache_key = f"{pid}:{ext}"
    if cache is not None:
        cached = cache.get("rcsb_structure", cache_key)
        if cached is not None:
            out = copy.deepcopy(cached)
            out["provenance"]["cache_hit"] = True
            return out

    url = f"https://files.rcsb.org/download/{pid}.{ext}"
    body, resolved_url = _http_get_bounded(url, client=client, transport=transport, timeout=timeout)
    content = body.decode("utf-8", errors="replace")
    if not content.strip():
        raise DatabaseLookupError(f"RCSB returned empty {canonical_fmt.upper()} file for '{pid}'.")

    record = {
        "pdb_id": pid,
        "format": canonical_fmt,
        "content": content,
        "size_bytes": len(body),
        "provenance": _build_provenance(
            provider="RCSB PDB",
            accession=pid,
            url=resolved_url,
            cache_hit=False,
        ),
    }
    if cache is not None:
        cache.set("rcsb_structure", cache_key, record, ttl_seconds=ttl_seconds)
    return record


def fetch_rcsb_entry(
    pdb_id: str,
    include_structure: bool = False,
    structure_format: str = "pdb",
    cache: Optional[DatabaseCache] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Fetch RCSB PDB metadata JSON and optionally the raw coordinate file."""
    pid = validate_pdb_id(pdb_id)
    meta_record: Optional[dict[str, Any]] = None
    if cache is not None:
        cached = cache.get("rcsb_entry", pid)
        if cached is not None:
            meta_record = copy.deepcopy(cached)
            meta_record["provenance"]["cache_hit"] = True

    if meta_record is None:
        url = f"https://data.rcsb.org/rest/v1/core/entry/{pid}"
        body, resolved_url = _http_get_bounded(url, client=client, transport=transport, timeout=timeout)
        import json

        try:
            raw = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DatabaseLookupError(f"Invalid JSON received from RCSB for '{pid}': {exc}") from exc

        struct_info = raw.get("struct") or {}
        exptl = raw.get("exptl") or []
        methods = [e.get("method") for e in exptl if isinstance(e, dict) and e.get("method")]
        entry_info = raw.get("rcsb_entry_info") or {}
        res_combined = entry_info.get("resolution_combined")
        resolution = float(res_combined[0]) if isinstance(res_combined, list) and res_combined else None
        acc_info = raw.get("rcsb_accession_info") or {}
        keywords = (raw.get("struct_keywords") or {}).get("pdbx_keywords")

        meta_record = {
            "pdb_id": pid,
            "title": struct_info.get("title"),
            "keywords": keywords,
            "experimental_methods": methods,
            "resolution_angstrom": resolution,
            "release_date": acc_info.get("initial_release_date"),
            "polymer_entity_count": entry_info.get("polymer_entity_count"),
            "deposited_atom_count": entry_info.get("deposited_atom_count"),
            "provenance": _build_provenance(
                provider="RCSB PDB",
                accession=pid,
                url=resolved_url,
                cache_hit=False,
            ),
        }
        if cache is not None:
            cache.set("rcsb_entry", pid, meta_record, ttl_seconds=ttl_seconds)

    if include_structure:
        struct_data = fetch_rcsb_structure(
            pid,
            fmt=structure_format,
            cache=cache,
            client=client,
            transport=transport,
            ttl_seconds=ttl_seconds,
            timeout=timeout,
        )
        meta_record["structure"] = {
            "format": struct_data["format"],
            "size_bytes": struct_data["size_bytes"],
            "content": struct_data["content"],
            "cache_hit": struct_data["provenance"]["cache_hit"],
        }
    return meta_record
