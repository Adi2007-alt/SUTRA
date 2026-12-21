"""Extensible biological database provider registry for SŪTRA.

Each provider declares strict anti-SSRF accession validation, selectable
``data_facets``, honest ``default_source_type`` provenance tags, and an
injectable-transport adapter callable.

Note on excluded providers:
  - **KEGG** is NOT enabled by default because direct programmatic access to
    the KEGG REST API is restricted to academic use and requires licensing for
    commercial/non-academic redistribution.
"""

from __future__ import annotations

import copy
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx

from databases.cache import DEFAULT_CACHE_TTL_SECONDS, DatabaseCache
from databases.clients import (
    DEFAULT_TIMEOUT_SECONDS,
    DatabaseValidationError,
    _http_get_bounded,
)

VALID_SOURCE_TYPES = frozenset({
    "database_retrieved",
    "experimental",
    "predicted",
    "curated",
})

# Safe search term regex when a provider supports keyword/name queries.
# Strictly forbids URL schemes, slashes, backslashes, query/fragment chars,
# traversal dots (".."), quotes, and control characters.
SAFE_SEARCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.,()+-]{1,99}$")

EXCLUDED_PROVIDERS: list[dict[str, str]] = [
    {
        "provider_id": "kegg",
        "display_name": "KEGG",
        "status": "not_enabled",
        "reason": (
            "KEGG REST API is restricted to academic use and requires a commercial "
            "license for redistribution. Not enabled by default; use Reactome or Rhea "
            "for openly licensed pathways and balanced reactions."
        ),
    }
]


@dataclass(frozen=True)
class DataFacet:
    """Describes a single selectable data facet offered by a provider."""

    facet_id: str
    label: str
    description: str
    default: bool = False
    format: str = "json"  # e.g., json, fasta, genbank, embl, pdb, mmcif, sdf, xml, tsv


@dataclass(frozen=True)
class ProviderSpec:
    """Metadata and execution contract for a biological database provider."""

    provider_id: str
    display_name: str
    category: str
    description: str
    base_url: str
    example_accessions: tuple[str, ...]
    accession_regex: str
    data_facets: tuple[DataFacet, ...]
    default_source_type: str
    fetcher: Callable[..., dict[str, Any]]
    allow_search: bool = False
    data_type_default: str = "other"
    notes: str = ""
    _compiled_re: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.default_source_type not in VALID_SOURCE_TYPES:
            raise ValueError(
                f"Invalid default_source_type '{self.default_source_type}' for provider '{self.provider_id}'."
            )
        if not self.data_facets:
            raise ValueError(f"Provider '{self.provider_id}' must declare at least one data facet.")
        object.__setattr__(self, "_compiled_re", re.compile(self.accession_regex))

    def facet_ids(self) -> list[str]:
        return [f.facet_id for f in self.data_facets]

    def default_facets(self) -> list[str]:
        defaults = [f.facet_id for f in self.data_facets if f.default]
        return defaults if defaults else [self.data_facets[0].facet_id]

    def validate_query(self, raw_query: str) -> tuple[str, bool]:
        """Validate ``raw_query`` against accession whitelist (and optional safe search).

        Returns ``(normalized_query, is_accession)``.
        Raises ``DatabaseValidationError`` on any potential SSRF, path traversal,
        control character, or unsupported format.
        """
        q = (raw_query or "").strip()
        if not q:
            raise DatabaseValidationError(
                f"Query or accession for provider '{self.provider_id}' cannot be empty."
            )
        # Hard anti-SSRF / injection guard checked before regex matching
        forbidden_tokens = ("://", "..", "/", "\\", "?", "&", "#", "@", "\x00", "\r", "\n", ";")
        if any(tok in q for tok in forbidden_tokens):
            raise DatabaseValidationError(
                f"Rejected unsafe characters in '{self.provider_id}' query '{raw_query}'."
            )
        if self._compiled_re.match(q):
            return q, True
        if self.allow_search and SAFE_SEARCH_RE.match(q):
            return q, False
        examples = ", ".join(self.example_accessions[:3])
        raise DatabaseValidationError(
            f"Invalid accession/query '{raw_query}' for provider '{self.display_name}'. "
            f"Expected format like: {examples}."
        )

    def resolve_facets(self, requested: Optional[list[str]]) -> list[str]:
        if not requested:
            return self.default_facets()
        allowed = set(self.facet_ids())
        cleaned: list[str] = []
        seen: set[str] = set()
        for f in requested:
            fid = (f or "").strip().lower()
            if not fid:
                continue
            if fid not in allowed:
                raise DatabaseValidationError(
                    f"Unsupported facet '{fid}' for provider '{self.provider_id}'. "
                    f"Valid facets: {', '.join(sorted(allowed))}."
                )
            if fid not in seen:
                cleaned.append(fid)
                seen.add(fid)
        return cleaned if cleaned else self.default_facets()

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "category": self.category,
            "description": self.description,
            "base_url": self.base_url,
            "example_accessions": list(self.example_accessions),
            "accession_regex": self.accession_regex,
            "allow_search": self.allow_search,
            "default_source_type": self.default_source_type,
            "data_type_default": self.data_type_default,
            "data_facets": [asdict(f) for f in self.data_facets],
            "default_facets": self.default_facets(),
            "notes": self.notes,
        }


def build_provider_provenance(
    provider_id: str,
    provider_name: str,
    accession: str,
    urls: list[str] | str,
    source_type: str,
    facets: list[str],
    cache_hit: bool = False,
    notes: Optional[str] = None,
) -> dict[str, Any]:
    """Construct a standardized provenance block for a provider fetch."""
    url_list = [urls] if isinstance(urls, str) else list(urls)
    if source_type not in VALID_SOURCE_TYPES:
        source_type = "database_retrieved"
    default_note = (
        f"Retrieved from {provider_name} (source_type='{source_type}'). "
        "Explicitly distinguishes experimental, predicted, curated, and database_retrieved records."
    )
    return {
        "source_type": source_type,
        "origin_tag": source_type,
        "provider_id": provider_id,
        "provider": provider_name,
        "accession": accession,
        "facets": list(facets),
        "url": url_list[0] if url_list else "",
        "urls": url_list,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "cache_hit": cache_hit,
        "notes": notes or default_note,
    }


def fetch_json_bounded(
    url: str,
    params: Optional[dict[str, str]] = None,
    headers: Optional[dict[str, str]] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[Any, str]:
    """HTTP GET helper returning parsed JSON and resolved URL."""
    import json
    from databases.clients import DatabaseLookupError

    if headers:
        owns = client is None
        active = client or httpx.Client(
            transport=transport,
            timeout=timeout,
            headers=headers,
            follow_redirects=True,
        )
        try:
            body, resolved = _http_get_bounded(
                url, params=params, client=active, timeout=timeout
            )
        finally:
            if owns:
                active.close()
    else:
        body, resolved = _http_get_bounded(
            url, params=params, client=client, transport=transport, timeout=timeout
        )
    try:
        return json.loads(body.decode("utf-8")), resolved
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatabaseLookupError(f"Invalid JSON received from {resolved}: {exc}") from exc


class ProviderRegistry:
    """In-memory registry of biological database providers."""

    def __init__(self) -> None:
        self._providers: dict[str, ProviderSpec] = {}

    def register(self, spec: ProviderSpec) -> None:
        self._providers[spec.provider_id.lower()] = spec

    def get(self, provider_id: str) -> ProviderSpec:
        pid = (provider_id or "").strip().lower()
        if pid not in self._providers:
            raise DatabaseValidationError(
                f"Unknown database provider '{provider_id}'. "
                f"Available providers: {', '.join(sorted(self._providers.keys()))}."
            )
        return self._providers[pid]

    def list_specs(self) -> list[ProviderSpec]:
        return list(self._providers.values())

    def catalog(self) -> dict[str, Any]:
        return {
            "providers": [spec.to_public_dict() for spec in self._providers.values()],
            "excluded_providers": list(EXCLUDED_PROVIDERS),
            "total_enabled": len(self._providers),
        }

    def fetch(
        self,
        provider_id: str,
        query_or_accession: str,
        facets: Optional[list[str]] = None,
        force_refresh: bool = False,
        cache: Optional[DatabaseCache] = None,
        client: Optional[httpx.Client] = None,
        transport: Optional[httpx.BaseTransport] = None,
        ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        spec = self.get(provider_id)
        norm_query, is_accession = spec.validate_query(query_or_accession)
        resolved_facets = spec.resolve_facets(facets)
        cache_key = f"{norm_query.upper() if is_accession else norm_query.lower()}:{'+'.join(sorted(resolved_facets))}"

        if cache is not None and not force_refresh:
            cached = cache.get(f"hub:{spec.provider_id}", cache_key)
            if cached is not None:
                out = copy.deepcopy(cached)
                if "provenance" in out and isinstance(out["provenance"], dict):
                    out["provenance"]["cache_hit"] = True
                return out

        result = spec.fetcher(
            query_or_accession=norm_query,
            is_accession=is_accession,
            facets=resolved_facets,
            client=client,
            transport=transport,
            timeout=timeout,
            cache=None if force_refresh else cache,
            ttl_seconds=ttl_seconds,
        )
        # Ensure consistent top-level envelope keys
        result.setdefault("provider", spec.provider_id)
        result.setdefault("display_name", spec.display_name)
        result.setdefault("query_or_accession", norm_query)
        result.setdefault("facets", resolved_facets)
        result.setdefault("category", spec.category)
        result.setdefault("data_type", spec.data_type_default)
        if "provenance" not in result or not isinstance(result["provenance"], dict):
            result["provenance"] = build_provider_provenance(
                provider_id=spec.provider_id,
                provider_name=spec.display_name,
                accession=norm_query,
                urls=[spec.base_url],
                source_type=spec.default_source_type,
                facets=resolved_facets,
                cache_hit=False,
            )
        else:
            result["provenance"].setdefault("source_type", spec.default_source_type)
            result["provenance"].setdefault("origin_tag", result["provenance"]["source_type"])
            result["provenance"].setdefault("provider_id", spec.provider_id)
            result["provenance"].setdefault("facets", resolved_facets)
            result["provenance"].setdefault("cache_hit", False)

        if cache is not None:
            cache.set(f"hub:{spec.provider_id}", cache_key, result, ttl_seconds=ttl_seconds)
        return result


default_registry = ProviderRegistry()


def list_providers() -> list[dict[str, Any]]:
    import databases.providers  # noqa: F401 - ensures providers registered

    return [s.to_public_dict() for s in default_registry.list_specs()]


def get_provider_catalog() -> dict[str, Any]:
    import databases.providers  # noqa: F401

    return default_registry.catalog()


def get_provider(provider_id: str) -> ProviderSpec:
    import databases.providers  # noqa: F401

    return default_registry.get(provider_id)


def fetch_from_provider(
    provider_id: str,
    query_or_accession: str,
    facets: Optional[list[str]] = None,
    force_refresh: bool = False,
    cache: Optional[DatabaseCache] = None,
    client: Optional[httpx.Client] = None,
    transport: Optional[httpx.BaseTransport] = None,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    import databases.providers  # noqa: F401

    return default_registry.fetch(
        provider_id=provider_id,
        query_or_accession=query_or_accession,
        facets=facets,
        force_refresh=force_refresh,
        cache=cache,
        client=client,
        transport=transport,
        ttl_seconds=ttl_seconds,
        timeout=timeout,
    )
